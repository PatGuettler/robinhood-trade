"""
One long daily history of stocks (dividends included) against 3-month T-bills, 1928 to today.

  Stocks   S&P 500 prices from Yahoo. Yahoo's index with dividends starts in 1988; before that each
           year's known dividends (research.datasets) are spread evenly over its trading days.
  T-bills  FRED TB3MS from 1934, yearly averages before that.
"""

from __future__ import annotations

import time
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from datetime import date

from fund import data
from research import datasets as D
from research import feeds as F


@dataclass
class Market:
    days: list[str]
    price: list[float]           # the S&P 500 number people quote
    stocks: list[float]          # growth of 1, dividends reinvested
    bills: list[float]           # growth of 1 in T-bills
    bill_rate: float             # latest yearly rate, percent

    def on_or_after(self, day: str) -> int:
        """May equal len(days) when `day` is still in the future."""
        return bisect_left(self.days, day)

    def upto(self, day: str) -> int:
        return bisect_right(self.days, day) - 1

    def growth(self, series: str, i: int, j: int) -> float:
        s = getattr(self, series)
        return (s[j] / s[i] - 1) * 100


def build(gspc: data.Series, total: data.Series, tbill: dict[str, float]) -> Market:
    days, px = gspc.days, gspc.close
    with_div = dict(zip(total.days, total.adj))
    count, year_end = Counter(d[:4] for d in days), {d[:4]: c for d, c in zip(days, px)}
    newest = max(tbill)
    stocks, bills = [1.0], [1.0]
    for i in range(1, len(days)):
        d, before, y = days[i], days[i - 1], int(days[i][:4])
        r = px[i] / px[i - 1]
        if d in with_div and before in with_div:
            r = with_div[d] / with_div[before]
        elif y in D.SP500_ANNUAL_TR and y < 1988 and str(y - 1) in year_end:
            yearly_dividends = (1 + D.SP500_ANNUAL_TR[y]) / (year_end[str(y)] / year_end[str(y - 1)])
            r *= yearly_dividends ** (1 / count[str(y)])
        rate = tbill.get(d[:7])
        if rate is None:
            rate = tbill[newest] if d[:7] > newest else D.TBILL_ANNUAL.get(y, 0.0) * 100
        gap = (date.fromisoformat(d) - date.fromisoformat(before)).days
        stocks.append(stocks[-1] * r)
        bills.append(bills[-1] * (1 + rate / 100) ** (gap / 365.25))
    return Market(days, px, stocks, bills, tbill[newest])


def _tbill() -> dict[str, float]:
    for attempt in range(4):                 # FRED drops connections now and then
        try:
            got = F._fetch_one_fred("TB3MS")
            if got:
                return got
        except Exception as e:  # noqa: BLE001 — retried, then raised below
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"FRED T-bill rates: {err}")


def check(gspc: data.Series, total: data.Series, days: int = 30) -> None:
    """
    One wrong price must never look like a crash. The S&P 500 comes as two separate series, with and without dividends, and their daily moves
    have never been more than 1.9 points apart since 1988. A bigger gap is a data error: stop, keep the last good answer and try again next run.
    """
    other = dict(zip(total.days, total.adj))
    for i in range(max(1, len(gspc.days) - days), len(gspc.days)):
        d, before = gspc.days[i], gspc.days[i - 1]
        if d in other and before in other and abs(gspc.close[i] / gspc.close[i - 1] - other[d] / other[before]) > 0.03:
            raise RuntimeError(f"S&P 500 prices for {d} do not agree with each other; nothing changed")


def load(last_day: str) -> Market:
    got = data.fetch(["^GSPC", "^SP500TR"], date(1927, 12, 1), last_day, strict=True)
    if len(got["^GSPC"].days) < 20000 or len(got["^SP500TR"].days) < 5000:
        raise RuntimeError("S&P 500 history came back incomplete")
    check(got["^GSPC"], got["^SP500TR"])
    return build(got["^GSPC"], got["^SP500TR"], _tbill())
