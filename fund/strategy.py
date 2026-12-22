"""Turns price history into target holdings. Pure functions: same prices in, same plan out."""

from __future__ import annotations

from fund import rules as R
from fund.data import Series


def rotation_table(prices: dict[str, Series], day: str) -> list[dict]:
    """Every rotation ETF with its momentum score and trend, best first."""
    rows = []
    for t in R.ROTATION_ETFS:
        s = prices.get(t)
        n = s.upto(day) if s else 0
        if n <= max(R.ROTATION_LOOKBACKS) or s.days[n - 1] != day:
            continue
        a = s.adj
        score = sum(a[n - 1] / a[n - 1 - k] - 1 for k in R.ROTATION_LOOKBACKS) / len(R.ROTATION_LOOKBACKS)
        trend = a[n - 1] / (sum(a[n - R.TREND_DAYS:n]) / R.TREND_DAYS) - 1
        rows.append({"ticker": t, "score": round(score, 6), "trend": round(trend, 6)})
    return sorted(rows, key=lambda r: (-r["score"], r["ticker"]))


def pick_rotation(table: list[dict]) -> dict[str, float]:
    if len(table) < R.ROTATION_HOLD:
        raise ValueError("not enough ETF data to decide")
    w: dict[str, float] = {}
    for r in table[:R.ROTATION_HOLD]:
        t = r["ticker"] if r["score"] > 0 and r["trend"] > 0 else R.SAFE
        w[t] = w.get(t, 0) + 1 / R.ROTATION_HOLD
    return w


def stock_table(prices: dict[str, Series], members, day: str) -> list[dict]:
    """Eligible S&P 500 stocks ranked by 12-month return, skipping the latest month."""
    rows = []
    for t in members:
        s = prices.get(t)
        n = s.upto(day) if s else 0
        if n <= R.STOCKS_LOOKBACK + 1 or s.days[n - 1] != day or s.close[n - 1] < R.STOCKS_MIN_PRICE:
            continue
        if sum(s.close[i] * s.volume[i] for i in range(n - 30, n)) / 30 < R.STOCKS_MIN_DOLLAR_VOLUME:
            continue
        a = s.adj
        if any(abs(a[i] / a[i - 1] - 1) > R.STOCKS_MAX_DAILY_JUMP for i in range(n - R.STOCKS_LOOKBACK, n)):
            continue
        rows.append({"ticker": t, "score": round(a[n - 1 - R.STOCKS_SKIP] / a[n - 1 - R.STOCKS_LOOKBACK] - 1, 6)})
    return sorted(rows, key=lambda r: (-r["score"], r["ticker"]))


def pick_stocks(table: list[dict], held) -> dict[str, float]:
    if len(table) < R.STOCKS_KEEP_RANK:
        raise ValueError("not enough stock data to decide")
    names = [r["ticker"] for r in table]
    keep = [t for t in names[:R.STOCKS_KEEP_RANK] if t in held][:R.STOCKS_HOLD]
    new = [t for t in names if t not in keep][:R.STOCKS_HOLD - len(keep)]
    return {t: 1 / R.STOCKS_HOLD for t in keep + new}
