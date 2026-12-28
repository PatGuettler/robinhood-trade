import assert from "node:assert/strict";
import test from "node:test";
import { buzz, isCall, isTicker, parseReddit, readMood, says, settle } from "../supabase/functions/crowd/rules.ts";

const now = Date.UTC(2026, 11, 28, 20), post = (body, tag, hours = 1) => ({ body, created_at: new Date(now - hours * 3600e3).toISOString(), entities: { sentiment: tag ? { basic: tag } : null } });

test("sorts talk into tips, fear and vibes, and skips old posts", () => {
  const m = readMood({ messages: [post("loading up, price target 200", "Bullish"), post("this will CRASH, bagholders", "Bearish"), post("to the moon \u{1F680}", "Bullish"),
    post("nice weather"), post("crash", "Bearish", 30)] }, now);
  assert.deepEqual(m, { messages: 4, bull: 2, bear: 1, tip: 1, fear: 1, vibe: 1 });
  assert.deepEqual(readMood({ messages: [post("short squeeze soon")] }, now), { messages: 1, bull: 0, bear: 0, tip: 1, fear: 0, vibe: 0 });
  assert.equal(readMood(null, now).messages, 0);
});

test("needs enough tagged posts before naming a mood", () => {
  const m = (bull, bear) => says({ messages: 30, bull, bear, tip: 2, fear: 9, vibe: 1 }).mood;
  assert.deepEqual([m(4, 0), m(9, 1), m(6, 4), m(3, 7)], ["quiet", "up", "split", "down"]);
  assert.equal(says({ messages: 30, bull: 0, bear: 0, tip: 2, fear: 9, vibe: 1 }).reason, "fear");
});

test("a busy day for everything is not a surge", () => {
  const all = [["AAPL", 100, 20], ["NVDA", 100, 20], ["GME", 100, 5]].map(([ticker, mentions, before]) => ({ ticker, mentions, before }));
  assert.ok(buzz(all[0], all) < 1.2 && buzz(all[2], all) > 2.5);
  assert.ok(isCall(20, 3, "up") && !isCall(20, 3, "split") && !isCall(5, 9, "up"));
  assert.ok(!isTicker("YOU") && !isTicker("<b>") && isTicker("GME"));
  assert.equal(parseReddit({ results: [{ ticker: "SPY", name: "A&amp;B", mentions: 5, mentions_24h_ago: null }] })[0].before, 0);
});

test("scores calls after costs, and a falling stock is a win for a 'down' call", () => {
  const days = (xs) => xs.map((close, i) => ({ day: `2026-12-${28 + i}`, close }));
  const c = { day: "2026-12-28", ticker: "X", direction: "up", price: 100, spy_price: 100 };
  const up = settle(c, days([100, 110]), days([100, 101]));
  assert.equal(up.ret_1d, 9.9);
  assert.equal(up.beat_spy_1d, 8.9);
  assert.equal(up.ret_5d, undefined);
  assert.equal(settle({ ...c, direction: "down" }, days([100, 90]), days([100, 101])).beat_spy_1d, 10.9);
  assert.equal(settle(c, days([100]), days([100])), null);
});
