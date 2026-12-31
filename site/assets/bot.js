import { nav, num, usd, pct, tone, esc, table, shortTable, chartUrl } from "./core.js";
import { doc, rows } from "./db.js";

nav("bot.html");
const $ = (id) => document.getElementById(id);
const PARTS = { swing: "10% plan", main: "3x fund test", options: "Options", stocks: "Stock picks", funds: "World fund picks", autopilot: "Autopilot", day: "Day trades" };
const IDEAS = { momentum: "Chase strength", rebound: "Buy the rebound", breakout: "Morning breakout", last_half_hour: "Last half hour" };
const NAMES = { SPY: "S&P 500 fund", BIL: "T-bills", SVXY: "Gains while the market is calm", TQQQ: "3x Nasdaq fund", IBIT: "Bitcoin fund", QQQ: "Nasdaq fund" };
// When the Autopilot sells each bet
const BET_EXIT = { turbo: "Nasdaq trend turns down", volatility: "The market stops being calm", bitcoin: "Bitcoin trend turns down", breakouts: "After 20 trading days", options: "Nasdaq trend turns down" };
// Weekdays the New York Stock Exchange is closed
const CLOSED = new Set(["2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
  "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25"]);

const at = (d) => new Date(d.slice(0, 10) + "T12:00");
const day = (d) => at(d).toLocaleDateString("en-US", { month: "short", day: "numeric" });
const longDay = (d) => at(d).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
const newYork = () => { const p = new Date().toLocaleString("sv-SE", { timeZone: "America/New_York" }); return { day: p.slice(0, 10), time: p.slice(11, 16) }; };
const clock = (iso) => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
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
function holdings(e, fund, bets, trades, today) {
  const out = (e?.swing?.holding || []).map(h => ({ part: "swing", ...h, gain: h.gain_pct, exit: h.selling ? "Selling at next open" : `Loss: closes under ${usd(h.sell_below)}` }));
  if (e?.boost) for (const h of e.boost.holding) {
    const m = e.boost.pick;
    out.push({ part: "main", ...h, gain: h.gain_pct, exit: h.ticker === "BIL" ? "A market is worth buying again" : e.boost.next ? "Selling at next open" : `Loss: ${m.market} closes under ${usd(m.sell_below)}` });
  }
  else if (e?.main) for (const [t, share] of Object.entries(e.weights).filter(([, w]) => w > 0)) {
    const buy = e.main.filter(x => x.ticker === t && x.side === "BUY").at(-1), price = e.main_price[t];
    out.push({ part: "main", ticker: t, name: NAMES[t] || e.sources[t]?.name || "", value: share * e.value, bought: buy?.day, paid: buy?.price, price, gain: buy?.price && price ? (price / buy.price - 1) * 100 : null,
      exit: t === "SPY" ? "Shmita sell signal" : t === "BIL" ? "Shmita buy signal" : "Stops earning its say" });
  }
  for (const h of e?.options?.holding || []) out.push({ part: "options", ...h, gain: h.gain_pct, exit: e.options.next ? "Selling at next open" : `Profit: near ${usd(h.doubles_at)} on SPY. Loss: ${h.stop_price ? `under ${usd(h.stop_price)}` : "none set"}, or its last day` });
  for (const k of ["stocks", "funds"]) {
    const p = e?.picks[k], leaving = new Set(p?.selling || []);
    for (const r of [...(p?.rows || []), ...(p?.exits || [])].filter(r => r.bought))
      out.push({ part: k, ...r, value: r.value, gain: r.gain_pct, exit: leaving.has(r.ticker) ? "Selling at next open" : `Loss: under ${usd(r.sell_below)}` });
  }
  for (const [bet, s] of Object.entries(fund?.sleeves || {})) if (bet !== "benchmark") for (const [t, qty] of Object.entries(s.pos)) {
    const b = bets.find(x => x.source === "live" && x.status === "open" && x.bet === bet && x.ticker === t), price = num(fund.marks[t]), x = s.exits?.[t], paid = b ? num(b.cost_usd) / qty : null;
    out.push({ part: "autopilot", ticker: t, name: NAMES[t] || "", value: qty * price, bought: b?.bought_on, paid, price, gain: b ? num(b.return_pct) : null, take_profit: x?.profit, exit: x ? `Loss: under ${usd(x.stop)}. Also when: ${BET_EXIT[bet][0].toLowerCase()}${BET_EXIT[bet].slice(1)}` : BET_EXIT[bet] || "—" });
  }
  for (const t of trades.filter(t => t.status === "open" && t.day === today))
    out.push({ part: "day", ticker: t.ticker, name: IDEAS[t.strategy], value: 1000 * num(t.last_price) / num(t.buy_price), bought: t.day, paid: num(t.buy_price), price: num(t.last_price), gain: (num(t.last_price) / num(t.buy_price) - 1) * 100,
      take_profit: num(t.target_price), exit: `Loss: ${usd(t.stop_price)}, or 3:55 PM` });
  return out;
}

// Orders already decided, waiting for the market to open.
function orders(e, fund) {
  const out = [], n = e?.boost?.next;
  for (const h of (e?.swing?.holding || []).filter(h => h.selling)) out.push({ part: "swing", side: "SELL", ...h, amount: h.value, why: h.selling });
  for (const w of (e?.swing?.watch || []).filter(w => w.order && !w.away_pct)) out.push({ part: "swing", side: "BUY", ...w, amount: e.swing.each });
  if (n) {
    out.push(...e.boost.holding.map(h => ({ part: "main", side: "SELL", ...h, why: n.why })));
    out.push({ part: "main", side: "BUY", ...n.buy, amount: e.value, why: n.why });
  }
  const x = e?.options?.next;
  if (x) out.push({ part: "options", ...x, amount: e.options.value });
  for (const k of ["stocks", "funds"]) {
    const p = e?.picks[k];
    if (!p) continue;
    for (const r of p.exits || []) out.push({ part: k, side: "SELL", ...r, amount: r.value, why: r.why });
    if (p.changing) for (const r of p.rows.filter(r => r.new)) out.push({ part: k, side: "BUY", ...r, amount: p.value / p.of });
  }
  for (const o of fund?.pending?.orders || []) if (o.sleeve !== "benchmark") out.push({ part: "autopilot", side: o.side, ticker: o.ticker, name: NAMES[o.ticker] || "", price: num(fund.marks[o.ticker]) || null, amount: null, why: o.why });
  return out;
}

// Every finished buy and sale, newest first.
function past(e, journal, bets, trades) {
  const out = (e?.main || []).map(t => ({ part: "main", ...t, name: NAMES[t.ticker] || "" }));
  out.push(...(e?.swing?.history || []).map(t => ({ part: "swing", ...t, gain: t.gain_pct })));
  out.push(...(e?.boost?.history || []).map(t => ({ part: "main", ...t, gain: t.gain_pct })));
  out.push(...(e?.options?.history || []).map(t => ({ part: "options", ...t, gain: t.gain_pct })));
  for (const k of ["stocks", "funds"]) out.push(...(e?.picks[k].history || []).map(t => ({ part: k, ...t, gain: t.gain_pct, why: t.why || "joined the top of the list" })));
  for (const j of journal.filter(j => ["BUY", "SELL"].includes(j.type) && j.sleeve !== "benchmark")) {
    const b = bets.find(x => x.source === "live" && x.bet === j.sleeve && x.ticker === j.ticker && (j.type === "BUY" ? x.bought_on : x.sold_on) === j.day);
    out.push({ part: "autopilot", day: j.day, side: j.type, ticker: j.ticker, name: NAMES[j.ticker] || "", price: num(j.price), amount: Math.abs(num(j.cash_delta)), gain: j.type === "SELL" && b ? num(b.return_pct) : null, why: j.type === "BUY" ? b?.why_bought : b?.why_sold });
  }
  for (const t of trades) {
    out.push({ part: "day", day: t.day, time: t.bought_at, side: "BUY", ticker: t.ticker, name: IDEAS[t.strategy], price: num(t.buy_price), amount: 1000, why: t.why_bought });
    if (t.status === "closed") out.push({ part: "day", day: t.day, time: t.sold_at, side: "SELL", ticker: t.ticker, name: IDEAS[t.strategy], price: num(t.sell_price), amount: 1000 * (1 + num(t.return_pct) / 100), gain: num(t.return_pct), why: t.why_sold });
  }
  return out.sort((a, b) => b.day.localeCompare(a.day) || (b.time || "").localeCompare(a.time || ""));
}

function drawSwing(e) {
  const s = e?.swing;
  if (!s) { $("swing").innerHTML = `<p>It picks its 100 stocks and first buy prices after today's close.</p>`; $("watch").innerHTML = `<p class="empty">The list arrives with the next evening update.</p>`; return; }
  const gain = (s.value / s.from - 1) * 100, spy = (s.spy_value / s.from - 1) * 100, orders = s.watch.filter(w => w.order).length;
  $("swing").innerHTML = `<p><b>${usd(s.value)}</b> (<span class="${tone(gain)}">${pct(gain)}</span>), started with ${usd(s.from)} on ${esc(day(s.since))}. ${e.as_of === s.since ? "First buys are at the next open." : `The S&amp;P 500 over the same days: <span class="${tone(spy)}">${pct(spy)}</span>.`}</p>
    <ol class="steps"><li><b>Watch</b> 100 stocks that move a lot.</li><li><b>Buy</b> when one drops 10% from its recent high.</li><li><b>Sell</b> when it gains 10%. Then wait for the next 10% drop.</li><li><b>Cut the loss</b> if it closes 20% under the price paid.</li></ol>
    <p class="muted">Owns ${s.holding.length} of ${s.slots} at most, about ${usd(s.each)} each. ${s.sales ? `${count(s.sales, "sale")} so far, ${s.wins} for a profit.` : "No sales yet."}</p>`;
  $("watch").innerHTML = `<p class="muted">${orders ? `Buy orders are set for the ${count(orders, "stock")} closest to their buy price.` : "No buy orders right now."} The rest wait for a free spot. New list in ${count(s.next_list_in, "trading day")}.</p>` + shortTable([
    { label: "Stock", cls: () => "wrap", html: stock }, { label: "Now", num: 1, get: r => money(r.price) },
    { label: "Buys at", num: 1, html: r => r.away_pct ? `${usd(r.buy_at)}<div class="small muted">${r.away_pct}% lower</div>` : `Next open<div class="small muted">${r.order ? "down 10%+" : "if there's room"}</div>` },
    { label: "Then sells at", num: 1, html: r => `<span class="pos">${usd(r.take_profit)}</span><div class="small muted">or loss: ${usd(r.sell_below)}</div>` }], s.watch, 10, "Nothing right now.");
}

function drawOptions(e) {
  const o = e?.options;
  if (!o) { $("options").innerHTML = `<p>It makes its first choice after today's close and buys at the next open.</p>`; return; }
  const h = o.holding[0], p = h || o.next, gain = (o.value / o.from - 1) * 100, done = Math.max(0, Math.min(100, (o.value - o.from) / (o.goal - o.from) * 100)), won = o.tries.filter(t => t.doubled).length;
  $("options").innerHTML = `<p><b>${usd(o.value)} of ${usd(o.goal)}</b> (<span class="${tone(gain)}">${pct(gain)}</span>)</p><div class="meter"><i style="width:${done}%"></i></div>` +
    (p ? table([{ label: `If the S&P 500 fund (SPY) ends at`, get: r => r[0] }, { label: "The $10,000 becomes", num: 1, get: r => r[1] }], [[`${usd(p.doubles_at)} or more`, "About double"], [`${usd(p.zero_at)} or less`, "Almost nothing"], ["In between", "Something in between"]]) +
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

// When it sells: for a profit, and to stop a loss
const exits = (r) => r.take_profit && !/^Selling/.test(r.exit) ? `<span class="pos">Profit: ${usd(r.take_profit)}</span><div>${esc(r.exit)}</div>` : esc(r.exit);
const stock = (r) => `${ticker(r)}<div class="small muted">${esc(r.name || "")}</div>`;

function drawOwns(own) {
  const groups = Object.keys(PARTS).map(k => [k, own.filter(r => r.part === k)]).filter(([, x]) => x.length);
  $("owns").innerHTML = groups.map(([k, list]) => `<h3>${PARTS[k]}: ${usd(list.reduce((a, r) => a + r.value, 0))}</h3>` + shortTable([
    { label: "Stock", cls: () => "wrap", html: stock },
    { label: "Bought", num: 1, html: r => `${money(r.paid)}<div class="small muted">${r.bought ? day(r.bought) : ""}</div>` },
    { label: "Now", num: 1, html: r => `${money(r.price)}<div class="small ${tone(r.gain)}">${r.gain == null ? "" : pct(r.gain)}</div>` },
    { label: "Sells at", cls: () => "wrap", html: exits }], list, 8)).join("") || `<p class="empty">Nothing right now.</p>`;
}

function drawDone(all) {
  const who = $("who").value, list = all.filter(r => who === "all" ? true : who === "slow" ? r.part !== "day" : r.part === who), sold = list.filter(r => r.side === "SELL" && r.gain != null);
  const won = sold.filter(r => r.gain > 0).length;
  $("done-note").innerHTML = sold.length ? `<b>${count(sold.length, "sale")}:</b> ${won} made money, ${sold.length - won} did not. Average <b class="${tone(sold.reduce((a, r) => a + r.gain, 0))}">${pct(sold.reduce((a, r) => a + r.gain, 0) / sold.length)}</b> each.` : "It has not sold anything here yet.";
  $("done").innerHTML = shortTable([
    { label: "When", html: r => `${day(r.day)}<div class="small muted">${r.time ? clock(r.time) : ""}</div>` },
    { label: "What", cls: () => "wrap", html: r => `${side(r.side).replace("Buy", "Bought").replace("Sell", "Sold")} ${ticker(r)}<div class="small muted">${PARTS[r.part]}${r.why ? `: ${esc(r.why)}` : ""}</div>` },
    { label: "Price", num: 1, html: r => `${money(r.price)}<div class="small muted">${r.amount == null ? "" : usd(r.amount)}</div>` },
    { label: "Result", num: 1, html: r => r.side === "BUY" ? `<span class="muted">—</span>` : r.gain == null ? "—" : `<span class="${tone(r.gain)}">${pct(r.gain)}</span>` }], list, 10, "Nothing yet.");
}

let all = [];

async function main() {
  const since = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10), none = () => [];
  const [e, fund, journal, bets, day_trades] = await Promise.all([doc("engine"), doc("fund_state").catch(() => null), rows("fund_journal", "", "seq").catch(none),
    rows("bot_trades", "source=eq.live", "bought_on").catch(none), rows("day_trades", `day=gte.${since}&strategy=neq.coin_flip`, "bought_at,strategy,ticker").catch(none)]);
  const now = newYork(), own = holdings(e, fund, bets, day_trades, now.day), next = orders(e, fund);
  all = past(e, journal, bets, day_trades);
  const opens = e ? nextOpen(e.as_of) : null, filled = opens && (now.day > opens || (now.day === opens && now.time >= "09:30"));
  const buying = next.filter(o => o.side === "BUY"), selling = next.filter(o => o.side === "SELL"), when = opens ? (now.day === opens ? "today" : longDay(opens)) : "";
  const old = e ? (Date.now() - new Date(e.updated_at)) / 864e5 : 0, s = e?.swing;
  $("sub").textContent = `Pretend money only. ${e ? `Last evening update: ${day(e.as_of)}. ` : ""}Day trades update every 5 minutes while the market is open.`;
  $("verdict").innerHTML = `<div class="notice ok"><b>${s ? `The 10% plan owns ${count(s.holding.length, "stock")} and is watching ${s.watch.length} to buy.` : "The 10% plan starts with the next evening update."}</b> ` +
    (next.length ? filled ? `It had ${count(next.length, "order")} for the ${esc(day(opens))} open. The prices it got show up this evening.` : `It ${[buying.length ? `buys ${count(buying.length, "stock").replace("stock", "stock or fund").replace("stock or funds", "stocks and funds")}` : "", selling.length ? `sells ${selling.length}` : ""].filter(Boolean).join(" and ")} ${esc(when)} at 9:30 AM New York time.` : "No orders are waiting.") + "</div>" +
    (old > 5 ? `<div class="notice err">Not updated for ${Math.floor(old)} days. Check the repo's Actions tab.</div>` : "");
  const todays = all.filter(r => r.day === now.day);
  $("kpis").innerHTML = kpi("Owns now", String(own.length), "stocks and funds") + kpi(filled ? "Orders today" : "Next open", next.length ? `${buying.length} buy, ${selling.length} sell` : "None", next.length ? `${day(opens)}, 9:30 AM New York` : "nothing waiting") +
    kpi("Traded today", String(todays.length), `${todays.filter(r => r.side === "BUY").length} bought, ${todays.filter(r => r.side === "SELL").length} sold`) + kpi("10% plan", s ? usd(s.value) : "—", "started with $100,000");
  $("next-note").innerHTML = !next.length ? "" : filled ? `<b>These were due at the ${esc(day(opens))} open.</b> They move to "What it owns now" after this evening's update.` : `<b>${esc(longDay(opens))}, 9:30 AM New York time.</b> Decided after the ${esc(day(e.as_of))} close. The price it gets will differ a little.`;
  const lists = [["SELL", selling], ["BUY", buying]].flatMap(([way, list]) => Object.keys(PARTS).map(k => [way, k, list.filter(o => o.part === k)])).filter(([, , x]) => x.length);
  $("next").innerHTML = lists.map(([way, k, list]) => `<h3>${side(way)} ${PARTS[k]}${way === "BUY" && list[0].amount ? `, ${usd(list[0].amount)} each` : ""}</h3>` + shortTable([
    { label: "Stock", cls: () => "wrap", html: stock }, { label: "Last price", num: 1, get: r => money(r.price) },
    way === "BUY" && list[0].sell_below ? { label: "Sells at", num: 1, html: r => `${r.take_profit ? `<span class="pos">Profit: ${usd(r.take_profit)}</span><br>` : ""}Loss: ${usd(r.sell_below)}` } : { label: "Why", cls: () => "wrap", get: r => r.why }], list, 8)).join("") || `<p class="empty">Nothing is waiting to be bought or sold.</p>`;
  drawOwns(own);
  drawSwing(e);
  drawGoal(e);
  drawOptions(e);
  if (!$("who").options.length) {
    $("who").innerHTML = [["all", "Everything"], ["slow", "Everything except day trades"], ...Object.entries(PARTS)].map(([k, n]) => `<option value="${k}">${n}</option>`).join("");
    $("who").addEventListener("change", () => drawDone(all));
  }
  drawDone(all);
  const review = e?.picks.stocks;
  $("when").innerHTML = table([{ label: "Part", cls: () => "wrap", html: r => `<b>${r[0]}</b><div class="small muted">${r[1]}</div>` }, { label: "Buys and sells", cls: () => "wrap", html: r => r[2] }], [
    [PARTS.swing, "$100,000 in up to 20 stocks", "Sets its prices each evening and buys or sells when the next day's price reaches them. Loss exits sell at the next open. The results show up in the evening."],
    [PARTS.main, "$10,000", "Picks the strongest market once a month. Goes to T-bills any day that market closes under its 200-day average, or when the shmita plan says sell."],
    [PARTS.options, "$10,000", "One bet lasting about a year. Sells when the money doubles, when 70% of it is gone, when the options end, or when the shmita plan says sell. Then it tries again with a new $10,000."],
    [PARTS.stocks, "$10,000 in 20 stocks", `New list every 20 trading days${review ? `, next after ${count(review.next_review_in, "trading day")}` : ""}. Sales on the day after a stock closes at its profit target or under its loss exit.`],
    [PARTS.funds, "$10,000 in 5 funds", "Same as the stock picks."],
    [`<a href="fund.html">${PARTS.autopilot}</a>`, "$100,000 in 5 risky bets", "Decides each evening, trades at the next open. Each bet has a stop loss. Only the stock breakouts have a profit price, because selling trend winners early cost money in tests."],
    [PARTS.day, "$1,000 a trade", "Between 9:35 AM and 3:55 PM New York time. Never holds overnight. Random comparison trades are left out here."]]);
}

const go = () => main().catch(x => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(x.message)}).</div>`; });
go();
setInterval(async () => {
  if (document.hidden) return;
  const lists = () => [...document.querySelectorAll("main details")], open = lists().map(d => d.open);      // keep opened lists open
  await go();
  lists().forEach((d, i) => { d.open = !!open[i]; });
}, 60000);
