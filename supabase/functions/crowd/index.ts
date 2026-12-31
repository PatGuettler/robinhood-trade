// What are ordinary people on social media excited or scared about? This runs the bot called Boomers. A database timer wakes it
// every 5 minutes while the market is open and less often at other times (supabase/migrations), with a one-time ticket like the market watcher.
//
//   ApeWisdom   counts how often each stock is mentioned on Reddit (WallStreetBets and similar)
//   Tradestie   the mood of WallStreetBets comments on Reddit, per stock (credited on the page)
//   StockTwits  recent posts per stock, many tagged bullish or bearish by their authors
//   4chan (through ApeWisdom), Bluesky, Yahoo's trending list   where else people talk about a stock or look it up
//   TradingView ideas, Seeking Alpha articles, Motley Fool, Hacker News and Elite Trader posts   feeds.ts
//   Bluesky and Mastodon posts, Yahoo Finance headlines   to read
// Only StockTwits and Reddit decide the mood. The rest show how widely a stock is discussed, and are saved for later study.
//
// StockTwits, Bluesky, Mastodon and headlines are asked about one stock at a time, so each check reads them for some stocks and keeps
// the last answer for the others (readFirst). Counts, Reddit's mood, prices and the feeds are new at every check.
//
// While the market is open it also runs the crowd account: pretend money that only follows the crowd (follow() in rules.ts).
//
// The history keeps counts only (crowd, and crowd_hours by hour and place). A few posts per stock are kept for reading until the next check replaces them.
// Reddit does not let programs read its posts, so the page links to them instead.
import { bluesky, elitetrader, fool, hackernews, type Heard, readFirst, seekingalpha, SLOW, stocktwits, tradingview } from "./feeds.ts";
import { buzz, follow, isCall, isTicker, parseDays, parseReddit, parseTrending, parseWsb, placesOf, type Post, type Quote, readMood, readPosts, type Reddit, redditSays, says, settle, skyCount, themeOf, together } from "./rules.ts";

const reply = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

async function db(fn: string, args: unknown) {
  // Supabase gives every function this key while it runs. It is never in the repo or in GitHub.
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
  const r = await fetch(`${Deno.env.get("SUPABASE_URL")}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", apikey: key, Authorization: `Bearer ${key}` },
    body: JSON.stringify(args),
  });
  if (!r.ok) throw new Error(`${fn}: ${r.status} ${await r.text()}`);
  return r.json();
}

// deno-lint-ignore no-explicit-any
async function get(url: string, as: "json" | "text" = "json"): Promise<any> {
  try {
    const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) TradeBot-Paper/1.0" }, signal: AbortSignal.timeout(12_000) });
    if (r.ok) return await r[as]();
    console.error(new URL(url).host, r.status);
    await r.body?.cancel();
  } catch (e) {
    console.error(new URL(url).host, String(e));
  }
  return null;
}

async function each<T, R>(list: T[], width: number, job: (x: T) => Promise<R>): Promise<R[]> {
  const out: R[] = [];
  let i = 0;
  await Promise.all(Array.from({ length: width }, async () => {
    while (i < list.length) { const k = i++; out[k] = await job(list[k]); }
  }));
  return out;
}

const GROUPS: Record<string, string> = { wallstreetbets: "WallStreetBets", stocks: "r/stocks", investing: "r/investing", options: "r/options", Daytrading: "r/Daytrading", WallStreetbetsELITE: "WallStreetbetsELITE", SPACs: "r/SPACs" };
const FORUMS = ["Motley Fool", "Hacker News", "Elite Trader", "Mastodon"];

const days = (t: string) => get(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(t)}?interval=1d&range=1mo&events=split`).then(parseDays);

async function run(ticket: string) {
  const start = await db("crowd_begin", { ticket });
  if (!start) return { status: 401, body: { error: "not allowed" } };
  const now = Date.now(), ape = (f: string) => get(`https://apewisdom.io/api/v1.0/filter/${f}/page/1`);
  // deno-lint-ignore no-explicit-any
  const last = new Map<string, any>(start.last.map((r: { ticker: string }) => [r.ticker, r])), lastAt = Math.max(0, ...start.last.map((r: { at: string }) => Date.parse(r.at)));
  const [groups, ideas, stockIdeas, articles, board, hn, elite, stream] = await Promise.all([
    new Date(now).getUTCMinutes() % 15 < 10 && last.size ? null : Promise.all(Object.entries(GROUPS).map(async ([f, name]) => [name, new Map(parseReddit(await ape(f)).map((r) => [r.ticker, r.mentions]))] as const)),
    get("https://www.tradingview.com/feed/", "text"), get("https://www.tradingview.com/feed/?stream=stocks", "text"), get("https://seekingalpha.com/feed.xml", "text"),
    get("https://discussion.fool.com/posts.json"), get("https://hn.algolia.com/api/v1/search_by_date?query=stock&tags=(comment,story)&hitsPerPage=100"),
    get("https://www.elitetrader.com/et/forums/-/index.rss", "text"), get("https://api.stocktwits.com/api/2/streams/trending.json")]);
  const [page1, page2, hot, spy, wsb, chans, looked] = await Promise.all([
    get("https://apewisdom.io/api/v1.0/filter/all-stocks/page/1"), get("https://apewisdom.io/api/v1.0/filter/all-stocks/page/2"),
    get("https://api.stocktwits.com/api/2/trending/symbols.json"), days("SPY"),
    get("https://tradestie.com/api/v1/apps/reddit").then(parseWsb),
    get("https://apewisdom.io/api/v1.0/filter/4chan/page/1").then(parseReddit), get("https://query1.finance.yahoo.com/v1/finance/trending/US?count=50").then(parseTrending)]);
  const chan = new Map(chans.map((r) => [r.ticker, r.mentions])), yahoo = new Set(looked), held: string[] = start.held.map((t: { ticker: string }) => t.ticker);
  const reddit = [...parseReddit(page1), ...parseReddit(page2)], by = new Map(reddit.map((r) => [r.ticker, r]));
  // deno-lint-ignore no-explicit-any
  const trending = (hot?.symbols ?? []).filter((s: any) => s.region === "US" && isTicker(s.symbol)).slice(0, 12);
  if (!reddit.length && !trending.length) throw new Error("neither source answered");
  // deno-lint-ignore no-explicit-any
  const info = new Map<string, any>(trending.map((s: any) => [s.symbol, s]));
  const known = new Set([...reddit.map((r) => r.ticker), ...last.keys(), ...info.keys()]);
  const feeds = [tradingview(ideas, now), tradingview(stockIdeas, now), seekingalpha(articles, now), fool(board, known, now), hackernews(hn, known, now), elitetrader(elite, known, now)];
  const heard: Heard[] = [...stocktwits(stream, now), ...feeds.flatMap((f) => f.heard)];
  // Posts in the last day by stock and place, as of the last check.
  const talk: Record<string, Record<string, number>> = start.talk, said = (t: string, ...from: string[]) => from.reduce((a, s) => a + (talk[t]?.[s] ?? 0), 0);
  const wide = Object.keys(talk).filter((t) => isTicker(t)).map((t) => [t, said(t, "TradingView", "Seeking Alpha", ...FORUMS)] as const).filter(([, n]) => n >= 3).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([t]) => t);
  const surging = reddit.filter((r) => r.mentions >= 10).sort((a, b) => buzz(b, reddit) - buzz(a, reddit)).slice(0, 10);
  // What the account owns comes first, so it always has a price and a mood for those.
  const names = [...new Set([...held, ...reddit.slice(0, 15).map((r) => r.ticker), ...surging.map((r) => r.ticker), ...info.keys(), ...looked.slice(0, 10), ...chans.filter((r) => r.mentions >= 3).slice(0, 5).map((r) => r.ticker), ...wide])].slice(0, 50);
  const ask = new Set(readFirst(names, held, new Map([...last].filter(([, r]) => r.read_at || r.at).map(([t, r]) => [t, Date.parse(r.read_at ?? r.at)])), now, now - lastAt > 25 * 60e3 ? 50 : SLOW));

  const shown: Post[] = feeds.flatMap((f) => f.posts), fresh: string[] = [], answered = new Set<string>(), quotes = new Map<string, Quote>();
  // deno-lint-ignore no-explicit-any
  const rows = (await each(names, 8, async (ticker): Promise<any> => {
    const old = last.get(ticker), slow = ask.has(ticker);
    const [px, posts, sky, news, toots] = await Promise.all([days(ticker), ...(!slow ? [] : [get(`https://api.stocktwits.com/api/2/streams/symbol/${ticker}.json`),
      get(`https://api.bsky.app/xrpc/app.bsky.feed.searchPosts?q=%24${ticker}&sort=latest&limit=100`), get(`https://query1.finance.yahoo.com/v1/finance/search?q=${ticker}&quotesCount=0&newsCount=10`), get(`https://mastodon.social/api/v1/timelines/tag/${ticker}?limit=20`)])]);
    if (!px) return null; // not a real, traded US stock
    quotes.set(ticker, px);
    if (posts || sky || news) {
      const read = readPosts(ticker, posts, sky, news, now, toots);
      shown.push(...read);
      fresh.push(ticker);
      heard.push(...stocktwits(posts, now).filter((h) => h.ticker === ticker), ...bluesky(ticker, sky, now),
        ...read.filter((p) => p.source === "Mastodon" && now - Date.parse(p.posted_at) < 864e5).map((p) => ({ source: p.source, id: p.link, ticker, at: p.posted_at, tag: null, kind: p.kind })));
      for (const [name, x] of [["StockTwits", posts], ["Bluesky", sky], ["News", news], ["Mastodon", toots]] as const) if (x) answered.add(name);
    }
    const r: Reddit = by.get(ticker) ?? { ticker, name: "", mentions: 0, before: 0, upvotes: 0 };
    const m = posts || !old ? readMood(posts, now) : { messages: old.messages, bull: old.bull, bear: old.bear, tip: old.tip, fear: old.fear, vibe: old.vibe }, s = says(m), w = wsb.get(ticker), reddit_mood = redditSays(w);
    const seen = { mentions: r.mentions, trending: info.has(ticker), chan: chan.get(ticker) ?? 0, sky: sky ? skyCount(ticker, sky, now) : old?.sky ?? 0, yahoo: yahoo.has(ticker),
      ideas: said(ticker, "TradingView"), articles: said(ticker, "Seeking Alpha"), forums: said(ticker, ...FORUMS) };
    return { at: new Date(now).toISOString(), ticker, name: r.name || String(info.get(ticker)?.title ?? "").slice(0, 60), theme: themeOf(ticker, info.get(ticker)?.sector ?? posts?.symbol?.sector) === "Other" && old ? old.theme : themeOf(ticker, info.get(ticker)?.sector ?? posts?.symbol?.sector),
      read_at: posts ? new Date(now).toISOString() : old?.read_at ?? old?.at ?? null, reddit_groups: groups ? Object.fromEntries(groups.filter(([, m]) => m.get(ticker)).map(([name, m]) => [name, m.get(ticker)])) : old?.reddit_groups ?? null,
      ...seen, places: placesOf(seen), mentions_before: r.before, buzz: r.mentions ? buzz(r, reddit) : null, ...m, ...s, ...together(s.mood, reddit_mood),
      reddit_comments: w?.comments ?? null, reddit_score: w?.score ?? null, reddit_mood,
      price: px.price, change_pct: px.prev ? Number(((px.price / px.prev - 1) * 100).toFixed(2)) : null };
  })).filter(Boolean);

  // Once a day, at the 3:10 PM check while the market is open, surges that agree on a direction go on the record.
  const ny = new Date(now).toLocaleString("sv-SE", { timeZone: "America/New_York" }), day = ny.slice(0, 10);
  const calls = ny.slice(11, 15) === "15:1" && ny[15] < "5" && spy?.open
    ? rows.filter((r) => isCall(r.mentions, r.buzz ?? 0, r.mood)).map((r) => ({ day, ticker: r.ticker, direction: r.mood, reason: r.reason, basis: r.basis, theme: r.theme,
      called_at: r.at, mentions: r.mentions, buzz: r.buzz, price: r.price, spy_price: spy.price }))
    : [];
  const open = Number(ny.slice(11, 13)) >= 16 && ny[14] === "1" && spy ? start.open : [];
  const past = new Map(await each([...new Set<string>(open.map((c: { ticker: string }) => c.ticker))], 6, async (t) => [t, await days(t)] as const));
  const results = open.map((c: Parameters<typeof settle>[0]) => { const p = past.get(c.ticker); return p ? settle(c, p.days, spy!.days) : null; }).filter(Boolean);
  const a = spy?.open ? follow(start, rows, quotes, spy.price, now) : null;
  for (const [name, x] of [["Reddit", reddit.length], ["Reddit mood", wsb.size], ["4chan", chans.length], ["Yahoo", looked.length], ["TradingView", ideas || stockIdeas], ["Seeking Alpha", articles], ["Motley Fool", board], ["Hacker News", hn], ["Elite Trader", elite]] as const) if (x) answered.add(name);
  const weekday = ![0, 6].includes(new Date(`${day}T12:00Z`).getUTCDay());
  return { status: 200, body: await db("crowd_save", { payload: { heard, fresh, sources: [...answered], rows, calls, results, posts: shown, trades: a?.trades ?? [], account: a ? [{ day, total: a.total, stocks: a.stocks, cash: a.cash, spy: spy!.price }] : [],
    reddit: (weekday ? [...wsb] : []).map(([ticker, w]) => ({ day, ticker, comments: w.comments, score: w.score })) } }) };
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return reply(405, { error: "POST only" });
  const ticket = (await req.json().catch(() => ({})))?.ticket;
  if (!/^[0-9a-f-]{36}$/.test(String(ticket))) return reply(401, { error: "not allowed" });
  try {
    const r = await run(ticket);
    return reply(r.status, r.body);
  } catch (e) {
    console.error(String(e));
    return reply(500, { error: "failed; see the function's logs" });
  }
});
