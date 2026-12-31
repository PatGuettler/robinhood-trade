"""
The lead plan: the 10% swing. Watch 100 stocks that move a lot, buy one after it drops 10%, sell it 10% higher, then wait for the next drop.
Tested: docs/ENGINE.md

Orders are set after each close and stay fixed for the next day, so the day's real high and low show which ones filled. Nothing is decided with later prices.
"""

from __future__ import annotations

from datetime import date
from math import log, sqrt

from fund.data import Series

START = 100_000.0
WATCH, SLOTS = 100, 20                       # stocks watched, stocks owned at most (each gets an equal share of the money)
DROP, GAIN, STOP = 0.10, 0.10, 0.20
HIGH_DAYS, SWING_DAYS, HISTORY = 20, 60, 252
REFRESH = 21                                 # trading days between new watch lists
COST = 0.001                                 # each way
MIN_PRICE, GONE_AFTER, WAIT_DAYS = 5.0, 15, 6
ALWAYS = ("ARM",)                            # watched whatever its rank


def new() -> dict:
    return {"cash": START, "pos": {}, "last": {}, "watch": [], "since": REFRESH, "orders": [], "trades": [], "last_day": None, "started": None, "spy": START}


def _high(s: Series, i: int) -> float:
    """The day's high. A lone wild tick far outside the open and close is a data error, so it is capped."""
    return min(s.high[i], max(s.open[i], s.close[i]) * 1.3)


def _low(s: Series, i: int) -> float:
    return max(s.low[i], min(s.open[i], s.close[i]) * 0.7)


def swing(s: Series, i: int) -> float:
    return sqrt(sum(log(s.adj[k] / s.adj[k - 1]) ** 2 for k in range(i + 1 - SWING_DAYS, i + 1)) / SWING_DAYS)


def choose(prices: dict[str, Series], members, day: str) -> list[str]:
    """The stocks that moved most from day to day over the last 60 days."""
    moves = {}
    for t in {*members, *ALWAYS}:
        s = prices.get(t)
        i = s.at(day) if s else None
        if i is not None and i >= HISTORY and s.close[i] > MIN_PRICE:
            moves[t] = swing(s, i)
    first = [t for t in ALWAYS if t in moves]
    return first + [t for t in sorted(moves, key=lambda t: (-moves[t], t)) if t not in first][:WATCH - len(first)]


def buy_point(b: dict, t: str, s: Series, i: int) -> tuple[float, float]:
    """(buy price, the high it is measured from): 10% under the highest price of the last 20 days, or since the bot last sold it if that is more recent."""
    start, sold = max(0, i + 1 - HIGH_DAYS), b["last"].get(t)
    top = 0.0
    if sold and (k := s.upto(sold["day"])) > start:
        start, top = k - 1, sold["price"]
    top = max([top, *(_high(s, k) for k in range(start, i + 1))])
    return top * (1 - DROP), top


def value(b: dict) -> float:
    return b["cash"] + sum(p["shares"] * p["price"] for p in b["pos"].values())


def _sell(b: dict, t: str, day: str, price: float, why: str) -> None:
    p = b["pos"].pop(t)
    b["cash"] += p["shares"] * price * (1 - COST)
    b["last"][t] = {"price": price, "day": day}
    b["trades"].append({"day": day, "side": "SELL", "ticker": t, "price": round(price, 2), "amount": round(p["shares"] * price, 2), "gain_pct": round((price / p["paid"] - 1) * 100, 2), "why": why})


def step(b: dict, prices: dict[str, Series], day: str) -> None:
    """Fills last night's orders from `day`'s prices. A stock bought today can be sold tomorrow at the earliest."""
    share = value(b) / SLOTS
    for t, p in b["pos"].items():
        if t in prices:
            b["cash"] += p["shares"] * prices[t].divs.get(day, 0.0)
    for o in sorted(b["orders"], key=lambda o: o["side"] == "BUY"):              # sales first: they free the money
        t = o["ticker"]
        s = prices.get(t)
        i = s.at(day) if s else None
        if i is None:
            continue
        if o["side"] == "SELL" and o["limit"] is None:
            _sell(b, t, day, s.open[i], o["why"])
        elif o["side"] == "SELL" and _high(s, i) >= o["limit"]:
            _sell(b, t, day, max(o["limit"], s.open[i]), o["why"])
        elif o["side"] == "BUY" and _low(s, i) <= o["limit"] and b["cash"] >= share * 0.2:
            price, spend = min(o["limit"], s.open[i]), min(share, b["cash"])
            b["cash"] -= spend
            b["pos"][t] = {"shares": spend * (1 - COST) / price, "paid": price, "bought": day, "price": price, "missing": 0}
            b["trades"].append({"day": day, "side": "BUY", "ticker": t, "price": round(price, 2), "amount": round(spend, 2), "why": o["why"]})
    b["orders"] = []
    for t, p in list(b["pos"].items()):
        s = prices.get(t)
        i = s.at(day) if s else None
        if i is not None:
            p["price"], p["missing"] = s.close[i], 0
        else:
            p["missing"] += 1
            if p["missing"] >= GONE_AFTER:
                _sell(b, t, day, p["price"], "it stopped trading")
    s = prices.get("SPY")
    if s and (i := s.at(day)):
        b["spy"] *= s.adj[i] / s.adj[i - 1]
    b["last_day"], b["since"] = day, b["since"] + 1


def decide(b: dict, prices: dict[str, Series], members, day: str, shmita_cash: bool = False) -> None:
    """Sets the orders for the next trading day."""
    b["last_day"], b["orders"] = day, []
    if b["since"] >= REFRESH and members:
        b["watch"], b["since"] = choose(prices, members, day), 0
    leaving = 0
    for t, p in b["pos"].items():
        goal = p["paid"] * (1 + GAIN)
        if shmita_cash or p["price"] <= p["paid"] * (1 - STOP):
            leaving += 1
            b["orders"].append({"side": "SELL", "ticker": t, "limit": None, "why": "the shmita plan says sell" if shmita_cash else f"stop loss: it closed {(1 - p['price'] / p['paid']) * 100:.0f}% under the price paid"})
        else:
            b["orders"].append({"side": "SELL", "ticker": t, "limit": goal, "why": f"reached its {GAIN:.0%} gain"})
    b["points"] = {}
    for t in b["watch"]:
        s = prices.get(t)
        i = s.at(day) if s else None
        if t not in b["pos"] and i is not None and i >= HIGH_DAYS:
            limit, top = buy_point(b, t, s, i)
            b["points"][t] = {"limit": limit, "top": top, "price": s.close[i]}
    free = 0 if shmita_cash else SLOTS - len(b["pos"]) + leaving
    for t in sorted(b["points"], key=lambda t: (b["points"][t]["price"] / b["points"][t]["limit"], t))[:free]:
        x = b["points"][t]
        b["orders"].append({"side": "BUY", "ticker": t, "limit": x["limit"], "why": f"dropped at least {DROP:.0%} from its recent high of ${x['top']:,.2f}"})


def _splits(b: dict, prices: dict[str, Series], after: str, today: str) -> None:
    """Downloaded prices are already restated for splits, so what was saved before one is restated here."""
    for t in {*b["pos"], *b["last"], *(o["ticker"] for o in b["orders"])}:
        for d, ratio in (prices[t].splits.items() if t in prices else ()):
            if after < d <= today:
                if p := b["pos"].get(t):
                    p.update(shares=p["shares"] * ratio, paid=p["paid"] / ratio, price=p["price"] / ratio)
                if t in b["last"]:
                    b["last"][t]["price"] /= ratio
                for o in b["orders"]:
                    if o["ticker"] == t and o["limit"]:
                        o["limit"] /= ratio


def run(b: dict | None, prices: dict[str, Series], cal: list[str], members, names: dict[str, str], shmita_cash: bool) -> dict:
    """Catches up on every day since it last ran, then sets the next orders."""
    b, today = b or new(), cal[-1]
    need = {*b["pos"], *(o["ticker"] for o in b["orders"])}
    late = [t for t in need if t not in prices or prices[t].at(today) is None]
    if late and (date.fromisoformat(today) - date.fromisoformat(b["last_day"])).days < WAIT_DAYS:
        print(f"10% plan: no prices yet for {late}, so it waits")
        return b
    if b["last_day"]:
        _splits(b, prices, b["last_day"], today)
        for d in [d for d in cal if d > b["last_day"]]:
            step(b, prices, d)
            if d != today:
                decide(b, prices, members, d, shmita_cash)
    b["started"] = b["started"] or today
    decide(b, prices, members, today, shmita_cash)
    b["trades"] = b["trades"][-400:]
    b["last"] = {t: x for t, x in b["last"].items() if t in b["watch"] or t in b["pos"]}
    b["show"] = show(b, names, today)
    return b


def show(b: dict, names: dict[str, str], day: str) -> dict:
    r2, label = lambda x: round(x, 2), lambda t: names.get(t, "")
    selling = {o["ticker"]: o["why"] for o in b["orders"] if o["side"] == "SELL" and o["limit"] is None}
    buying = {o["ticker"] for o in b["orders"] if o["side"] == "BUY"}
    holding = [{"ticker": t, "name": label(t), "bought": p["bought"], "paid": r2(p["paid"]), "price": r2(p["price"]), "value": r2(p["shares"] * p["price"]), "gain_pct": round((p["price"] / p["paid"] - 1) * 100, 2),
                "take_profit": r2(p["paid"] * (1 + GAIN)), "sell_below": r2(p["paid"] * (1 - STOP)), "selling": selling.get(t),
                "exit": f"reaches ${p['paid'] * (1 + GAIN):,.2f} for a {GAIN:.0%} gain, or closes under ${p['paid'] * (1 - STOP):,.2f}"} for t, p in sorted(b["pos"].items(), key=lambda x: x[1]["paid"] / x[1]["price"])]
    watch = [{"ticker": t, "name": label(t), "price": r2(x["price"]), "high": r2(x["top"]), "buy_at": r2(x["limit"]), "away_pct": round(max(x["price"] / x["limit"] - 1, 0) * 100, 1), "order": t in buying,
              "take_profit": r2(min(x["limit"], x["price"]) * (1 + GAIN)), "sell_below": r2(min(x["limit"], x["price"]) * (1 - STOP))} for t, x in sorted(b["points"].items(), key=lambda x: (x[1]["price"] / x[1]["limit"], x[0]))]
    sold = [t for t in b["trades"] if t["side"] == "SELL"]
    return {"as_of": day, "since": b["started"], "from": START, "value": r2(value(b)), "spy_value": r2(b["spy"]), "cash": r2(b["cash"]), "slots": SLOTS, "each": r2(value(b) / SLOTS), "holding": holding, "watch": watch, "next_list_in": REFRESH - b["since"],
            "sales": len(sold), "wins": sum(t["gain_pct"] > 0 for t in sold), "history": [{**t, "name": label(t["ticker"])} for t in b["trades"]]}
