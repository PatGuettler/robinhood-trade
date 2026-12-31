import assert from "node:assert/strict";
import test from "node:test";
import { buzz, isCall, isTicker, parseReddit, parseWsb, readMood, readPosts, redditSays, says, settle, together } from "../supabase/functions/crowd/rules.ts";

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

test("posts to read: recent, about the stock, no repeats, no usernames, safe links", () => {
  const st = { messages: [{ id: 1, user: { username: "secret_name" }, ...post("$GME loading up https://x.co/a &amp; holding", "Bullish") }, { id: 2, user: { username: "b" }, ...post("$GME loading up & holding") }, { id: 3, user: { username: "b" }, ...post("$GME") }, { id: 4, user: { username: "b" }, ...post("this will crash hard", "Bearish", 30) }] };
  const sky = (text, uri = "at://did:plc:abc/app.bsky.feed.post/3kx") => ({ uri, author: { handle: "secret_name" }, record: { text, langs: ["en"], createdAt: new Date(now - 7200e3).toISOString() } });
  const news = [["GME", "https://ok.com/a"], ["AMC", "https://ok.com/b"], ["GME", "javascript:alert(1)"]].map(([t, link], i) => ({ title: `Headline number ${i}`, publisher: "Paper", link, providerPublishTime: now / 1000 - 60, relatedTickers: [t] }));
  const got = readPosts("GME", st, { posts: [sky("a feeling about $GME"), sky("$GMEX is another stock"), sky("bad link $GME here", "at://x/<b>")] }, { news }, now);
  assert.deepEqual(got.map(p => [p.source, p.text, p.link, p.tag, p.kind]), [["StockTwits", "$GME loading up & holding", "https://stocktwits.com/secret_name/message/1", "Bullish", "tip"],
    ["Bluesky", "a feeling about $GME", "https://bsky.app/profile/did:plc:abc/post/3kx", null, "vibe"], ["News", "Headline number 0", "https://ok.com/a", "Paper", null]]);
  assert.doesNotMatch(got.map(p => p.text).join(), /secret_name/);
  assert.equal(readPosts("GME", { messages: [{ id: 9, user: { username: "b" }, ...post("long ".repeat(100)) }] }, null, null, now)[0].text.length, 280);
  const emoji = readPosts("GME", { messages: [{ id: 9, user: { username: "b" }, ...post("\u0000cut \ud83d here " + "\u{1F680}".repeat(400)) }] }, null, null, now)[0].text;
  assert.ok(emoji.isWellFormed() && [...emoji].length === 280 && emoji.startsWith("cut here"));
  assert.deepEqual(readPosts("GME", null, null, null, now), []);
});

test("Reddit is a second vote: it can confirm, decide alone, or split the crowd", () => {
  const w = parseWsb([{ ticker: "GME", no_of_comments: 9, sentiment_score: 0.2, sentiment: "Bullish" }, { ticker: "AMC", no_of_comments: 9, sentiment_score: -0.3 }, { ticker: "BB", no_of_comments: 2, sentiment_score: 0.9 }, { ticker: "TSLA", no_of_comments: 50, sentiment_score: 0.01 }, { ticker: "<b>", sentiment_score: 1 }]);
  assert.deepEqual(["GME", "AMC", "BB", "TSLA", "NONE", "<b>"].map(t => redditSays(w.get(t))), ["up", "down", null, null, null, null]);
  assert.deepEqual([together("up", "up"), together("up", null), together("quiet", "down"), together("up", "down"), together("split", "up"), together("quiet", null)].map(x => [x.mood, x.basis]),
    [["up", "both"], ["up", "StockTwits"], ["down", "Reddit"], ["split", null], ["split", null], ["quiet", null]]);
  assert.equal(parseWsb({ error: "limit" }).size, 0);
});
