import { nav, usd, pct, tone, esc, table, shortTable, chartUrl } from "./core.js";
import { doc } from "./db.js";

nav("engine.html");
const $ = (id) => document.getElementById(id);
const FIXED = { SPY: "S&P 500 fund (SPY)", BIL: "T-bills (BIL)" };
const STATUS = { proven: ["green", "✓ Has a say"], testing: ["yellow", "Testing"], "not proven": ["gray", "Not proven"], "not working": ["red", "✗ Not working"] };
const day = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const colored = (x) => `<span class="${tone(x)}">${pct(x)}</span>`;

function picks(e, k) {
  const p = e.picks[k], ok = e.sources[k].status === "proven";
  $(`${k}-badge`).textContent = ok ? "Has a say" : "Practice, don't copy";
  $(`${k}-badge`).className = `badge ${ok ? "green" : "yellow"}`;
  $(`${k}-note`).textContent = `Top of ${p.scanned.toLocaleString("en-US")} that trade enough to buy easily. ${p.changing ? "The practice portfolio buys these at the next market open" : `Next change in ${p.next_review_in} trading days`}, ${Math.round(100 / p.of)}% of its money in each.` + (p.selling.length ? ` It sells ${p.selling.join(", ")}.` : "") + " If a day ends at or above the profit price, or below the loss price, it sells the next morning. The loss price is 20% under the highest close since buying, so it moves up as the price rises.";
  $(k).innerHTML = shortTable([
    { label: k === "stocks" ? "Stock" : "Market", cls: () => "wrap", html: r => `<a class="ticker" href="${chartUrl(r.ticker)}" target="_blank" rel="noopener noreferrer">${esc(r.ticker)}</a>${r.new ? ` <span class="badge green">new</span>` : ""}<div class="small muted">${esc(r.name)}</div>` },
    { label: "Price", num: 1, get: r => usd(r.price) }, { label: "Past year", num: 1, html: r => r.year_pct == null ? "—" : colored(r.year_pct) }, { label: "Sells at", num: 1, html: r => `${r.take_profit ? `<span class="pos">Profit: ${usd(r.take_profit)}</span><br>` : ""}Loss: ${usd(r.sell_below)}` },
  ], p.rows, 8, "Nothing is above its average right now.");
}

async function main() {
  const e = await doc("engine");
  if (!e) { $("verdict").innerHTML = `<div class="notice warn"><b>The first scan runs this evening.</b> Come back after 6:30 PM New York time.</div>`; return; }
  const main = e.boost?.next?.buy.name || e.boost?.holding[0]?.name || "T-bills", name = (k) => k === "boost" ? main : FIXED[k] || e.sources[k].name, hold = Object.entries(e.weights).filter(([, x]) => x > 0), all = Object.entries(e.sources), proven = all.filter(([, s]) => s.status === "proven");
  $("sub").textContent += ` Last scan: ${day(e.as_of)}.`;
  const old = (Date.now() - new Date(e.updated_at)) / 864e5;
  $("verdict").innerHTML = `<div class="notice ${e.stock_share < 1 ? "warn" : "ok"}"><b>Hold ${hold.map(([k, x]) => `${Math.round(x * 100)}% ${esc(name(k))}`).join(", ")}.</b> ${e.changed || e.boost?.next ? "Changed today: trade at the next market open." : "No change today."}</div>` +
    (old > 5 ? `<div class="notice err">Not updated for ${Math.floor(old)} days. Check the repo's Actions tab.</div>` : "");
  const lead = (e.value / e.spy_value - 1) * 100;
  $("kpis").innerHTML = kpi("Looked at", e.looked_at.toLocaleString("en-US"), "stocks and funds tonight") + kpi("In the market", `${Math.round(e.stock_share * 100)}%`, "the rest is in T-bills") +
    kpi("Have a say", `${proven.length} of ${all.length}`, "sources that proved themselves") + kpi(`${usd(e.base || 10000).replace(".00", "")} is now`, usd(e.value), e.days.length ? `${pct(lead)} against the S&P 500` : "starts tomorrow", e.days.length ? tone(lead) : "");
  $("steps").innerHTML = table([{ label: "Question", cls: () => "wrap", html: r => `<b>${r[0]}</b>` }, { label: "Answer", cls: () => "wrap", html: r => r[1] }], [
    ["1. In stocks, or out?", `The <a href="shmita.html">shmita plan</a> decides, because timing the market with it has beaten staying in. It says <b>${esc(e.shmita)}</b>. (The trend alarm says ${esc(e.trend)}, for information.)`],
    ["2. Which market?", e.boost ? `The strongest of three over 3 months, through a fund that moves 3 times as much. The <a href="bot.html">goal is to double in a year</a>, so this is risky on purpose. Now: ${esc(e.boost.why)}.` : "The S&P 500 fund."],
    ["3. Any other source?", proven.length ? `${proven.map(([, s]) => esc(s.name)).join(", ")} earned a share.` : `None of the ${all.length} sources below has proved itself yet.`],
    ["4. So tonight", hold.map(([k, x]) => `${Math.round(x * 100)}% ${esc(name(k))}`).join("<br>")]]);
  $("sources").innerHTML = table([
    { label: "Source", cls: () => "wrap", html: ([, s]) => esc(s.name) }, { label: "Verdict", html: ([, s]) => `<span class="badge ${STATUS[s.status][0]}">${STATUS[s.status][1]}</span>` },
    { label: "Days", num: 1, get: ([, s]) => `${s.days} of ${s.days_needed}` }, { label: "vs S&P 500", num: 1, html: ([, s]) => s.days ? colored(s.lead_pct) : "—" }], all);
  picks(e, "stocks");
  picks(e, "funds");
  $("tested").innerHTML = table([{ label: "", get: r => r[0] }, { label: "Per year", num: 1, get: r => r[1] }, { label: "Worst drop", num: 1, get: r => r[2] }],
    [["S&P 500 fund", "10.7%", "53%"], ["The ranking used here", "9.6%", "45%"], ["Biggest winners of the past year", "5.5%", "65%"], ["Winners after a one-week dip", "8.9%", "58%"]]);
}

main().catch(x => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(x.message)}).</div>`; });
