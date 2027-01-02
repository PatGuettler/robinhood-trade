import { nav, readRepoFile, getSettings, parseCSV, num, usd, pct, tone, esc, table, LOCAL_DATA } from "./core.js";
import { rows } from "./db.js";

nav("report.html");
const $ = (id) => document.getElementById(id);
const BETS = { turbo: "Turbo Nasdaq", volatility: "Short volatility", bitcoin: "Bitcoin trend", resting: "Idle cash in strong markets", breakouts: "Stock breakouts", options: "Options" };
const day = (d) => d ? new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "—";
const get = async (f) => { const r = await fetch(f); return r.ok ? r.text() : null; };
const points = (x) => `${x < 0 ? "−" : "+"}${Math.abs(x).toFixed(1)}`;
const colored = (x, f = points) => `<span class="${tone(x)}">${f(x)}</span>`;

const tradeCols = [
  { label: "Bet", get: r => BETS[r.bet] }, { label: "What", html: r => `<span class="ticker">${esc(r.ticker)}</span>` },
  { label: "Bought", get: r => day(r.bought_on) }, { label: "Sold", get: r => r.sold_on ? day(r.sold_on) : "still held" },
  { label: "Return", num: 1, html: r => colored(num(r.return_pct), pct) }, { label: "S&P 500 meanwhile", num: 1, get: r => pct(r.sp500_same_days_pct) },
  { label: "Why it bought", cls: () => "wrap", get: r => r.why_bought }, { label: "Why it sold", cls: () => "wrap", get: r => r.why_sold || "—" }];

async function main() {
  const L = JSON.parse(await get("data/bot_lessons.json"));
  const bets = Object.entries(L.bets).map(([k, v]) => ({ k, ...v }));
  const steady = bets.filter(b => b.before_2017?.beat_sp500_by > 0 && b.since_2017?.beat_sp500_by > 0).map(b => BETS[b.k]);
  const weak = bets.filter(b => b.since_2017?.beat_sp500_by <= 0).map(b => BETS[b.k]);
  const list = (x) => x.length > 1 ? `${x.slice(0, -1).join(", ")} and ${x.at(-1)}` : x[0];
  $("verdict").innerHTML = (steady.length ? `<div class="notice ok"><b>Good:</b> ${esc(list(steady))} beat the S&amp;P 500 per trade both before and after 2017.</div>` : "") +
    (weak.length ? `<div class="notice warn"><b>Weak:</b> ${esc(list(weak))} ${weak.length > 1 ? "have" : "has"} lagged the S&amp;P 500 per trade since 2017.</div>` : "");
  $("bets-note").textContent = `From a replay of today's rules, ${day(L.start)} to ${day(L.end)}. The rules were picked knowing these years, so expect worse in real life.`;
  $("bets").innerHTML = table([
    { label: "Bet", get: b => BETS[b.k] }, { label: "Trades", num: 1, get: b => b.all.trades.toLocaleString() }, { label: "Won", num: 1, get: b => `${b.all.won_pct}%` },
    { label: "Average win", num: 1, get: b => pct(b.all.average_win_pct) }, { label: "Average loss", num: 1, get: b => pct(b.all.average_loss_pct) },
    { label: "Days held", num: 1, get: b => b.all.average_days_held },
    { label: "Points vs S&P, to 2016", num: 1, html: b => b.before_2017 ? colored(b.before_2017.beat_sp500_by) : "—" },
    { label: "Since 2017", num: 1, html: b => b.since_2017 ? colored(b.since_2017.beat_sp500_by) : "—" }], bets) +
    `<p class="muted">Points vs S&amp;P: how much an average trade beat the S&amp;P 500 over the same days.</p>`;
  const real = L.patterns.filter(p => p.holds_up);
  $("pat-note").textContent = `${L.patterns_checked} patterns checked; about ${L.expected_by_luck} would look real by luck alone. ${real.length} passed: same direction in both halves and too big to be ordinary luck. Test a pattern on new trades before changing a rule because of it.`;
  $("patterns").innerHTML = table([
    { label: "Bet", get: p => BETS[p.bet] }, { label: "When", cls: () => "wrap", get: p => `${p.question}: ${p.answer}` }, { label: "Trades", num: 1, get: p => p.trades },
    { label: "Points vs its other trades", num: 1, html: p => colored(p.better_than_other_trades_by) },
    { label: "To 2016", num: 1, html: p => colored(p.before_2017) }, { label: "Since 2017", num: 1, html: p => colored(p.since_2017) },
    { label: "Holds up?", html: p => `<span class="badge ${p.holds_up ? "green" : "gray"}">${p.holds_up ? "✓ passed" : "could be luck"}</span>` }], L.patterns.slice(0, 12));

  const liveText = await (LOCAL_DATA ? get(`${LOCAL_DATA}signals/bot_trades.csv`) : readRepoFile("signals/bot_trades.csv", "paper-data")).catch(() => null);
  const cloud = LOCAL_DATA ? [] : await rows("bot_trades", "source=eq.live", "bought_on.desc,bet,ticker").catch(() => []);
  const live = cloud.length ? cloud : parseCSV(liveText).reverse();
  $("live").innerHTML = table(tradeCols, live, "The live trade log starts with the next daily run.");
  const old = parseCSV(await get("data/bot_trades_replay.csv")).filter(r => r.status === "closed").sort((a, b) => num(b.return_pct) - num(a.return_pct));
  $("extremes").innerHTML = table(tradeCols, [...old.slice(0, 5), ...old.slice(-5)]);
  const s = getSettings(), base = `https://raw.githubusercontent.com/${encodeURIComponent(s.owner)}/${encodeURIComponent(s.repo)}/paper-data/`;
  const files = [["data/bot_trades_replay.csv", "bot_trades_replay.csv", `${old.length.toLocaleString()} past trades: when, what, why, conditions, result (${usd(old.reduce((a, r) => a + num(r.profit_usd), 0))} pretend profit)`],
    ["data/bot_lessons.json", "bot_lessons.json", "The two tables above"], ...(liveText ? [[`${base}signals/bot_trades.csv`, "bot_trades.csv", "Live trades, same columns"]] : [])];
  $("files").innerHTML = table([{ label: "File", html: r => `<a href="${r[0]}" download>${r[1]}</a>` }, { label: "What's in it", cls: () => "wrap", get: r => r[2] }], files);
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">${esc(e.message)}</div>`; });
