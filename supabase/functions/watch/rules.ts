// The day-trading experiment. No network or database here, so the same code can be tested and replayed.
// Four ideas and one coin flip each buy a pretend $1,000 of a stock, at most once a day per idea and stock,
// and are always out by the close. The coin flip has the same exits: an idea that can't beat it has no skill.
//
// Honest fills: a rule sees only finished 5-minute bars and buys at the NEXT bar's opening price. Each side costs
// 0.05%. If one bar touches both the stop and the target, the stop is assumed to have come first.

export const BAR = 300, COST = 0.0005;
export const STRATEGIES = ["momentum", "rebound", "breakout", "last_half_hour", "coin_flip"] as const;
export const INDEXES = ["SPY", "QQQ", "IWM"];

export type Bar = { t: number; o: number; h: number; l: number; c: number; v: number };
export type Pick = { ticker: string; avg_volume: number; range_pct: number };
// `day`, `start` and `end` describe the regular session the latest bars belong to.
export type Chart = { ticker: string; day: string; start: number; end: number; prevClose: number; bars: Bar[]; offset: number };
// deno-lint-ignore no-explicit-any
export type Trade = Record<string, any>;

const round = (x: number, n = 4) => Number(x.toFixed(n));
const iso = (t: number) => new Date(t * 1000).toISOString();
export const dayOf = (t: number, offset: number) => new Date((t + offset) * 1000).toISOString().slice(0, 10);

// deno-lint-ignore no-explicit-any
export function parseChart(json: any): Chart | null {
  const r = json?.chart?.result?.[0], m = r?.meta, q = r?.indicators?.quote?.[0], p = m?.currentTradingPeriod?.regular;
  if (!r?.timestamp?.length || !q || !p) return null;
  const bars: Bar[] = [];
  r.timestamp.forEach((t: number, i: number) => {
    const b = { t, o: q.open[i], h: q.high[i], l: q.low[i], c: q.close[i], v: q.volume?.[i] ?? 0 };
    // Yahoo adds a "right now" point between bars; only whole 5-minute bars are used.
    if (t % BAR === 0 && [b.o, b.h, b.l, b.c].every((x) => typeof x === "number" && x > 0)) bars.push(b);
  });
  if (!bars.length) return null;
  return { ticker: m.symbol, day: dayOf(p.start, m.gmtoffset), start: p.start, end: p.end, offset: m.gmtoffset,
    prevClose: m.previousClose ?? m.chartPreviousClose, bars };
}

// A fixed "random" number from 0 to 1 for a day and ticker, so the coin flip can be replayed.
export function dice(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  h = Math.imul(h ^ (h >>> 13), 3266489909);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

type Moment = { change: number; vwap: number; pace: number };

function moments(c: Chart, bars: Bar[], avgVolume: number): Moment[] {
  let vol = 0, money = 0;
  return bars.map((b) => {
    vol += b.v;
    money += (b.h + b.l + b.c) / 3 * b.v;
    const elapsed = (b.t + BAR - c.start) / (c.end - c.start);
    return { change: (b.c / c.prevClose - 1) * 100, vwap: vol ? money / vol : b.c, pace: avgVolume ? vol / (avgVolume * elapsed) : 0 };
  });
}

// Does this idea say buy, judged at the end of finished bar i?
function says(name: string, c: Chart, bars: Bar[], m: Moment[], i: number): string | null {
  const b = bars[i], now = b.t + BAR, x = m[i], opened = (now - c.start) / 60, left = (c.end - now) / 60;
  const index = INDEXES.includes(c.ticker);
  if (name === "last_half_hour") {
    if (!index || left !== 30) return null;
    const first = bars.filter((k) => k.t < c.start + 1800).at(-1);
    const move = first ? (first.c / c.prevClose - 1) * 100 : 0;
    return move > 0 ? `The first half hour was up ${move.toFixed(2)}%, and the last often follows the first` : null;
  }
  if (opened < 15 || left < 60) return null;
  if (name === "coin_flip") {
    if (dice(`${c.day}|${c.ticker}|flip`) >= 1 / 3) return null;
    const slots = (c.end - c.start) / BAR - 15; // finished bars that pass the time limits above
    return Math.round(opened / 5) - 3 === Math.floor(dice(`${c.day}|${c.ticker}|when`) * slots) ? "Coin flip: bought at a random time" : null;
  }
  if (name === "momentum" && x.change >= 1.5 && x.change <= 12 && b.c > x.vwap && x.pace >= 1.5) {
    return `Up ${x.change.toFixed(1)}% today with ${x.pace.toFixed(1)}x normal trading`;
  }
  if (name === "rebound" && i > 0 && x.change <= -2 && x.change >= -12 && b.c > x.vwap && bars[i - 1].c <= m[i - 1].vwap) {
    return `Down ${Math.abs(x.change).toFixed(1)}% today but climbing back above its average price`;
  }
  if (name === "breakout" && opened > 30 && x.pace >= 1.5) {
    const top = Math.max(...bars.filter((k) => k.t < c.start + 1800).map((k) => k.h));
    if (b.c > top) return `Broke above its first half hour high of $${top.toFixed(2)} with ${x.pace.toFixed(1)}x normal trading`;
  }
  return null;
}

// Follows an open trade through every bar since it was bought. Safe to repeat: it always starts from the entry.
export function follow(t: Trade, bars: Bar[], now: number, end: number, spy: Bar[]): Trade {
  const from = Date.parse(t.bought_at) / 1000, out = { ...t };
  let hi = t.buy_price, lo = t.buy_price;
  const close = (b: Bar, price: number, why: string, atOpen = false) => {
    out.status = "closed";
    out.sold_at = iso(b.t);
    out.sell_price = round(price);
    out.why_sold = why;
    out.minutes_held = Math.round((b.t - from) / 60);
    out.return_pct = round((price / t.buy_price - 1) * 100);
    const s = spy.filter((k) => k.t <= b.t).at(-1);
    if (s && t.spy_at_buy) {
      out.spy_same_time_pct = round(((atOpen ? s.o : s.c) / t.spy_at_buy - 1) * 100);
      out.beat_spy_by = round(out.return_pct - out.spy_same_time_pct);
    }
  };
  const life = bars.filter((b) => b.t >= from && b.t < end);
  for (const b of life) {
    if (b.t > from && b.o <= t.stop_price) { close(b, b.o * (1 - COST), "Stop loss (jumped below it)", true); break; }
    if (b.t > from && b.o >= t.target_price) { close(b, b.o * (1 - COST), "Hit its target", true); break; }
    if (b.t >= end - BAR) { close(b, b.o * (1 - COST), "End of day", true); break; }
    if (b.t + BAR > now) break; // this bar isn't finished
    lo = Math.min(lo, b.l);
    if (b.l <= t.stop_price) { close(b, t.stop_price * (1 - COST), "Stop loss"); break; }
    hi = Math.max(hi, b.h);
    if (b.h >= t.target_price) { close(b, t.target_price * (1 - COST), "Hit its target"); break; }
  }
  const last = life.at(-1);
  if (out.status === "open" && last && now >= end) close(last, last.c * (1 - COST), "End of day");
  out.best_pct = round((hi / t.buy_price - 1) * 100);
  out.worst_pct = round((lo / t.buy_price - 1) * 100);
  if (out.status === "open" && last) out.last_price = round(last.c);
  return out;
}

export type Market = { spy: Chart; vix: number | null };

// Everything that changed: new trades, and open ones brought up to date.
export function step(charts: Chart[], picks: Pick[], known: Trade[], market: Market, now: number): Trade[] {
  const out: Trade[] = [], spy = market.spy, byTicker = new Map(charts.map((c) => [c.ticker, c]));
  for (const t of known.filter((k) => k.status === "open")) {
    const c = byTicker.get(t.ticker);
    if (!c) continue;
    const today = t.day === c.day;
    const bars = c.bars.filter((b) => dayOf(b.t, c.offset) === t.day);
    if (!bars.length) continue;
    // A trade left open from an earlier day (the watcher missed the close) ends with that day's last bar.
    out.push(follow(t, bars, today ? now : Infinity, today ? c.end : bars.at(-1)!.t + BAR, spy.bars.filter((b) => dayOf(b.t, spy.offset) === t.day)));
  }
  for (const p of picks) {
    const c = byTicker.get(p.ticker);
    if (!c || c.day !== spy.day || !c.prevClose) continue;
    const bars = c.bars.filter((b) => b.t >= c.start && b.t < c.end), m = moments(c, bars, p.avg_volume);
    for (const name of STRATEGIES) {
      if (known.some((k) => k.strategy === name && k.ticker === p.ticker && k.day === c.day)) continue;
      for (let i = 0; i + 1 < bars.length; i++) {
        const next = bars[i + 1];
        if (next.t !== bars[i].t + BAR || next.t > now) continue;
        const why = says(name, c, bars, m, i);
        if (!why) continue;
        const price = next.o * (1 + COST), step = Math.max(p.range_pct / 3, 0.3) / 100;
        const s = spy.bars.filter((b) => b.t <= next.t).at(-1);
        const trade: Trade = {
          strategy: name, ticker: p.ticker, day: c.day, status: "open", bought_at: iso(next.t), buy_price: round(price),
          stop_price: round(price * (1 - step)), target_price: round(price * (1 + 2 * step)), why_bought: why,
          noticed_at: iso(now), minutes_late: Math.max(0, Math.round((now - next.t) / 60)),
          minutes_after_open: Math.round((next.t - c.start) / 60), change_pct: round(m[i].change, 2), volume_pace: round(m[i].pace, 2),
          vs_average_price_pct: round((bars[i].c / m[i].vwap - 1) * 100, 2), range_pct: round(p.range_pct, 2),
          spy_change_pct: s ? round((s.o / spy.prevClose - 1) * 100, 2) : null, spy_at_buy: s?.o ?? null, vix: market.vix,
        };
        out.push(follow(trade, bars, now, c.end, spy.bars));
        break;
      }
    }
  }
  return out;
}
