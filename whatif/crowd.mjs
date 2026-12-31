// The crowd bot's real rules on invented prices. Nobody can guess a crowd's mood, so three simple ones are tried.
import { readFileSync } from "node:fs";
import { follow } from "../supabase/functions/crowd/rules.ts";

const MOODS = { "Crowd that chases what rose": (m) => m > .03 ? "up" : m < -.06 ? "down" : "quiet", "Crowd that buys the dip": (m) => m < -.05 ? "up" : m > .12 ? "down" : "quiet", "Crowd that is always hopeful": () => "up" };
const { held: start, total, futures } = JSON.parse(readFileSync(0));

const run = ({ days, prices }, mood) => {
  const names = Object.keys(prices).filter((t) => t !== "SPY").sort(), values = [];
  let held = structuredClone(start), cash = total - held.reduce((a, h) => a + Number(h.amount_usd) + Number(h.profit_usd), 0);
  days.forEach((d, i) => {
    const sold = [], week = (t) => i > 5 ? prices[t][3][i - 1] / prices[t][3][i - 6] - 1 : 0;       // the mood only knows yesterday's close
    const rows = names.map((t, k) => ({ ticker: t, name: t, theme: "", mentions: 100 - (k * 7 + i * 3) % 50, buzz: 1, mood: mood(week(t)), mood_before: mood(week(t)), basis: "Reddit", places: ["Reddit", "Yahoo"] }));
    for (let k = 0; k < 4; k++) {                                                                     // four checks a day: open, low, high, close
      const quotes = new Map(names.map((t) => [t, { price: prices[t][k][i], prev: prices[t][k][i], usual: 1e9, open: true, days: [], stock: true, splits: [] }]));
      const a = follow({ held, cash, sold_today: sold }, rows, quotes, prices.SPY[k][i], Date.parse(`${d}T15:00:00Z`) + k * 5.4e6);
      for (const x of a.trades) if (x.status === "closed") sold.push(x.ticker);
      held = a.trades.filter((x) => x.status === "open"); cash = a.cash;
      if (cash < -1 || !Number.isFinite(a.total)) throw new Error(`bad money on ${d}: ${cash}`);
      if (k === 3) values.push(a.total);
    }
  });
  let high = total, fall = 0;
  for (const v of values) { high = Math.max(high, v); fall = Math.min(fall, v / high - 1); }
  return [(values.at(-1) / total - 1) * 100, fall * 100];
};
console.log(JSON.stringify(futures.map((f) => Object.fromEntries(Object.entries(MOODS).map(([k, m]) => [k, run(f, m)])))));
