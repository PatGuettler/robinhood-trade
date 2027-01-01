"""
Prices in, orders out. Pure functions, so an audit can repeat every decision:
  signals()  measures the market from prices up to and including `day`
  orders()   turns those signals and the current holdings into trades
"""

from __future__ import annotations

from datetime import date
from math import sqrt

from fund import options
from fund import rules as R
from fund.data import Series


def _above_average(s: Series, day: str, n: int) -> tuple[bool, float]:
    i = s.at(day)
    if i is None:
        raise ValueError(f"no price for {day}")
    if i + 1 < n:
        return False, 0.0
    gap = s.adj[i] / (sum(s.adj[i + 1 - n:i + 1]) / n) - 1
    return gap > 0, round(gap, 5)


def wobble(s: Series, day: str) -> float:
    """How much a fund swings lately: the last 20 daily moves as a yearly pace."""
    i = s.at(day)
    moves = [s.adj[k] / s.adj[k - 1] - 1 for k in range(max(1, i + 1 - R.WOBBLE_DAYS), i + 1)]
    return round(sqrt(sum(m * m for m in moves) / max(len(moves), 1) * 252), 4)


def market_readings(prices: dict[str, Series], day: str) -> dict[str, dict]:
    """How strong each market for idle money is. `exit`: today's price of its 200-day average."""
    out = {}
    for t in R.REST_FUNDS:
        s = prices.get(t)
        i = s.at(day) if s else None
        if i is None or i < max(R.REST_LOOKS):
            continue
        _, gap = _above_average(s, day, R.TREND_DAYS)
        out[t] = {"strength": round(sum(s.adj[i] / s.adj[i - n] - 1 for n in R.REST_LOOKS) / len(R.REST_LOOKS), 5), "vs_average": gap, "exit": round(s.close[i] / (1 + gap), 2)}
    return out


def strongest(readings: dict[str, dict]) -> list[str]:
    rising = [t for t, r in readings.items() if r["vs_average"] > 0 and r["strength"] > 0]
    return sorted(rising, key=lambda t: (-readings[t]["strength"], t))[:R.REST_TOP]


def breakouts(prices: dict[str, Series], members, day: str) -> list[dict]:
    out = []
    for t in members:
        s = prices.get(t)
        i = s.at(day) if s else None
        if i is None or i < 31 or s.open[i] / s.close[i - 1] - 1 <= R.BREAKOUT_GAP or \
                s.close[i] / s.close[i - 1] - 1 <= R.BREAKOUT_GAIN or s.close[i] < R.BREAKOUT_MIN_PRICE:
            continue
        dollars = [s.close[k] * s.volume[k] for k in range(i - 30, i)]
        avg = sum(dollars) / 30
        if avg < R.BREAKOUT_MIN_DOLLAR_VOLUME or s.close[i] * s.volume[i] < R.BREAKOUT_VOLUME * avg:
            continue
        out.append({"ticker": t, "gap": round(s.open[i] / s.close[i - 1] - 1, 4),
                    "gain": round(s.close[i] / s.close[i - 1] - 1, 4), "volume": round(s.close[i] * s.volume[i] / avg, 2)})
    return sorted(out, key=lambda r: (-r["volume"], r["ticker"]))


def signals(prices: dict[str, Series], members, day: str, was_up: bool = False) -> dict:
    """`was_up`: whether the Nasdaq trend was on at the last decision. It needs a 2% move past the average to change."""
    _, trend = _above_average(prices[R.TREND_FUND], day, R.TREND_DAYS)
    up = trend > (-R.TREND_BUFFER if was_up else R.TREND_BUFFER)
    vix, vix3 = (prices[s].at(day) if s in prices else None for s in (R.VIX, R.VIX3M))
    if vix is None or vix3 is None:
        raise ValueError(f"no volatility index for {day}")
    v = round(prices[R.VIX].close[vix] / prices[R.VIX3M].close[vix3], 4)
    btc = prices.get(R.SWITCHES["bitcoin"])
    b_up, b = _above_average(btc, day, R.BITCOIN_DAYS) if btc and btc.at(day) is not None else (False, 0.0)
    svxy = prices.get(R.SWITCHES["volatility"])
    swings = wobble(prices[R.TREND_FUND], day)
    return {"nasdaq_swings": swings, "turbo_size": round(min(1.0, R.TURBO_WOBBLE / max(swings, 0.01)), 2),
            "on": {"turbo": up, "volatility": bool(v < 1 and svxy and svxy.at(day) is not None), "bitcoin": b_up},
            "nasdaq_was_up": was_up, "nasdaq_vs_200day": trend, "vix_vs_3month": v, "bitcoin_vs_50day": b,
            "option": options.choose(prices, day) if up else None, "breakouts": breakouts(prices, members, day)}


def orders(sig: dict, held: dict[str, dict[str, int]], day: str) -> list[dict]:
    """`held` maps sleeve -> {ticker: trading days held}. An order with `part` is for that part of the holding (sell) or of the bet's money (buy)."""
    out = []

    def add(sleeve, side, ticker, why, **part):
        out.append({"sleeve": sleeve, "side": side, "ticker": ticker, "why": why, **part})

    pct = lambda x: f"{abs(x):.1%} {'above' if x > 0 else 'below'}"
    why = {"turbo": f"Nasdaq-100 is {pct(sig['nasdaq_vs_200day'])} its 200-day average",
           "volatility": "Market is calm: near-term fear is below longer-term fear" if sig["on"]["volatility"]
           else "Near-term fear has jumped above longer-term fear",
           "bitcoin": f"Bitcoin fund is {pct(sig['bitcoin_vs_50day'])} its 50-day average"}
    for sleeve, fund in R.SWITCHES.items():
        if sig["on"][sleeve] and fund not in held[sleeve]:
            part = {"part": sig["turbo_size"]} if sleeve == "turbo" and sig["turbo_size"] < 1 else {}
            add(sleeve, "BUY", fund, why[sleeve] + (f". Swings are big, so only {part['part']:.0%} of this bet's money" if part else ""), **part)
        elif not sig["on"][sleeve] and fund in held[sleeve]:
            add(sleeve, "SELL", fund, why[sleeve])

    waiting = set(sig.get("waiting", []))
    out = [o for o in out if not (o["side"] == "BUY" and o["sleeve"] in waiting)]
    leaving = {(o["sleeve"], o["ticker"]) for o in out}
    cut = {}
    for sleeve, levels in sig.get("exits", {}).items():
        for t, x in levels.items():
            if x["price"] <= x["stop"]:
                cut[(sleeve, t)] = f"Stop loss: closed at ${x['price']:,.2f}, under ${x['stop']:,.2f}"
            elif x["profit"] and x["price"] >= x["profit"]:
                cut[(sleeve, t)] = f"Took profit: closed at ${x['price']:,.2f}, over ${x['profit']:,.2f}"
    for sleeve, fund in R.SWITCHES.items():
        if (sleeve, fund) in cut and (sleeve, fund) not in leaving:
            add(sleeve, "SELL", fund, cut[(sleeve, fund)])
    fund, size, now = R.SWITCHES["turbo"], sig["turbo_size"], sig.get("turbo_now", 0)
    if fund in held["turbo"] and not any(o["ticker"] == fund for o in out) and abs(size - now) > R.TURBO_STEP:
        text = f"The Nasdaq-100 is swinging at a {sig['nasdaq_swings']:.0%} yearly pace: {'less' if size < now else 'more'} in this bet, {size:.0%} of its money instead of {now:.0%}"
        add("turbo", *(("SELL", fund, text) if size < now else ("BUY", fund, text)), part=round(1 - size / now if size < now else size - now, 4))

    keep = False
    for o in held["options"]:
        left = (options.parse(o)[1] - date.fromisoformat(day)).days
        if not sig["option"]:
            add("options", "SELL", o, why["turbo"])
        elif left <= R.OPTION_EXIT_DAYS:
            add("options", "SELL", o, f"Only {left} days left; swapping for a later one")
        elif ("options", o) in cut:
            add("options", "SELL", o, cut[("options", o)])
            waiting.add("options")
        else:
            keep = True
    if sig["option"] and not keep and "options" not in waiting:
        add("options", "BUY", sig["option"], why["turbo"])

    stocks = dict(held["breakouts"])
    for t, n in sorted(held["breakouts"].items()):
        if n >= R.BREAKOUT_HOLD_DAYS:
            add("breakouts", "SELL", t, f"Held {n} trading days")
            del stocks[t]
        elif ("breakouts", t) in cut:
            add("breakouts", "SELL", t, cut[("breakouts", t)])
            del stocks[t]
    for b in sig["breakouts"]:
        if len(stocks) < R.BREAKOUT_SLOTS and b["ticker"] not in held["breakouts"]:
            add("breakouts", "BUY", b["ticker"],
                f"Jumped {b['gain']:.0%} on {b['volume']:.0f}x normal trading")
            stocks[b["ticker"]] = 0
    buying = {o["sleeve"] for o in out if o["side"] == "BUY" and o["sleeve"] != "breakouts"}
    # Idle money comes last, so it only gets what the other orders leave. `quiet` orders are not worth an email.
    readings = sig.get("markets", {})
    best = strongest(readings)
    basket = best + [R.PARK] * (len(best) < R.REST_TOP)
    for sleeve in R.SLEEVES:                         # a fixed order: saved plans are read back sorted by name
        have, idle = sig.get("parked", {}).get(sleeve, []), sleeve in sig.get("idle", [])
        gone = [t for t in have if t not in basket]
        for t in gone:
            add(sleeve, "SELL", t, "Its money moves into rising markets" if t == R.PARK else "It closed below its 200-day average" if readings.get(t, {}).get("vs_average", 0) <= 0
                else "Other markets are stronger now", **({"quiet": True} if t == R.PARK else {}))
        for t in basket if sleeve not in buying and (have or idle) else []:
            if t == R.PARK and (idle or gone):
                add(sleeve, "BUY", t, "Idle cash earns interest in T-bills: fewer than three markets are rising", quiet=True)
            elif t != R.PARK and (t not in have or idle or gone):
                r = readings[t]
                add(sleeve, "BUY", t, f"One of the strongest rising markets: {r['strength']:+.0%} on average over 3, 6 and 12 months. Sells if a weekly check finds it below ${r['exit']:,.2f}, or three others stronger",
                    **({"quiet": True} if t in have else {}))
    return out
