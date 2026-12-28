import { nav, tone, esc, table } from "./core.js";
import { loadSignals, localFile } from "./db.js";

nav("shmita.html");
const $ = (id) => document.getElementById(id);
const at = (d) => new Date(d.slice(0, 10) + "T12:00");
const day = (d) => d ? at(d).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "—";
const month = (d) => at(d).toLocaleDateString("en-US", { month: "long", year: "numeric" });
const until = (d) => Math.max(0, Math.round((at(d) - Date.now()) / 864e5));
const wait = (n) => n > 60 ? `in ${Math.round(n / 30.44)} months` : n === 1 ? "tomorrow" : n ? `in ${n} days` : "today";
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const points = (x) => `${x < 0 ? "−" : x > 0 ? "+" : ""}${Math.abs(x).toFixed(1)}`;

const big = (x) => Math.round(x).toLocaleString("en-US");
const times = (x) => `${x.toFixed(x < 10 ? 2 : 1)}x`;

function timeline(s) {
  const start = at(s.last_watch_ended), end = at(s.watch_until).getTime() + 120 * 864e5, X = (d) => Math.min(100, Math.max(0, (d - start) / (end - start) * 100));
  const now = X(Date.now()), a = X(at(s.watch_from)), b = X(at(s.watch_until));
  $("timeline").innerHTML = `<div class="plan-bar" role="img" aria-label="Own stocks until ${esc(day(s.watch_from))}, then watch for signs until ${esc(day(s.watch_until))}">
      <i class="own" style="width:${a}%">Own stocks</i><i class="out" style="width:${b - a}%">Watch</i><i class="own" style="width:${100 - b}%"></i><b style="left:${now}%"><span>Today</span></b></div>` +
    table([{ label: "When", html: r => r[0] }, { label: "What to do", cls: () => "wrap", html: r => r[1] }], [
      [`<b>${esc(day(s.watch_from))}</b>`, "Start watching. Keep your stocks until the signs come on. You get emails a year, 90 days and 14 days before."],
      ["Signs come on", `<b class="neg">Sell.</b> The S&P 500 is 10% below its one-year high <b>and</b> under its 200-day average. You get an email that evening.`],
      ["Rebound", `<b class="pos">Buy back.</b> Stocks climb 20% from their low. In the past that took ${s.daily.months_out.toFixed(0)} months on average. If the signs return, it sells again.`],
      [`<b>${esc(day(s.watch_until))}</b>`, "The watch ends, a year after the shmita year. Anything still out goes back into stocks."]]);
}

function signs(s) {
  const plan = s.signs.filter(x => x.plan), on = plan.filter(x => x.on).length;
  $("signs-count").innerHTML = `<span class="badge ${["green", "yellow", "red"][on]}">${on} of ${plan.length} sell signs on</span>`;
  $("signs-note").innerHTML = s.phase === "out" ? `The plan is out of stocks. It buys back if the S&P 500 closes above <b>${big(s.buy_above)}</b>. Today: ${big(s.price)}.`
    : `The S&P 500 is at <b>${big(s.price)}</b>. Both sell signs would be on below <b>${big(s.sell_below)}</b>, ${((1 - s.sell_below / s.price) * 100).toFixed(1)}% lower.` + (s.phase === "before" ? ` They only count for this plan from ${esc(day(s.watch_from))}. Before that, the trend alarm watches for you.` : "");
  $("signs").innerHTML = table([
    { label: "Sign", html: r => `<b>${esc(r.name)}</b>` }, { label: "", html: r => `<span class="badge ${r.on ? "red" : "green"}">${r.on ? "⚠ On" : "✓\u00a0Off"}</span>` },
    { label: "Now", cls: () => "wrap", html: r => esc(r.now) + (r.plan ? "" : ` <span class="muted">(background only)</span>`) }], s.signs);
}

function works(s) {
  const d = s.daily, j = s.july, h = s.hold;
  const won = s.cycles.filter(c => c.plan > c.stayed + 50).length, same = s.cycles.filter(c => Math.abs(c.plan - c.stayed) <= 50).length;
  $("works-note").innerHTML = `It came out ahead in ${won} of ${d.times} cycles, about even in ${same}, and behind in ${d.times - won - same}. <b>The big wins are the crashes:</b> when there was none, selling cost a little or nothing. Counting from 1930 and leaving out the best cycle, it still made ${times(d.without_best)} the money. ` +
    `Run in the other years of the 7-year cycle, the same plan mostly lost (${d.other_years.filter(x => x < 1).length} of 6), so the timing matters. The signs were picked after seeing this history, and it is only ${d.times} cycles, so part of it could be luck.`;
  $("works").innerHTML = table([{ label: "", get: r => r[0] }, { label: "Money vs never selling", num: 1, html: r => r[1] ? `<b>${times(r[1].all)}</b>` : "1x" }, { label: "Since 1959", num: 1, get: r => r[1] ? times(r[1].since_1959) : "1x" }, { label: "Worst drop since 1959", num: 1, get: r => `${r[2].worst_drop_pct.toFixed(0)}%` }],
    [["Daily signs (the plan)", d, d.follow], ["Fixed dates: July 1, back when the year ends", j, j.follow], ["Never sell", null, h]]);
}

const cash = (x) => x >= 1e6 ? `$${(x / 1e6).toFixed(1)} million` : `$${big(x)}`;
const short = (x) => x >= 1e9 ? `$${x / 1e9}B` : x >= 1e6 ? `$${x / 1e6}M` : `$${x / 1e3}k`;

function growthChart(s) {
  const host = $("growth"), pts = s.growth[$("since").value], last = pts.at(-1), W = host.clientWidth || 600, H = 260, l = 46, r = 10, t = 12, b = 24;
  $("growth-note").innerHTML = `<b>The shmita plan ended with ${times(last.plan / last.stayed)} the money.</b> $10,000 put in stocks in ${pts[0].year + 1} became <b class="pos">${cash(last.plan)}</b> by selling on the warning signs around each shmita and buying back on the rebound. Never selling: <b>${cash(last.stayed)}</b>. Before taxes. Each line up the side is 10 times more money.`;
  const top = Math.log10(Math.max(last.plan, last.stayed) * 1.3), lo = Math.log10(Math.min(...pts.flatMap(p => [p.plan, p.stayed])) * 0.9), X = (i) => l + i / (pts.length - 1) * (W - l - r), Y = (v) => t + (1 - (Math.log10(v) - lo) / (top - lo)) * (H - t - b);
  const line = (k) => pts.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p[k]).toFixed(1)}`).join("");
  let g = "";
  for (const c of s.cycles) { const i = +c.year - pts[0].year - 0.5, j = i + 2.2; if (i >= 0) g += `<rect x="${X(i)}" width="${X(j) - X(i)}" y="${t}" height="${H - t - b}" style="fill:var(--red);opacity:.14"/>`; }
  for (let e = Math.ceil(lo); e <= top; e++) g += `<line class="grid" x1="${l}" x2="${W - r}" y1="${Y(10 ** e)}" y2="${Y(10 ** e)}"/><text class="axis" x="${l - 5}" y="${Y(10 ** e) + 4}" text-anchor="end">${short(10 ** e)}</text>`;
  const every = pts.length > 60 ? 20 : 10;
  pts.forEach((p, i) => { if (p.year % every === 0 && i) g += `<text class="axis" x="${X(i)}" y="${H - 6}" text-anchor="middle">${p.year}</text>`; });
  host.innerHTML = `<div class="legend-row"><span class="pos">━ Shmita plan</span><span>╍ Never sold</span><span class="neg">▒ Shmita watch</span></div><svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Growth of $10,000: shmita plan ${esc(cash(last.plan))}, never selling ${esc(cash(last.stayed))}">${g}
    <path class="line" style="stroke:var(--text-2);stroke-dasharray:5 4" d="${line("stayed")}"/><path class="line pos" d="${line("plan")}"/><rect class="hit" x="${l}" y="${t}" width="${W - l - r}" height="${H - t - b}"/></svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg"), tip = host.querySelector(".chart-tip"), hit = host.querySelector(".hit");
  hit.addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect(), px = (e.clientX - box.left) * W / box.width, p = pts[Math.max(0, Math.min(pts.length - 1, Math.round((px - l) / (W - l - r) * (pts.length - 1))))];
    tip.innerHTML = `End of ${p.year}<br><b>Plan ${cash(p.plan)}</b><br>Never sold ${cash(p.stayed)}`;
    tip.style.display = "block"; tip.style.top = "30px"; tip.style.left = `${Math.max(0, Math.min(px / W * box.width + 12, box.width - tip.offsetWidth - 4))}px`;
  });
  hit.addEventListener("pointerleave", () => { tip.style.display = "none"; });
}

function money(s) {
  if (!s.growth) { $("growth-note").textContent = "These numbers arrive with the next evening update."; return; }
  $("since").addEventListener("change", () => growthChart(s));
  growthChart(s);
  $("cycles").innerHTML = table([{ label: "Watch", get: c => `${c.year}–${c.until.slice(2)}` }, { label: "Stayed in", num: 1, get: c => `$${big(c.stayed)}` }, { label: "Shmita plan", num: 1, html: c => `<b>$${big(c.plan)}</b>` },
    { label: "Difference", num: 1, html: c => { const d = c.plan - c.stayed; return Math.abs(d) < 50 ? "same" : `<span class="${tone(d)}">${d > 0 ? "+" : "−"}$${big(Math.abs(d))}</span>`; } }], s.cycles);
  const all = s.cycles.flatMap(c => c.trades).reverse();
  $("trades").innerHTML = `<details><summary class="muted">Show every sale</summary>` + table([{ label: "Sold", get: t => day(t.sold) }, { label: "Bought back", get: t => day(t.bought_back) }, { label: "Price", num: 1, html: t => `<span class="${t.price_pct < 0 ? "pos" : "neg"}">${points(t.price_pct)}%</span>` },
    { label: "100 shares became", num: 1, get: t => Math.round(t.shares_after * 100) }], all) + `</details><p class="muted">Sells and buys at the close a day after the sign. Includes T-bill interest and missed dividends, before taxes. The sign levels are the usual definitions of a correction and a new bull market, chosen after seeing this history, so expect less.</p>`;
}

const odds = (r) => `${r.crashes} of ${r.times}`, share = (r) => r.times ? r.crashes / r.times * 100 : 0;

function when(s) {
  const o = s.outlook, danger = (r) => r.month >= o.danger_from && r.month <= o.danger_to;
  $("when-note").innerHTML = `<b>Around ${esc(month(o.danger_from))} to ${esc(month(o.danger_to))}.</b> Owning stocks from that point in the cycle, you were hit by a crash within a year in up to <b>${odds(o.highest)}</b> cycles. ` +
    `For any random month it is about 1 in ${Math.round(100 / o.normal_pct)}. Right now it is ${odds(o.now)}. The plan starts watching before then, on ${esc(day(s.watch_from))}. ` +
    `This is how often it happened before, not a promise: ${o.highest.times} cycles is a small sample, and even in the worst month ${o.highest.times - o.highest.crashes} cycles passed with no crash.`;
  const from = o.now.month < o.year_early.month ? o.now.month : o.year_early.month, rows = o.months.filter(r => r.month >= from && r.month <= s.watch_until);
  const host = $("when-chart"), W = host.clientWidth || 600, H = 220, l = 40, r = 8, t = 18, b = 26, top = 60, bw = (W - l - r) / rows.length;
  const Y = (v) => t + (1 - v / top) * (H - t - b);
  let g = [0, 20, 40, 60].map(v => `<line class="grid" x1="${l}" x2="${W - r}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${l - 6}" y="${Y(v) + 4}" text-anchor="end">${v}%</text>`).join("");
  rows.forEach((p, i) => {
    const x = l + i * bw;
    g += `<rect x="${x + 1}" width="${Math.max(1, bw - 2)}" y="${Y(share(p))}" height="${Y(0) - Y(share(p))}" rx="2" style="fill:var(${danger(p) ? "--red" : "--muted"})"/>`;
    if (i && p.month.slice(5, 7) === "01") g += `<text class="axis" x="${x}" y="${H - 6}">${p.month.slice(0, 4)}</text>`;
    if (p.month === s.watch_from) g += `<line x1="${x}" x2="${x}" y1="${t}" y2="${Y(0)}" style="stroke:var(--text);stroke-width:2"/><text class="axis" x="${x + 4}" y="${t - 5}" style="fill:var(--text)">Watch starts</text>`;
    if (p.month === o.year_early.month) g += `<text class="axis" x="${x}" y="${Y(Math.max(share(p), o.normal_pct)) - 8}" style="fill:var(--text)">${esc(month(p.month).replace("July", "Jul"))}</text>`;
  });
  host.innerHTML = `<div class="legend-row"><span>■ Riskiest months are red</span><span>╍ Normal: ${o.normal_pct.toFixed(0)}%</span></div><svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Chance of a crash within a year, by month. The same numbers are in the table below">${g}
    <line x1="${l}" x2="${W - r}" y1="${Y(o.normal_pct)}" y2="${Y(o.normal_pct)}" style="stroke:var(--text);stroke-dasharray:5 4"/><rect class="hit" x="${l}" y="${t}" width="${W - l - r}" height="${H - t - b}"/></svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg"), tip = host.querySelector(".chart-tip"), hit = host.querySelector(".hit");
  hit.addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect(), px = (e.clientX - box.left) * W / box.width, p = rows[Math.max(0, Math.min(rows.length - 1, Math.floor((px - l) / bw)))];
    tip.innerHTML = `Holding from ${esc(month(p.month))}<br><b>${odds(p)}</b> had a crash within a year`;
    tip.style.display = "block"; tip.style.top = "30px"; tip.style.left = `${Math.max(0, Math.min(px / W * box.width + 12, box.width - tip.offsetWidth - 4))}px`;
  });
  hit.addEventListener("pointerleave", () => { tip.style.display = "none"; });
  $("when-table").innerHTML = `<details><summary class="muted">Show as a table</summary>` + table([{ label: "Holding from", get: p => month(p.month) }, { label: "Crash within a year", num: 1, get: odds }, { label: "Chance", num: 1, get: p => `${share(p).toFixed(0)}%` }], rows) + `</details>`;
}

function years(s, plans) {
  const o = s.outlook, early = plans.find(p => p.id === "july_year_before"), y = at(o.sell.month).getFullYear(), late = o.year_early.month < new Date().toISOString().slice(0, 10);
  $("year-title").textContent = late ? "Which year is the shmita?" : `Why not July ${y - 1}?`;
  $("year-note").innerHTML = `The last shmita year ended ${esc(day(s.last_ended))}. The next one is seven years later: <b>${esc(day(s.starts))} to ${esc(day(s.ends))}</b>. ` +
    `We are in year ${o.cycle_year} of 7 now.${late ? "" : ` July ${y - 1} is a full year before the usual July, and history says that is too soon.`}`;
  $("years").innerHTML = table([{ label: "Starting July 1", get: r => r[0] }, { label: "Crash within a year", num: 1, get: r => odds(r[1]) }, { label: "Selling helped", num: 1, get: r => r[2] }], [
    [`${y - 1}`, o.year_early, `${early.times_selling_helped} of ${early.times}`], [`${y} (when the plan starts)`, o.sell, `${s.july.helped} of ${s.july.times}`]]) +
    `<p class="muted">"Selling helped" is for selling on that day: it buys back in July ${y} for the first row, and when the shmita year ends for the second.</p>`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const YEAR = ["the start year", "year 2", "year 3"];

function pathChart(host, rows) {
  const W = host.clientWidth || 600, H = 230, l = 40, r = 12, t = 12, b = 26, all = rows.flatMap(x => [x.shmita, x.other]);
  const lo = Math.floor(Math.min(...all) / 10) * 10, hi = Math.ceil(Math.max(...all) / 10) * 10;
  const X = (i) => l + i / (rows.length - 1) * (W - l - r), Y = (v) => t + (1 - (v - lo) / (hi - lo)) * (H - t - b);
  const line = (k) => rows.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p[k]).toFixed(1)}`).join("");
  let g = "";
  for (let v = lo; v <= hi; v += 10) g += `<line class="grid" x1="${l}" x2="${W - r}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${l - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
  const every = W < 500 ? 8 : 4;
  rows.forEach((p, i) => { if (i % every === 0) g += `<text class="axis" x="${X(i)}" y="${H - 6}" text-anchor="middle">${MONTHS[(p.month - 1) % 12]}</text>`; });
  host.innerHTML = `<div class="legend-row"><span class="neg">━ Shmita cycles</span><span>╍ Other years</span></div>
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Average stock level: shmita cycles stay flat or fall after July while other years rise">${g}
    <path class="line" style="stroke:var(--text-2);stroke-dasharray:5 4" d="${line("other")}"/><path class="line neg" d="${line("shmita")}"/>
    <line class="cross" y1="${t}" y2="${H - b}" visibility="hidden"/><rect class="hit" x="${l}" y="${t}" width="${W - l - r}" height="${H - t - b}"/></svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg"), tip = host.querySelector(".chart-tip"), cross = host.querySelector(".cross"), hit = host.querySelector(".hit");
  hit.addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect(), i = Math.max(0, Math.min(rows.length - 1, Math.round(((e.clientX - box.left) * W / box.width - l) / (W - l - r) * (rows.length - 1)))), p = rows[i];
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible");
    tip.innerHTML = `${MONTHS[(p.month - 1) % 12]} of ${YEAR[Math.floor((p.month - 1) / 12)]}<br><b>Shmita ${p.shmita}</b><br>Other years ${p.other}`;
    tip.style.display = "block"; tip.style.top = "30px"; tip.style.left = `${Math.min(X(i) / W * box.width + 12, box.width - tip.offsetWidth - 4)}px`;
  });
  hit.addEventListener("pointerleave", () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); });
}

async function main() {
  let { v, snapshot } = await loadSignals();
  if (!v.shmita?.daily) { v = JSON.parse(await localFile("data/signals/latest.json")); snapshot = true; }
  const s = v.shmita, o = s.outlook, stale = (Date.now() - new Date(v.updated_at)) / 864e5, risk = share(o.now) / o.normal_pct;
  $("sub").textContent += ` Prices through ${day(v.as_of)}.`;
  const say = { before: ["ok", `Keep your stocks. Start watching ${esc(day(s.watch_from))}, ${wait(until(s.watch_from))}.`],
    watching: ["warn", `Keep your stocks, but watch. Sell if the S&P 500 closes below ${big(s.sell_below)}.`],
    out: ["err", `Be in T-bills or cash since ${esc(day(s.sold_on))}. Buy back above ${big(s.buy_above)}.`] }[s.phase];
  $("verdict").innerHTML = `<div class="notice ${say[0]}"><b>${say[1]}</b></div>` +
    (snapshot ? `<div class="notice warn">Saved copy from ${esc(day(v.updated_at))}.</div>` : stale > 5 ? `<div class="notice err">Not updated for ${Math.floor(stale)} days. Check the repo's Actions tab.</div>` : "");
  $("kpis").innerHTML = kpi("Crash risk now", risk >= 2 ? "High" : risk >= 1.3 ? "Raised" : "Normal", `${odds(o.now)} past cycles fell 20% within a year from here`, risk >= 1.3 ? "neg" : "") +
    kpi("Most likely time", month(o.highest.month).replace(/^(\w{3})\w*/, "$1"), `${odds(o.highest)} fell 20% within a year`, "neg") +
    (s.phase === "out" ? kpi("Buy back above", big(s.buy_above), `S&P 500 is at ${big(s.price)}`, "pos") : kpi("Sell below", big(s.sell_below), s.phase === "before" ? `only from ${day(s.watch_from)}` : `S&P 500 is at ${big(s.price)}`)) +
    kpi("Usual time out", `${s.daily.months_out.toFixed(0)} months`, "from selling to buying back");
  money(s);
  signs(s);
  timeline(s);
  when(s);
  works(s);
  years(s, v.july);
  pathChart($("avg-path"), s.path);
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">${esc(e.message)}</div>`; });
