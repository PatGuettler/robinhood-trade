// Filled in the crowd account's first days once, on 2026-12-31 (docs/CROWD.md). It trades with the live rules, follow() in rules.ts.
//   node --experimental-strip-types supabase/functions/crowd/replay.mjs > payload.json
//
// Until the first saved check (Dec 28, 3:44 PM) it knows only Reddit's list of the weekday before, read at 9:40 AM. After that it uses
// each saved check at the time it was made. Prices are Yahoo's at that minute. Chart prices are only used for the minutes themselves, never ahead.
// It ran before the changes of 2026-12-31 (two readings in a row, 25% profit price), so running it again gives other trades.
// Only Reddit and StockTwits were recorded in those days, so one place is enough here instead of two.
import { readFileSync } from "node:fs";
import { follow, isTicker, placesOf, redditSays, themeOf } from "./rules.ts";

const c = JSON.parse(readFileSync(new URL("../../../site/assets/supabase.json", import.meta.url)));
const rows = async (q) => { const r = await fetch(`${c.url}/rest/v1/${q}`, { headers: { apikey: c.publishable_key } }); if (!r.ok) throw new Error(`${q}: ${r.status}`); return r.json(); };
const FROM = "2026-12-22", TO = "2026-12-30", DAYS = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"];

const wsb = await rows(`reddit_days?day=gte.2026-12-21&day=lt.${TO}&order=day,ticker`), saved = [];
for (let n = 0; ; n += 1000) { const x = await rows(`crowd?at=lt.2026-12-31&order=at,ticker&limit=1000&offset=${n}`); saved.push(...x); if (x.length < 1000) break; }
const checks = Object.entries(Object.groupBy(saved, (r) => r.at)).map(([at, list]) => ({ at: Date.parse(at), list }));

const bars = new Map();
async function load(t) {
  if (bars.has(t)) return;
  const r = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${t}?interval=5m&period1=${Date.parse(FROM) / 1000}&period2=${Date.parse(TO) / 1000 + 86400}`, { headers: { "User-Agent": "Mozilla/5.0 TradeBot-Paper/1.0" } });
  const x = r.ok ? (await r.json()).chart?.result?.[0] : null, q = x?.indicators?.quote?.[0];
  bars.set(t, x?.timestamp ? { stock: x.meta.instrumentType === "EQUITY", name: x.meta.shortName ?? "", open: new Map(x.timestamp.map((s, i) => [s * 1000, q.open[i]])) } : null);
}
const names = [...new Set(["SPY", ...wsb.filter((r) => isTicker(r.ticker) && redditSays({ comments: r.comments, score: Number(r.score) }) === "up").map((r) => r.ticker), ...saved.filter((r) => r.mood === "up").map((r) => r.ticker)])];
for (let i = 0; i < names.length; i += 8) await Promise.all(names.slice(i, i + 8).map(load));
const missing = names.filter((t) => !bars.get(t));
const priceAt = (t, at) => { const b = bars.get(t); for (let k = 0; b && k < 4; k++) { const p = b.open.get(Math.floor(at / 3e5) * 3e5 - k * 3e5); if (p) return p; } return null; };

let held = [], cash = 100000;
const done = [], account = [];
for (const day of DAYS) {
  const at = (hm) => Date.parse(`${day}T${hm}:00-05:00`), end = day === "2026-12-24" ? "12:41" : "15:51", sold = [];
  let last = null;
  const times = new Map();
  for (let t = at("09:40"); t < at(end); t += 18e5) times.set(t, null);
  for (const k of checks) if (k.at >= at("09:35") && k.at < at(end)) { times.delete(Math.floor(k.at / 6e4) * 6e4); times.set(k.at, k.list); }
  const before = [...new Set(wsb.map((r) => r.day))].filter((d) => d < day).at(-1), early = day <= "2026-12-28";
  for (const [t, list] of [...times].sort((a, b) => a[0] - b[0])) {
    let talk = [];
    if (list) talk = list.map((r) => { const p = placesOf({ mentions: r.mentions, trending: r.trending, chan: 0, sky: 0, yahoo: false }); return { ticker: r.ticker, name: r.name, theme: r.theme, mentions: r.mentions, buzz: r.buzz && Number(r.buzz), mood: r.mood, basis: r.basis ?? "StockTwits", places: p }; });
    else if (early && t === at("09:40")) talk = wsb.filter((r) => r.day === before && isTicker(r.ticker)).map((r) => ({ ticker: r.ticker, name: bars.get(r.ticker)?.name ?? "", theme: themeOf(r.ticker), mentions: r.comments, buzz: null, mood: redditSays({ comments: r.comments, score: Number(r.score) }) ?? "quiet", basis: "Reddit", places: ["Reddit"] }));
    const real = new Map(talk.map((r) => [r.ticker, r.places])), quotes = new Map();
    for (const n of new Set([...held.map((h) => h.ticker), ...talk.map((r) => r.ticker)])) { const p = priceAt(n, t); if (p) quotes.set(n, { price: Number(p.toFixed(4)), prev: null, open: true, days: [], stock: bars.get(n).stock, splits: [] }); }
    const spy = priceAt("SPY", t), a = follow({ held, cash, sold_today: sold }, talk.map((r) => ({ ...r, places: r.places.length ? [...r.places, "-"] : [] })), quotes, spy, t);
    for (const x of a.trades) if (x.places.includes("-")) { x.places = real.get(x.ticker); x.why_bought = `${x.basis ?? x.why_bought.split(" it goes up")[0]} it goes up. People are talking about it on ${x.places.join(" and ")}${x.why_bought.match(/, [\d.]+ times the usual on Reddit$/)?.[0] ?? ""}`; }
    for (const x of a.trades) if (x.status === "closed") { done.push(x); sold.push(x.ticker); }
    held = a.trades.filter((x) => x.status === "open"); cash = a.cash;
    last = { day, total: a.total, stocks: a.stocks, cash: a.cash, spy };
  }
  account.push(last);
}
console.error("no prices:", missing.join(" ") || "none");
console.log(JSON.stringify({ trades: [...done, ...held], account }));
