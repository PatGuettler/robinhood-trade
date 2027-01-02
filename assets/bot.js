import { nav, num, usd, pct, tone, esc, table, shortTable, chartUrl } from "./core.js";
import { doc, rows } from "./db.js";

nav("bot.html");
const $ = (id) => document.getElementById(id);
const BOTS = { swing: "10% plan", swing2: "10% v2", crowd: "Boomers", autopilot: "Autopilot", shmita: "Shmita plan" };                   // the five in the six-month trial
const TESTS = { main: "3x fund test", options: "Options", stocks: "Stock picks", funds: "World fund picks", day: "Day trades" };
const PARTS = { ...BOTS, ...TESTS }, HUES = { swing: "#338ced", swing2: "#338ced", crowd: "#e76624", autopilot: "#00a888", shmita: "#d28e05" };
// How each trial bot works, in short. "Good" and "bad" come from tests on past prices (docs/ENGINE.md, CROWD.md, SIGNALS.md, WHATIF.md)
const HOW = {
  swing: ["Buys jumpy stocks on a dip and takes a quick 10%.", "A stock falls to its average price of the last 20 days or lower. Half of its stocks are tech, biotech and peptide companies picked by research. The rest are the S&P 500 stocks that move most.", "It gains 10%, or closes 20% under the price paid.", "Prices that swing up and down, or climb.", "Long crashes. It keeps buying as stocks fall."],
  swing2: ["The 10% plan with brakes for a crash.", "A stock falls to its average price of the last 20 days or lower. Half of its stocks are tech, biotech and peptide companies picked by research. In the other half it owns at most 4 stocks from one sector. It never buys while the whole market is jumpy.", "It gains 10%, or closes 20% under the price paid.", "Prices that swing up and down, or climb. It should fall less than the 10% plan.", "Fast climbs, when it makes less, and slow slides."],
  crowd: ["Buys what people online are excited about.", "At least two places talk about a stock and the mood on StockTwits and Reddit is hopeful. It listens to Reddit, StockTwits, TradingView, Seeking Alpha, 4chan, Bluesky, Yahoo and a few forums, every 5 minutes while the market is open. It skips tiny stocks and ones already up more than 50% that day.", "It gains 25%, falls 20%, or the mood turns gloomy twice in a row.", "Hype that keeps going.", "Hype that fades. It lost money in both past periods we could test."],
  autopilot: ["Five separate risky bets: a 3x Nasdaq fund, calm markets, bitcoin, stocks that jump, and options.", "A bet's own signal is good, such as the Nasdaq being clearly above its 200-day average. The 3x bet gets smaller when the Nasdaq swings a lot. Once a week, money no bet is using goes into the three strongest of eight markets, if they are rising: US, small, foreign and emerging stocks, gold, bonds, and oil and crops. Otherwise it earns interest in T-bills.", "That signal ends, or the bet hits its stop loss.", "Strong climbs.", "Choppy markets with many false starts. When almost everything falls it mostly sits in T-bills, which pay interest."],
  shmita: ["Owns the whole S&P 500 and steps aside for a shmita sell-off.", "It stays in stocks. After a sale it buys back once stocks climb 20% from their low.", "Both warning signs trigger during sell season, July 2028 to September 2030.", "Big, long falls during sell season.", "Falls before July 2028, which it sits through, and quick rebounds after a sale."],
};
const PLANS = ["swing", "swing2"], DASHED = new Set(["swing2"]);                       // version 2 shares its colour with the original and is dashed
const TRIAL = { start: "2026-12-22", end: "2027-06-22", live: "2026-12-31", v2: "2027-01-04" };       // as in engine/trial.py
const IDEAS = { momentum: "Chase strength", rebound: "Buy the rebound", breakout: "Morning breakout", last_half_hour: "Last half hour" };
// Autopilot's idle money: the strongest rising markets (fund/rules.py)
const REST = new Set(["SPY", "IWM", "EFA", "EEM", "GLD", "IEF", "TLT", "DBC"]);
const NAMES = { SPY: "S&P 500 fund", IWM: "Small US companies", EFA: "Europe and Japan", EEM: "Emerging markets", GLD: "Gold", IEF: "10-year US bonds", TLT: "20-year US bonds", DBC: "Oil, metals and crops", BIL: "T-bills", SVXY: "Gains while the market is calm", TQQQ: "3x Nasdaq fund", IBIT: "Bitcoin fund", QQQ: "Nasdaq fund" };
// When the Autopilot sells each bet
const BET_EXIT = { turbo: "Nasdaq trend turns down", volatility: "The market stops being calm", bitcoin: "Bitcoin trend turns down", breakouts: "After 20 trading days", options: "Nasdaq trend turns down" };
// Weekdays the New York Stock Exchange is closed
const CLOSED = new Set(["2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
  "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25"]);

const at = (d) => new Date(d.slice(0, 10) + "T12:00");
const day = (d) => at(d).toLocaleDateString("en-US", { month: "short", day: "numeric" });
const longDay = (d) => at(d).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
const newYork = () => { const p = new Date().toLocaleString("sv-SE", { timeZone: "America/New_York" }); return { day: p.slice(0, 10), time: p.slice(11, 16) }; };
const BASE = 100000, DAY_SIZE = 2500;      // what every account starts with, and each day trade
const clock = (iso) => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });
const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const money = (x) => x == null ? "—" : usd(x);
const ticker = (r) => /\s/.test(r.ticker) ? `<b>${esc(r.ticker)}</b>` : `<a class="ticker" href="${chartUrl(r.ticker)}" target="_blank" rel="noopener noreferrer">${esc(r.ticker)}</a>`;
const side = (s) => `<span class="badge ${s === "BUY" ? "green" : "red"}">${s === "BUY" ? "Buy" : "Sell"}</span>`;

export function nextOpen(after) {
  const d = at(after);
  for (;;) {
    d.setDate(d.getDate() + 1);
    const s = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    if (d.getDay() % 6 && !CLOSED.has(s)) return s;
  }
}

// Everything the bot owns, from all of its parts.
function holdings(e, fund, bets, trades, today, crowd) {
  const out = PLANS.flatMap(k => (e?.[k]?.holding || []).map(h => ({ part: k, ...h, gain: h.gain_pct, stop: num(h.sell_below), leaving: h.selling })));
  for (const h of e?.plan?.holding || []) out.push({ part: "shmita", ...h, gain: h.gain_pct, stop: "By signal", note: `Sells when: ${h.exit}`, leaving: e.plan.next?.why });
  if (e?.boost) for (const h of e.boost.holding) {
    const m = e.boost.pick;
    out.push({ part: "main", ...h, gain: h.gain_pct, stop: "See below", note: `No stop price of its own. It sells if the ${m.name} fund (${m.market}, now ${usd(m.price)}) closes under ${usd(m.sell_below)}, its 200-day average.`, leaving: e.boost.next?.why });
  }
  else if (e?.main) for (const [t, share] of Object.entries(e.weights).filter(([, w]) => w > 0)) {
    const buy = e.main.filter(x => x.ticker === t && x.side === "BUY").at(-1), price = e.main_price[t];
    out.push({ part: "main", ticker: t, name: NAMES[t] || e.sources[t]?.name || "", value: share * e.value, bought: buy?.day, paid: buy?.price, price, gain: buy?.price && price ? (price / buy.price - 1) * 100 : null, stop: "By signal" });
  }
  for (const h of e?.options?.holding || []) out.push({ part: "options", ...h, gain: h.gain_pct, take_profit: (e.options.goal - e.options.value + h.value) / (h.contracts * 100), stop: h.stop_price ? num(h.stop_price) : "None", note: "Sells when the money doubles, or when 70% of it is gone. Prices are estimates.", leaving: e.options.next?.why });
  for (const k of ["stocks", "funds"]) {
    const p = e?.picks[k], leaving = new Set(p?.selling || []);
    for (const r of [...(p?.rows || []), ...(p?.exits || [])].filter(r => r.bought))
      out.push({ part: k, ...r, gain: r.gain_pct, stop: num(r.sell_below), leaving: leaving.has(r.ticker) ? r.why || "no longer near the top" : null });
  }
  for (const [bet, s] of Object.entries(fund?.sleeves || {})) if (bet !== "benchmark") for (const [t, qty] of Object.entries(s.pos)) if (!REST.has(t)) {
    const b = bets.find(x => x.source === "live" && x.status === "open" && x.bet === bet && x.ticker === t), price = num(fund.marks[t]), x = s.exits?.[t], paid = b ? num(b.cost_usd) / qty : null;
    out.push({ part: "autopilot", ticker: t, name: NAMES[t] || "", value: qty * price, bought: b?.bought_on, paid, price, gain: b ? num(b.return_pct) : null, take_profit: x?.profit, stop: x ? num(x.stop) : "By signal", note: `Also sells when: ${BET_EXIT[bet] || "its signal ends"}`,
      leaving: fund.pending?.orders?.find(o => o.side === "SELL" && !o.part && o.sleeve === bet && o.ticker === t)?.why });
  }
  const rest = {};                                                  // several bets can share one market: shown as one holding
  for (const [bet, s] of Object.entries(fund?.sleeves || {})) if (bet !== "benchmark") for (const [t, qty] of Object.entries(s.pos)) if (REST.has(t)) rest[t] = (rest[t] || 0) + num(qty);
  for (const [t, qty] of Object.entries(rest)) {
    const b = bets.find(x => x.source === "live" && x.status === "open" && x.bet === "resting" && x.ticker === t), price = num(fund.marks[t]), gain = b ? num(b.return_pct) : null;
    out.push({ part: "autopilot", ticker: t, name: NAMES[t], value: qty * price, bought: b?.bought_on, paid: b ? price / (1 + gain / 100) : null, price, gain, stop: num(fund.resting?.markets?.[t]?.exit) || "By signal",
      note: "Money no bet is using. Checked once a week: it sells under the stop price, or when three other markets are stronger. No profit price, so a winner can keep running.",
      leaving: fund.pending?.orders?.find(o => o.side === "SELL" && o.ticker === t)?.why });
  }
  for (const t of trades.filter(t => t.status === "open" && t.day === today))
    out.push({ part: "day", ticker: t.ticker, name: IDEAS[t.strategy], value: DAY_SIZE * num(t.last_price) / num(t.buy_price), bought: t.day, paid: num(t.buy_price), price: num(t.last_price), gain: (num(t.last_price) / num(t.buy_price) - 1) * 100,
      take_profit: num(t.target_price), stop: num(t.stop_price), note: `${IDEAS[t.strategy]}. Sells by 3:55 PM` });
  for (const t of crowd.filter(t => t.status === "open"))
    out.push({ part: "crowd", ticker: t.ticker, name: t.name, value: num(t.amount_usd) + num(t.profit_usd), bought: t.bought_at, paid: num(t.buy_price), price: num(t.last_price), gain: num(t.return_pct),
      take_profit: num(t.target_price), stop: num(t.stop_price), note: `${t.why_bought}. Also sells if the crowd turns against it.` });
  return out;
}

// Orders already decided, waiting for the market to open.
function orders(e, fund) {
  const out = [], n = e?.boost?.next;
  for (const k of PLANS) for (const h of (e?.[k]?.holding || []).filter(h => h.selling)) out.push({ part: k, side: "SELL", ...h, amount: h.value, why: h.selling });
  for (const k of PLANS) for (const w of (e?.[k]?.watch || []).filter(w => w.order)) out.push({ part: k, side: "BUY", ...w, amount: e[k].each, buys: w.away_pct ? usd(w.buy_at) : "At open", waits: w.away_pct > 0 });
  const p = e?.plan?.next;
  if (p) {
    out.push(...e.plan.holding.map(h => ({ part: "shmita", side: "SELL", ...h, amount: h.value, why: p.why })));
    out.push({ part: "shmita", side: "BUY", ...p, amount: e.plan.value, ...(p.ticker === "BIL" ? {} : { stop: "By signal" }) });
  }
  if (n) {
    out.push(...e.boost.holding.map(h => ({ part: "main", side: "SELL", ...h, why: n.why })));
    out.push({ part: "main", side: "BUY", ...n.buy, amount: e.value, why: n.why, ...(n.buy.ticker === "BIL" ? {} : { sell: "When doubled", stop: "By signal" }) });
  }
  const x = e?.options?.next;
  if (x) out.push({ part: "options", ...x, amount: e.options.value, ...(x.side === "BUY" ? { sell: "When doubled", stop: "70% loss" } : {}) });
  for (const k of ["stocks", "funds"]) {
    const p = e?.picks[k];
    if (!p) continue;
    for (const r of p.exits || []) out.push({ part: k, side: "SELL", ...r, amount: r.value, why: r.why });
    if (p.changing) for (const r of p.rows.filter(r => r.new)) out.push({ part: k, side: "BUY", ...r, amount: p.value / p.of });
  }
  const told = new Set();
  for (const o of fund?.pending?.orders || []) if (o.sleeve !== "benchmark" && !((REST.has(o.ticker) || o.ticker === "BIL") && told.has(o.side + o.ticker)) && told.add(o.side + o.ticker)) out.push({ part: "autopilot", side: o.side, ticker: o.ticker, name: NAMES[o.ticker] || "", price: num(fund.marks[o.ticker]) || null, amount: null, why: o.why, ...(REST.has(o.ticker) && o.side === "BUY" ? { stop: num(fund.resting?.markets?.[o.ticker]?.exit) || "By signal" } : {}) });
  return out;
}

// Every finished buy and sale, newest first.
function past(e, journal, bets, trades, crowd) {
  const out = (e?.main || []).map(t => ({ part: "main", ...t, name: NAMES[t.ticker] || "" }));
  for (const k of PLANS) out.push(...(e?.[k]?.history || []).map(t => ({ part: k, ...t, gain: t.gain_pct })));
  out.push(...(e?.plan?.history || []).map(t => ({ part: "shmita", ...t, gain: t.gain_pct })));
  out.push(...(e?.boost?.history || []).map(t => ({ part: "main", ...t, gain: t.gain_pct })));
  out.push(...(e?.options?.history || []).map(t => ({ part: "options", ...t, gain: t.gain_pct })));
  for (const k of ["stocks", "funds"]) out.push(...(e?.picks[k].history || []).map(t => ({ part: k, ...t, gain: t.gain_pct, why: t.why || "joined the top of the list" })));
  const seen = {};
  for (const j of journal.filter(j => ["BUY", "SELL"].includes(j.type) && j.sleeve !== "benchmark")) {
    const rest = REST.has(j.ticker), key = j.day + j.type + j.ticker;
    if ((rest || j.ticker === "BIL") && seen[key]) { seen[key].amount += Math.abs(num(j.cash_delta)); continue; }
    const b = bets.find(x => x.source === "live" && x.bet === (rest ? "resting" : j.sleeve) && x.ticker === j.ticker && (j.type === "BUY" ? x.bought_on : x.sold_on) === j.day);
    out.push(seen[key] = { part: "autopilot", day: j.day, side: j.type, ticker: j.ticker, name: NAMES[j.ticker] || "", price: num(j.price), amount: Math.abs(num(j.cash_delta)), gain: j.type === "SELL" && b ? num(b.return_pct) : null, why: j.ticker === "BIL" ? (j.type === "BUY" ? "Idle cash earns interest" : "Needed for another trade") : j.type === "BUY" ? b?.why_bought || (rest ? "Idle money added" : "") : b?.why_sold || (rest ? "Needed for another trade" : "") });
  }
  for (const t of trades) {
    out.push({ part: "day", day: t.day, time: t.bought_at, side: "BUY", ticker: t.ticker, name: IDEAS[t.strategy], price: num(t.buy_price), amount: DAY_SIZE, why: t.why_bought });
    if (t.status === "closed") out.push({ part: "day", day: t.day, time: t.sold_at, side: "SELL", ticker: t.ticker, name: IDEAS[t.strategy], price: num(t.sell_price), amount: DAY_SIZE * (1 + num(t.return_pct) / 100), gain: num(t.return_pct), why: t.why_sold });
  }
  for (const t of crowd) {
    const on = (iso) => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "America/New_York" });
    out.push({ part: "crowd", day: on(t.bought_at), time: t.bought_at, side: "BUY", ticker: t.ticker, name: t.name, price: num(t.buy_price), amount: num(t.amount_usd), why: t.why_bought });
    if (t.status === "closed") out.push({ part: "crowd", day: on(t.sold_at), time: t.sold_at, side: "SELL", ticker: t.ticker, name: t.name, price: num(t.sell_price), amount: num(t.amount_usd) + num(t.profit_usd), gain: num(t.return_pct), why: t.why_sold });
  }
  return out.sort((a, b) => b.day.localeCompare(a.day) || (b.time || "").localeCompare(a.time || ""));
}

function drawSwing(e) {
  const s = e?.swing;
  if (!s) { $("swing").innerHTML = `<p>It picks its 100 stocks and first buy prices after today's close.</p>`; $("watch").innerHTML = `<p class="empty">The list arrives with the next evening update.</p>`; return; }
  const gain = (s.value / s.from - 1) * 100, spy = (s.spy_value / s.from - 1) * 100, orders = s.watch.filter(w => w.order).length;
  $("swing").innerHTML = `<p><b>${usd(s.value)}</b> (<span class="${tone(gain)}">${pct(gain)}</span>), started with ${usd(s.from)} on ${esc(day(s.since))}. ${e.as_of === s.since ? "First buys are at the next open." : `The S&amp;P 500 over the same days: <span class="${tone(spy)}">${pct(spy)}</span>.`}</p>
    <ol class="steps"><li><b>Watch</b> 100 stocks: 50 tech, biotech and peptide stocks picked by research, and 50 others that move a lot.</li><li><b>Buy</b> when one is at or under its average price of the last 20 days.</li><li><b>Sell</b> when it gains 10%. Then wait for the next chance.</li><li><b>Cut the loss</b> if it closes 20% under the price paid.</li></ol>
    <p class="muted">Owns ${s.holding.length} of ${s.slots} at most, about ${usd(s.each)} each. ${s.sales ? `${count(s.sales, "sale")} so far, ${s.wins} for a profit.` : "No sales yet."}</p>`;
  $("watch").innerHTML = `<p class="muted">${orders ? `Buy orders are set for ${count(orders, "stock")}.` : "No buy orders right now."} The rest wait for a free spot. New list in ${count(s.next_list_in, "trading day")}.</p>` + shortTable([
    { label: "Stock", cls: () => "wrap", html: stock }, { label: "Now", num: 1, get: r => money(r.price) },
    { label: "Buys at", num: 1, html: r => r.away_pct ? `${usd(r.buy_at)}<div class="small muted">${r.away_pct}% lower</div>` : `Next open<div class="small muted">${r.order ? "under average" : "if there's room"}</div>` },
    { label: "Then sells at", num: 1, html: r => `<span class="pos">${usd(r.take_profit)}</span><div class="small muted">or loss: ${usd(r.sell_below)}</div>` }], s.watch, 10, "Nothing right now.");
}

// The researched tech, biotech and peptide stocks (engine/targets.py). Both 10% plans use the same list.
const GROUPS = { tech: "Tech", bio: "Biotech", peptide: "Peptides" };
function drawTargets(e) {
  const plans = PLANS.filter(k => e?.[k]?.picked), all = {};
  $("targets-card").hidden = !plans.length;
  if (!plans.length) return;
  for (const k of plans) for (const w of e[k].watch.filter(w => w.group)) { all[w.ticker] ||= { ...w, by: [] }; if (w.order) all[w.ticker].by.push(k); }
  const rows = Object.values(all), set = rows.filter(r => r.by.length), s = e[plans[0]].spots;
  const full = plans.filter(k => e[k].holding.filter(h => !h.selling).length >= e[k].slots).map(k => BOTS[k]);
  $("targets").innerHTML = `<p>Picked by research on ${esc(day(e[plans[0]].picked))}. They fill half of each 10% plan: ${s.tech} tech, ${s.bio} biotech and ${s.peptide} peptide stocks. One of each group may be high risk.</p>
    <p>${set.length ? `<b>Buy orders for ${esc(longDay(nextOpen(e.as_of)))}:</b> ${set.map(r => `${esc(r.ticker)} (${r.by.map(k => BOTS[k]).join(", ")})`).join(", ")}.` : "<b>No buy orders right now.</b>"} ${full.length ? `The ${full.join(" and ")} ${full.length > 1 ? "are" : "is"} full, so a target waits until something is sold.` : ""}</p>` +
    Object.entries(GROUPS).map(([g, name]) => `<h3>${name}</h3>` + shortTable([
      { label: "Stock", cls: () => "wrap", html: r => `${ticker(r)} <span class="badge ${r.risk === "trusted" ? "green" : "yellow"}">${r.risk === "trusted" ? "Trusted" : "High risk"}</span><div class="small muted">${esc(r.about)}</div>` },
      { label: "Buys at", num: 1, html: r => r.away_pct ? `${usd(r.buy_at)}<div class="small muted">now ${usd(r.price)}</div>` : `${usd(r.price)}<div class="small muted">${r.by.length ? "ordered" : "in range now"}</div>` },
      { label: "Then sells at", num: 1, html: r => `<span class="pos">${usd(r.take_profit)}</span><div class="small muted">or loss: ${usd(r.sell_below)}</div>` }],
      rows.filter(r => r.group === g).sort((a, b) => !!b.by.length - !!a.by.length || !!a.away_pct - !!b.away_pct || (a.risk === "high risk") - (b.risk === "high risk") || a.away_pct - b.away_pct), 4, "Nothing right now.")).join("");
}

function drawV2(e) {
  const s = e?.swing2, v = s?.v2;
  $("v2").innerHTML = v ? `<p><b>${usd(s.value)}</b>, owns ${count(s.holding.length, "stock")}. <span class="badge ${v.paused ? "yellow" : "green"}">${v.paused ? "Buying is paused" : "Buying as normal"}</span></p>
    <p>The market's jumpiness is <b>${v.jumpy_pct.toFixed(0)}%</b>. Buying stops above <b>${v.limit_pct}%</b>. A calm market is about 12%, and March 2020 was about 80%.</p>` : `<p>It starts with the next evening update.</p>`;
}

function drawOptions(e) {
  const o = e?.options;
  if (!o) { $("options").innerHTML = `<p>It makes its first choice after today's close and buys at the next open.</p>`; return; }
  const h = o.holding[0], p = h || o.next, gain = (o.value / o.from - 1) * 100, done = Math.max(0, Math.min(100, (o.value - o.from) / (o.goal - o.from) * 100)), won = o.tries.filter(t => t.doubled).length;
  $("options").innerHTML = `<p><b>${usd(o.value)} of ${usd(o.goal)}</b> (<span class="${tone(gain)}">${pct(gain)}</span>)</p><div class="meter"><i style="width:${done}%"></i></div>` +
    (p ? table([{ label: `If the S&P 500 fund (SPY) ends at`, get: r => r[0] }, { label: `The ${usd(o.from).replace(".00", "")} becomes`, num: 1, get: r => r[1] }], [[`${usd(p.doubles_at)} or more`, "About double"], [`${usd(p.zero_at)} or less`, "Almost nothing"], ["In between", "Something in between"]]) +
      `<p class="muted">SPY is at ${usd(o.spot)}. ${h ? `Bought ${esc(day(h.bought))}.` : "Not bought yet."}</p>` : "") + `<p class="muted">Now: ${esc(o.why)}.</p>` +
    (o.tries.length ? `<p><b>${count(o.tries.length, "past try").replace("trys", "tries")}:</b> ${won} doubled.</p>` : "");
}

function drawGoal(e) {
  const b = e?.boost, g = b?.goal;
  if (!g) { $("goal").innerHTML = `<p>The new plan makes its first choice after today's close and buys at the next open.</p>`; return; }
  const done = Math.max(0, Math.min(100, (e.value - g.from) / (g.target - g.from) * 100)), left = Math.max(0, Math.round((at(g.by) - Date.now()) / 864e5)), gain = (e.value / g.from - 1) * 100;
  $("goal").innerHTML = `<p><b>${usd(e.value)} of ${usd(g.target)}</b> (<span class="${tone(gain)}">${pct(gain)}</span>), ${g.reached ? `reached ${esc(day(g.reached))}. The money stays safe in T-bills until ${esc(day(g.by))}.` : `${count(left, "day")} left, until ${esc(at(g.by).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }))}.`}</p>
    <div class="meter"><i style="width:${done}%"></i></div>` + table([{ label: "Market", cls: () => "wrap", html: r => `<b>${esc(r.name)}</b>${r.market === b.pick.market ? ` <span class="badge green">Picked</span>` : ""}` }, { label: "3 months", num: 1, html: r => `<span class="${tone(r.gain_pct)}">${pct(r.gain_pct)}</span>` },
      { label: "vs 200-day average", num: 1, html: r => `<span class="${tone(r.above_pct)}">${pct(r.above_pct)}</span>` }], b.seen) + `<p class="muted">Now: ${esc(b.why)}.</p>` +
    (b.goals.length ? table([{ label: "Past years", get: x => `${x.start.slice(0, 4)}–${x.ended.slice(0, 4)}` }, { label: "Started", num: 1, get: x => usd(x.from) }, { label: "Ended", num: 1, get: x => usd(x.value) }, { label: "Doubled", get: x => x.reached ? "Yes" : "No" }], b.goals) : "");
}

// What each account is worth: stocks at the last price, plus cash. T-bills count as cash.
function accounts(e, fund, own, days, crowd) {
  const s = e?.swing, o = e?.options, out = {}, held = (k) => own.filter(r => r.part === k && r.ticker !== "BIL").reduce((a, r) => a + r.value, 0);
  const add = (k, from, total) => { const stocks = held(k); out[k] = { from, total, stocks, cash: Math.max(0, total - stocks) }; };
  if (s) add("swing", s.from, s.value);
  if (e?.swing2) add("swing2", e.swing2.from, e.swing2.value);
  if (e?.plan) add("shmita", e.plan.from, e.plan.value);
  add("crowd", BASE, BASE + crowd.reduce((a, t) => a + num(t.profit_usd), 0));
  const base = e?.base || 10000;                                    // the record before 2026-12-31
  if (e) { add("main", base, e.value); for (const k of ["stocks", "funds"]) add(k, base, e.picks[k].value); }
  if (o) add("options", o.from, o.value);
  if (fund) add("autopilot", BASE, held("autopilot") + Object.entries(fund.sleeves).reduce((a, [k, x]) => a + (k === "benchmark" ? 0 : num(x.cash) || 0), 0));
  const open = own.filter(r => r.part === "day"), today = days.filter(d => d.strategy !== "coin_flip");
  add("day", BASE, BASE + today.reduce((a, d) => a + num(d.trades) * num(d.avg_pct) / 100 * DAY_SIZE, 0) + open.reduce((a, r) => a + r.value - DAY_SIZE, 0));
  const sum = (k) => Object.entries(out).reduce((a, [name, x]) => a + (BOTS[name] ? x[k] : 0), 0);
  return { all: { from: sum("from"), total: sum("total"), stocks: sum("stocks"), cash: sum("cash") }, ...out };
}

// The five bots since the first day, best first, with the S&P 500 between them.
function drawTrial(m, series, spy, now) {
  const days = [...new Set(Object.values(series).flatMap(s => [...s.keys()]))].filter(d => d >= TRIAL.start && d <= TRIAL.end).sort(), nth = new Set([...days, ...(now.day >= TRIAL.live && now.day <= TRIAL.end && now.time >= "09:30" && nextOpen(new Date(at(now.day).getTime() - 864e5).toLocaleDateString("sv-SE")) === now.day ? [now.day] : [])]).size;
  let total = 0;
  for (let d = "2026-12-21"; (d = nextOpen(d)) <= TRIAL.end;) total++;
  const over = now.day > TRIAL.end, line = Object.keys(BOTS).filter(k => m[k]).map(k => ({ k, name: BOTS[k], v: m[k].total })), last = spy.at(-1);
  if (last) line.push({ k: "", name: "Just holding the S&P 500", v: last });
  line.sort((a, b) => b.v - a.v);
  let place = 0;
  $("trial").innerHTML = `<h2>${over ? "The six-month trial is over" : `Six-month trial: day ${nth} of ${total}`}</h2><p class="small muted">Five bots, $100,000 of pretend money each, from Dec 22 to June 22, 2027. Tap one to see what it owns and did.</p>
    <div class="race">${line.map(r => `<${r.k ? `button data-bot="${r.k}"` : `div class="mark"`}><span class="place">${r.k ? ++place : ""}</span><i ${DASHED.has(r.k) ? `class="ring" style="border-color:${HUES[r.k]}"` : `style="background:${HUES[r.k] || "var(--muted)"}"`}></i><span class="who">${esc(r.name)}</span><b>${usd(r.v).replace(/\.\d\d$/, "")}</b><em class="${tone(r.v - BASE)}">${Math.abs(r.v - BASE) < 5 ? "0.00%" : pct((r.v / BASE - 1) * 100)}</em></${r.k ? "button" : "div"}>`).join("")}</div>
    ${chart(days, series)}
    <details class="rest"><summary>Show every day</summary>${table([{ label: "Day", html: d => `${day(d)}${d < TRIAL.live ? `<div class="small muted">Filled in*</div>` : ""}` }, ...Object.keys(BOTS).map(k => ({ label: BOTS[k].replace(" plan", ""), num: 1, html: d => { const v = series[k].get(d); return v ? `<span class="${tone(v - BASE)}">${pct((v / BASE - 1) * 100)}</span>` : "—"; } }))], [...days].reverse())}</details>
    <p class="small muted">*Autopilot traded live from day 1. The other four started later, so their days before Dec 31 (Jan 4 for v2) were filled in afterwards: the same rules on the real prices, using only what was known at each moment. Those trades say "Filled in". On Dec 31, after the close, Autopilot started earning interest on idle cash and switches less often, and Boomers got a higher profit price and stricter buying. From Jan 4, Autopilot also puts less in its 3x bet when the Nasdaq swings a lot, and puts idle cash into the strongest rising markets. Their earlier days stay as they were.</p>`;
  for (const b of $("trial").querySelectorAll("[data-bot]")) b.addEventListener("click", () => { $("acct").value = b.dataset.bot; drawAccount(); $("port").scrollIntoView({ behavior: "smooth", block: "start" }); });
}

function chart(days, series) {
  if (days.length < 2) return "";
  const W = 360, H = 170, L = 38, B = 18, gain = (v) => (v / BASE - 1) * 100, vals = Object.values(series).flatMap(s => days.map(d => s.get(d)).filter(Boolean).map(gain));
  const top = Math.max(1, Math.ceil(Math.max(...vals))), low = Math.min(-1, Math.floor(Math.min(...vals))), x = (i) => L + i / days.length * (W - L - 6), y = (g) => 6 + (top - g) / (top - low) * (H - B - 12);
  const path = (k) => [`M${x(0)},${y(0).toFixed(1)}`, ...days.map((d, i) => series[k].get(d) ? `L${x(i + 1).toFixed(1)},${y(gain(series[k].get(d))).toFixed(1)}` : "")].join("");
  return `<svg viewBox="0 0 ${W} ${H}" class="trial-chart" role="img" aria-label="Gain or loss of each bot since the start, by day">${[top, 0, low].map(g => `<line x1="${L}" x2="${W}" y1="${y(g)}" y2="${y(g)}" stroke="var(--border)"/><text x="${L - 6}" y="${y(g) + 4}" text-anchor="end">${g > 0 ? "+" : g < 0 ? "−" : ""}${Math.abs(g)}%</text>`).join("")}
    ${Object.keys(BOTS).map(k => `<path d="${path(k)}" fill="none" stroke="${HUES[k]}" stroke-width="2" stroke-linejoin="round"${DASHED.has(k) ? ` stroke-dasharray="5 4"` : ""}/>`).join("")}
    ${days.map((d, i) => `<rect x="${(x(i + 1) - (W - L) / days.length / 2).toFixed(1)}" y="0" width="${((W - L) / days.length).toFixed(1)}" height="${H - B}" fill="transparent"><title>${day(d)}: ${Object.keys(BOTS).filter(k => series[k].get(d)).map(k => `${BOTS[k]} ${pct(gain(series[k].get(d)))}`).join(", ")}</title></rect>`).join("")}
    <text x="${L}" y="${H - 3}">Start</text><text x="${W}" y="${H - 3}" text-anchor="end">${day(days.at(-1))}</text></svg>`;
}

const stock = (r) => `${ticker(r)}<div class="small muted">${esc(r.name || "")}</div>`;

const say = (x) => esc(x.charAt(0).toUpperCase() + x.slice(1));
const cell = (label, value, cls = "") => `<div><span>${label}</span><b class="${cls}">${esc(value)}</b></div>`;
const rowsOf = (list, one, n, empty) => list.length ? list.slice(0, n).map(one).join("") + (list.length > n ? `<details class="rest"><summary>Show ${list.length - n} more</summary>${list.slice(n).map(one).join("")}</details>` : "") : `<p class="empty">${empty}</p>`;
// How far a sell price or stop is from the price paid, in percent or in dollars for the whole holding
let unit = "pct";
try { unit = localStorage.getItem("tradebot.unit") === "usd" ? "usd" : "pct"; } catch { /* private mode: start with percent */ }
const change = (to, paid, shares) => unit === "pct" ? pct((to / paid - 1) * 100).replace(/\.(\d)\d%$/, ".$1%").replace(".0%", "%") : usd((to - paid) * shares, true);
const level = (label, x, r, paid, shares, cls) => typeof x !== "number" || !isFinite(x) ? cell(label, x || "By signal", cls) :
  `<div><span>${label}</span><b class="${cls}">${usd(x)}</b>${paid > 0 && isFinite(shares) ? `<em class="${tone(x - paid)}">${change(x, paid, shares)}</em>` : ""}</div>`;
const both = (r, paid, shares) => level("Sell at", r.sell || r.take_profit, r, paid, shares, "") + level("Stop loss", r.stop ?? r.sell_below, r, paid, shares, "");

function holdRow(r) {
  return `<article class="hold"><div class="top"><div>${ticker(r)} ${r.leaving ? `<span class="badge red">Selling next open</span>` : ""}<div class="small muted">${esc(r.name || "")}${acct() === "all" ? ` · ${PARTS[r.part]}` : ""}</div></div>
      <div class="right"><b>${usd(r.value)}</b><div class="${tone(r.gain)}">${r.gain == null ? "" : unit === "usd" && r.paid ? usd((r.price - r.paid) * r.value / r.price, true) : pct(r.gain)}</div></div></div>
    <div class="four">${cell("Bought", money(r.paid))}${cell("Now", money(r.price))}${both(r, r.paid, r.value / r.price)}</div>${r.leaving ? `<p class="small neg">Selling because: ${esc(r.leaving)}</p>` : ""}${r.note ? `<p class="small muted">${esc(r.note)}</p>` : ""}</article>`;
}

function orderRow(r) {
  const buy = r.side === "BUY", pays = r.waits ? r.buy_at : r.price;
  return `<article class="hold"><div class="top"><div>${side(r.side)} ${ticker(r)}<div class="small muted">${esc(r.name || "")}${acct() === "all" ? ` · ${PARTS[r.part]}` : ""}</div></div>
      <div class="right"><b>${r.amount == null ? "" : usd(r.amount)}</b></div></div>
    ${buy && r.ticker !== "BIL" ? `<div class="four">${cell("Now", money(r.price))}${cell("Buy at", r.buys || "At open")}${both(r, pays, r.amount / pays)}</div>` : `<p class="small muted">${say(r.why || "")}</p>`}</article>`;
}

// These accounts decide during the day, so nothing waits overnight.
const LIVE = { crowd: "This account decides every 5 minutes while the market is open, so nothing waits overnight.", day: "Day trades are decided while the market is open, so nothing waits overnight." };
let view = null;
const acct = () => $("acct").value || "all", inView = (r) => acct() === "all" ? !!BOTS[r.part] : r.part === acct();

function drawHow() {
  const k = acct(), h = HOW[k];
  $("how").hidden = !h && k !== "all";
  $("how").innerHTML = h ? `<h2>How ${/^\d|^Boom/.test(BOTS[k]) ? "" : "the "}${esc(BOTS[k])} works</h2><p><b>${esc(h[0])}</b></p><dl class="how">${["Buys when", "Sells when", "Likes", "Struggles with"].map((t, i) => `<dt>${t}</dt><dd>${esc(h[i + 1])}</dd>`).join("")}</dl>`
    : k === "all" ? `<h2>How the bots work</h2><dl class="how">${Object.entries(HOW).map(([b, x]) => `<dt><button class="link" data-bot="${b}">${esc(BOTS[b])}</button></dt><dd>${esc(x[0])}</dd>`).join("")}</dl><p class="small muted">Tap a name for when it buys and sells, and which markets help or hurt it.</p>` : "";
  for (const b of $("how").querySelectorAll("[data-bot]")) b.addEventListener("click", () => { $("acct").value = b.dataset.bot; drawAccount(); });
}

function drawAccount() {
  drawHow();
  const { own, next, money: m, filled, opens, when } = view, k = acct(), a = m[k];
  const list = own.filter(r => inView(r) && r.ticker !== "BIL").sort((x, y) => !!y.leaving - !!x.leaving || y.value - x.value), orders = next.filter(inView), buys = orders.filter(o => o.side === "BUY"), sells = orders.filter(o => o.side === "SELL");
  if (a && a.from) {
    const parked = own.filter(r => inView(r) && r.ticker === "BIL").reduce((x, r) => x + r.value, 0), up = a.total - a.from, share = a.total ? a.stocks / a.total * 100 : 0;
    $("port").innerHTML = `<div class="total">${usd(a.total)}</div><div class="${tone(up)}">${usd(up, true)} (${pct(up / a.from * 100)}) <span class="muted">since the start</span></div>
      <div class="split" role="img" aria-label="${share.toFixed(0)}% in the market"><i style="width:${share}%"></i></div>
      <div class="two"><div><span><i class="dot in"></i>In the market</span><b>${usd(a.stocks)}</b><em>${share.toFixed(0)}%</em></div><div><span><i class="dot"></i>Cash</span><b>${usd(a.cash)}</b><em>${(100 - share).toFixed(0)}%</em></div></div>${parked > 1 ? `<p class="small muted">${usd(parked)} of the cash is in T-bills, earning interest.</p>` : ""}`;
  } else {
    const v = list.reduce((x, r) => x + r.value, 0);
    $("port").innerHTML = `<div class="total">${usd(v)}</div><p class="muted">This arrives with the next evening update.</p>`;
  }
  for (const [id, u] of [["unit-pct", "pct"], ["unit-usd", "usd"]]) { $(id).className = unit === u ? "on" : ""; $(id).setAttribute("aria-pressed", String(unit === u)); }
  $("own-title").textContent = `Stocks owned (${list.length})`;
  $("owns").innerHTML = rowsOf(list, holdRow, 10, "No stocks right now.");
  $("next-title").textContent = `Next trades (${orders.length})`;
  $("next-note").innerHTML = !orders.length ? "" : filled ? `<b>These orders were for ${esc(day(opens))}.</b> The results show up after this evening's update.` : `<b>${esc(when)}, from 9:30 AM New York time.</b> ${[buys.length ? count(buys.length, "buy") : "", sells.length ? count(sells.length, "sale") : ""].filter(Boolean).join(", ")}.${buys.some(b => b.waits) ? " A buy only happens if the price falls to \"Buy at\"." : ""}`;
  $("next").innerHTML = rowsOf([...sells, ...buys], orderRow, 10, LIVE[k] || "No orders are waiting.");
  drawDone(all);
}

const filledIn = (r) => r.part === "swing2" ? r.day < TRIAL.v2 : ["swing", "crowd", "shmita"].includes(r.part) && r.day < TRIAL.live;
function drawDone(all) {
  const list = all.filter(inView), sold = list.filter(r => r.side === "SELL" && r.gain != null);
  const won = sold.filter(r => r.gain > 0).length;
  $("done-note").innerHTML = sold.length ? `<b>${count(sold.length, "sale")}:</b> ${won} made money, ${sold.length - won} did not. Average <b class="${tone(sold.reduce((a, r) => a + r.gain, 0))}">${pct(sold.reduce((a, r) => a + r.gain, 0) / sold.length)}</b> each.` : "It has not sold anything here yet.";
  $("done").innerHTML = shortTable([
    { label: "When", html: r => `${day(r.day)}<div class="small muted">${r.time ? clock(r.time) : ""}</div>` },
    { label: "What", cls: () => "wrap", html: r => `${side(r.side).replace("Buy", "Bought").replace("Sell", "Sold")} ${ticker(r)}<div class="small muted">${[acct() === "all" ? PARTS[r.part] : "", r.why ? say(r.why) : ""].filter(Boolean).join(": ")}${filledIn(r) ? ` <span class="badge gray">Filled in</span>` : ""}</div>` },
    { label: "Price", num: 1, html: r => `${money(r.price)}<div class="small muted">${r.amount == null ? "" : usd(r.amount)}</div>` },
    { label: "Result", num: 1, html: r => r.side === "BUY" ? `<span class="muted">—</span>` : r.gain == null ? "—" : `<span class="${tone(r.gain)}">${pct(r.gain)}</span>` }], list, 10, "Nothing yet.");
}

let all = [];

async function main() {
  const since = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10), none = () => [];
  const [e, fund, journal, bets, day_trades, days, crowd, crowd_days, fund_days] = await Promise.all([doc("engine"), doc("fund_state").catch(() => null), rows("fund_journal", "", "seq").catch(none),
    rows("bot_trades", "source=eq.live", "bought_on").catch(none), rows("day_trades", `day=gte.${since}&strategy=neq.coin_flip`, "bought_at,strategy,ticker").catch(none), rows("day_trade_days", "", "day,strategy").catch(none), rows("crowd_trades", "", "bought_at,ticker").catch(none), rows("crowd_days", "", "day").catch(none), rows("fund_days", `day=gte.${TRIAL.start}`, "day").catch(none)]);
  const now = newYork(), own = holdings(e, fund, bets, day_trades, now.day, crowd), next = orders(e, fund);
  all = past(e, journal, bets, day_trades, crowd);
  const opens = e ? nextOpen(e.as_of) : null, filled = opens && (now.day > opens || (now.day === opens && now.time >= "09:30"));
  const old = e ? (Date.now() - new Date(e.updated_at)) / 864e5 : 0;
  $("sub").textContent = `Pretend money. ${e ? `Updated after the ${day(e.as_of)} close.` : ""}`;
  $("verdict").innerHTML = old > 5 ? `<div class="notice err">Not updated for ${Math.floor(old)} days. Check the repo's Actions tab.</div>` : "";
  view = { own, next, money: accounts(e, fund, own, days, crowd), filled, opens, when: opens ? (now.day === opens ? "Today" : longDay(opens)) : "" };
  if (!$("acct").options.length) {
    $("acct").innerHTML = [["all", "All five bots"], ...Object.entries(BOTS)].map(([k, n]) => `<option value="${k}">${n}</option>`).join("") +
      `<optgroup label="Other tests">${Object.entries(TESTS).map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</optgroup>`;
    if (PARTS[location.hash.slice(1)]) $("acct").value = location.hash.slice(1);      // bot.html#crowd opens that account
    $("acct").addEventListener("change", drawAccount);
    for (const [id, u] of [["unit-pct", "pct"], ["unit-usd", "usd"]]) $(id).addEventListener("click", () => {
      unit = u;
      try { localStorage.setItem("tradebot.unit", u); } catch { /* private mode: not remembered */ }
      drawAccount();
    });
  }
  const by = (list, k) => new Map((list || []).map(r => [r.day, num(r[k])]));
  drawTrial(view.money, { swing: by(e?.swing?.days, "value"), swing2: by(e?.swing2?.days, "value"), crowd: by(crowd_days, "total"), autopilot: by(fund_days, "total"), shmita: by(e?.plan?.days, "value") }, fund_days.map(r => num(r.benchmark)).filter(Boolean), now);
  drawAccount();
  drawSwing(e);
  drawTargets(e);
  drawV2(e);
  drawGoal(e);
  drawOptions(e);
  const review = e?.picks.stocks;
  $("when").innerHTML = table([{ label: "Part", cls: () => "wrap", html: r => `<b>${r[0]}</b><div class="small muted">${r[1]}</div>` }, { label: "Buys and sells", cls: () => "wrap", html: r => r[2] }], [
    [PARTS.swing, "$100,000 in up to 20 stocks", "Sets its prices each evening and buys or sells when the next day's price reaches them. Loss exits sell at the next open. The results show up in the evening."],
    [PARTS.swing2, "$100,000 in up to 20 stocks", "Same as the 10% plan, but no more than 4 stocks from one sector in the half that is not researched, and no buying while the market is too jumpy. It still sells then."],
    [`<a href="crowd.html">${PARTS.crowd}</a>`, "$100,000 in up to 10 stocks", "Every 5 minutes from 9:30 AM New York time. Buys what people online are hopeful about. Sells at a 25% gain, a 20% loss, or when the crowd turns against it."],
    [`<a href="shmita.html">${PARTS.shmita}</a>`, "$100,000 in the S&P 500 fund", "Holds stocks until the shmita plan says sell, then holds T-bills until it says buy back. Trades at the next open."],
    [PARTS.main, "$100,000", "Picks the strongest market once a month. Goes to T-bills any day that market closes under its 200-day average, or when the shmita plan says sell."],
    [PARTS.options, "$100,000", "One bet lasting about a year. Sells when the money doubles, when 70% of it is gone, when the options end, or when the shmita plan says sell. Then it tries again with a new $100,000."],
    [PARTS.stocks, "$100,000 in 20 stocks", `New list every 20 trading days${review ? `, next after ${count(review.next_review_in, "trading day")}` : ""}. Sales on the day after a stock closes at its profit target or under its loss exit.`],
    [PARTS.funds, "$100,000 in 5 funds", "Same as the stock picks."],
    [`<a href="fund.html">${PARTS.autopilot}</a>`, "$100,000 in 5 risky bets", "Decides each evening, trades at the next open. Each bet has a stop loss. Only the stock breakouts have a profit price, because selling trend winners early cost money in tests."],
    [PARTS.day, "$100,000, $2,500 a trade", "Between 9:35 AM and 3:55 PM New York time. Never holds overnight. Random comparison trades are left out here."]]);
}

const go = () => main().catch(x => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(x.message)}).</div>`; });
go();
setInterval(async () => {
  if (document.hidden) return;
  const lists = () => [...document.querySelectorAll("main details")], open = lists().map(d => d.open);      // keep opened lists open
  await go();
  lists().forEach((d, i) => { d.open = !!open[i]; });
}, 60000);
