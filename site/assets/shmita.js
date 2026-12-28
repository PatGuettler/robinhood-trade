import { nav, pct, esc, table, barChart } from "./core.js";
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

function timeline(s) {
  const start = at(s.last_buy_back), end = at(s.buy_back).getTime() + 120 * 864e5, X = (d) => Math.min(100, Math.max(0, (d - start) / (end - start) * 100));
  const now = X(Date.now()), a = X(at(s.sell)), b = X(at(s.buy_back));
  $("timeline").innerHTML = `<div class="plan-bar" role="img" aria-label="Own stocks until ${esc(day(s.sell))}, T-bills until ${esc(day(s.buy_back))}, then stocks again">
      <i class="own" style="width:${a}%">Own stocks</i><i class="out" style="width:${b - a}%">T-bills</i><i class="own" style="width:${100 - b}%"></i><b style="left:${now}%"><span>Today</span></b></div>` +
    table([{ label: "Date", get: r => day(r[0]) }, { label: "", get: r => r[0] < new Date().toISOString().slice(0, 10) ? "done" : wait(until(r[0])) }, { label: "What happens", cls: () => "wrap", html: r => r[1] }], [
      [s.sell, `<b class="neg">Sell season opens.</b> July 1 before the shmita year. You get emails a year, 90 days and 14 days before.`],
      [s.starts, "The shmita year starts (Rosh Hashanah)."],
      [s.buy_back, `<b class="pos">Buy back.</b> The shmita year ends. You get emails 90 days and 14 days before.`]]);
}

function signs(s) {
  const on = s.signs.filter(x => x.on).length;
  $("signs-count").innerHTML = `<span class="badge ${on ? on > 2 ? "red" : "yellow" : "green"}">${on} of ${s.signs.length} on</span>`;
  $("signs-note").textContent = s.phase === "before" ? `These are checked every weekday, but only matter for this plan from ${day(s.sell)}. A sign before then is not a shmita signal.`
    : "Sell season is open, so the trend alarm matters now.";
  $("signs").innerHTML = table([
    { label: "Sign", html: r => `<b>${esc(r.name)}</b>` }, { label: "", html: r => `<span class="badge ${r.on ? "red" : "green"}">${r.on ? "⚠ On" : "✓ Off"}</span>` },
    { label: "Now", cls: () => "wrap", get: r => r.now }, { label: "Use it?", cls: () => "wrap", get: r => r.tested ? "Yes. This is the sell sign" : "Background only. Not tested with shmita" }], s.signs);
}

const odds = (r) => `${r.crashes} of ${r.times}`, share = (r) => r.times ? r.crashes / r.times * 100 : 0;

function when(s) {
  const o = s.outlook, danger = (r) => r.month >= o.danger_from && r.month <= o.danger_to;
  $("when-note").innerHTML = `<b>Around ${esc(month(o.danger_from))} to ${esc(month(o.danger_to))}.</b> Owning stocks from that point in the cycle, you were hit by a crash within a year in up to <b>${odds(o.highest)}</b> cycles. ` +
    `For any random month it is about 1 in ${Math.round(100 / o.normal_pct)}. Right now it is ${odds(o.now)}. That is why the plan sells before then, on ${esc(day(s.sell))}. ` +
    `This is how often it happened before, not a promise: ${o.highest.times} cycles is a small sample, and even in the worst month ${o.highest.times - o.highest.crashes} cycles passed with no crash.`;
  const from = o.now.month < o.year_early.month ? o.now.month : o.year_early.month, rows = o.months.filter(r => r.month >= from && r.month <= s.averages.best.buy_back.slice(0, 4) + "-09-01");
  const host = $("when-chart"), W = host.clientWidth || 600, H = 220, l = 40, r = 8, t = 18, b = 26, top = 60, bw = (W - l - r) / rows.length;
  const Y = (v) => t + (1 - v / top) * (H - t - b);
  let g = [0, 20, 40, 60].map(v => `<line class="grid" x1="${l}" x2="${W - r}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${l - 6}" y="${Y(v) + 4}" text-anchor="end">${v}%</text>`).join("");
  rows.forEach((p, i) => {
    const x = l + i * bw;
    g += `<rect x="${x + 1}" width="${Math.max(1, bw - 2)}" y="${Y(share(p))}" height="${Y(0) - Y(share(p))}" rx="2" style="fill:var(${danger(p) ? "--red" : "--muted"})"/>`;
    if (i && p.month.slice(5, 7) === "01") g += `<text class="axis" x="${x}" y="${H - 6}">${p.month.slice(0, 4)}</text>`;
    if (p.month === s.sell) g += `<line x1="${x}" x2="${x}" y1="${t}" y2="${Y(0)}" style="stroke:var(--text);stroke-width:2"/><text class="axis" x="${x + 4}" y="${t - 5}" style="fill:var(--text)">Sell</text>`;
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
  const o = s.outlook, early = plans.find(p => p.id === "july_year_before"), y = at(s.sell).getFullYear(), late = o.year_early.month < new Date().toISOString().slice(0, 10);
  $("year-title").textContent = late ? "Which year is the shmita?" : `Why not July ${y - 1}?`;
  $("year-note").innerHTML = `The last shmita year ended ${esc(day(s.last_buy_back))}. The next one is seven years later: <b>${esc(day(s.starts))} to ${esc(day(s.ends))}</b>. ` +
    `We are in year ${o.cycle_year} of 7 now.${late ? "" : ` July ${y - 1} is a full year before the usual July sale, and history says that is too soon.`}`;
  $("years").innerHTML = table([{ label: "Sell on July 1", get: r => r[0] }, { label: "Crash within a year", num: 1, get: r => odds(r[1]) }, { label: "Selling helped", num: 1, get: r => r[2] }], [
    [`${y - 1}`, o.year_early, `${early.times_selling_helped} of ${early.times}`], [`${y} (the plan)`, o.sell, `${s.averages.july.helped} of ${s.averages.july.times}`]]) +
    `<p class="muted">"Selling helped" buys back in July ${y} for the first row, and when the shmita year ends for the second.</p>`;
}

function falls(s) {
  const f = s.outlook.falls, n = (k) => f.filter(x => x.began === k).length;
  $("falls-note").innerHTML = `The biggest fall in each cycle, over the three years around the shmita. <b>${n("out")} of ${f.length}</b> began while the plan was out of stocks. ${n("before")} began before the July sale and ${n("after")} after buying back, ` +
    `so the dates alone don't catch everything. The trend alarm runs all the time and emails you separately.`;
  const B = { before: ["yellow", "Before the sale"], out: ["green", "✓ While out"], after: ["red", "✗ After buying back"] };
  $("falls").innerHTML = table([{ label: "Top", get: r => day(r.top) }, { label: "Bottom", get: r => day(r.bottom) }, { label: "Fall", num: 1, get: r => `${points(r.fall_pct)}%` },
    { label: "It began", html: r => `<span class="badge ${B[r.began][0]}">${B[r.began][1]}</span>` }], f);
}

function dip(s) {
  const a = s.averages.july, c = s.cases;
  $("dip-note").innerHTML = `<b>Yes, over all the cycles together.</b> Selling on July 1 and buying back when the shmita year ended left you with <b>${a.all.toFixed(2)} times</b> the money of never selling. ` +
    `But it came from a few crashes. Without the best cycle it is ${a.without_best.toFixed(2)} times, and it helped in ${a.helped} of ${a.times}. In the typical cycle it made almost no difference.`;
  $("dip").innerHTML = table([
    { label: "Sold", get: r => month(r.sold) }, { label: "Lowest while out", num: 1, get: r => `${points(r.lowest_pct)}%` },
    { label: "Price when buying back", num: 1, html: r => `<span class="${r.buy_back_price_pct < 0 ? "pos" : "neg"}">${points(r.buy_back_price_pct)}%</span>` },
    { label: "100 shares became", num: 1, get: r => Math.round(r.shares_after * 100) },
    { label: "", html: r => `<span class="badge ${r.shares_after > 1 ? "green" : "red"}">${r.shares_after > 1 ? "✓ more" : "✗ fewer"}</span>` }], c) +
    `<p class="muted">Prices are compared with the day you sold. Shares include the T-bill interest you earned and the dividends you missed. Before taxes, which would take part of the gain in a normal account.</p>`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const YEAR = ["the start year", "year 2", "year 3"];

function pathChart(host, rows, startMonth) {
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

function averages(s) {
  const a = s.averages, b = a.best, y = at(s.sell).getFullYear(), name = (k) => `${MONTHS[(k - 1) % 12]} ${y + Math.floor((k - 1) / 12)}`;
  $("avg-note").innerHTML = `<b>Close to it.</b> The best months in the past were a little later: sell around ${esc(month(b.sell))} and buy back around ${esc(month(b.buy_back))}. That left you with ${b.all.toFixed(2)} times the money of never selling. ` +
    `Those months were picked by looking back, so expect much less. When each cycle was tested with months picked from the <i>other</i> cycles, it was ${b.unseen.toFixed(2)} times, and only ${b.unseen_without_best.toFixed(2)} without the single best cycle. It helped in ${b.helped} of ${b.times} cycles.`;
  pathChart($("avg-path"), a.path);
  const color = (v) => { const k = Math.min(1, Math.abs(Math.log(v)) / Math.log(4)) * 0.55; return `rgba(${v >= 1 ? "0,200,150" : "255,80,80"},${k.toFixed(2)})`; };
  $("avg-grid").innerHTML = `<div class="table-wrap"><table class="grid-table"><thead><tr><th>Sell ↓ Buy back →</th>${a.buy_months.map(k => `<th class="num">${name(k)}</th>`).join("")}</tr></thead><tbody>` +
    a.sell_months.map((k, i) => `<tr><td><b>${name(k)}</b></td>${a.grid[i].map((v, j) => v == null ? "<td></td>" : `<td class="num${k === b.sell_month && a.buy_months[j] === b.buy_month ? " best" : ""}" style="background:${color(v)}">${v.toFixed(2)}</td>`).join("")}</tr>`).join("") +
    `</tbody></table></div><p class="muted">Trades on the first trading day of each month. The outlined box is the best pair; scroll right to see it. Notice how much a few weeks matter: buying back in September ${y + 1} or October ${y + 1} gives very different results, because the 1931, 2001 and 2008 crashes all hit in September.</p>`;
}

function ways(s) {
  const { july: j, sign: w, hold: h } = s;
const f = (x) => `${x.follow.yearly_pct.toFixed(1)}% a year`, d = (x) => `${x.follow.worst_drop_pct.toFixed(0)}%`;
  $("ways-note").innerHTML = `<b>It's close.</b> Waiting avoids the biggest mistakes: it never sold in ${w.times - w.times_sold} of ${w.times} cycles, when stocks kept rising. But it sells later in a real crash. ` +
    `Since 1959, selling on July 1 made ${f(j)} with a worst drop of ${d(j)}, and waiting made ${f(w)} with a worst drop of ${d(w)}.`;
  $("ways").innerHTML = table([
    { label: "", get: r => r[0] }, { label: "Sold", num: 1, get: r => r[1] ? `${r[1].times_sold} of ${r[1].times}` : "—" }, { label: "Selling helped", num: 1, get: r => r[1] ? `${r[1].times_selling_helped} of ${r[1].times_sold}` : "—" },
    { label: "Average gain", num: 1, get: r => r[1] ? points(r[1].average_gain) : "—" }, { label: "Worst mistake", num: 1, get: r => r[1] ? points(r[1].worst_gain) : "—" },
    { label: "Per year*", num: 1, get: r => `${r[2].yearly_pct.toFixed(1)}%` }, { label: "Worst drop*", num: 1, get: r => `${r[2].worst_drop_pct.toFixed(0)}%` },
  ], [["Wait for the trend alarm", w, w.follow], ["Sell on July 1 no matter what", j, j.follow], ["Never sell", null, h]]) +
    `<p class="muted">* Since 1959. Gains are in points: how much better T-bills did than stocks while you were out. Only ${w.times} cycles exist, a few crashes make most of the gain, and the waiting rule was tested after seeing this history. Tried at the same dates in the other years of the 7-year cycle, waiting ranks ${w.rank_of_7} of 7 here and July 1 ranks ${j.rank_of_7}. Interesting, not proof. Before taxes.</p>`;
  const draw = () => barChart($("ways-chart"), s.cases.map(c => ({ label: c.sold.slice(0, 4), v: c[$("way").value],
    note: $("way").value === "sign_gain" ? (c.sign_sold ? `Sold ${day(c.sign_sold)}, back ${day(c.bought_back)}` : "The sign never came, so it kept its stocks") : `Sold ${day(c.sold)}, back ${day(c.bought_back)}` })),
    { fmt: (v) => points(v).replace(/\.0$/, "") });
  $("way").addEventListener("change", draw);
  draw();
  $("ways-table").innerHTML = `<details><summary class="muted">Show as a table</summary>` + table([
    { label: "July of", get: c => c.sold.slice(0, 4) }, { label: "Stocks did", num: 1, get: c => pct(c.stocks_pct) }, { label: "T-bills did", num: 1, get: c => pct(c.tbills_pct) },
    { label: "July 1 gain", num: 1, get: c => points(c.july_gain) }, { label: "Sign came", get: c => c.sign_sold ? day(c.sign_sold) : "never" }, { label: "Waiting gain", num: 1, get: c => points(c.sign_gain) }], s.cases) + `</details>`;
}

function july(plans) {
  const by = Object.fromEntries(plans.map(p => [p.id, p]));
  const early = by.july_year_before, main = by.july_before_start;
  $("july-note").innerHTML = `The next shmita year starts ${esc(day(by.shmita_only.sell))} and ends ${esc(day(by.shmita_only.buy_back))}. ` +
    `<b>Selling in ${esc(month(early.sell))} would be a year early.</b> Selling at that point helped only ${early.times_selling_helped} of ${early.times} times. ` +
    `Selling in ${esc(month(main.sell))} helped ${main.times_selling_helped} of ${main.times} times: it won because a few crashes were huge, not because it was usually right.`;
  $("july").innerHTML = table([
    { label: "Sell", get: p => month(p.sell) }, { label: "Buy back", get: p => month(p.buy_back) },
    { label: "Selling helped", num: 1, get: p => `${p.times_selling_helped} of ${p.times}` },
    { label: "Stocks did, average", num: 1, get: p => pct(p.stocks_average_pct) },
    { label: "T-bills did, average", num: 1, get: p => pct(p.tbills_average_pct) },
    { label: "Rank among the 7 cycle years", num: 1, get: p => `${p.rank_of_7} of 7` },
  ], plans) + `<p class="muted">Rank 1 means selling worked better in that year than at the same dates in the other six years of the cycle. Luck alone gives rank 1 one time in seven, so this is weak evidence.</p>`;
  $("case-pick").innerHTML = plans.map(p => `<option value="${esc(p.id)}">Sell ${esc(month(p.sell))}, buy back ${esc(month(p.buy_back))}</option>`).join("");
  const draw = () => {
    const p = by[$("case-pick").value];
    $("case-title").textContent = "What stocks did while you would have been out";
    barChart($("case-chart"), p.cases.map(c => ({ label: c.sold.slice(0, 4), v: c.stocks_pct, note: `${day(c.sold)} to ${day(c.bought_back)}. T-bills ${pct(c.tbills_pct)}` })),
      { fmt: (v) => `${v < 0 ? "−" : ""}${Math.abs(v).toFixed(0)}%` });
    $("case-chart").querySelector("svg")?.setAttribute("aria-label", "Stock return in each past cycle; the same numbers are in the table below");
    $("case-table").innerHTML = `<details><summary class="muted">Show as a table</summary>` + table([
      { label: "Sold", get: c => day(c.sold) }, { label: "Bought back", get: c => day(c.bought_back) },
      { label: "Stocks did", num: 1, get: c => pct(c.stocks_pct) }, { label: "T-bills did", num: 1, get: c => pct(c.tbills_pct) },
      { label: "Selling helped", get: c => c.tbills_pct > c.stocks_pct ? "yes" : "no" }], p.cases) + `</details>`;
  };
  $("case-pick").value = main.id;
  $("case-pick").addEventListener("change", draw);
  draw();
}

async function main() {
  let { v, snapshot } = await loadSignals();
  if (!v.shmita?.outlook) { v = JSON.parse(await localFile("data/signals/latest.json")); snapshot = true; }
  const s = v.shmita, n = until(s.sell), stale = (Date.now() - new Date(v.updated_at)) / 864e5;
  $("sub").textContent += ` Based on prices through ${day(v.as_of)}.`;
  const say = { before: ["ok", `Keep your stocks for now. Sell season opens ${esc(day(s.sell))}, ${wait(n)}.`],
    waiting: ["warn", `Sell season is open, but the sell sign hasn't come. The July 1 rule says be out now. The patient way says hold until the trend alarm comes on.`],
    sold: ["err", `Be in T-bills or cash until ${esc(day(s.buy_back))}. The sell sign came on ${esc(day(s.sign_came_on))}.`] }[s.phase];
  $("verdict").innerHTML = `<div class="notice ${say[0]}"><b>${say[1]}</b></div>` +
    (snapshot ? `<div class="notice warn">Saved copy from ${esc(day(v.updated_at))}.</div>` : stale > 5 ? `<div class="notice err">Not updated for ${Math.floor(stale)} days. Check the repo's Actions tab.</div>` : "");
  $("kpis").innerHTML = kpi("Sell", day(s.sell), n ? wait(n) : "season is open", "neg") + kpi("Buy back", day(s.buy_back), wait(until(s.buy_back)), "pos") +
    kpi("Crash risk now", share(s.outlook.now) >= 2 * s.outlook.normal_pct ? "High" : share(s.outlook.now) >= 1.3 * s.outlook.normal_pct ? "Raised" : "Normal", `${odds(s.outlook.now)} past cycles crashed within a year from here`) +
    kpi("Sell sign", s.trend_state === "cash" ? "On" : "Off", "the trend alarm");
  when(s);
  years(s, v.july);
  timeline(s);
  signs(s);
  dip(s);
  falls(s);
  averages(s);
  ways(s);
  july(v.july);
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">${esc(e.message)}</div>`; });
