// Reads the mood of stock talk by non-professionals. No network or database here, so it can be tested.
//
//   tip   someone telling others what to buy: "loading up", "price target", "about to squeeze"
//   fear  worry or panic: "crash", "dumping", "bagholder"
//   vibe  a feeling with no reason given: "to the moon", rockets, "lfg", "my gut says"
//
// Simple word lists miss jokes and sarcasm. They are fixed so the record stays fair: changing one restarts it.

const TIP = /\b(buy(ing)?|bought|add(ed|ing)|load(ed|ing)|accumulat\w+|calls?|price targets?|pt|targets?|entry|breakouts?|support|resistance|squeez\w+|undervalued|catalysts?|dd|earnings play|swing)\b/i;
const FEAR = /\b(crash\w*|dump\w*|tank(ed|ing|s)?|puts?|short(ed|ing)?(?! (squeez|interest|term))|scam|bag ?hold\w*|bags|overvalued|bubble|panic\w*|sell(ing)?|sold|bankrupt\w*|dilut\w+|rug ?pull\w*|recession|collaps\w+|bleed\w*|worthless|rip)\b/i;
const VIBE = /\b(moon\w*|rockets?|yolo|lfg|lets? go+|let's go+|diamond hands?|gut|feel(s|ing)?|vibes?|apes?|tendies|send it|lambo|printing|trust me|ez|easy money)\b|[\u{1F680}\u{1F48E}\u{1F315}\u{1F525}\u{1F911}\u{1F98D}]/iu;

export const KINDS = ["tip", "fear", "vibe"] as const;
export const SURGE = 3, MIN_MENTIONS = 15, MIN_TAGS = 8, UP = 0.75, DOWN = 0.45; // StockTwits users lean bullish, so 45% is gloomy

// Reddit counters mistake everyday words for tickers.
const WORDS = new Set("A ALL AM AN ANY ARE AT BE BIG BY CAN CIA DD DO EU EV FOR FUN GO GOOD HAS HE ICE IT JUST LIFE LOVE MAGA MAN NEW NEXT NICE NOW OLD ON ONE OPEN OR OUT PLAY PM PUMP REAL RUN SAFE SEE SO TA TECH TELL TRUE TWO UK UP US USA VERY WELL WIN WORK YOU".split(" "));
export const isTicker = (t: string) => /^[A-Z]{1,5}$/.test(t) && !WORDS.has(t);

const THEMES: Record<string, string> = {
  "Whole market": "SPY QQQ IWM DIA VOO VTI TQQQ SQQQ VIX UVXY",
  "AI and chips": "NVDA AMD MU AVGO TSM INTC SMCI ARM MRVL ASML SOXL SOXX SMH SNDK ALAB LITE CRWV NBIS QCOM NLST",
  "Big tech": "AAPL MSFT GOOG GOOGL AMZN META NFLX TSLA ORCL",
  "Crypto": "MSTR COIN MARA RIOT CLSK CIFR IREN HUT IBIT BITO WULF BMNR CRCL",
  "Quantum": "IONQ RGTI QBTS QUBT ARQQ",
  "Meme stocks": "GME AMC BB DJT KOSS OPEN RDDT HOOD SOFI PLTR GPRO BYND",
  "Space": "RKLB ASTS LUNR SPCE RDW PL SPCX",
  "Energy and metals": "USAR MP UUUU UEC OKLO SMR CCJ XOM CVX UNG BOIL KOLD USO GLD SLV GDX BE LNG ET",
};
const THEME = new Map(Object.entries(THEMES).flatMap(([k, v]) => v.split(" ").map((t) => [t, k] as [string, string])));
const SECTOR: Record<string, string> = { HealthTechnology: "Drugs and health", HealthServices: "Drugs and health", Finance: "Banks and finance", ElectronicTechnology: "Tech hardware",
  TechnologyServices: "Software", ConsumerServices: "Shops and leisure", RetailTrade: "Shops and leisure", ConsumerDurables: "Shops and leisure", EnergyMinerals: "Energy and metals", NonEnergyMinerals: "Energy and metals" };
export const themeOf = (ticker: string, sector?: string) => THEME.get(ticker) ?? SECTOR[sector ?? ""] ?? "Other";

export type Reddit = { ticker: string; name: string; mentions: number; before: number; upvotes: number };

// deno-lint-ignore no-explicit-any
export function parseReddit(json: any): Reddit[] {
  return (json?.results ?? []).filter((r: { ticker: string }) => isTicker(r.ticker)).map((r: Record<string, string | number | null>) => ({
    ticker: r.ticker, name: String(r.name ?? "").replace(/&amp;/g, "&").slice(0, 60), mentions: Number(r.mentions) || 0, before: Number(r.mentions_24h_ago) || 0, upvotes: Number(r.upvotes) || 0 }));
}

// How many times its normal share of the talk a stock is getting. Comparing shares, not counts, keeps a
// busy Monday from looking like a surge in everything.
export function buzz(r: Reddit, all: Reddit[]): number {
  const now = all.reduce((a, x) => a + x.mentions, 0), before = all.reduce((a, x) => a + x.before, 0);
  if (!now || !before) return 1;
  const usual = r.before / before * now;
  return Number(((r.mentions + 3) / (usual + 3)).toFixed(2)); // +3 so a few stray posts don't look like a trend
}

export const clean = (t: unknown) => String(t ?? "").replace(/https?:\S+/g, "").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&gt;/g, ">").replace(/&lt;/g, "<").replace(/&amp;/g, "&").replace(/\p{Cs}/gu, "").replace(/[\u0000-\u001f\u007f\s]+/g, " ").trim(); // the database refuses control characters and halves of emoji
export const kindOf = (t: string) => FEAR.test(t) ? "fear" : TIP.test(t) ? "tip" : VIBE.test(t) ? "vibe" : null;

export type Post = { ticker: string; source: "StockTwits" | "Bluesky" | "Mastodon" | "News" | "TradingView" | "Seeking Alpha" | "Motley Fool" | "Hacker News"; posted_at: string; text: string; link: string; tag: string | null; kind: string | null };

// A few recent posts and headlines per stock, each with a link to the original. A name appears only inside a link, where StockTwits needs it.
// deno-lint-ignore no-explicit-any
export function readPosts(ticker: string, st: any, sky: any, news: any, now: number, toots: any = null): Post[] {
  const out: Post[] = [], seen = new Set<string>();
  const add = (source: Post["source"], at: number, raw: unknown, link: string, tag: string | null, days: number) => {
    const text = clean(raw), key = text.toLowerCase().slice(0, 80);
    if (!(at <= now + 600e3 && now - at < days * 864e5) || text.replace(/\$[A-Z.]+/g, "").trim().length < 8 || seen.has(key) || !link.startsWith("https://")) return false;
    seen.add(key);
    out.push({ ticker, source, posted_at: new Date(at).toISOString(), text: [...text].length > 280 ? `${[...text].slice(0, 279).join("")}…` : text, link, tag, kind: source === "News" ? null : kindOf(text) });
    return true;
  };
  let n = 0;
  for (const x of st?.messages ?? []) if (n < 10 && /^\d+$/.test(String(x.id)) && /^\w+$/.test(String(x.user?.username)) && add("StockTwits", Date.parse(x.created_at), x.body, `https://stocktwits.com/${x.user.username}/message/${x.id}`, x.entities?.sentiment?.basic ?? null, 1)) n++;
  n = 0;
  for (const x of sky?.posts ?? []) {
    const [, did, id] = String(x.uri).match(/^at:\/\/(did:[\w:.%-]+)\/app\.bsky\.feed\.post\/(\w+)$/) ?? [], r = x.record ?? {};
    if (n < 5 && id && (r.langs ?? ["en"]).includes("en") && new RegExp(`\\$${ticker}\\b`).test(r.text ?? "") && add("Bluesky", Date.parse(r.createdAt), r.text, `https://bsky.app/profile/${did}/post/${id}`, null, 4)) n++;
  }
  n = 0;
  for (const x of Array.isArray(toots) ? toots : []) {
    const text = String(x.content ?? "").replace(/<[^>]+>/g, " ").replace(/# (?=\w)/g, "#");
    // A ticker can also be a word or a program, so the post has to be about stocks.
    if (n < 5 && x.language === "en" && !x.sensitive && new RegExp(`[$#]\\s?${ticker}\\b`, "i").test(text) && /\$[A-Z]{1,5}\b|\b(stocks?|shares|invest\w*|trad(er|ing)|markets?)\b/i.test(text) && add("Mastodon", Date.parse(x.created_at), text, String(x.url), null, 4)) n++;
  }
  n = 0;
  for (const x of news?.news ?? []) if (n < 5 && (x.relatedTickers ?? []).includes(ticker) && add("News", Number(x.providerPublishTime) * 1000, x.title, String(x.link), String(x.publisher ?? "").slice(0, 40) || null, 5)) n++;
  return out;
}

export type Mood = { messages: number; bull: number; bear: number; tip: number; fear: number; vibe: number };

// deno-lint-ignore no-explicit-any
export function readMood(json: any, now: number): Mood {
  const m: Mood = { messages: 0, bull: 0, bear: 0, tip: 0, fear: 0, vibe: 0 };
  for (const x of json?.messages ?? []) {
    if (now - Date.parse(x.created_at) > 24 * 3600e3) continue;
    const text = String(x.body ?? "").replace(/https?:\S+/g, ""), tag = x.entities?.sentiment?.basic;
    m.messages++;
    if (tag === "Bullish") m.bull++;
    if (tag === "Bearish") m.bear++;
    if (TIP.test(text)) m.tip++;
    if (FEAR.test(text)) m.fear++;
    if (VIBE.test(text)) m.vibe++;
  }
  return m;
}

export function says(m: Mood): { mood: "up" | "down" | "split" | "quiet"; reason: string | null } {
  const tags = m.bull + m.bear, share = m.bull / tags;
  const top = [...KINDS].sort((a, b) => m[b] - m[a])[0];
  return { mood: tags < MIN_TAGS ? "quiet" : share >= UP ? "up" : share <= DOWN ? "down" : "split", reason: m[top] >= 3 ? top : null };
}

// Reddit's mood comes from Tradestie, which reads WallStreetBets comments and scores them from -1 (gloomy) to 1 (hopeful).
export const MIN_COMMENTS = 5, CLEAR = 0.05;
export type Wsb = { comments: number; score: number };
// deno-lint-ignore no-explicit-any
export function parseWsb(json: any): Map<string, Wsb> {
  return new Map((Array.isArray(json) ? json : []).filter((r) => isTicker(r?.ticker) && Number.isFinite(r.sentiment_score)).map((r) => [r.ticker, { comments: Number(r.no_of_comments) || 0, score: r.sentiment_score }]));
}
export const redditSays = (w?: Wsb): "up" | "down" | null => !w || w.comments < MIN_COMMENTS || Math.abs(w.score) < CLEAR ? null : w.score > 0 ? "up" : "down";

// Two votes, StockTwits and Reddit. One alone is enough; if they disagree the crowd is split.
export function together(stocktwits: string, reddit: "up" | "down" | null): { mood: string; basis: string | null } {
  if (!reddit || stocktwits === "split") return { mood: stocktwits, basis: stocktwits === "up" || stocktwits === "down" ? "StockTwits" : null };
  if (stocktwits === "quiet") return { mood: reddit, basis: "Reddit" };
  return stocktwits === reddit ? { mood: reddit, basis: "both" } : { mood: "split", basis: null };
}

// Where a stock is being talked about. The crowd account buys only what at least two places are talking about.
// The small forums (Motley Fool, Hacker News, Mastodon) count as one place together. Added on 2026-12-31, after the close: TradingView, Seeking Alpha and forums.
export const PLACES = ["Reddit", "StockTwits", "4chan", "Bluesky", "Yahoo", "TradingView", "Seeking Alpha", "forums"] as const;
export type Seen = { mentions: number; trending: boolean; chan: number; sky: number; yahoo: boolean; ideas?: number; articles?: number; forums?: number };
export const placesOf = (s: Seen): string[] => PLACES.filter((_, i) => [s.mentions >= 10, s.trending, s.chan >= 3, s.sky >= 10, s.yahoo, (s.ideas ?? 0) >= 2, (s.articles ?? 0) >= 3, (s.forums ?? 0) >= 3][i]);
// deno-lint-ignore no-explicit-any
export const skyCount = (ticker: string, sky: any, now: number) => (sky?.posts ?? []).filter((x: any) => now - Date.parse(x.record?.createdAt) < 864e5 && new RegExp(`\\$${ticker}\\b`).test(x.record?.text ?? "")).length;
// deno-lint-ignore no-explicit-any
export const parseTrending = (json: any): string[] => (json?.finance?.result?.[0]?.quotes ?? []).map((q: any) => q.symbol).filter((t: string) => typeof t === "string" && isTicker(t));

// A "call" is a sudden surge of talk that agrees on a direction. These are what gets scored.
export const isCall = (mentions: number, surge: number, mood: string) => mentions >= MIN_MENTIONS && surge >= SURGE && (mood === "up" || mood === "down");

export type Day = { day: string; close: number };
export type Quote = { price: number; prev: number | null; usual: number; open: boolean; days: Day[]; stock: boolean; splits: { at: number; times: number }[] };
// deno-lint-ignore no-explicit-any
export function parseDays(json: any): Quote | null {
  const r = json?.chart?.result?.[0], m = r?.meta, c = r?.indicators?.quote?.[0]?.close;
  if (!m?.regularMarketPrice || !r.timestamp || !c) return null;
  const p = m.currentTradingPeriod?.regular, now = Date.now() / 1000;
  const today = new Date((now + m.gmtoffset) * 1000).toISOString().slice(0, 10), finished = p ? now > p.end + 300 : false;
  const days = r.timestamp.map((t: number, i: number) => ({ day: new Date((t + m.gmtoffset) * 1000).toISOString().slice(0, 10), close: c[i], i }))
    .filter((d: Day) => typeof d.close === "number" && (d.day < today || finished));
  // The dollars that change hands on a normal day: the middle one of the finished days, so one wild day does not count.
  const v = r.indicators.quote[0].volume ?? [], dollars = days.map((d: { close: number; i: number }) => d.close * (v[d.i] ?? 0)).sort((a: number, b: number) => a - b);
  const before = days.filter((d: Day) => d.day < new Date((m.regularMarketTime + m.gmtoffset) * 1000).toISOString().slice(0, 10)).at(-1);
  // deno-lint-ignore no-explicit-any
  const splits = Object.values(r.events?.splits ?? {}).map((x: any) => ({ at: x.date * 1000, times: x.numerator / x.denominator })).filter((x) => x.times > 0);
  return { price: m.regularMarketPrice, prev: before?.close ?? null, usual: days.length < 10 ? 0 : dollars[Math.floor(dollars.length / 2)], days: days.map(({ day, close }: Day) => ({ day, close })), stock: m.instrumentType === "EQUITY", splits,
    open: !!p && now >= p.start && now < p.end && m.regularMarketTime >= p.start };
}

const COST = 0.0005;
export type Call = { day: string; ticker: string; direction: string; price: number; spy_price: number };
export type Result = Pick<Call, "day" | "ticker"> & Record<string, number | string>;

// What happened after a call: at the next day's close, and five trading days later. For "down" calls a fall counts as a win.
export function settle(c: Call, stock: Day[], spy: Day[]): Result | null {
  const later = spy.filter((d) => d.day > c.day), out: Result = { day: c.day, ticker: c.ticker };
  const side = c.direction === "up" ? 1 : -1;
  for (const [n, name] of [[1, "1d"], [5, "5d"]] as const) {
    const s = later[n - 1], x = s && stock.find((d) => d.day === s.day);
    if (!s || !x) continue;
    const move = side * (x.close / c.price - 1) * 100 - 2 * COST * 100, market = side * (s.close / c.spy_price - 1) * 100;
    out[`ret_${name}`] = Number(move.toFixed(3));
    out[`beat_spy_${name}`] = Number((move - market).toFixed(3));
  }
  return "ret_1d" in out ? out : null;
}

// The crowd account: pretend money that only follows the crowd. Buys what the crowd is hopeful about, sells at a 25% gain,
// at a 20% loss, or when the crowd turns against it. Tested on past Reddit data: docs/CROWD.md. Changed on 2026-12-31 after the close, live from Jan 4:
// 25% instead of 10%, two readings in a row instead of one, and no tiny or already spiking stocks. Trades bought before keep their 10% price.
export const GAIN = 0.25, STOP = 0.20, SLOTS = 10, MIN_PRICE = 2, MIN_TRADED = 20e6, MAX_JUMP = 0.5, FEE = 0.001;
export type Trade = { id: string; ticker: string; name: string; theme: string; status: string; bought_at: string; buy_price: number; shares: number; amount_usd: number; why_bought: string;
  target_price: number; stop_price: number; sold_at: string | null; sell_price: number | null; why_sold: string | null; last_price: number; last_at: string; profit_usd: number; return_pct: number;
  spy_at_buy: number; spy_same_time_pct: number; beat_spy_by: number; places: string[]; mood_now: string };
export type Row = { ticker: string; name: string; theme: string; mentions: number; buzz: number | null; mood: string; mood_before: string | null; basis: string | null; places: string[] };
export type Book = { held: Trade[]; cash: number; sold_today: string[] };

const two = (x: number, n = 2) => Number(x.toFixed(n));
const list = (x: string[]) => x.length < 2 ? x.join("") : `${x.slice(0, -1).join(", ")} and ${x.at(-1)}`;
const who = (basis: string | null) => basis === "both" ? "StockTwits and Reddit both say" : `${basis} says`;

// One check while the market is open. Prices are the ones seen right now, so every trade could have been made.
export function follow(book: Book, rows: Row[], quotes: Map<string, Quote>, spy: number, now: number): { trades: Trade[]; total: number; stocks: number; cash: number } {
  const at = new Date(now).toISOString(), by = new Map(rows.map((r) => [r.ticker, r])), trades: Trade[] = [];
  let cash = Number(book.cash);
  for (const h of book.held) {
    const q = quotes.get(h.ticker), t: Trade = { ...h }, r = by.get(h.ticker);
    trades.push(t);
    if (!q?.open) continue; // no fresh price: keep it as it is
    for (const s of q.splits) if (s.at > Date.parse(h.last_at)) { t.shares *= s.times; t.buy_price /= s.times; t.target_price /= s.times; t.stop_price /= s.times; }
    const ret = (q.price * (1 - FEE)) / (t.buy_price * (1 + FEE)) - 1, market = spy / t.spy_at_buy - 1;
    Object.assign(t, { last_price: q.price, last_at: at, return_pct: two(ret * 100, 3), profit_usd: two(t.amount_usd * ret), spy_same_time_pct: two(market * 100, 3), beat_spy_by: two((ret - market) * 100, 3), mood_now: r?.mood ?? "quiet" });
    const why = q.price >= t.target_price ? `It reached its profit price, ${Math.round((t.target_price / t.buy_price - 1) * 100)}% up` : q.price <= t.stop_price ? "It hit its stop loss, 20% down" : r?.mood === "down" && r.mood_before === "down" ? `The crowd turned against it: ${who(r.basis)} down` : null;
    if (why) { Object.assign(t, { status: "closed", sold_at: at, sell_price: q.price, why_sold: why }); cash += t.amount_usd + t.profit_usd; }
  }
  const worth = () => trades.reduce((a, t) => a + (t.status === "open" ? t.amount_usd + t.profit_usd : 0), 0), total = cash + worth();
  const taken = new Set([...trades.map((t) => t.ticker), ...book.sold_today]); // never buys back on the day it sold
  const want = rows.filter((r) => { const q = quotes.get(r.ticker); return r.mood === "up" && r.mood_before === "up" && r.places.length >= 2 && !taken.has(r.ticker) && q?.open && q.stock && q.price >= MIN_PRICE && q.usual >= MIN_TRADED && q.prev && q.price <= q.prev * (1 + MAX_JUMP); })
    .sort((a, b) => b.places.length - a.places.length || b.mentions - a.mentions);
  for (const r of want.slice(0, SLOTS - trades.filter((t) => t.status === "open").length)) {
    const amount = two(Math.min(total / SLOTS, cash)), price = quotes.get(r.ticker)!.price, ret = (1 - FEE) / (1 + FEE) - 1;
    if (amount < total / SLOTS / 2) break;
    cash -= amount;
    trades.push({ id: `${r.ticker}:${at}`, ticker: r.ticker, name: r.name, theme: r.theme, status: "open", bought_at: at, buy_price: price, shares: two(amount / (price * (1 + FEE)), 4), amount_usd: amount,
      why_bought: `${who(r.basis)} it goes up. People are talking about it on ${list(r.places)}${(r.buzz ?? 0) >= 1.5 ? `, ${r.buzz!.toFixed(1)} times the usual on Reddit` : ""}`,
      target_price: two(price * (1 + GAIN), 4), stop_price: two(price * (1 - STOP), 4), sold_at: null, sell_price: null, why_sold: null, last_price: price, last_at: at, profit_usd: two(amount * ret), return_pct: two(ret * 100, 3),
      spy_at_buy: spy, spy_same_time_pct: 0, beat_spy_by: two(ret * 100, 3), places: r.places, mood_now: r.mood });
  }
  return { trades, total: two(cash + worth()), stocks: two(worth()), cash: two(cash) };
}
