import { nav, readRepoFile, getSettings, parseCSV, num, usd, pct, tone, esc, chartUrl, table, LOCAL_DATA } from "./core.js";

nav("fund.html");
const $ = (id) => document.getElementById(id);
const START = 100000;
const SLEEVES = { turbo: "Turbo Nasdaq: 3x fund (TQQQ) while the trend is up", volatility: "Short volatility: SVXY while the market is calm",
  bitcoin: "Bitcoin fund (IBIT) while the trend is up", breakouts: "Stock breakouts: big jumps on heavy trading, held 20 days",
  options: "Options: Nasdaq (QQQ) calls while the trend is up" };
const read = async (f) => {
  if (!LOCAL_DATA) return readRepoFile(`fund/${f}`, "paper-data");
  const r = await fetch(LOCAL_DATA + f); return r.ok ? r.text() : null;
};
const json = async (f) => { const t = await read(f); return t ? JSON.parse(t) : null; };
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${k}</div><div class="v ${cls}">${v}</div><div class="s">${s}</div></div>`;
const day = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });

// Two lines, bot and S&P 500, labelled in a legend and on hover.
function twoLines(host, rows) {
  if (rows.length < 2) { host.innerHTML = `<p class="empty">The chart starts after two trading days.</p>`; return; }
  const W = host.clientWidth || 600, H = 240, l = 64, r = 12, t = 12, b = 26, all = rows.flatMap(x => [x.a, x.b]);
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo || 1) * 0.06; lo -= pad; hi += pad;
  const X = (i) => l + i / (rows.length - 1) * (W - l - r), Y = (v) => t + (1 - (v - lo) / (hi - lo)) * (H - t - b);
  const path = (k) => rows.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p[k]).toFixed(1)}`).join("");
  const grid = [0, 1, 2, 3].map(i => lo + pad + (hi - lo - 2 * pad) * i / 3).map(v =>
    `<line class="grid" x1="${l}" x2="${W - r}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${l - 8}" y="${Y(v) + 4}" text-anchor="end">${v >= 1e6 ? `$${(v / 1e6).toFixed(1)}M` : `$${Math.round(v).toLocaleString()}`}</text>`).join("");
  host.innerHTML = `<div style="font-size:12px;margin-bottom:6px"><span class="pos">━ Bot</span> &nbsp; <span class="muted">╍ S&amp;P 500</span></div>
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Bot value compared with the S&amp;P 500">${grid}
    <text class="axis" x="${l}" y="${H - 6}">${esc(day(rows[0].day))}</text><text class="axis" x="${W - r}" y="${H - 6}" text-anchor="end">${esc(day(rows.at(-1).day))}</text>
    <path class="line" style="stroke:var(--text-2);stroke-dasharray:5 4" d="${path("b")}"/><path class="line pos" d="${path("a")}"/>
    <line class="cross" y1="${t}" y2="${H - b}" visibility="hidden"/><rect class="hit" x="${l}" y="${t}" width="${W - l - r}" height="${H - t - b}"/></svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg"), tip = host.querySelector(".chart-tip"), cross = host.querySelector(".cross");
  host.querySelector(".hit").addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(rows.length - 1, Math.round(((e.clientX - box.left) * W / box.width - l) / (W - l - r) * (rows.length - 1))));
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible");
    tip.innerHTML = `${esc(day(rows[i].day))}<br><b class="pos">Bot ${usd(rows[i].a)}</b><br>S&amp;P 500 ${usd(rows[i].b)}`;
    tip.style.display = "block"; tip.style.top = "30px";
    tip.style.left = `${Math.min(X(i) / W * box.width + 12, box.width - tip.offsetWidth - 4)}px`;
  });
  host.querySelector(".hit").addEventListener("pointerleave", () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); });
}

// Independent of the Python code: re-add the journal here and check every fingerprint.
async function recheck(journal) {
  const cols = ["seq", "day", "sleeve", "type", "ticker", "qty", "price", "cash_delta", "cash_after", "plan_id", "recorded_at"];
  let prev = "start"; const cash = {};
  for (const r of journal) {
    const bytes = new TextEncoder().encode(`${prev}|${cols.map(c => r[c]).join("|")}`);
    const h = [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map(x => x.toString(16).padStart(2, "0")).join("");
    if (h !== r.hash) return `entry ${r.seq} was edited`;
    prev = h;
    cash[r.sleeve] = Math.round(((cash[r.sleeve] || 0) + num(r.cash_delta)) * 100) / 100;
    if (Math.abs(cash[r.sleeve] - num(r.cash_after)) > 0.005) return `entry ${r.seq} does not add up`;
  }
  return null;
}

async function live() {
  const [card, audit, state, eq, jr] = await Promise.all([json("summary.json"), json("audit.json"), json("state.json"), read("equity.csv"), read("journal.csv")]);
  if (!card) { $("verdict").innerHTML = `<div class="notice warn">The bot hasn't run yet. It starts on the first weekday evening after this is merged to <code>main</code>.</div>`; return; }
  const cls = { Working: "ok", "Not working": "err" }[card.verdict] || "warn";
  const stale = (Date.now() - new Date(card.updated_at)) / 864e5;
  $("verdict").innerHTML = `<div class="notice ${cls}"><b>${esc(card.verdict)}.</b> ${esc(card.explanation)}</div>` +
    (stale > 5 ? `<div class="notice err">The bot hasn't run for ${Math.floor(stale)} days. Check the repo's Actions tab.</div>` : "");
  const equity = parseCSV(eq), journal = parseCSV(jr);
  if (card.value != null) {
    $("kpis").innerHTML = kpi("Bot", usd(card.value), `started with ${usd(START)} on ${esc(day(card.started))}`) +
      kpi("Bot return", pct(card.return_pct), `worst drop ${card.max_drawdown_pct.toFixed(1)}%`, tone(card.return_pct)) +
      kpi("S&amp;P 500 return", pct(card.spy_return_pct), `worst drop ${card.spy_max_drawdown_pct.toFixed(1)}%`, tone(card.spy_return_pct));
    const last = equity.at(-1), put = {}, own = {};
    journal.forEach(r => {
      if (["START", "MOVE"].includes(r.type)) put[r.sleeve] = (put[r.sleeve] || 0) + num(r.cash_delta);
      if (["BUY", "SELL", "SPLIT"].includes(r.type)) { const o = own[r.sleeve] ||= {}; o[r.ticker] = (o[r.ticker] || 0) + num(r.qty); }
    });
    $("sleeves").innerHTML = table([
      { label: "Bet", cls: () => "wrap", get: r => SLEEVES[r.k] },
      { label: "Holding now", cls: () => "wrap", get: r => Object.entries(own[r.k] || {}).filter(([, q]) => q > 1e-5).map(([t]) => t).join(", ") || "cash" },
      { label: "Value", num: 1, get: r => usd(last[r.k]) },
      { label: "Gain / loss", num: 1, html: r => { const g = num(last[r.k]) - put[r.k]; return `<span class="${tone(g)}">${usd(g, true)}</span>`; } },
    ], Object.keys(SLEEVES).map(k => ({ k })));
  }
  twoLines($("chart"), equity.map(e => ({ day: e.day, a: num(e.total), b: num(e.benchmark) })));

  const mine = await recheck(journal);
  const checks = [...audit.checks, { title: "Your browser agrees", how: "This page just re-added the record with separate code", status: mine ? "fail" : "pass", problems: mine ? [mine] : [] }];
  const bad = checks.some(c => c.status === "fail");
  $("audit-badge").innerHTML = `<span class="badge ${bad ? "red" : "green"}">${bad ? "Problem found" : "All checks passed"}</span>`;
  $("audit-time").textContent = `checked ${new Date(audit.checked_at).toLocaleString()}`;
  $("audit").innerHTML = checks.map(c => `<div class="check-row"><div class="icon ${c.status === "pass" ? "pos" : c.status === "fail" ? "neg" : "muted"}">${c.status === "pass" ? "✓" : c.status === "fail" ? "✗" : "…"}</div>
    <div>${esc(c.title)}<div class="muted">${esc(c.how)}${c.status === "waiting" ? " (nothing to check yet)" : ""}</div>${c.problems.map(p => `<div class="neg">${esc(p)}</div>`).join("")}</div></div>`).join("");
  const s = getSettings(), base = `https://github.com/${encodeURIComponent(s.owner)}/${encodeURIComponent(s.repo)}`;
  $("links").innerHTML = `Outside proof: <a href="${base}/issues?q=label%3Atrade-plan">emailed plans</a> and <a href="${base}/commits/paper-data/fund">saved records</a>, both dated by GitHub.`;

  $("trades").innerHTML = table([
    { label: "Date", get: r => r.day }, { label: "", html: r => `<span class="badge ${r.type === "BUY" ? "green" : "gray"}">${esc(r.type)}</span>` },
    { label: "What", html: r => r.ticker.includes(" ") ? `<span class="ticker">${esc(r.ticker)}</span>` : `<a class="ticker" href="${chartUrl(r.ticker)}" target="_blank" rel="noopener">${esc(r.ticker)}</a>` },
    { label: "Amount", num: 1, get: r => usd(Math.abs(num(r.cash_delta))) }, { label: "Price", num: 1, get: r => usd(r.price) }, { label: "Part", get: r => r.sleeve },
  ], journal.filter(r => ["BUY", "SELL"].includes(r.type) && r.sleeve !== "benchmark").reverse(), "No trades yet.");

  const last = journal.filter(r => r.plan_id.startsWith("plan-")).at(-1)?.plan_id;
  const id = state.pending?.id || last, plan = id && await json(`plans/${id}.json`);
  if (plan) {
    $("plan-note").textContent = `made after the ${day(plan.based_on_close)} close · ${state.pending ? "trades at the next open" : "done"}`;
    $("plan").innerHTML = table([
      { label: "Action", html: r => `<span class="badge ${r.side === "BUY" ? "green" : "yellow"}">${esc(r.side)}</span>` },
      { label: "What", html: r => `<span class="ticker">${esc(r.ticker)}</span> <span class="muted">${esc(plan.names?.[r.ticker] || "")}</span>` },
      { label: "Price then", num: 1, get: r => usd(plan.estimates[r.ticker]) }, { label: "Why", cls: () => "wrap", get: r => r.why },
    ], plan.orders.filter((o, i, all) => o.sleeve !== "benchmark" && !(o.quiet && all.some(x => !x.quiet)) && all.findIndex(x => x.side === o.side && x.ticker === o.ticker && x.sleeve !== "benchmark") === i), "This plan only moved money between bets.");
  }
}

async function past() {
  const b = await (await fetch("backtest.json")).json(), all = b.results.all;
  const recent = b.years.filter(y => y.year >= "2024"), grow = (k) => (recent.reduce((a, y) => a * (1 + y[k] / 100), 1) - 1) * 100;
  $("bt-note").textContent = `A replay of the same code from ${day(b.start)} to ${day(b.end)}. Treat it with suspicion: these bets were picked because they did well in these years, option prices are estimates, and Bitcoin's rise is unlikely to repeat. Since 2024 alone the bot made ${grow("fund").toFixed(0)}% and the S&P 500 made ${grow("spy").toFixed(0)}%.`;
  twoLines($("bt-chart"), b.monthly.map(m => ({ day: m.day, a: m.total, b: m.benchmark })));
  $("bt").innerHTML = table([
    { label: "Period", get: r => r[0] === "all" ? "Everything" : r[0] },
    { label: "Bot, per year", num: 1, get: r => pct(r[1].total.yearly_return) }, { label: "S&P 500, per year", num: 1, get: r => pct(r[1].benchmark.yearly_return) },
    { label: "Bot worst drop", num: 1, get: r => `${r[1].total.worst_drop}%` }, { label: "S&P 500 worst drop", num: 1, get: r => `${r[1].benchmark.worst_drop}%` },
  ], Object.entries(b.results));
}

live().catch(e => { $("verdict").innerHTML = `<div class="notice err">${esc(e.message)}</div>`; });
past().catch(() => { $("bt-note").textContent = "Backtest results could not be loaded."; });
