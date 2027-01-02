import { nav, num, usd, pct, tone, esc, table, chartUrl } from "./core.js";
import { rows } from "./db.js";

nav("trades.html");
const $ = (id) => document.getElementById(id);
const PARTS = { swing: "10% plan", swing2: "10% v2", crowd: "Boomers", autopilot: "Autopilot", shmita: "Shmita plan", main: "3x fund test", options: "Options", stocks: "Stock picks", funds: "World fund picks", day: "Day trades", random: "Random comparison trades" };
const IDEAS = { momentum: "Chase strength", rebound: "Buy the rebound", breakout: "Morning breakout", last_half_hour: "Last half hour", coin_flip: "Random pick",
  crowd: "Follow the crowd", turbo: "Turbo Nasdaq", volatility: "Short volatility", bitcoin: "Bitcoin trend", resting: "Idle cash in strong markets", breakouts: "Stock breakouts", options: "Nasdaq options" };
const RESULTS = { all: "All", good: "Made money", bad: "Lost money", open: "Still open" };
const BADGE = { good: ["green", "Made money"], bad: ["red", "Lost money"], open: ["yellow", "Open"] };
const PAGE = 25;

const day = (d) => new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
const clock = (iso) => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });
const when = (d, t) => day(d) + (t ? `, ${clock(t)}` : "");
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const count = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
const idea = (t) => IDEAS[t.strategy] || t.strategy || "";
const say = (s) => { const x = String(s || "").trim(); return x ? esc(x[0].toUpperCase() + x.slice(1)) + (/[.!?]$/.test(x) ? "" : ".") : ""; };
const average = (list, k) => list.reduce((a, t) => a + num(t[k]), 0) / list.length;
const partOf = (t) => t.random ? "random" : t.account;

export function csv(list) {
  if (!list.length) return "";
  const cols = Object.keys(list[0]);
  const cell = (x) => { let s = x == null ? "" : String(x); if (typeof x === "string" && /^[=+@\t\r-]/.test(s)) s = `'${s}`; return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };      // a leading ' stops spreadsheets from running text as a formula
  return [cols.join(","), ...list.map(t => cols.map(c => cell(t[c])).join(","))].join("\r\n");
}

function save(name, text, type) {
  const a = document.createElement("a"), url = URL.createObjectURL(new Blob([text], { type }));
  a.href = url; a.download = name;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function card(t) {
  const [color, word] = BADGE[t.result], name = t.kind === "option" ? `<b>${esc(t.ticker)}</b>` : `<a class="ticker" href="${chartUrl(t.ticker)}" target="_blank" rel="noopener noreferrer">${esc(t.ticker)}</a>`;
  const price = (p) => p == null ? "" : ` at ${usd(p)}`;
  return `<article class="trade"><div class="top"><div>${name} <span class="badge ${color}">${word}</span>${t.filled_in ? ` <span class="badge gray">Filled in</span>` : ""}<div class="small muted">${esc(PARTS[partOf(t)])}${idea(t) ? `: ${esc(idea(t))}` : ""}</div></div>
      <div class="num ${tone(t.return_pct)}">${t.return_pct == null ? "—" : pct(t.return_pct)}<div class="small">${t.profit_usd == null ? "" : usd(t.profit_usd)}</div></div></div>
    <p><b>Bought</b> ${esc(when(t.opened_on, t.opened_at))}${price(t.buy_price)}${t.amount_usd == null ? "" : `, ${usd(t.amount_usd)} in all`}. ${say(t.why_bought)}</p>
    <p>${t.status === "closed" ? `<b>Sold</b> ${esc(when(t.closed_on, t.closed_at))}${price(t.sell_price)}. ${say(t.why_sold)}` : `<b>Sells when:</b> ${say(t.sells_when) || "Its plan says so."}${t.last_price == null ? "" : ` Now${price(t.last_price)}.`}`}</p></article>`;
}

let all = [], shown = PAGE;
const chosen = () => {
  const part = $("part").value || "all", result = $("result").value || "all", find = $("find").value.trim().toLowerCase();
  return all.filter(t => (part === "all" ? !t.random : partOf(t) === part) && (result === "all" || t.result === result) &&
    (!find || [t.ticker, t.name, idea(t), t.why_bought, t.why_sold].some(x => String(x || "").toLowerCase().includes(find))));
};

function draw() {
  const list = chosen(), done = list.filter(t => t.status === "closed");
  $("note").innerHTML = done.length ? `<b>${count(done.length, "finished trade")}:</b> ${done.filter(t => t.result === "good").length} made money. Average <b class="${tone(average(done, "return_pct"))}">${pct(average(done, "return_pct"))}</b>.` : "";
  $("list").innerHTML = list.slice(0, shown).map(card).join("") || `<p class="empty">No trades match.</p>`;
  $("more").hidden = list.length <= shown;
}

function drawIdeas() {
  const groups = new Map();
  for (const t of all) { const k = `${partOf(t)}|${idea(t)}`; groups.set(k, [...(groups.get(k) || []), t]); }
  const list = [...groups].map(([k, x]) => ({ part: k.split("|")[0], idea: k.split("|")[1], n: x.length, done: x.filter(t => t.status === "closed"), avg: average(x, "return_pct"), usd: x.reduce((a, t) => a + num(t.profit_usd), 0) })).sort((a, b) => b.avg - a.avg);
  $("ideas").innerHTML = table([{ label: "Idea", cls: () => "wrap", html: r => `<b>${esc(r.idea)}</b><div class="small muted">${esc(PARTS[r.part])}</div>` },
    { label: "Trades", num: 1, html: r => `${r.n}<div class="small muted">${r.done.length} done</div>` },
    { label: "Made money", num: 1, get: r => r.done.length ? `${Math.round(r.done.filter(t => t.result === "good").length / r.done.length * 100)}%` : "—" },
    { label: "Average", num: 1, html: r => `<span class="${tone(r.avg)}">${pct(r.avg)}</span><div class="small muted">${usd(r.usd)}</div>` }], list) + `<p class="muted">Averages include open trades and trading costs. Under about 100 trades, luck decides most of it.</p>`;
}

async function main() {
  // Four of the five trial bots started later than the trial (engine/trial.py). Their earlier trades were filled in afterwards with the same rules.
  all = (await rows("all_trades", "", "opened_on.desc,opened_at.desc.nullslast,id")).map(t => ({ ...t, filled_in: t.opened_on < ({ swing: "2026-12-31", crowd: "2026-12-31", shmita: "2026-12-31", swing2: "2027-01-04" }[t.account] || "") }));
  const mine = all.filter(t => !t.random), done = mine.filter(t => t.status === "closed"), open = mine.filter(t => t.status === "open"), good = done.filter(t => t.result === "good");
  $("verdict").innerHTML = mine.length ? `<div class="notice ok"><b>${count(mine.length, "trade")} so far, ${open.length} still open.</b> Each one stays on record, good or bad.</div>` : `<div class="notice ok">No trades yet.</div>`;
  $("kpis").innerHTML = kpi("Made money", String(good.length), "finished trades") + kpi("Lost money", String(done.length - good.length), "finished trades") +
    kpi("Finished trades", usd(done.reduce((a, t) => a + num(t.profit_usd), 0)), "profit or loss", tone(done.reduce((a, t) => a + num(t.profit_usd), 0))) + kpi("Open trades", usd(open.reduce((a, t) => a + num(t.profit_usd), 0)), "so far", tone(open.reduce((a, t) => a + num(t.profit_usd), 0)));
  const used = new Set(all.map(partOf)), pick = (id, list) => { $(id).innerHTML = list.map(([k, n]) => `<option value="${k}">${n}</option>`).join(""); };
  pick("part", [["all", "Everything"], ...Object.entries(PARTS).filter(([k]) => used.has(k))]);
  pick("result", Object.entries(RESULTS));
  for (const [id, on] of [["part", "change"], ["result", "change"], ["find", "input"]]) $(id).addEventListener(on, () => { shown = PAGE; draw(); });
  $("more").addEventListener("click", () => { shown += PAGE * 2; draw(); });
  const today = new Date().toISOString().slice(0, 10);
  $("csv").addEventListener("click", () => save(`tradebot-trades-${today}.csv`, csv(chosen()), "text/csv"));
  $("csv-all").addEventListener("click", () => save(`tradebot-all-trades-${today}.csv`, csv(all), "text/csv"));
  $("json-all").addEventListener("click", () => save(`tradebot-all-trades-${today}.json`, JSON.stringify(all, null, 1), "application/json"));
  const c = await fetch("assets/supabase.json").then(r => r.json());
  $("code").textContent = `curl "${c.url}/rest/v1/all_trades?order=opened_on.desc&limit=1000" -H "apikey: ${c.publishable_key}" -H "Accept: text/csv"`;
  drawIdeas();
  draw();
}

main().catch(x => { $("verdict").innerHTML = `<div class="notice err">The trades could not be loaded (${esc(x.message)}). Try again in a minute.</div>`; });
