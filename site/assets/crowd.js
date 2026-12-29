import { nav, num, pct, tone, esc, shortTable, table } from "./core.js";
import { doc, rows } from "./db.js";

nav("crowd.html");
const $ = (id) => document.getElementById(id);
const MOOD = { up: ["green", "▲ Up"], down: ["red", "▼ Down"], split: ["yellow", "Split"], quiet: ["gray", "Unclear"] };
const REASON = { tip: "Tips", fear: "Fear", vibe: "Vibe" };
const STATUS = { testing: ["yellow", "Testing"], "worth a look": ["green", "✓ Passed"], "not working": ["red", "✗ Not working"], "not proven": ["gray", "Not proven"] };
const FORENSIC = {
  BAD_DATA_RETAIL_TRAP: ["red", "⚠ Bad-data trap"],
  PRO_EXIT_LIQUIDITY: ["amber", "⚠ Pros selling into crowd"],
  QUIET_BROKER_ACCUMULATION: ["cyan", "✓ Quiet broker buy"],
  PRO_CONFIRMED_CATALYST: ["green", "✓ Broker-backed"],
  RETAIL_PANIC_PRO_ABSORPTION: ["cyan", "Pro bid into fear"],
  CONFIRMED_RISK_OFF: ["red", "Both selling"],
  BALANCED_PARTICIPATION: ["gray", "Mixed flow"],
};

const badge = ([c, t]) => `<span class="badge ${c}">${t}</span>`;
const colored = (x) => `<span class="${tone(x)}">${pct(x)}</span>`;
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const stock = (r) => `<a class="ticker" href="https://stocktwits.com/symbol/${encodeURIComponent(r.ticker)}" target="_blank" rel="noopener noreferrer">${esc(r.ticker)}</a>`;
const sum = (list, k) => list.reduce((a, r) => a + (num(r[k]) || 0), 0);
const when = (iso) => new Date(iso).toLocaleString("en-US", { timeZone: "America/New_York", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

const moodOf = (bull, bear) => bull + bear < 8 ? "quiet" : bull / (bull + bear) >= 0.75 ? "up" : bull / (bull + bear) <= 0.45 ? "down" : "split";

// Tips, fear and vibes as three labelled bars, so it never relies on color alone.
const mix = (r) => num(r.messages) ? `<div class="mix">${Object.keys(REASON).map(k => { const p = Math.round(num(r[k]) / num(r.messages) * 100); return `<span>${REASON[k]}</span><i><b class="${k}" style="width:${p}%"></b></i><em>${p}%</em>`; }).join("")}</div>` : "—";

let FMAP = new Map();
let CALLMAP = new Map();

function forensicCell(ticker) {
  const f = FMAP.get(ticker);
  if (!f) return `<span class="muted">—</span>`;
  const tag = FORENSIC[f.forensic_regime] || ["gray", "Mixed"];
  const trf = f.finra_trf?.trf_off_exchange_pct;
  const oc = f.session_clock?.open_to_close_ratio;
  return `${badge(tag)}<div class="small muted">Bad-data ${f.retail_bad_data_score.toFixed(0)} · Pro ${f.pro_conviction_score.toFixed(0)}${trf != null ? ` · ${trf.toFixed(0)}% off-exch` : ""}${oc != null ? ` · ${oc.toFixed(1)}x open/close` : ""}</div>`;
}

// Past calls show the verdict recorded on the evening of the call, never today's (no hindsight).
function callCell(c) {
  const a = CALLMAP.get(`${c.day}|${c.ticker}`);
  if (!a || a.forensic_regime === "UNSCORED") return `<span class="muted">not checked that day</span>`;
  const tag = FORENSIC[a.forensic_regime] || ["gray", "Mixed"];
  const sc = (v) => (v == null ? "—" : Number(v).toFixed(0));
  return `${badge(tag)}<div class="small muted">Bad-data ${sc(a.retail_bad_data_score)} · Pro ${sc(a.pro_conviction_score)}${a.trf_off_exchange_pct != null ? ` · ${Number(a.trf_off_exchange_pct).toFixed(0)}% off-exch` : ""}</div>`;
}

async function loadForensics() {
  const [cloudF, localR] = await Promise.all([
    doc("forensics").catch(() => null),
    fetch("research.json", { cache: "no-store" }).then(r => r.ok ? r.json() : null).catch(() => null),
  ]);
  const bundledF = localR?.retail_vs_pro_forensics || null;
  if (cloudF && (!bundledF || (cloudF.as_of || "") >= (bundledF.as_of || ""))) return cloudF;
  return bundledF;
}

function draw(now) {
  const v = $("show").value, by = (k) => [...now].sort((a, b) => (num(b[k]) || 0) - (num(a[k]) || 0));
  let list;
  if (v === "traps") {
    list = [...now]
      .filter(r => ["BAD_DATA_RETAIL_TRAP", "PRO_EXIT_LIQUIDITY"].includes(FMAP.get(r.ticker)?.forensic_regime))
      .sort((a, b) => (FMAP.get(b.ticker)?.retail_bad_data_score || 0) - (FMAP.get(a.ticker)?.retail_bad_data_score || 0));
  } else if (v === "pro") {
    list = [...now]
      .filter(r => ["QUIET_BROKER_ACCUMULATION", "PRO_CONFIRMED_CATALYST", "RETAIL_PANIC_PRO_ABSORPTION"].includes(FMAP.get(r.ticker)?.forensic_regime))
      .sort((a, b) => (FMAP.get(b.ticker)?.pro_conviction_score || 0) - (FMAP.get(a.ticker)?.pro_conviction_score || 0));
  } else {
    list = v === "buzz" || v === "mentions" ? by(v) : by("mentions").filter(r => v === "up" || v === "down" ? r.mood === v : r.reason === v);
  }
  $("stocks").innerHTML = shortTable([
    { label: "Stock", cls: () => "wrap", html: r => `${stock(r)}<div class="small muted">${r.mentions} posts${num(r.buzz) ? `, <span class="${num(r.buzz) >= 3 ? "pos" : ""}">${num(r.buzz).toFixed(1)}x usual</span>` : ""}</div>` },
    { label: "Crowd says", html: r => badge(MOOD[r.mood]) },
    { label: "Based on", html: mix },
    { label: "Brokers vs. Crowd", cls: () => "wrap", html: r => forensicCell(r.ticker) },
    { label: "Price today", num: 1, html: r => colored(r.change_pct) },
  ], list, 8, "None matching this filter right now.");
}

function renderForensicsCard(forensics) {
  const host = $("forensics-highlights");
  if (!forensics?.tickers?.length) {
    host.innerHTML = `<p class="empty">Forensic broker comparison will appear after the next research scan.</p>`;
    return;
  }
  const interesting = forensics.tickers.filter(
    r => r.forensic_regime !== "BALANCED_PARTICIPATION" || r.social?.reddit_buzz_x >= 2.0
  );
  host.innerHTML = shortTable([
    { label: "Stock", html: r => `<b>${esc(r.ticker)}</b> <span class="muted">$${num(r.price).toFixed(2)}</span>` },
    { label: "Verdict", html: r => badge(FORENSIC[r.forensic_regime] || ["gray", r.forensic_regime]) },
    { label: "Bad-Data / Pro", num: 1, html: r => `<span class="${r.retail_bad_data_score >= 55 ? "neg" : ""}">${r.retail_bad_data_score.toFixed(0)}</span> / <span class="${r.pro_conviction_score >= 55 ? "pos" : ""}">${r.pro_conviction_score.toFixed(0)}</span>` },
    { label: "Off-Exch TRF", num: 1, get: r => `${r.finra_trf.trf_off_exchange_pct.toFixed(1)}% (${r.finra_trf.short_exempt_pct.toFixed(2)}% ex)` },
    { label: "Open / Close 30m", num: 1, get: r => `${r.session_clock.open_to_close_ratio.toFixed(2)}x` },
    { label: "Why (Microstructure Evidence)", cls: () => "wrap", html: r => esc((r.evidence || []).slice(0, 2).join(" · ") || "Balanced lit & off-exchange participation") },
  ], interesting.length ? interesting : forensics.tickers, 8);
}

async function main() {
  const [now, score, calls, forensics] = await Promise.all([
    rows("crowd_now", "", "ticker"),
    rows("crowd_score", "", "topic,bucket.desc"),
    rows("crowd_calls", `day=gte.${new Date(Date.now() - 21 * 864e5).toISOString().slice(0, 10)}`, "day.desc,buzz.desc,ticker"),
    loadForensics(),
  ]);
  if (forensics?.tickers) {
    FMAP = new Map(forensics.tickers.map(t => [t.ticker, t]));
    CALLMAP = new Map((forensics.audited_crowd_calls || []).map(a => [`${a.day}|${a.ticker}`, a]));
  }
  renderForensicsCard(forensics);

  const passed = score.filter(s => s.status === "worth a look"), days = Math.max(0, ...score.map(s => s.days));
  $("verdict").innerHTML = passed.length ? `<div class="notice ok"><b>The crowd has passed the test on: ${passed.map(s => esc(s.bucket)).join(", ")}.</b> Worth a small try, not a promise.</div>`
    : `<div class="notice warn"><b>Don't buy because of this yet.</b> Day ${days} of 60 in finding out whether the crowd is ever right. People also hype stocks they want to sell to you.</div>`;
  if (!now.length) { $("stocks").innerHTML = `<p class="empty">The first check has not run yet.</p>`; return; }
  $("sub").textContent += ` Last: ${when(now[0].at)} New York.`;

  const trapCount = now.filter(r => ["BAD_DATA_RETAIL_TRAP", "PRO_EXIT_LIQUIDITY"].includes(FMAP.get(r.ticker)?.forensic_regime)).length;
  const bull = sum(now, "bull"), bear = sum(now, "bear"), top = [...now].sort((a, b) => (num(b.buzz) || 0) - (num(a.buzz) || 0))[0], loud = [...now].sort((a, b) => b.mentions - a.mentions)[0];
  $("kpis").innerHTML = kpi("Crowd mood", bull + bear ? `${Math.round(bull / (bull + bear) * 100)}% positive` : "—", "of tagged posts. This crowd is usually positive") +
    kpi("Biggest surge", top.ticker, `${num(top.buzz).toFixed(1)}x its usual talk`) +
    kpi("Most talked about", loud.ticker, `${loud.mentions} Reddit posts in a day`) +
    kpi("Bad-data traps now", String(trapCount), "crowd surges lacking broker/lit backing", trapCount > 0 ? "neg" : "");

  const groups = Object.values(now.reduce((a, r) => { (a[r.theme] ||= { theme: r.theme, list: [] }).list.push(r); return a; }, {})).map(g => {
    const t = Object.fromEntries(["mentions", "messages", "bull", "bear", "tip", "fear", "vibe"].map(k => [k, sum(g.list, k)]));
    return { ...g, ...t, mood: moodOf(t.bull, t.bear), change: sum(g.list, "change_pct") / g.list.length };
  }).filter(g => g.theme !== "Other").sort((a, b) => b.mentions - a.mentions || b.messages - a.messages);
  $("themes").innerHTML = shortTable([
    { label: "Group", cls: () => "wrap", html: g => `<b>${esc(g.theme)}</b><div class="small muted">${g.list.slice(0, 5).map(r => esc(r.ticker)).join(", ")}${g.list.length > 5 ? "…" : ""}<br>${g.mentions} posts</div>` },
    { label: "Crowd says", html: g => badge(MOOD[g.mood]) },
    { label: "Based on", html: mix },
    { label: "Price today", num: 1, html: g => colored(g.change) },
  ], groups, 6);

  draw(now);
  $("show").addEventListener("change", () => draw(now));

  const names = { up: "Crowd said up", down: "Crowd said down", tip: "Mostly tips", fear: "Mostly fear", vibe: "Mostly a vibe", unclear: "No clear reason" };
  $("score").innerHTML = table([
    { label: "", get: s => names[s.bucket] }, { label: "Verdict", html: s => badge(STATUS[s.status]) }, { label: "Evidence", get: s => `${s.days} of 60 days` }, { label: "Calls", num: 1, get: s => s.calls },
    { label: "Right", num: 1, get: s => `${Math.round(num(s.right_pct))}%` }, { label: "Next day vs S&P 500", num: 1, html: s => colored(s.beat_spy_1d) }, { label: "5 days vs S&P 500", num: 1, html: s => colored(s.beat_spy_5d) },
  ], score, "No results yet. The first ones come the evening after the first call.");
  $("calls").innerHTML = table([
    { label: "Day", get: c => new Date(c.day + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }) },
    { label: "Stock", html: stock },
    { label: "Crowd said", html: c => badge(MOOD[c.direction]) },
    { label: "Mostly", get: c => REASON[c.reason] || "—" },
    { label: "Surge", num: 1, get: c => `${num(c.buzz).toFixed(1)}x` },
    { label: "Broker check", cls: () => "wrap", html: callCell },
    { label: "Next day vs S&P 500", num: 1, html: c => c.beat_spy_1d == null ? "waiting" : colored(c.beat_spy_1d) },
    { label: "5 days vs S&P 500", num: 1, html: c => c.beat_spy_5d == null ? "waiting" : colored(c.beat_spy_5d) },
  ], calls.slice(0, 40), "None yet. Calls are only made when a surge has a clear mood.");
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(e.message)}).</div>`; });
