// What are ordinary people on social media excited or scared about? A database timer wakes this every hour on
// weekdays (supabase/migrations), with a one-time ticket like the market watcher.
//
//   ApeWisdom   counts how often each stock is mentioned on Reddit (WallStreetBets and similar)
//   StockTwits  recent posts per stock, many tagged bullish or bearish by their authors
//
// Only counts are saved: no posts and no usernames.
import { buzz, isCall, isTicker, parseDays, parseReddit, readMood, type Reddit, says, settle, themeOf } from "./rules.ts";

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
async function get(url: string): Promise<any> {
  try {
    const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) TradeBot-Paper/1.0" }, signal: AbortSignal.timeout(12_000) });
    if (r.ok) return await r.json();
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

const days = (t: string) => get(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(t)}?interval=1d&range=1mo`).then(parseDays);

async function run(ticket: string) {
  const start = await db("crowd_begin", { ticket });
  if (!start) return { status: 401, body: { error: "not allowed" } };
  const now = Date.now(), [page1, page2, hot, spy] = await Promise.all([
    get("https://apewisdom.io/api/v1.0/filter/all-stocks/page/1"), get("https://apewisdom.io/api/v1.0/filter/all-stocks/page/2"),
    get("https://api.stocktwits.com/api/2/trending/symbols.json"), days("SPY")]);
  const reddit = [...parseReddit(page1), ...parseReddit(page2)], by = new Map(reddit.map((r) => [r.ticker, r]));
  // deno-lint-ignore no-explicit-any
  const trending = (hot?.symbols ?? []).filter((s: any) => s.region === "US" && isTicker(s.symbol)).slice(0, 12);
  if (!reddit.length && !trending.length) throw new Error("neither source answered");
  // deno-lint-ignore no-explicit-any
  const info = new Map<string, any>(trending.map((s: any) => [s.symbol, s]));
  const surging = reddit.filter((r) => r.mentions >= 10).sort((a, b) => buzz(b, reddit) - buzz(a, reddit)).slice(0, 10);
  const names = [...new Set([...reddit.slice(0, 15), ...surging].map((r) => r.ticker).concat([...info.keys()]))].slice(0, 35);

  // deno-lint-ignore no-explicit-any
  const rows = (await each(names, 6, async (ticker): Promise<any> => {
    const [posts, px] = await Promise.all([get(`https://api.stocktwits.com/api/2/streams/symbol/${ticker}.json`), days(ticker)]);
    if (!px) return null; // not a real, traded US stock
    const r: Reddit = by.get(ticker) ?? { ticker, name: "", mentions: 0, before: 0, upvotes: 0 };
    const m = readMood(posts, now), s = says(m);
    return { at: new Date(now).toISOString(), ticker, name: r.name || String(info.get(ticker)?.title ?? "").slice(0, 60), theme: themeOf(ticker, info.get(ticker)?.sector ?? posts?.symbol?.sector),
      mentions: r.mentions, mentions_before: r.before, buzz: r.mentions ? buzz(r, reddit) : null, trending: info.has(ticker), ...m, ...s,
      price: px.price, change_pct: px.prev ? Number(((px.price / px.prev - 1) * 100).toFixed(2)) : null };
  })).filter(Boolean);

  // Once a day, at the 3 PM check while the market is open, surges that agree on a direction go on the record.
  const ny = new Date(now).toLocaleString("sv-SE", { timeZone: "America/New_York" }), day = ny.slice(0, 10);
  const calls = ny.slice(11, 13) === "15" && spy?.open
    ? rows.filter((r) => isCall(r.mentions, r.buzz ?? 0, r.mood)).map((r) => ({ day, ticker: r.ticker, direction: r.mood, reason: r.reason, theme: r.theme,
      called_at: r.at, mentions: r.mentions, buzz: r.buzz, price: r.price, spy_price: spy.price }))
    : [];
  const open = Number(ny.slice(11, 13)) >= 16 && spy ? start.open : [];
  const past = new Map(await each([...new Set<string>(open.map((c: { ticker: string }) => c.ticker))], 6, async (t) => [t, await days(t)] as const));
  const results = open.map((c: Parameters<typeof settle>[0]) => { const p = past.get(c.ticker); return p ? settle(c, p.days, spy!.days) : null; }).filter(Boolean);
  return { status: 200, body: await db("crowd_save", { payload: { rows, calls, results } }) };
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
