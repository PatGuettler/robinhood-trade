// The day-trading rules, on made-up prices. Run: node --experimental-strip-types --test tests/watch.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { BAR, COST, follow, parseChart, step } from "../supabase/functions/watch/rules.ts";

const START = Date.UTC(2026, 11, 28, 14, 30) / 1000, END = START + 6.5 * 3600;
const chart = (ticker, closes, volume = 1000, prevClose = 100) => ({ ticker, day: "2026-12-28", start: START, end: END, offset: -18000, prevClose,
  bars: closes.map((c, i) => { const o = i ? closes[i - 1] : c; return { t: START + i * BAR, o, h: Math.max(o, c), l: Math.min(o, c), c, v: volume }; }) });
const pick = (ticker) => ({ ticker, avg_volume: 1000, range_pct: 3 });
const flat = Array(78).fill(100), spy = chart("SPY", flat);
const upTo = (c, now) => ({ ...c, bars: c.bars.filter((b) => b.t <= now) });
const play = (c, nows) => {
  const known = new Map();
  for (const now of nows) {
    for (const t of step([upTo(c, now), upTo(spy, now)], [pick(c.ticker)], [...known.values()], { spy: upTo(spy, now), vix: 15 }, now)) {
      assert.notEqual(known.get(t.strategy)?.status, "closed", "a closed trade came back");
      known.set(t.strategy, t);
    }
  }
  return known;
};
const every5 = Array.from({ length: 82 }, (_, i) => START + 300 * (i + 1) + 8);
const rising = chart("UP", flat.map((_, i) => 100 + Math.min(i, 10) * 0.3), 1000);

test("buys at the next bar's open, plus costs, never at the price that gave the signal", () => {
  const t = play(rising, every5).get("momentum"), i = (Date.parse(t.bought_at) / 1000 - START) / BAR;
  assert.equal(t.buy_price, Number((rising.bars[i].o * (1 + COST)).toFixed(4)));
  assert.ok((rising.bars[i - 1].c / 100 - 1) * 100 >= 1.5);
  assert.equal(t.minutes_late, 0);
});

test("later prices can't change an earlier decision, and missed checks change nothing", () => {
  const strip = ({ noticed_at, minutes_late, last_price, ...t }) => t;
  const live = play(rising, every5), once = play(rising, [END + 900]);
  assert.deepEqual([...live].map(([k, t]) => [k, strip(t)]), [...once].map(([k, t]) => [k, strip(t)]));
  assert.ok(once.get("momentum").minutes_late > 60);
  const crash = chart("UP", rising.bars.map((b, i) => i > 20 ? 50 : b.c));
  assert.equal(play(crash, every5).get("momentum").bought_at, live.get("momentum").bought_at);
});

test("everything is sold by the close, also when the watcher missed it", () => {
  for (const t of play(rising, every5).values()) assert.equal(t.status, "closed");
  const open = play(rising, every5.slice(0, 20)).get("momentum");
  assert.equal(open.status, "open");
  const next = { ...rising, day: "2026-12-29", start: START + 86400, end: END + 86400 };
  const [t] = step([next, spy], [], [open], { spy, vix: 15 }, START + 86400 + 600);
  assert.equal(t.status, "closed");
  assert.equal(t.why_sold, "End of day");
});

test("if one bar touches both the stop and the target, the stop counts", () => {
  const t = { ticker: "X", day: "2026-12-28", status: "open", bought_at: new Date(START * 1000).toISOString(), buy_price: 100, stop_price: 99, target_price: 102, spy_at_buy: 100 };
  const out = follow(t, [{ t: START, o: 100, h: 103, l: 98, c: 100, v: 1 }], START + 301, END, spy.bars);
  assert.equal(out.why_sold, "Stop loss");
  assert.ok(out.return_pct < -1);
});

test("Yahoo's half-finished point is ignored and bad data gives nothing", () => {
  const q = { open: [1, 1, 1], high: [1, 1, 1], low: [1, 1, 1], close: [1, 1, null], volume: [5, 5, 5] };
  const meta = { symbol: "X", gmtoffset: -18000, previousClose: 1, currentTradingPeriod: { regular: { start: START, end: END } } };
  assert.equal(parseChart({ chart: { result: [{ meta, timestamp: [START, START + 292, START + 300], indicators: { quote: [q] } }] } }).bars.length, 1);
  assert.equal(parseChart({}), null);
});
