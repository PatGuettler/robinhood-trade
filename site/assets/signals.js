import { nav, readRepoFile, getSettings, parseCSV, num, pct, esc, table, barChart, LOCAL_DATA } from "./core.js";
import { rows, doc } from "./db.js";

nav("signals.html");
const $ = (id) => document.getElementById(id);
const NAMES = { trend: "Trend alarm", calendar: "Shmita calendar" };
const day = (d) => d ? new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "—";
const month = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { month: "long", year: "numeric" });
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const local = async (f) => { const r = await fetch(f); return r.ok ? r.text() : null; };
const live = (f) => (LOCAL_DATA ? local(`${LOCAL_DATA}signals/${f}`) : readRepoFile(`signals/${f}`, "paper-data")).catch(() => null);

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
  // Supabase first; the paper-data branch if that is missing or older; the copy saved with the site as a last resort.
  const [cloud, branch] = await Promise.all([LOCAL_DATA ? null : doc("signals").catch(() => null), live("latest.json").then(t => t && JSON.parse(t))]);
  const db = !!cloud && (!branch || cloud.updated_at >= branch.updated_at), snapshot = !cloud && !branch;
  const v = db ? cloud : branch || JSON.parse(await local("data/signals/latest.json")), { trend: t, calendar: c } = v.signals;
  const out = [t, c].filter(s => s.state === "cash").length;
  $("sub").textContent += ` Based on prices through ${day(v.as_of)}.`;
  const stale = (Date.now() - new Date(v.updated_at)) / 864e5;
  $("verdict").innerHTML = `<div class="notice ${["ok", "warn", "err"][out]}"><b>${["Both signals say stay in stocks.", `${esc(NAMES[t.state === "cash" ? "trend" : "calendar"])} says cash. The other says stocks.`, "Both signals say cash."][out]}</b></div>` +
    (snapshot ? `<div class="notice warn">Saved copy from ${esc(day(v.updated_at))}. Live updates and emails have not started yet.</div>` : stale > 5 ? `<div class="notice err">Not updated for ${Math.floor(stale)} days. Check the repo's Actions tab.</div>` : "");
  $("kpis").innerHTML = kpi(NAMES.trend, t.state, t.next, t.state === "cash" ? "neg" : "pos") +
    kpi(NAMES.calendar, c.state, `${c.next}, in ${c.event.days} days`, c.state === "cash" ? "neg" : "pos") +
    kpi("S&P 500", v.sp500.toLocaleString("en-US", { maximumFractionDigits: 0 }), `${Math.abs(t.now.gap_pct)}% ${t.now.gap_pct < 0 ? "below" : "above"} its 10-month average`) +
    kpi("T-bills pay", `${v.tbill_yield_pct.toFixed(1)}%`, "a year, while you wait in cash");

  const f = t.follow[1], h = t.hold[1], g = c.follow[1];
  $("trust-note").textContent = `The trend alarm is crash insurance. It is wrong most of the time and earned slightly less than never selling, but its worst drop since 1959 was ${f.worst_drop_pct.toFixed(0)}% instead of ${h.worst_drop_pct.toFixed(0)}%. The shmita rule earned more, but it rests on only ${c.times_sold} past cases.`;
  const row = (name, helped, p) => ({ name, helped, p });
  $("trust").innerHTML = table([
    { label: "Since 1959", get: r => r.name }, { label: "Selling helped (since 1928)", num: 1, get: r => r.helped },
    { label: "Per year", num: 1, get: r => `${r.p.yearly_pct.toFixed(1)}%` }, { label: "Worst drop", num: 1, get: r => `${r.p.worst_drop_pct.toFixed(0)}%` },
    { label: "$10,000 became", num: 1, get: r => `$${(r.p.ten_thousand_became / 1e6).toFixed(1)}M` },
  ], [row("Never sell", "—", h), row(NAMES.trend, `${t.times_selling_helped} of ${t.times_sold}`, f), row(NAMES.calendar, `${c.times_selling_helped} of ${c.times_sold}`, g)]) +
    `<p class="muted">Before taxes. In a normal account, each sale can also mean a tax bill.</p>`;
  july(v.july);

  $("read-date").textContent = v.readings_as_of ? `as of ${day(v.readings_as_of)}` : "";
  const mood = { good: ["green", "Good for stocks"], bad: ["red", "Bad for stocks"], neutral: ["gray", "Neutral"] };
  $("readings").innerHTML = table([
    { label: "Topic", get: r => r.topic }, { label: "Now", cls: () => "wrap", get: r => r.now }, { label: "What it means", cls: () => "wrap", get: r => r.meaning },
    { label: "", html: r => `<span class="badge ${mood[r.mood][0]}">${mood[r.mood][1]}</span>` }], v.readings, "Not available right now.");

  const alerts = snapshot ? [] : db ? await rows("signal_alerts", "", "created_at") : parseCSV(await live("alerts.csv"));
  $("alerts").innerHTML = table([
    { label: "Date", get: a => day(a.created_at) }, { label: "Signal", get: a => NAMES[a.signal] || "All" },
    { label: "Said", get: a => a.kind === "START" ? "Emails turned on" : a.kind === "HEADS_UP" ? `Reminder: ${a.side} on ${day(a.event_date)}` : a.side },
    { label: "S&P 500 then", num: 1, get: a => num(a.sp500).toLocaleString("en-US", { maximumFractionDigits: 0 }) }], alerts.reverse(), "None yet.");
  const rounds = db ? await rows("signal_record", "", "sold_on.desc,signal") : parseCSV(snapshot ? await local("data/signals/signal_record.csv") : await live("signal_record.csv"));
  $("rounds").innerHTML = table([
    { label: "Signal", get: r => NAMES[r.signal] }, { label: "Sold", get: r => day(r.sold_on) }, { label: "Bought back", get: r => r.bought_back_on ? day(r.bought_back_on) : "still out" },
    { label: "Stocks did", num: 1, get: r => pct(r.stocks_did_pct) }, { label: "T-bills did", num: 1, get: r => pct(r.tbills_did_pct) },
    { label: "Selling helped?", html: r => `<span class="badge ${r.selling_helped === "yes" ? "green" : "red"}">${r.selling_helped === "yes" ? "✓ yes" : "✗ no"}</span>` },
    { label: "Record", get: r => r.when }], rounds.slice(0, 15)) + `<p class="muted">Latest 15 of ${rounds.length}. All of them are in the download below.</p>`;

  const s = getSettings(), base = snapshot || LOCAL_DATA ? "data/signals/" : `https://raw.githubusercontent.com/${encodeURIComponent(s.owner)}/${encodeURIComponent(s.repo)}/paper-data/signals/`;
  const files = [["months.csv", "One row per month since 1928: stocks, T-bills, both signals, shmita year"], ["signal_record.csv", "Every sell signal and how it turned out"],
    ["latest.json", "Everything on this page"], ...(snapshot ? [] : [["daily.csv", "One row per day of live signals"], ["alerts.csv", "Every email"]])];
  $("files").innerHTML = table([{ label: "File", html: r => `<a href="${base}${r[0]}" download>${r[0]}</a>` }, { label: "What's in it", cls: () => "wrap", get: r => r[1] }], files);
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">${esc(e.message)}</div>`; });
