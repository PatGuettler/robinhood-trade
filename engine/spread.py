"""
The options account: one bet per try that the S&P 500 is higher a year from now. Pays about double or little or nothing. Tested: docs/ENGINE.md

It buys a call option close to today's price and sells one further up. The sale pays for part of the first option, and in return the gain stops at
the higher price. The higher price is the lowest one that turns the $10,000 into $20,000. Each try starts with a fresh $10,000 of pretend money.

Free feeds have no option quotes, so prices are ESTIMATED from the 1-year volatility index (Black-Scholes, with dearer low strikes).
Orders are decided after the close and filled at the next open.
"""

from __future__ import annotations

from datetime import date, timedelta
from math import exp, log, sqrt
from statistics import NormalDist

from fund.data import Series
from fund.options import third_friday

FUND, VOL, RATE = "SPY", "^VIX1Y", "^IRX"
NEED = {FUND, VOL, RATE}
START, GOAL = 10_000.0, 20_000.0
STRIKE_STEP, SHARES = 5, 100
VOL_CUT, SKEW, DIVIDENDS = 0.02, 0.30, 0.012  # the index averages all strikes, so the middle one is a bit cheaper; skew per unit of distance
COST = 0.005                                 # of each option's price, each way
NEAR = 0.03                                  # the first option starts within this much of today's price
STOP = 0.70                                  # sell when this much of the $10,000 is gone
SPARE = 0.03                                 # money kept free in case the open is dearer
_N = NormalDist().cdf


def new() -> dict:
    return {"last_day": None, "cash": START, "pos": None, "order": None, "why": "", "tries": [], "trades": []}


def symbol(p: dict) -> str:
    return f"{FUND} {p['expiry']} C{p['low']}/C{p['high']}"


def describe(p: dict) -> str:
    return f"S&P 500 options: gains from ${p['low']} up to ${p['high']}, until {p['expiry']}"


def call(spot: float, strike: float, years: float, vol: float, rate: float) -> float:
    if years <= 0:
        return max(spot - strike, 0.0)
    forward = spot * exp((rate - DIVIDENDS) * years)
    v = max(vol - VOL_CUT - SKEW * log(strike / forward) / sqrt(years), 0.06)
    d = (log(forward / strike) + v * v * years / 2) / (v * sqrt(years))
    return exp(-rate * years) * (forward * _N(d) - strike * _N(d - v * sqrt(years)))


def legs(p: dict, prices: dict[str, Series], day: str, when: str = "close") -> tuple[float, float]:
    s = prices[FUND]
    # At the open, the day's own closing volatility is not known yet
    known = day if when == "close" else s.days[s.upto(day) - 2]
    vol, rate = (prices[t].close[prices[t].upto(known) - 1] / 100 for t in (VOL, RATE))
    years = (date.fromisoformat(p["expiry"]) - date.fromisoformat(day)).days / 365
    spot = getattr(s, when)[s.at(day)]
    return call(spot, p["low"], years, vol, rate), call(spot, p["high"], years, vol, rate)


def to_buy(p, prices, day, when="close") -> float:
    a, b = legs(p, prices, day, when)
    return a - b + COST * (a + b)


def to_sell(p, prices, day, when="close") -> float:
    a, b = legs(p, prices, day, when)
    return min(max(a - b - COST * (a + b), 0.0), p["high"] - p["low"])


def pick(prices: dict[str, Series], day: str, cash: float) -> dict | None:
    """The last monthly expiry within a year, and the lowest upper price that can reach the goal."""
    limit = date.fromisoformat(day) + timedelta(365)
    expiry = third_friday(limit.year, limit.month)
    if expiry > limit:
        expiry = third_friday(*((limit.year - 1, 12) if limit.month == 1 else (limit.year, limit.month - 1)))
    s = prices[FUND]
    spot, lots = s.close[s.at(day)], []
    for low in range(int(spot * (1 - NEAR) / STRIKE_STEP + 1) * STRIKE_STEP, int(spot * (1 + NEAR)) + 1, STRIKE_STEP):
        for high in range(low + STRIKE_STEP, int(spot * 1.3), STRIKE_STEP):
            p = {"expiry": expiry.isoformat(), "low": low, "high": high}
            each = to_buy(p, prices, day) * SHARES
            n = int(cash * (1 - SPARE) / each)                    # whole contracts only
            if n and cash + n * ((high - low) * SHARES - each) >= GOAL:
                lots.append(p)
                break
    if lots:
        return min(lots, key=lambda p: (p["high"], p["low"]))
    return None


def value(b: dict, prices: dict[str, Series], day: str) -> float:
    """What it would have if everything were sold now."""
    return b["cash"] + (b["pos"]["n"] * SHARES * to_sell(b["pos"], prices, day) if b["pos"] else 0)


def stop_price(b: dict) -> float:
    """The price per share of the pair at which the stop loss sells."""
    return round(max(START * (1 - STOP) - b["cash"], 0) / (b["pos"]["n"] * SHARES), 2)


def _close(b: dict, day: str, price: float, why: str) -> None:
    p = b["pos"]
    b["cash"] += p["n"] * SHARES * price
    b["trades"].append({"day": day, "side": "SELL", "ticker": symbol(p), "name": describe(p), "price": round(price, 2), "amount": round(p["n"] * SHARES * price, 2),
                        "gain_pct": round((price / p["paid"] - 1) * 100, 2), "why": why})
    b["tries"].append({"start": p["bought"], "ended": day, "value": round(b["cash"], 2), "doubled": b["cash"] >= GOAL * 0.995})
    b["pos"], b["cash"] = None, START


def step(b: dict, prices: dict[str, Series], day: str) -> None:
    """Fills last night's order at `day`'s open, then settles options that end today."""
    o, b["order"] = b["order"], None
    if o and o["side"] == "BUY":
        p = {k: o[k] for k in ("expiry", "low", "high")}
        each = to_buy(p, prices, day, "open")
        n = int(b["cash"] / (each * SHARES))
        if n:
            b["cash"] -= n * SHARES * each
            b["pos"] = {**p, "n": n, "paid": round(each, 4), "bought": day, "why": o["why"]}
            b["trades"].append({"day": day, "side": "BUY", "ticker": symbol(p), "name": describe(p), "price": round(each, 2), "amount": round(n * SHARES * each, 2), "contracts": n, "why": o["why"]})
    elif o and b["pos"]:
        _close(b, day, to_sell(b["pos"], prices, day, "open"), o["why"])
    if b["pos"] and day >= b["pos"]["expiry"]:
        p, s = b["pos"], prices[FUND]
        spot = s.close[s.upto(p["expiry"]) - 1]
        got = min(max(spot - p["low"], 0.0), p["high"] - p["low"])
        _close(b, day, got, f"the options ended with the S&P 500 fund at ${spot:,.2f}")


def decide(b: dict, prices: dict[str, Series], day: str, shmita_cash: bool) -> None:
    b["last_day"], b["order"] = day, None
    if b["pos"]:
        if value(b, prices, day) >= GOAL:
            b["order"] = {"side": "SELL", "why": "the money doubled"}
        elif value(b, prices, day) <= START * (1 - STOP):
            b["order"] = {"side": "SELL", "why": f"stop loss: {STOP:.0%} of the money was gone"}
        elif shmita_cash:
            b["order"] = {"side": "SELL", "why": "the shmita plan says sell"}
        b["why"] = b["order"]["why"] if b["order"] else "waiting for the S&P 500 to rise"
    elif shmita_cash:
        b["why"] = "the shmita plan says to stay out"
    elif p := pick(prices, day, b["cash"]):
        spot = prices[FUND].close[prices[FUND].at(day)]
        b["why"] = f"stocks rise in most years. The money doubles if the S&P 500 fund gains {(p['high'] / spot - 1) * 100:.0f}% to ${p['high']}. If it ends under ${p['low']}{', which is above today' if p['low'] > spot else ''}, almost all of it is lost"
        b["order"] = {"side": "BUY", **p, "why": b["why"]}
    else:
        b["why"] = "options are too dear to double the money today"


def run(b: dict | None, prices: dict[str, Series], cal: list[str], shmita_cash: bool) -> dict:
    """Catches up on every day since it last ran. Without tonight's prices it waits for the next run."""
    b, today = b or new(), cal[-1]
    ready = all(prices.get(t) and prices[t].upto(today) and (date.fromisoformat(today) - date.fromisoformat(prices[t].days[prices[t].upto(today) - 1])).days <= 5 for t in NEED)
    if not ready:
        print("options account: prices are missing, so it waits")
        return b
    for d in [d for d in cal if b["last_day"] and d > b["last_day"]]:
        step(b, prices, d)
        b["last_day"] = d
    decide(b, prices, today, shmita_cash)
    b["trades"] = b["trades"][-200:]
    b["show"] = show(b, prices, today)
    return b


def show(b: dict, prices: dict[str, Series], day: str) -> dict:
    p, o, out = b["pos"], b["order"], []
    spot = round(prices[FUND].close[prices[FUND].at(day)], 2)
    if p:
        now = to_sell(p, prices, day)
        out = [{"ticker": symbol(p), "name": describe(p), "contracts": p["n"], "bought": p["bought"], "paid": round(p["paid"], 2), "price": round(now, 2), "value": round(p["n"] * SHARES * now, 2),
                "gain_pct": round((now / p["paid"] - 1) * 100, 2), "exit": f"the money doubles, the price falls to ${stop_price(b):,.2f}, or it ends on {p['expiry']}", "doubles_at": p["high"], "stop_price": stop_price(b), "even_at": round(p["low"] + p["paid"], 2), "zero_at": p["low"]}]
    buy = o and o["side"] == "BUY"
    return {"as_of": day, "value": round(value(b, prices, day), 2), "goal": GOAL, "from": START, "spot": spot, "why": b["why"], "holding": out, "tries": b["tries"], "history": b["trades"],
            "next": o and {"side": o["side"], "ticker": symbol(o if buy else p), "name": describe(o if buy else p), "price": round(to_buy(o, prices, day) if buy else to_sell(p, prices, day), 2), "why": o["why"],
                           "doubles_at": (o if buy else p)["high"], "zero_at": (o if buy else p)["low"], "expiry": (o if buy else p)["expiry"]}}
