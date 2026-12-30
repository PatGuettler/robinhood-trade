"""Pretend portfolios. Values follow dividend-adjusted prices, so splits and dividends need no special care."""

from __future__ import annotations

from fund.data import Series

COST = 0.001                                 # each buy and each sale of a stock or fund
MONEY = 10_000                               # each book starts with this much pretend money; books count in shares of it
EXIT = 0.20                                  # sell a pick this far under its highest close. Tested: docs/ENGINE.md
SWINGS, TARGET_DAYS = 1.5, 60                # take profit this many normal 3-month swings above the buy price


def target(swing_pct: float) -> float:
    """Growth at which to take profit. A stock that moves more each day gets a higher target."""
    return 1 + SWINGS * swing_pct / 100 * TARGET_DAYS ** 0.5


def ratio(s: Series | None, a: str, b: str, opening: bool = False) -> float:
    """Growth from the close of `a` to the close (or the open) of `b`. 1 if it did not trade."""
    if s is None or not s.days:
        return 1.0
    i, j = s.upto(a) - 1, s.upto(b) - 1
    if i < 0 or j <= i:
        return 1.0
    end = s.open[j] * s.adj[j] / s.close[j] if opening and s.days[j] == b else s.adj[j]
    return end / s.adj[i]


def quote(s: Series, day: str) -> float:
    return s.close[s.upto(day) - 1]


def step(book: dict, prices: dict[str, Series], prev: str, day: str) -> float:
    """
    Moves a portfolio one day on and returns its gain in percent. Orders were decided at `prev`'s close and are
    filled at `day`'s open: `want` is a whole new list after a review, `sell` only takes things out.
    `pos` remembers, for each holding, its growth since it was bought and the highest that got.
    """
    held, before = book["held"], sum(book["held"].values()) + book["cash"]
    pos, sell, want = book.setdefault("pos", {}), book.get("sell") or {}, book.get("want")
    trades = {t: ratio(prices.get(t), prev, day) for t in held}
    opens = {t: ratio(prices.get(t), prev, day, True) for t in held}
    ready = lambda t: prices.get(t) and prices[t].at(day) is not None

    def sold(t, why, value):
        p = pos.pop(t, None)
        book["trades"].append({"day": day, "side": "SELL", "ticker": t, "price": round(prices[t].open[prices[t].at(day)], 2) if ready(t) else None,
                               "gain_pct": round((p["now"] * opens[t] - 1) * 100, 2) if p else None, "why": why, "amount": round(value * MONEY, 2)})

    if want is not None:
        value = {t: v * opens[t] for t, v in held.items()}
        want = [t for t in want if ready(t)]
        total = sum(value.values()) + book["cash"]
        size = total / book["slots"]
        fee = sum(abs((size if t in want else 0) - value.get(t, 0)) for t in set(want) | set(value)) * COST
        size -= fee / book["slots"]
        for t in sorted(set(held) - set(want)):
            sold(t, sell.get(t, "no longer near the top"), value[t])
        for t in want:
            grown = ratio(prices[t], prev, day) / ratio(prices[t], prev, day, True)
            if t in held:
                pos.setdefault(t, {"now": 1.0, "top": 1.0, "bought": prev, "paid": quote(prices[t], prev)})
                pos[t]["now"] *= trades[t]
            else:
                paid = round(prices[t].open[prices[t].at(day)], 2)
                pos[t] = {"now": grown, "top": 1.0, "bought": day, "paid": paid}
                if goal := (book.get("targets") or {}).get(t):
                    pos[t]["target"] = goal
                book["trades"].append({"day": day, "side": "BUY", "ticker": t, "price": paid, "amount": round(size * MONEY, 2), "why": (book.get("reasons") or {}).get(t, "")})
            value[t] = size * grown
        book["cash"] = total - fee - size * len(want)
        book["held"] = {t: value[t] for t in want}
        book["want"], book["sell"] = None, {}
    else:
        gone = [t for t in sell if t in held and ready(t)]
        for t in gone:
            book["cash"] += held[t] * opens[t] * (1 - COST)
            sold(t, sell[t], held[t] * opens[t])
        book["held"] = {t: v * trades[t] for t, v in held.items() if t not in gone}
        book["sell"] = {t: why for t, why in sell.items() if t in book["held"]}
        for t in book["held"]:
            if t in pos:
                pos[t]["now"] *= trades[t]
    for p in pos.values():
        p["top"] = max(p["top"], p["now"])
    return ((sum(book["held"].values()) + book["cash"]) / before - 1) * 100


def exit_price(p: dict | None, price: float) -> float:
    """Sell when a day closes below this: EXIT under the highest close since it was bought."""
    return price * (p["top"] / p["now"] if p else 1) * (1 - EXIT)


def exits(book: dict) -> dict[str, str]:
    out = {t: f"fell {EXIT:.0%} from its high" for t, p in book.get("pos", {}).items() if p["now"] < p["top"] * (1 - EXIT)}
    return out | {t: f"reached its profit target of {(p['target'] - 1) * 100:+.0f}%" for t, p in book.get("pos", {}).items() if t not in out and p["now"] >= p.get("target", 1e9)}


def profit_price(p: dict | None, price: float, goal: float | None = None) -> float | None:
    """Take profit when a day closes at or above this. For a stock not bought yet, `goal` counts from today's price."""
    goal, now = (p.get("target"), p["now"]) if p else (goal, 1.0)
    return price * goal / now if goal else None


def choose(ranked: list[dict], held, slots: int) -> list[str]:
    """Keep what is still in the top 3x and above its average; fill the rest from the top."""
    good = [r["ticker"] for r in ranked if r["ok"]]
    keep = [r["ticker"] for r in ranked if r["ticker"] in held and r["ok"] and r["rank"] <= 3 * slots]
    return (keep + [t for t in good if t not in keep])[:slots]
