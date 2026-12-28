"""Pretend portfolios. Values follow dividend-adjusted prices, so splits and dividends need no special care."""

from __future__ import annotations

from fund.data import Series

COST = 0.001                                 # each buy and each sale of a stock or fund


def ratio(s: Series | None, a: str, b: str, opening: bool = False) -> float:
    """Growth from the close of `a` to the close (or the open) of `b`. 1 if it did not trade."""
    if s is None or not s.days:
        return 1.0
    i, j = s.upto(a) - 1, s.upto(b) - 1
    if i < 0 or j <= i:
        return 1.0
    end = s.open[j] * s.adj[j] / s.close[j] if opening and s.days[j] == b else s.adj[j]
    return end / s.adj[i]


def step(book: dict, prices: dict[str, Series], prev: str, day: str) -> float:
    """
    Moves a portfolio one day on and returns its gain in percent. Orders in `book["want"]` were decided at
    `prev`'s close and are filled at `day`'s open.
    """
    held, before = book["held"], sum(book["held"].values()) + book["cash"]
    if book.get("want") is not None:
        held = {t: v * ratio(prices.get(t), prev, day, True) for t, v in held.items()}
        want = [t for t in book["want"] if prices.get(t) and prices[t].at(day) is not None]
        total = sum(held.values()) + book["cash"]
        size = total / book["slots"]
        traded = sum(abs((size if t in want else 0) - held.get(t, 0)) for t in set(want) | set(held))
        for t in set(held) - set(want):
            book["trades"].append({"day": day, "side": "SELL", "ticker": t})
        for t in want:
            if t not in held:
                book["trades"].append({"day": day, "side": "BUY", "ticker": t})
        fee = traded * COST
        size -= fee / book["slots"]
        rest = lambda t: ratio(prices[t], prev, day) / ratio(prices[t], prev, day, True)
        book["cash"] = total - fee - size * len(want)
        book["held"] = {t: size * rest(t) for t in want}
        book["want"] = None
    else:
        book["held"] = {t: v * ratio(prices.get(t), prev, day) for t, v in held.items()}
    return ((sum(book["held"].values()) + book["cash"]) / before - 1) * 100


def choose(ranked: list[dict], held, slots: int) -> list[str]:
    """Keep what is still in the top 3x and above its average; fill the rest from the top."""
    good = [r["ticker"] for r in ranked if r["ok"]]
    keep = [r["ticker"] for r in ranked if r["ticker"] in held and r["ok"] and r["rank"] <= 3 * slots]
    return (keep + [t for t in good if t not in keep])[:slots]
