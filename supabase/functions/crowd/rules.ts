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

// A "call" is a sudden surge of talk that agrees on a direction. These are what gets scored.
export const isCall = (mentions: number, surge: number, mood: string) => mentions >= MIN_MENTIONS && surge >= SURGE && (mood === "up" || mood === "down");

export type Day = { day: string; close: number };
// deno-lint-ignore no-explicit-any
export function parseDays(json: any): { price: number; prev: number | null; open: boolean; days: Day[] } | null {
  const r = json?.chart?.result?.[0], m = r?.meta, c = r?.indicators?.quote?.[0]?.close;
  if (!m?.regularMarketPrice || !r.timestamp || !c) return null;
  const p = m.currentTradingPeriod?.regular, now = Date.now() / 1000;
  const today = new Date((now + m.gmtoffset) * 1000).toISOString().slice(0, 10), finished = p ? now > p.end + 300 : false;
  const days = r.timestamp.map((t: number, i: number) => ({ day: new Date((t + m.gmtoffset) * 1000).toISOString().slice(0, 10), close: c[i] }))
    .filter((d: Day) => typeof d.close === "number" && (d.day < today || finished));
  const before = days.filter((d: Day) => d.day < new Date((m.regularMarketTime + m.gmtoffset) * 1000).toISOString().slice(0, 10)).at(-1);
  return { price: m.regularMarketPrice, prev: before?.close ?? null, days,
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
