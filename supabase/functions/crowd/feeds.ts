// Wider places where people write about stocks. Each check reads their newest posts, whatever stock they are about.
// No network or database here, so it can be tested. Only public feeds that allow programs (docs/CROWD.md).
import { clean, isTicker, kindOf, type Post } from "./rules.ts";

export type Heard = { source: string; id: string; ticker: string; at: string; tag: string | null; kind: string | null };
export type Feed = { heard: Heard[]; posts: Post[] };

// Bare capitals that are usually not a stock when someone writes a sentence.
const JARGON = new Set("ACA ADP AGI AI ALL API APP APR ARR ATH ATM BYD CAD CDC CEO CFO CGT CLI CPI CPU CTO DCF DNA DOE DOJ DRAM EPS ESG ETF EUR FBI FCF FDA FED FIRE FOMC FOMO FTC FYI GAAP GDP GPU HBM HODL IDE IMF IMO IPO IRA IRS JIT LLC LLM LOL MBA MCP NAV NOT NYC NYSE OTC PDF PER PMI PPI PSA QQE RAG RAM RIP ROE ROI ROTH RSI SAAS SEC SDK SQL SSD SSN TAX TLDR TPU TTM URL USB USD VAT VC VPN WSJ YOY YTD".split(" "));
const NAMES: Record<string, string> = { nvidia: "NVDA", tesla: "TSLA", microsoft: "MSFT", micron: "MU", palantir: "PLTR", gamestop: "GME", broadcom: "AVGO", coinbase: "COIN", microstrategy: "MSTR", robinhood: "HOOD", netflix: "NFLX", spacex: "SPCX", sandisk: "SNDK", coreweave: "CRWV", boeing: "BA", oracle: "ORCL" };
const NAMED = new RegExp(`\\b(${Object.keys(NAMES).join("|")})\\b`, "gi");
const STOCKS = /\$[A-Z]{1,5}\b|\b(stocks?|shares|shareholders?|earnings|dividends?|puts|calls|options|short(ed|ing)|market cap|valuations?|portfolio|ticker)\b/i;

const NOT_STOCKS = new Set(["GOLD", "DXY", "SPX", "NDX", "DJI", "BTC", "ETH", "SOL", "XRP", "US30", "OIL"]);      // TradingView charts of metals, indexes and coins
const MARKET = /\$[A-Z]{1,5}\b|\b(stocks|stock (price|market)|shares|shareholders?|earnings|market cap|short(ed|ing)|valuations?)\b/i;   // "stock" alone also means supplies

/** The stocks a text is about: $TICKER, a known ticker in capitals, or a company whose name has no other meaning. */
export function tickersIn(text: string, known: Set<string>): string[] {
  const out = new Set<string>();
  for (const [, t] of text.matchAll(/\$([A-Z]{1,5})\b/g)) if (isTicker(t)) out.add(t);
  for (const [t] of text.matchAll(/\b[A-Z]{3,5}\b/g)) if (known.has(t) && isTicker(t) && !JARGON.has(t)) out.add(t);
  for (const [n] of text.matchAll(NAMED)) out.add(NAMES[n.toLowerCase()]);
  return [...out];
}

const fresh = (at: number, now: number) => at <= now + 600e3 && now - at < 864e5;

function put(f: Feed, source: Post["source"], id: string, at: number, raw: string, link: string, tickers: string[], now: number, tag: string | null = null) {
  const text = clean(raw);
  // A list of many tickers is an advertisement or a table, not an opinion about one of them.
  if (!id || !fresh(at, now) || !link.startsWith("https://") || text.length < 8 || tickers.length > 5) return;
  const posted_at = new Date(at).toISOString(), kind = kindOf(text), cut = [...text].length > 280 ? `${[...text].slice(0, 279).join("")}…` : text;
  for (const ticker of tickers) {
    f.heard.push({ source, id, ticker, at: posted_at, tag, kind });
    f.posts.push({ ticker, source, posted_at, text: cut, link, tag, kind });
  }
}

const items = (xml: string | null) => [...(xml ?? "").matchAll(/<item>([\s\S]*?)<\/item>/g)].map((m) => m[1]);
const field = (item: string, name: string) => (item.match(new RegExp(`<${name}(?: [^>]*)?>([\\s\\S]*?)</${name}>`))?.[1] ?? "").replace(/^\s*<!\[CDATA\[|\]\]>\s*$/g, "").trim();
const plain = (html: string) => html.replace(/<aside[\s\S]*?<\/aside>|<blockquote[\s\S]*?<\/blockquote>/g, " ").replace(/<[^>]+>/g, " ");

/** TradingView: trade ideas its members publish. The chart's symbol is in the link. */
export function tradingview(xml: string | null, now: number): Feed {
  const f: Feed = { heard: [], posts: [] };
  for (const i of items(xml)) {
    const url = field(i, "link").replace(/&amp;/g, "&"), [, t, id] = url.match(/^https:\/\/www\.tradingview\.com\/chart\/([A-Z]{1,5})\/(\w+)/) ?? [];
    if (t && isTicker(t) && !NOT_STOCKS.has(t)) put(f, "TradingView", id, Date.parse(field(i, "pubDate")), field(i, "title"), url, [t], now);
  }
  return f;
}

/** Seeking Alpha: articles by its authors, each marked with the stocks it is about. */
export function seekingalpha(xml: string | null, now: number): Feed {
  const f: Feed = { heard: [], posts: [] };
  for (const i of items(xml)) {
    const url = field(i, "link").replace(/&amp;/g, "&").split("?")[0], t = [...i.matchAll(/<category type="symbol"[^>]*>([^<]+)</g)].map((m) => m[1].trim()).filter(isTicker);
    put(f, "Seeking Alpha", url.match(/\/(?:article|news)\/(\d+)/)?.[1] ?? "", Date.parse(field(i, "pubDate")), field(i, "title"), url, [...new Set(t)], now);
  }
  return f;
}

/** The Motley Fool's public message board. */
// deno-lint-ignore no-explicit-any
export function fool(json: any, known: Set<string>, now: number): Feed {
  const f: Feed = { heard: [], posts: [] };
  for (const p of json?.latest_posts ?? []) {
    const text = `${p.topic_title ?? ""}: ${plain(String(p.cooked ?? ""))}`;
    if (STOCKS.test(text) && /^[\w-]+$/.test(String(p.topic_slug))) put(f, "Motley Fool", String(p.id), Date.parse(p.created_at), text, `https://discussion.fool.com/t/${p.topic_slug}/${Number(p.topic_id)}/${Number(p.post_number)}`, tickersIn(text, known), now);
  }
  return f;
}

/** Hacker News, through its public search: comments that mention stocks. */
// deno-lint-ignore no-explicit-any
export function hackernews(json: any, known: Set<string>, now: number): Feed {
  const f: Feed = { heard: [], posts: [] };
  for (const h of json?.hits ?? []) {
    const text = clean(plain(String(h.comment_text ?? h.title ?? "")).replace(/&#x27;/g, "'").replace(/&#x2F;/g, "/"));
    if (MARKET.test(text) && /^\d+$/.test(String(h.objectID))) put(f, "Hacker News", h.objectID, Date.parse(h.created_at), text, `https://news.ycombinator.com/item?id=${h.objectID}`, tickersIn(text, known), now);
  }
  return f;
}

/** Elite Trader: a forum of people who trade for themselves. */
export function elitetrader(xml: string | null, known: Set<string>, now: number): Feed {
  const f: Feed = { heard: [], posts: [] };
  for (const i of items(xml)) {
    const at = Date.parse(field(i, "pubDate")), text = `${field(i, "title")}: ${plain(field(i, "content:encoded"))}`;
    put(f, "Elite Trader", `${field(i, "guid")}:${at}`, at, text, field(i, "link"), tickersIn(text, known), now);
  }
  return f;
}

/** Every StockTwits message in a stream, for each stock it names. Counted only: the posts to read come from readPosts. */
// deno-lint-ignore no-explicit-any
export function stocktwits(json: any, now: number): Heard[] {
  const out: Heard[] = [];
  for (const m of json?.messages ?? []) {
    const at = Date.parse(m.created_at), t = [...new Set<string>((m.symbols ?? []).map((s: { symbol: string }) => s.symbol).filter(isTicker))];
    if (!m.id || !fresh(at, now) || t.length > 5) continue;
    for (const ticker of t) out.push({ source: "StockTwits", id: String(m.id), ticker, at: new Date(at).toISOString(), tag: m.entities?.sentiment?.basic ?? null, kind: kindOf(clean(m.body)) });
  }
  return out;
}

// deno-lint-ignore no-explicit-any
export function bluesky(ticker: string, json: any, now: number): Heard[] {
  const out: Heard[] = [], names = new RegExp(`\\$${ticker}\\b`);
  for (const p of json?.posts ?? []) {
    const at = Date.parse(p.record?.createdAt), text = String(p.record?.text ?? "");
    if (p.uri && fresh(at, now) && names.test(text)) out.push({ source: "Bluesky", id: String(p.uri), ticker, at: new Date(at).toISOString(), tag: null, kind: kindOf(clean(text)) });
  }
  return out;
}

// StockTwits allows about 200 reads an hour. What the account owns is read every 10 minutes, new names next, then whatever was read longest ago.
export const SLOW = 13;
export function readFirst(names: string[], held: string[], read: Map<string, number>, now: number, room = SLOW): string[] {
  const age = (t: string) => now - (read.get(t) ?? 0), own = new Set(held), rank = (t: string) => own.has(t) && age(t) > 540e3 ? 2 : read.has(t) ? 0 : 1;
  return [...names].sort((a, b) => rank(b) - rank(a) || age(b) - age(a)).slice(0, room);
}
