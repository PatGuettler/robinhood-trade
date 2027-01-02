import { getSettings, parseCSV, num, pct, esc, table, LOCAL_DATA } from "./core.js";
import { rows, loadSignals, liveSignals as live, localFile as local } from "./db.js";

// Part of the Shmita page: its ids start with "alert-"
const $ = (id) => document.getElementById(`alert-${id}`);
const NAMES = { trend: "Trend alarm", calendar: "Shmita plan" };
const day = (d) => d ? new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "—";
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;

async function main() {
  const { v, db, snapshot } = await loadSignals(), { trend: t, calendar: c } = v.signals;
  const out = [t, c].filter(s => s.state === "cash").length;
  $("sub").textContent += ` Based on prices through ${day(v.as_of)}.`;
  const stale = (Date.now() - new Date(v.updated_at)) / 864e5;
  $("verdict").innerHTML = `<div class="notice ${["ok", "warn", "err"][out]}"><b>${["Both signals say stay in stocks.", `${esc(NAMES[t.state === "cash" ? "trend" : "calendar"])} says cash. The other says stocks.`, "Both signals say cash."][out]}</b></div>` +
    (snapshot ? `<div class="notice warn">Saved copy from ${esc(day(v.updated_at))}. Live updates and emails have not started yet.</div>` : stale > 5 ? `<div class="notice err">Not updated for ${Math.floor(stale)} days. Check the repo's Actions tab.</div>` : "");
  $("kpis").innerHTML = kpi(NAMES.trend, t.state, t.next, t.state === "cash" ? "neg" : "pos") +
    kpi(NAMES.calendar, c.state, c.next, c.state === "cash" ? "neg" : "pos") +
    kpi("S&P 500", v.sp500.toLocaleString("en-US", { maximumFractionDigits: 0 }), `${Math.abs(t.now.gap_pct)}% ${t.now.gap_pct < 0 ? "below" : "above"} its 10-month average`) +
    kpi("T-bills pay", `${v.tbill_yield_pct.toFixed(1)}%`, "a year, while you wait in cash");

  const f = t.follow[1], h = t.hold[1], g = c.follow[1];
  $("trust-note").textContent = `The trend alarm is crash insurance. It is wrong most of the time and earned slightly less than never selling, but its worst drop since 1959 was ${f.worst_drop_pct.toFixed(0)}% instead of ${h.worst_drop_pct.toFixed(0)}%. The shmita rule earned more, but it rests on only 14 past cycles.`;
  const row = (name, helped, p) => ({ name, helped, p });
  $("trust").innerHTML = table([
    { label: "Since 1959", get: r => r.name }, { label: "Selling helped (since 1928)", num: 1, get: r => r.helped },
    { label: "Per year", num: 1, get: r => `${r.p.yearly_pct.toFixed(1)}%` }, { label: "Worst drop", num: 1, get: r => `${r.p.worst_drop_pct.toFixed(0)}%` },
    { label: "$10,000 became", num: 1, get: r => `$${(r.p.ten_thousand_became / 1e6).toFixed(1)}M` },
  ], [row("Never sell", "—", h), row(NAMES.trend, `${t.times_selling_helped} of ${t.times_sold}`, f), row(NAMES.calendar, `${c.times_selling_helped} of ${c.times_sold}`, g)]) +
    `<p class="muted">Before taxes. In a normal account, each sale can also mean a tax bill.</p>`;

  $("read-date").textContent = v.readings_as_of ? `as of ${day(v.readings_as_of)}` : "";
  const mood = { good: ["green", "Good for stocks"], bad: ["red", "Bad for stocks"], neutral: ["gray", "Neutral"] };
  $("readings").innerHTML = table([
    { label: "Topic", get: r => r.topic }, { label: "Now", cls: () => "wrap", get: r => r.now }, { label: "What it means", cls: () => "wrap", get: r => r.meaning },
    { label: "", html: r => `<span class="badge ${mood[r.mood][0]}">${mood[r.mood][1]}</span>` }], v.readings, "Not available right now.");

  const alerts = snapshot ? [] : db ? await rows("signal_alerts", "", "created_at") : parseCSV(await live("alerts.csv"));
  $("alerts").innerHTML = table([
    { label: "Date", get: a => day(a.created_at) }, { label: "Signal", get: a => NAMES[a.signal] || "All" },
    { label: "Said", get: a => a.kind === "START" ? "Emails turned on" : a.kind === "WARNING" ? "Warning: sell signs triggered" : a.kind === "HEADS_UP" ? `Reminder: shmita sell season ${a.side === "SELL" ? "starts" : "ends"} ${day(a.event_date)}` : a.side },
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
