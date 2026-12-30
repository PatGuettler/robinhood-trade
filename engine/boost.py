"""
The main money's goal: double within a year. High risk on purpose, pretend money only. Tested: docs/ENGINE.md

Once a month it picks the strongest of three markets over the past 3 months and holds a fund that moves 3 times as much each day.
It goes to T-bills while that market is under its 200-day average, while the shmita plan says sell, and once the goal is reached.
Every order is decided after the close and filled at the next open.
"""

from __future__ import annotations

from datetime import date, timedelta

from engine import book
from fund.data import Series

CASH = "BIL"
MARKETS = {"SPY": ("UPRO", "S&P 500"), "QQQ": ("TQQQ", "Nasdaq"), "SMH": ("SOXL", "Computer chips")}      # market: (3x fund, name)
NAMES = {**{f: f"3x {n} fund" for f, n in MARKETS.values()}, CASH: "T-bills"}
NEED = {*MARKETS, *NAMES}
STRONG_DAYS, AVERAGE_DAYS = 63, 200
TIMES, YEAR = 2, 365


def new(value: float, day: str) -> dict:
    return {"book": {"held": {}, "cash": value / book.MONEY, "want": None, "slots": 1, "trades": []}, "month": "", "pick": "", "why": "",
            "goal": goal(value, day), "goals": []}


def goal(value: float, day: str) -> dict:
    return {"start": day, "from": round(value, 2), "target": round(value * TIMES, 2), "by": (date.fromisoformat(day) + timedelta(YEAR)).isoformat(), "reached": ""}


def read(prices: dict[str, Series], today: str) -> list[dict]:
    """Each market's 3-month gain and distance from its 200-day average, strongest first. Uses closes up to `today` only."""
    out = []
    for t, (fund, name) in MARKETS.items():
        s = prices[t]
        i = s.upto(today)                                          # number of days up to and including today
        px = s.adj[:i]
        if len(px) <= AVERAGE_DAYS:
            raise RuntimeError(f"not enough history for {t}")
        avg = sum(px[-AVERAGE_DAYS:]) / AVERAGE_DAYS
        out.append({"market": t, "fund": fund, "name": name, "gain_pct": round((px[-1] / px[-1 - STRONG_DAYS] - 1) * 100, 2),
                    "above_pct": round((px[-1] / avg - 1) * 100, 2), "sell_below": round(s.close[i - 1] * avg / px[-1], 2), "price": round(s.close[i - 1], 2)})
    return sorted(out, key=lambda r: -r["gain_pct"])


def decide(b: dict, prices: dict[str, Series], today: str, value: float, shmita_cash: bool) -> list[dict]:
    """Sets tomorrow's order. Returns what it saw."""
    seen, g, bk = read(prices, today), b["goal"], b["book"]
    if not g["reached"] and value >= g["target"]:
        g["reached"] = today
    if today >= g["by"]:                                           # the year is over: note how it went and start again
        b["goals"].append({**g, "ended": today, "value": round(value, 2)})
        b["goal"] = g = goal(value, today)
    if b["month"] != today[:7]:
        b["month"], b["pick"] = today[:7], seen[0]["market"]
    m = next(r for r in seen if r["market"] == b["pick"])
    if g["reached"]:
        want, why = CASH, "the money doubled, so it is kept safe until the year is over"
    elif shmita_cash:
        want, why = CASH, "the shmita plan says sell"
    elif m["above_pct"] <= 0:
        want, why = CASH, f"{m['name']} fell under its 200-day average"
    else:
        want, why = m["fund"], f"{m['name']} was the strongest market of the past 3 months and is above its 200-day average"
    b["why"] = why
    if set(bk["held"]) == {want}:
        bk["want"], bk["sell"] = None, {}
    else:
        bk["want"], bk["sell"] = [want], {t: why for t in bk["held"]}
    return seen


def step(b: dict, prices: dict[str, Series], prev: str, day: str) -> float:
    n, why = len(b["book"]["trades"]), b["why"]
    got = book.step(b["book"], prices, prev, day)
    for t in b["book"]["trades"][n:]:
        t["why"] = why
    b["book"]["trades"] = b["book"]["trades"][-200:]
    return got


def show(b: dict, prices: dict[str, Series], today: str, value: float, share: float, seen: list[dict]) -> dict:
    """For the site and the email."""
    bk, m = b["book"], next(r for r in seen if r["market"] == b["pick"])
    price = lambda t: round(book.quote(prices[t], today), 2)
    total = sum(bk["held"].values()) + bk["cash"]
    holding = [{"ticker": t, "name": NAMES[t], "price": price(t), "bought": bk["pos"][t]["bought"], "paid": bk["pos"][t]["paid"],
                "gain_pct": round((bk["pos"][t]["now"] - 1) * 100, 2),
                "take_profit": None if t == CASH else round(price(t) * b["goal"]["target"] / value, 2), "value": round(value * share * v / total, 2)} for t, v in bk["held"].items()]
    want = (bk["want"] or [None])[0]
    return {"goal": b["goal"], "goals": b["goals"], "why": b["why"], "pick": m, "seen": seen, "holding": holding,
            "next": want and {"buy": {"ticker": want, "name": NAMES[want], "price": price(want)}, "sell": [h["ticker"] for h in holding], "why": b["why"]},
            "history": [{**t, "name": NAMES[t["ticker"]]} for t in bk["trades"]]}
