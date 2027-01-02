// Runs the real Bot page code: what it owns, what it will trade and what it did must each be right at every stage.
import { test } from "node:test";
import assert from "node:assert/strict";
import { run } from "./page_stub.mjs";

const pick = (t, k = {}) => ({ ticker: t, name: `${t} Inc`, price: 50, year_pct: 20, rank: 1, sell_below: 40, new: true, bought: null, paid: null, gain_pct: null, value: null, ...k });
const book = (rows, k = {}) => ({ rows, scanned: 2202, selling: [], exits: [], done: [], history: [], next_review_in: 20, changing: false, of: 20, value: 10000, ...k });
const engine = (k = {}) => ({ as_of: "2026-12-31", updated_at: "2026-12-31T23:00:00Z", weights: { SPY: 1, BIL: 0 }, sources: {}, value: 10100, main_price: { SPY: 745 },
  main: [{ day: "2026-12-28", side: "BUY", ticker: "SPY", share: 1, amount: 10000, price: 738.58, why: "the shmita plan says to be in stocks" }], picks: { stocks: book([]), funds: book([], { of: 5 }) }, ...k });
const MARKETS = [{ market: "SPY", fund: "UPRO", name: "S&P 500", gain_pct: -3.2, above_pct: 0.7, sell_below: 733.25, price: 738.58 }, { market: "QQQ", fund: "TQQQ", name: "Nasdaq", gain_pct: -7.7, above_pct: -1.2, sell_below: 687, price: 678.67 }];
const boost = (k = {}) => ({ goal: { start: "2026-12-29", from: 10000, target: 20000, by: "2027-12-29", reached: "" }, goals: [], why: "S&P 500 was the strongest", pick: MARKETS[0], seen: MARKETS, holding: [], next: null, history: [], ...k });
const UPRO = { ticker: "UPRO", name: "3x S&P 500 fund", price: 110, bought: "2026-12-30", paid: 100, gain_pct: 10, value: 11000 };
const FUND = { sleeves: { benchmark: { pos: { SPY: 137 } }, volatility: { pos: { SVXY: 361.548585 } }, turbo: { pos: {} } }, marks: { SVXY: 57.57, SPY: 745 }, pending: null };
const JOURNAL = [{ seq: 7, day: "2026-12-22", sleeve: "volatility", type: "BUY", ticker: "SVXY", qty: 361.5, price: 55.3176, cash_delta: -20000 }, { seq: 8, day: "2026-12-22", sleeve: "benchmark", type: "BUY", ticker: "SPY", qty: 137, price: 729, cash_delta: -100000 }];
const BETS = [{ source: "live", status: "open", bet: "volatility", ticker: "SVXY", bought_on: "2026-12-22", sold_on: null, return_pct: 4.07, cost_usd: 20000, why_bought: "Market is calm", why_sold: null }];
const trade = (t, k = {}) => ({ strategy: "rebound", ticker: t, day: "2027-01-04", status: "open", bought_at: "2027-01-04T15:00:00Z", buy_price: 10, stop_price: 9.8, target_price: 10.4, last_price: 10.1, why_bought: "Down 3% but climbing", ...k });

async function open(now, { e = engine(), fund = FUND, trades = [], days = [], crowd = [], crowd_days = [], fund_days = [], acct = "" } = {}) {
  const tables = { fund_journal: JOURNAL, bot_trades: BETS, day_trades: trades, day_trade_days: days, crowd_trades: crowd, crowd_days, fund_days }, asked = [];
  const p = await run("bot.js", now, async (url) => {
    url = String(url); asked.push(url);
    const reply = (x) => ({ ok: true, status: 200, json: async () => x });
    if (url.includes("supabase.json")) return reply({ url: "https://db", publishable_key: "k" });
    if (url.includes("documents?name=eq.engine")) return reply(e ? [{ data: e }] : []);
    if (url.includes("documents?name=eq.fund_state")) return reply([{ data: fund }]);
    return reply(tables[url.match(/v1\/(\w+)/)[1]]);
  });
  if (acct) { p.nodes.acct.value = acct; p.nodes.acct.onchange(); }
  const html = p.all();
  for (const [k, h] of Object.entries(html)) assert.doesNotMatch(h, /undefined|NaN|Invalid Date|Infinity|null/, k);
  assert.ok(asked.some(u => u.includes("strategy=neq.coin_flip")));
  return { ...html, unit: (u) => { p.nodes[`unit-${u}`].onclick(); return p.html("owns") + p.html("next"); }, pick: (k) => { p.nodes.acct.value = k; p.nodes.acct.onchange(); return Object.fromEntries(["port", "owns", "next"].map(x => [x, p.html(x)])); }, show: (who) => { p.nodes.acct.value = who; p.nodes.acct.onchange(); return [p.html("done-note"), p.html("done")]; }, done: p.done, list: html.done };
}

test("before the open: orders are listed with the right day, skipping the holiday and the weekend", async () => {
  const p = await open("2027-01-01T15:00:00Z", { e: engine({ picks: { stocks: book([pick("RPRX"), pick("KO")], { changing: true }), funds: book([], { of: 5 }) } }), acct: "stocks" });
  assert.match(p["next-note"], /Monday, January 4, from 9:30 AM.*2 buys/s);
  assert.match(p.next, /Buy<\/span>.*RPRX.*\$500\.00.*Now.*\$50\.00.*Buy at.*At open.*Stop loss.*\$40\.00/s);
  assert.doesNotMatch(p.owns, /RPRX/);                              // not owned until bought
  assert.match(p.pick("main").owns, /SPY.*\+0\.87%.*Bought.*\$738\.58.*By signal/s);
  assert.match(p.pick("autopilot").owns, /SVXY.*\+4\.07%.*\$55\.32/s);
  p.done();
});
test("after the open, before the evening update: says the orders are being filled", async () => {
  const e = engine({ picks: { stocks: book([pick("RPRX")], { changing: true }), funds: book([]) } });
  const p = await open("2027-01-04T15:30:00Z", { e, acct: "stocks" });
  assert.match(p["next-note"], /These orders were for Jan 4/);
  assert.match(p["next-note"], /after this evening's update/);
  p.done();
});
test("holding, selling and past trades each land in their own list", async () => {
  const own = pick("RPRX", { new: false, bought: "2026-12-29", paid: 45, gain_pct: 11.1, value: 555 }), out = pick("KO", { new: false, bought: "2026-12-29", paid: 60, gain_pct: -16.7, value: 416, why: "fell 20% from its high" });
  const history = [{ day: "2026-12-29", side: "BUY", ticker: "DGX", name: "Quest", price: 270, amount: 500 }, { day: "2026-12-31", side: "SELL", ticker: "DGX", name: "Quest", price: 216, amount: 400, gain_pct: -20, why: "fell 20% from its high" }];
  const p = await open("2027-01-04T16:00:00Z", { acct: "stocks", e: engine({ as_of: "2027-01-04", picks: { stocks: book([own], { exits: [out], selling: ["KO"], history }), funds: book([]) } }),
    trades: [trade("COIN"), trade("PATH", { status: "closed", sold_at: "2027-01-04T15:40:00Z", sell_price: 10.4, return_pct: 3.95, why_sold: "Hit its target" })], days: [{ day: "2027-01-04", strategy: "rebound", trades: 1, avg_pct: 3.95 }, { day: "2027-01-04", strategy: "coin_flip", trades: 9, avg_pct: 50 }] });
  assert.match(p["next-note"], /Tuesday, January 5.*1 sale/s);
  assert.match(p.next, /Sell<\/span>.*KO.*Fell 20% from its high/s);
  assert.match(p.owns, /RPRX.*Stop loss.*\$40\.00/s);
  assert.match(p.owns, /KO.*Selling next open.*RPRX/s);
  assert.doesNotMatch(p.owns, /PATH|DGX/);
  const day = p.pick("day");
  assert.match(day.owns, /COIN.*Sell at.*\$10\.40.*Stop loss.*\$9\.80.*3:55 PM/s);
  assert.doesNotMatch(day.owns, /PATH|RPRX/);
  assert.match(day.port, /\$100,123\.75.*In the market.*\$2,525\.00.*Cash.*\$97,598\.75/s);
  assert.match(p.show("day")[0], /1 sale:<\/b> 1 made money/);
  const [note, list] = p.show("stocks");
  assert.match(note, /1 sale:<\/b> 0 made money, 1 did not/);
  assert.match(list, /Sold<\/span>.*DGX.*−20\.00%/s);
  assert.doesNotMatch(list, /PATH|SVXY/);
  p.done();
});
test("main money: about to buy, holding, selling and doubled", async () => {
  const picks = { stocks: book([]), funds: book([]) }, buy = { buy: { ticker: "UPRO", name: "3x S&P 500 fund", price: 100 }, sell: [], why: "S&P 500 was the strongest" };
  let p = await open("2027-01-01T15:00:00Z", { acct: "main", e: engine({ value: 10000, picks, boost: boost({ next: buy }) }) });
  assert.match(p.next, /UPRO.*3x S&amp;P 500 fund.*\$10,000\.00/s);
  assert.match(p.goal, /\$10,000\.00 of \$20,000\.00.*362 days left.*Picked/s);
  p.done();
  p = await open("2027-01-01T15:00:00Z", { acct: "main", e: engine({ value: 11000, picks, boost: boost({ holding: [UPRO], history: [{ day: "2026-12-30", side: "BUY", ticker: "UPRO", name: "3x S&P 500 fund", price: 100, amount: 10000, why: "strongest" }] }) }) });
  assert.match(p.owns, /UPRO.*\+10\.00%.*S&amp;P 500 fund \(SPY, now \$738\.58\) closes under \$733\.25/s);
  assert.match(p.goal, /width:10%/);
  assert.match(p.list, /SPY.*738\.58/s);                             // what the old plan did stays in the record
  p.done();
  p = await open("2027-01-01T15:00:00Z", { acct: "main", e: engine({ value: 11000, picks, boost: boost({ holding: [UPRO], next: { buy: { ticker: "BIL", name: "T-bills", price: 91 }, sell: ["UPRO"], why: "S&P 500 fell under its 200-day average" } }) }) });
  assert.match(p.next, /Sell<\/span>.*UPRO.*fell under.*Buy<\/span>.*BIL/s);
  p.done();
  p = await open("2027-07-01T15:00:00Z", { acct: "main", e: engine({ value: 20500, picks, boost: boost({ goal: { ...boost().goal, reached: "2027-06-20" }, holding: [{ ...UPRO, ticker: "BIL", name: "T-bills" }] }) }) });
  assert.match(p.goal, /reached Jun 20.*safe in T-bills/s);
  p.done();
});
test("options: waiting, holding, and past tries", async () => {
  const picks = { stocks: book([]), funds: book([]) }, o = { as_of: "2026-12-31", value: 10000, goal: 20000, from: 10000, spot: 736.27, why: "stocks rise in most years", holding: [], tries: [], history: [], next: { side: "BUY", ticker: "SPY 2027-12-17 C755/C820", name: "S&P 500 options", price: 31.55, why: "w", doubles_at: 820, zero_at: 755 } };
  let p = await open("2027-01-01T15:00:00Z", { acct: "options", e: engine({ picks, options: o }) });
  assert.match(p.options, /\$10,000\.00 of \$20,000\.00.*\$820\.00 or more.*About double.*Not bought yet/s);
  assert.match(p.next, /SPY 2027-12-17 C755\/C820.*\$10,000\.00.*When doubled.*70% loss/s);
  p.done();
  p = await open("2027-01-05T15:00:00Z", { acct: "options", e: engine({ picks, options: { ...o, value: 11500, next: null, holding: [{ ticker: "SPY 2027-12-17 C755/C820", name: "S&P 500 options", contracts: 3, bought: "2027-01-04", paid: 31, price: 36, value: 10800, gain_pct: 16.1, doubles_at: 820, even_at: 786, zero_at: 755 }], tries: [{ start: "a", ended: "b", value: 1, doubled: true }] } }) });
  assert.match(p.owns, /C755\/C820.*\$10,800\.00.*\+16\.10%.*Sell at.*\$64\.33.*None/s);
  assert.match(p.options, /width:15%.*Bought Jan 4.*1 past try:<\/b> 1 doubled/s);
  p.done();
});
test("each holding shows where it takes profit and where it stops a loss", async () => {
  const held = pick("KO", { new: false, bought: "2026-12-29", paid: 48, gain_pct: 4, value: 520, take_profit: 57.5 });
  const p = await open("2027-01-05T15:00:00Z", { acct: "main", e: engine({ picks: { stocks: book([held]), funds: book([]) }, boost: boost({ holding: [{ ...UPRO, take_profit: 200 }] }) }), trades: [trade("DAY", { day: "2027-01-05", bought_at: "2027-01-05T14:50:00Z" })] });
  assert.match(p.owns, /UPRO.*Sell at.*\$200\.00.*SPY/s);
  assert.match(p.pick("stocks").owns, /KO.*Bought.*\$48\.00.*Sell at.*\$57\.50.*Stop loss.*\$40\.00/s);
  p.done();
});
test("the Autopilot shows its stop loss, and a profit price only when it has one", async () => {
  const sl = (t, x) => ({ pos: { [t]: 10 }, exits: { [t]: x } });
  const fund = { ...FUND, sleeves: { ...FUND.sleeves, volatility: sl("SVXY", { price: 57.57, stop: 44.25, profit: null }) } };
  const p = await open("2027-01-05T15:00:00Z", { e: engine({ picks: { stocks: book([]), funds: book([]) } }), fund });
  assert.match(p.owns, /SVXY.*Sell at.*By signal.*Stop loss.*\$44\.25.*market stops being calm/s);
  p.done();
  const parked = { ...fund, sleeves: { ...fund.sleeves, turbo: { cash: 0, pos: { BIL: 100 } } }, marks: { ...fund.marks, BIL: 91.5 } };
  const q = await open("2027-01-06T15:00:00Z", { acct: "autopilot", e: engine({ picks: { stocks: book([]), funds: book([]) } }), fund: parked });
  assert.match(q.port, /\$9,150\.00 of the cash is in T-bills, earning interest/);
  assert.doesNotMatch(q.owns, /BIL/);
  q.done();
  // Idle money in rising markets: one holding per market, with its exit price, and orders told once
  const sl2 = { cash: 0, pos: { GLD: 10 } }, rest = { ...fund, sleeves: { ...fund.sleeves, turbo: sl2, options: sl2 }, marks: { ...fund.marks, GLD: 330 }, resting: { markets: { GLD: { exit: 300 }, EFA: { exit: 95 } } },
    pending: { orders: ["turbo", "options"].map(sleeve => ({ sleeve, side: "BUY", ticker: "EFA", why: "One of the strongest rising markets" })) } };
  const g = await open("2027-01-06T15:00:00Z", { acct: "autopilot", e: engine({ picks: { stocks: book([]), funds: book([]) } }), fund: rest });
  assert.match(g.owns, /GLD.*Gold.*\$6,600\.00.*Stop loss.*\$300\.00/s);
  assert.equal(g.owns.match(/class="hold"/g).length, 2);
  assert.equal(g.next.match(/EFA<\/a>/g).length, 1);
  g.done();
});
test("the researched targets show their group, risk, reason and prices", async () => {
  const w = (ticker, group, risk, k) => ({ ticker, name: ticker, price: 95, buy_at: 90, away_pct: 5.6, order: false, take_profit: 99, sell_below: 72, group, risk, about: `About ${ticker}`, ...k });
  const swing = { since: "2026-12-21", from: 100000, value: 100000, spy_value: 100000, cash: 1, slots: 1, each: 5000, next_list_in: 20, sales: 0, wins: 0, history: [], picked: "2027-01-02", spots: { tech: 4, bio: 3, peptide: 3 },
    holding: [{ ticker: "OLD", name: "Old", bought: "2026-12-31", paid: 50, price: 50, value: 5000, gain_pct: 0, take_profit: 55, sell_below: 40, selling: null }],
    watch: [w("CHIP", "tech", "trusted"), w("GENE", "bio", "high risk"), w("PEP", "peptide", "trusted", { price: 88, away_pct: 0 }), { ...w("OTH"), group: undefined }] };
  const swing2 = { ...swing, holding: [], watch: [w("CHIP", "tech", "trusted"), w("PEP", "peptide", "trusted", { price: 88, away_pct: 0, order: true })] };
  let p = await open("2027-01-02T15:00:00Z", { e: engine({ as_of: "2026-12-31", swing, swing2, picks: { stocks: book([]), funds: book([]) } }) });
  const t = globalThis.document.getElementById("targets").innerHTML;
  assert.match(t, /half of each 10% plan: 4 tech, 3 biotech and 3 peptide.*Buy orders for Monday, January 4:<\/b> PEP \(10% v2\)\..*10% plan is full/s);
  assert.match(t, /Tech<\/h3>.*CHIP.*Trusted.*About CHIP.*\$90\.00.*now \$95\.00.*\$99\.00.*loss: \$72\.00.*Biotech<\/h3>.*GENE.*High risk.*Peptides<\/h3>.*PEP.*ordered/s);
  assert.doesNotMatch(t, /OTH/);
  p.done();
  p = await open("2027-01-02T15:00:00Z", { e: engine({ picks: { stocks: book([]), funds: book([]) } }) });
  assert.equal(globalThis.document.getElementById("targets-card").hidden, true);
  p.done();
});
test("the 10% plan shows what it owns, its buy prices and both exits", async () => {
  const w = (ticker, k) => ({ ticker, name: ticker, price: 95, high: 100, buy_at: 90, away_pct: 5.6, order: true, take_profit: 99, sell_below: 72, ...k });
  const swing = { since: "2026-12-30", from: 100000, value: 101000, spy_value: 100500, cash: 1, slots: 20, each: 5050, next_list_in: 20, sales: 1, wins: 1,
    holding: [{ ticker: "WIN", name: "Win", bought: "2026-12-31", paid: 50, price: 53, value: 5300, gain_pct: 6, take_profit: 55, sell_below: 40, selling: null }, { ticker: "CUT", name: "Cut", bought: "2026-12-31", paid: 50, price: 39, value: 3900, gain_pct: -22, take_profit: 55, sell_below: 40, selling: "stop loss: it closed 22% under the price paid" }],
    watch: [w("NOW", { price: 88, away_pct: 0 }), w("NEAR"), w("FAR", { order: false, away_pct: 12 })], history: [{ day: "2026-12-31", side: "BUY", ticker: "WIN", name: "Win", price: 50, amount: 5000, why: "dropped at least 10%" }] };
  const p = await open("2027-01-03T15:00:00Z", { e: engine({ swing, picks: { stocks: book([]), funds: book([]) } }) });
  const mine = p.pick("swing");
  assert.match(mine.port, /\$101,000\.00.*\+\$1,000\.00 \(\+1\.00%\).*width:9\.1.*In the market.*\$9,200\.00.*9%.*Cash.*\$91,800\.00.*91%/s);
  assert.match(p.owns, /CUT.*Selling next open.*WIN.*\$5,300\.00.*\+6\.00%.*Bought.*\$50\.00.*Now.*\$53\.00.*Sell at.*\$55\.00.*Stop loss.*\$40\.00/s);
  assert.match(p.next, /Sell<\/span>.*CUT.*Stop loss: it closed.*Buy<\/span>.*NOW.*At open.*\$99\.00.*NEAR.*Buy at.*\$90\.00/s);
  assert.match(mine.owns, /WIN.*\$55\.00.*\+10%.*\$40\.00.*−20%/s);
  assert.match(mine.next, /NEAR.*\$99\.00.*\+10%.*\$72\.00.*−20%/s);                  // from the price it would pay
  const dollars = p.unit("usd");
  assert.match(dollars, /WIN.*\+\$300\.00.*\$55\.00.*\+\$500\.00.*\$40\.00.*−\$1,000\.00/s);
  assert.match(dollars, /NEAR.*\$99\.00.*\+\$505\.00.*\$72\.00.*−\$1,010\.00/s);
  assert.doesNotMatch(dollars, /NaN|undefined|Infinity/);
  p.unit("pct");
  assert.doesNotMatch(p.next, /FAR/);
  assert.match(p["next-note"], /only happens if the price falls/);
  assert.doesNotMatch(mine.owns, /SVXY/);
  assert.match(p.watch, /NEAR.*\$90\.00.*5\.6% lower/s);
  p.done();
});
test("the yardstick's own purchase is never shown, and a missing engine record does not break the page", async () => {
  const p = await open("2027-01-04T16:00:00Z", { e: null });
  assert.doesNotMatch(p.owns + p.list, /SPY/);
  assert.match(p.owns, /SVXY/);
  p.done();
});
test("the total is the trial bots only: stocks plus cash, without the other tests or the yardstick", async () => {
  const held = pick("KO", { new: false, bought: "2026-12-29", paid: 48, gain_pct: 4, value: 520 }), sl = (cash, pos = {}) => ({ cash, pos });
  const fund = { marks: { SVXY: 50, SPY: 745 }, pending: null, sleeves: { benchmark: sl(0, { SPY: 137 }), volatility: sl(0, { SVXY: 400 }), turbo: sl(80000) } };
  const p = await open("2027-01-05T15:00:00Z", { e: engine({ value: 11000, picks: { stocks: book([held]), funds: book([]) }, boost: boost({ holding: [{ ...UPRO, ticker: "BIL", name: "T-bills" }] }) }), fund });
  assert.match(p.port, /\$200,000\.00.*\$0\.00.*\$20,000\.00.*10%.*\$180,000\.00.*90%/s);
  assert.match(p.pick("main").port, /\$11,000\.00.*\$0\.00.*0%.*\$11,000\.00.*100%/s);           // T-bills count as cash
  assert.doesNotMatch(p.owns, /BIL|SPY|KO/);
  p.done();
});

test("the crowd account: what it owns, what it sold and why, and its money", async () => {
  const c = (ticker, k = {}) => ({ id: ticker, ticker, name: `${ticker} Inc`, status: "open", bought_at: "2027-01-04T14:40:00Z", buy_price: 100, shares: 99.9, amount_usd: 10000, why_bought: "Reddit says it goes up", target_price: 110, stop_price: 80, last_price: 105, profit_usd: 480, return_pct: 4.8, ...k });
  const p = await open("2027-01-05T15:00:00Z", { crowd: [c("BB"), c("GME", { status: "closed", sold_at: "2027-01-05T14:40:00Z", sell_price: 79, profit_usd: -2116, return_pct: -21.16, why_sold: "It hit its stop loss, 20% down" })] });
  const a = p.pick("crowd");
  assert.match(a.port, /\$98,364\.00.*\$10,480\.00.*\$87,884\.00/s);
  assert.match(a.owns, /BB.*\+4\.80%.*\$100\.00.*\$105\.00.*\$110\.00.*\$80\.00.*Reddit says it goes up/s);
  assert.doesNotMatch(a.owns, /GME|SVXY/);
  assert.match(a.next, /every 5 minutes/);
  assert.match(p.show("crowd")[1], /Sold.*GME.*stop loss.*21\.16%/s);
  p.done();
});
test("the trial ranks the bots, counts the days and marks what was filled in afterwards", async () => {
  const days = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"], line = (k, end) => days.map((day, i) => ({ day, [k]: 100000 + (end - 100000) * (i + 1) / 6 }));
  const plan = { from: 100000, value: 98000, next: null, days: line("value", 98000), holding: [{ ticker: "SPY", name: "S&P 500 fund", bought: "2026-12-22", paid: 728.9, price: 729.59, value: 98000, gain_pct: 0.09, exit: "The shmita plan's warning signs trigger" }],
    history: [{ day: "2026-12-22", side: "BUY", ticker: "SPY", name: "S&P 500 fund", price: 728.9, amount: 100000, why: "the shmita plan says to be in stocks" }] };
  const swing = { since: "2026-12-21", from: 100000, value: 101000, spy_value: 100500, cash: 101000, slots: 20, each: 5050, next_list_in: 20, sales: 0, wins: 0, holding: [], watch: [], history: [{ day: "2026-12-31", side: "BUY", ticker: "WIN", name: "Win", price: 50, amount: 5000, why: "at its average" }], days: line("value", 101000) };
  const fund = { ...FUND, sleeves: { ...FUND.sleeves, volatility: { cash: 0, pos: { SVXY: 350 } }, turbo: { cash: 80000, pos: {} } } };
  const of = (now) => open(now, { fund, e: engine({ as_of: "2026-12-30", swing, plan, picks: { stocks: book([]), funds: book([]) } }), crowd_days: line("total", 100000), fund_days: line("total", 100485).map(r => ({ ...r, benchmark: 100047 })) });
  const swing2 = { ...swing, value: 100200, cash: 95200, days: line("value", 100200), holding: [{ ticker: "WIN", name: "Win", bought: "2026-12-31", paid: 50, price: 50, value: 5000, gain_pct: 0, take_profit: 55, sell_below: 40, selling: null }], v2: { jumpy_pct: 27, limit_pct: 25, paused: true, per_sector: 4 } };
  let p = await of("2026-12-31T04:00:00Z");
  assert.match(p.trial, /day 6 of 124/);
  assert.match(p.trial, /10% plan.*101,000.*\+1\.00%.*Autopilot.*Just holding the S&amp;P 500.*100,047.*Boomers.*Shmita plan.*98,000.*−2\.00%/s);
  assert.equal(p.trial.match(/<path/g).length, 5);
  assert.doesNotMatch(p.trial, /10% v2<\/span>/);             // until its first evening it has no place in the ranking
  assert.match(p.trial, /Dec 22<div class="small muted">Filled in/);
  assert.match(p.show("shmita")[1], /Bought.*SPY.*The shmita plan says to be in stocks.*Filled in/s);
  assert.doesNotMatch(p.show("swing")[1], /Filled in/);            // bought live on Dec 31
  assert.match(p.pick("shmita").owns, /SPY.*warning signs trigger/s);
  p.done();
  p = await of("2026-12-31T15:00:00Z");
  assert.match(p.trial, /day 7 of 124/);
  p.done();
  p = await of("2027-01-01T16:00:00Z");
  assert.match(p.trial, /day 6 of 124/);                             // a holiday is not a trading day
  p.done();
  p = await open("2026-12-31T04:00:00Z", { fund, e: engine({ as_of: "2026-12-30", swing, swing2, plan, picks: { stocks: book([]), funds: book([]) } }), crowd_days: line("total", 100000), fund_days: line("total", 100485).map(r => ({ ...r, benchmark: 100047 })) });
  assert.match(p.trial, /10% plan<\/span>.*class="ring".*10% v2<\/span><b>\$100,200.*\+0\.20%.*Autopilot/s);
  assert.match(p.trial, /stroke-dasharray/);
  assert.match(p.pick("swing2").owns, /WIN.*\$55\.00.*\$40\.00/s);
  assert.match(p.show("swing2")[1], /WIN.*Filled in/s);               // its first live trades are on Jan 4
  p.pick("swing2");
  assert.match(globalThis.document.getElementById("how").innerHTML, /How 10% v2 works.*brakes for a crash.*Buys when.*4 stocks from one sector.*Sells when.*Likes.*Struggles with/s);
  p.pick("all");
  assert.match(globalThis.document.getElementById("how").innerHTML, /How the bots work.*10% plan.*10% v2.*Boomers.*Autopilot.*Shmita plan/s);
  assert.match(p.v2, /Buying is paused.*27%.*Buying stops above <b>25%/s);
  p.done();
});
