import assert from "node:assert/strict";
import test from "node:test";
import { fool, hackernews, readFirst, seekingalpha, tickersIn, tradingview } from "../supabase/functions/crowd/feeds.ts";
import { buzz, follow, isCall, isTicker, parseDays, parseReddit, parseTrending, parseWsb, placesOf, readMood, readPosts, redditSays, says, settle, skyCount, together } from "../supabase/functions/crowd/rules.ts";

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

test("the crowd account: buys hopeful talk from two places, sells at +25%, -20% or when the crowd turns", () => {
  const q = (price, more) => ({ price, prev: price, usual: 5e7, open: true, days: [], stock: true, splits: [], ...more });
  const row = (ticker, mood = "up", places = ["Reddit", "Yahoo"], mentions = 20) => ({ ticker, name: ticker, theme: "Other", mentions, buzz: 4, mood, mood_before: mood, basis: "both", places });
  const empty = { held: [], cash: 100000, sold_today: ["OLD"] }, t0 = now, later = now + 1800e3;
  const quotes = new Map([["A", q(100)], ["B", q(50)], ["C", q(10)], ["ONE", q(10)], ["FUND", q(10, { stock: false })], ["CHEAP", q(1)], ["OLD", q(10)], ["SHUT", q(10, { open: false })]]);
  const a = follow(empty, [row("C"), row("A", "up", ["Reddit", "4chan", "Yahoo"]), row("B", "down"), row("ONE", "up", ["Reddit"]), row("FUND"), row("CHEAP"), row("OLD"), row("SHUT")], quotes, 700, t0);
  assert.deepEqual(a.trades.map(t => t.ticker), ["A", "C"]);
  assert.equal(a.cash, 80000);
  assert.ok(Math.abs(a.total - 100000 + 2 * 19.98) < 0.1);
  assert.ok(a.trades[0].target_price === 125 && a.trades[0].stop_price === 80);
  assert.match(a.trades[0].why_bought, /StockTwits and Reddit both say it goes up\. People are talking about it on Reddit, 4chan and Yahoo, 4\.0 times/);

  const book = { held: a.trades, cash: a.cash, sold_today: [] };
  const next = (pa, pc, rows = [], more) => follow(book, rows, new Map([["A", q(pa, more)], ["C", q(pc)]]), 707, later);
  assert.equal(next(110.5, 9).trades[0].status, "open");
  const won = next(125.5, 9);
  assert.deepEqual(won.trades.map(t => [t.status, t.why_sold]), [["closed", "It reached its profit price, 25% up"], ["open", null]]);
  assert.equal(won.trades[0].return_pct, 25.249);
  assert.ok(Math.abs(won.cash - 80000 - 12524.9) < 0.2 && Math.abs(won.trades[0].spy_same_time_pct - 1) < 1e-9);
  assert.match(next(100, 8).trades[1].why_sold, /stop loss/);
  assert.match(next(100, 10, [row("A", "down")]).trades[0].why_sold, /crowd turned against it: StockTwits and Reddit both say down/);
  assert.equal(next(50, 10, [], { splits: [{ at: later - 1, times: 2 }] }).trades[0].status, "open");      // a 2-for-1 split is not a loss
  assert.equal(next(1, 10, [], { open: false }).trades[0].status, "open");

  // Trades bought before Jan 4, 2027 keep the 10% price they were bought with.
  const old = follow({ ...book, held: [{ ...a.trades[0], target_price: 110 }] }, [], new Map([["A", q(110.5)]]), 707, later).trades[0];
  assert.deepEqual([old.status, old.why_sold], ["closed", "It reached its profit price, 10% up"]);

  // One reading is not enough, in either direction.
  const once = (t, mood, before) => ({ ...row(t, mood), mood_before: before });
  assert.equal(next(100, 10, [once("A", "down", "up")]).trades[0].status, "open");
  assert.equal(follow(empty, [once("A", "up", "split"), once("C", "up", null)], quotes, 700, t0).trades.length, 0);
  // Tiny stocks and ones that already shot up, like WNW on Dec 31, 2026: 88 cents to $3.44 in a day.
  const pump = new Map([["TINY", q(3, { usual: 1e6 })], ["PUMP", q(3.44, { prev: .61 })], ["NEW", q(9, { prev: null })], ["FINE", q(14, { prev: 10 })]]);
  assert.deepEqual(follow(empty, ["TINY", "PUMP", "NEW", "FINE"].map(t => row(t)), pump, 700, t0).trades.map(t => t.ticker), ["FINE"]);

  const many = Array.from({ length: 14 }, (_, i) => "ABCDEFGHIJKLMN"[i] + "Q");
  const full = follow({ held: [], cash: 100000, sold_today: [] }, many.map(t => row(t)), new Map(many.map(t => [t, q(20)])), 700, t0);
  assert.ok(full.trades.length === 10 && Math.abs(full.cash) < 1);
});

test("more places: 4chan, Bluesky and Yahoo count, and Mastodon posts must be about stocks", () => {
  assert.deepEqual(placesOf({ mentions: 10, trending: false, chan: 3, sky: 9, yahoo: true }), ["Reddit", "4chan", "Yahoo"]);
  assert.deepEqual(parseTrending({ finance: { result: [{ quotes: [{ symbol: "BTC-USD" }, { symbol: "BB" }, { symbol: "^VIX" }] }] } }), ["BB"]);
  const sky = { posts: [2, 30].map(h => ({ record: { text: "$BB up", createdAt: new Date(now - h * 3600e3).toISOString() } })) };
  assert.equal(skyCount("BB", sky, now), 1);
  const toot = (id, content, more) => ({ content, url: `https://m.social/@x/${id}`, language: "en", created_at: new Date(now - 3600e3).toISOString(), ...more });
  const got = readPosts("NVDA", null, null, null, now, [toot(1, "<p>New #<span>NVDA</span> screen reader release today</p>"), toot(2, "<p>#<span>NVDA</span> stock looks strong today</p>"), toot(3, "<p>#NVDA stock &amp; more</p>", { language: "de" })]);
  assert.deepEqual(got.map(p => [p.source, p.text]), [["Mastodon", "#NVDA stock looks strong today"]]);
});

const rss = (...xs) => `<rss>${xs.map(x => `<item>${Object.entries(x).map(([k, v]) => k === "raw" ? v : `<${k}>${v}</${k}>`).join("")}</item>`).join("")}</rss>`, hour = new Date(now - 3600e3).toUTCString();

test("wider feeds: finds the stock, skips metals, old posts, ads and unsafe links", () => {
  const tv = tradingview(rss({ title: "MU strong", link: "https://www.tradingview.com/chart/MU/abc-MU/", pubDate: hour }, { title: "Gold signal", link: "https://www.tradingview.com/chart/GOLD/x1/", pubDate: hour },
    { title: "Old idea here", link: "https://www.tradingview.com/chart/AMD/x2/", pubDate: new Date(now - 9e7).toUTCString() }, { title: "Bitcoin idea", link: "https://www.tradingview.com/chart/BTCUSD/x3/", pubDate: hour }), now);
  assert.deepEqual(tv.heard.map(h => [h.source, h.id, h.ticker]), [["TradingView", "abc", "MU"]]);
  const sa = seekingalpha(rss({ title: "Lithium &amp; miners", link: "https://seekingalpha.com/article/12-x?source=feed", pubDate: hour, raw: '<category type="symbol" link="x">LIT</category><category type="symbol" link="x">ILIT</category><category type="author">A Name</category>' }), now);
  assert.deepEqual(sa.posts.map(p => [p.ticker, p.text, p.link]), [["LIT", "Lithium & miners", "https://seekingalpha.com/article/12-x"], ["ILIT", "Lithium & miners", "https://seekingalpha.com/article/12-x"]]);
  const known = new Set(["NVDA", "ADM", "API", "BB"]), at = new Date(now - 3600e3).toISOString(), hit = (objectID, comment_text) => ({ objectID, comment_text, created_at: at });
  assert.deepEqual(hackernews({ hits: [hit("1", "Old stock goes to ADM as frozen berries"), hit("2", "The API is slow, says Nvidia&#x27;s own team. Its shares fell"), hit("3", "I like stocks")] }, known, now).posts.map(p => [p.ticker, p.link]), [["NVDA", "https://news.ycombinator.com/item?id=2"]]);
  const post = (id, cooked) => ({ id, cooked, topic_title: "My portfolio", topic_slug: "my-portfolio", topic_id: 5, post_number: id, created_at: at, username: "secret_name" });
  const mf = fool({ latest_posts: [post(1, "<aside>quoting $AMC</aside><p>I bought $BB</p>"), post(2, "$AMC $BB $GME $MU $AMD $TSLA list")] }, known, now);
  assert.deepEqual(mf.posts.map(p => [p.ticker, p.link]), [["BB", "https://discussion.fool.com/t/my-portfolio/5/1"]]);
  assert.doesNotMatch(JSON.stringify([mf, sa]), /secret_name|A Name/);
  for (const f of [tradingview(null, now), seekingalpha("<html>", now), fool(null, known, now), hackernews({}, known, now)]) assert.deepEqual(f, { heard: [], posts: [] });
  assert.deepEqual(tickersIn("CEO of NVDA and $GME", known), ["GME", "NVDA"]);
});

test("each check reads owned stocks every 10 minutes, then new names, then the oldest", () => {
  const m = (min) => now - min * 6e4, read = new Map([["OWN", m(10)], ["JUST", m(5)], ["OLD", m(40)], ["MID", m(20)]]);
  assert.deepEqual(readFirst(["JUST", "MID", "OLD", "NEW", "OWN"], ["OWN", "JUST"], read, now, 4), ["OWN", "NEW", "OLD", "MID"]);
  // Over an hour of 5-minute checks: owned stocks are never older than 10 minutes, and StockTwits is asked fewer than 200 times.
  const names = Array.from({ length: 45 }, (_, i) => `T${i}`), own = names.slice(0, 10), seen = new Map(names.map(t => [t, now])); let asked = 0, worst = 0, slow = 0;
  for (let k = 1; k <= 36; k++) { const t = now + k * 3e5; for (const x of readFirst(names, own, seen, t)) { seen.set(x, t); asked++; } worst = Math.max(worst, ...own.map(x => t - seen.get(x))); slow = Math.max(slow, ...names.map(x => t - seen.get(x))); }
  assert.ok(asked / 3 <= 160 && worst <= 6e5 && slow <= 30 * 6e4, `${asked / 3} an hour, owned ${worst / 6e4} min, others ${slow / 6e4} min`);
});

test("wider places count toward the two a stock needs; small forums count as one", () => {
  const none = { mentions: 0, trending: false, chan: 0, sky: 0, yahoo: false };
  assert.deepEqual(placesOf({ ...none, ideas: 2, articles: 2, forums: 3 }), ["TradingView", "forums"]);
  assert.deepEqual(placesOf(none), []);
});

test("a normal day's trading is the middle of the finished days, so one wild day does not hide a tiny stock", () => {
  const day0 = Date.parse("2026-11-30T14:30:00Z") / 1000, n = 15, timestamp = Array.from({ length: n }, (_, i) => day0 + i * 86400);
  const json = (len) => ({ chart: { result: [{ meta: { regularMarketPrice: 5, regularMarketTime: timestamp[len - 1], gmtoffset: -18000, instrumentType: "EQUITY" }, timestamp: timestamp.slice(0, len),
    indicators: { quote: [{ close: Array(len).fill(1), volume: Array.from({ length: len }, (_, i) => i === 7 ? 4e8 : 1e5) }] } }] } });
  assert.equal(parseDays(json(n)).usual, 1e5);
  assert.equal(parseDays(json(5)).usual, 0);
  assert.deepEqual(Object.keys(parseDays(json(n)).days[0]), ["day", "close"]);
});
