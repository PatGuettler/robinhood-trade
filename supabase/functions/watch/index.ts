// The market watcher. A database timer wakes it every 5 minutes while the US market is open
// (supabase/migrations). It reads public prices, runs the pretend trades and saves what it saw.
//
// Each wake-up carries a one-time ticket the database just made. Without a fresh one nothing happens, so
// strangers who find this address can't start it and there is no password to store.
import { BAR, type Chart, INDEXES, parseChart, type Pick, step } from "./rules.ts";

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

async function chart(ticker: string, range: string): Promise<Chart | null> {
  for (let i = 0; i < 2; i++) {
    try {
      const r = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(ticker)}?interval=5m&range=${range}`, {
        headers: { "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) TradeBot-Paper/1.0" }, signal: AbortSignal.timeout(10_000),
      });
      if (r.ok) return parseChart(await r.json());
      await r.body?.cancel();
    } catch { /* try once more */ }
    await new Promise((ok) => setTimeout(ok, 1000));
  }
  return null;
}

async function charts(tickers: string[], range: string): Promise<Chart[]> {
  const queue = [...tickers], out: Chart[] = [];
  await Promise.all(Array.from({ length: 15 }, async () => {
    for (let t = queue.shift(); t; t = queue.shift()) {
      const c = await chart(t, range);
      if (c) out.push(c);
    }
  }));
  return out;
}

async function run(ticket: string) {
  const start = await db("watch_begin", { ticket });
  if (!start) return { status: 401, body: { error: "not allowed" } };
  const picks: Pick[] = start.watchlist;
  if (!picks.length) return { status: 200, body: { skipped: "no watchlist yet" } };
  await new Promise((ok) => setTimeout(ok, 8000)); // let the bar that just ended reach Yahoo

  const [spy, vix] = await Promise.all([chart("SPY", "1d"), chart("^VIX", "1d")]);
  if (!spy) throw new Error("no SPY prices");
  const now = Math.floor(Date.now() / 1000);
  const last = spy.bars.at(-1)!;
  if (last.t < spy.start || now > spy.end + 3 * 3600) return { status: 200, body: { skipped: "market closed" } }; // a holiday

  const held: string[] = start.trades.map((t: { ticker: string }) => t.ticker);
  const names = [...new Set([...picks.map((p) => p.ticker), ...held, ...INDEXES])];
  // Trades left open from an earlier day need that day's bars too.
  const old = start.trades.some((t: { day: string; status: string }) => t.status === "open" && t.day < spy.day);
  const got = await charts(names, old ? "5d" : "1d");
  const spyBars = got.find((c) => c.ticker === "SPY") ?? spy;
  const vixNow = vix?.bars.at(-1)?.c ?? null;
  const trades = step(got, picks, start.trades, { spy: spyBars, vix: vixNow }, now);

  const today = got.filter((c) => c.day === spy.day && c.prevClose);
  const move = (c: Chart) => (c.bars.at(-1)!.c / c.prevClose - 1) * 100;
  const done = now >= spy.end + BAR && !start.saved_today;
  const saved = await db("watch_save", {
    payload: {
      tick: {
        at: new Date(now * 1000).toISOString(), day: spy.day, spy: last.c, spy_change_pct: move(spy), vix: vixNow,
        stocks_up_pct: today.length ? today.filter((c) => move(c) > 0).length / today.length * 100 : null,
        watched: names.length, answered: got.length,
      },
      trades,
      bars: done ? today.map((c) => ({ day: c.day, ticker: c.ticker, prev_close: c.prevClose,
        bars: c.bars.filter((b) => b.t >= c.start && b.t < c.end)
          .map((b) => [(b.t - c.start) / 60, ...[b.o, b.h, b.l, b.c].map((x) => Number(x.toFixed(4))), b.v]) })) : [],
    },
  });
  return { status: 200, body: saved };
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
