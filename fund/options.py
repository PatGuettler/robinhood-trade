"""
Option contracts, named like "QQQ 2027-03-19 C560", and an ESTIMATED price for them.

Free feeds with real option quotes need an account, so prices come from the
Black-Scholes formula, using the Nasdaq-100 volatility index (VXN). Trades then
pay 3% extra each way. Real quotes will differ.
"""

from __future__ import annotations

from datetime import date, timedelta
from math import exp, log, sqrt
from statistics import NormalDist

from fund import rules as R
from fund.data import Series

SHARES = 100
_N = NormalDist().cdf


def parse(symbol: str) -> tuple[str, date, float]:
    fund, expiry, strike = symbol.split(" ")
    return fund, date.fromisoformat(expiry), float(strike[1:])


def _d1(spot, strike, years, vxn, rate):
    m = log(strike / spot) / max(vxn * sqrt(years), 1e-6)
    iv = max(vxn * (R.OPTION_IV - R.OPTION_SKEW * m), 0.05)
    return (log(spot / strike) + (rate + iv * iv / 2) * years) / (iv * sqrt(years)), iv


def call_value(spot: float, strike: float, years: float, vxn: float, rate: float) -> float:
    if years <= 0:
        return max(spot - strike, 0.0)
    d1, iv = _d1(spot, strike, years, vxn, rate)
    return max(spot * _N(d1) - strike * exp(-rate * years) * _N(d1 - iv * sqrt(years)), spot - strike, 0.0)


def _market(prices: dict[str, Series], day: str, when: str) -> tuple[float, float, float] | None:
    q = prices[R.TREND_FUND]
    i = q.at(day)
    if i is None:
        return None
    last = lambda s, f: getattr(prices[s], f)[prices[s].upto(day) - 1] / 100
    return getattr(q, when)[i], last(R.VXN, when), last(R.RATE, "close")


def price(symbol: str, prices: dict[str, Series], day: str, when: str) -> float | None:
    """Dollars per contract at that day's open or close."""
    m = _market(prices, day, when)
    if not m:
        return None
    _, expiry, strike = parse(symbol)
    return call_value(m[0], strike, (expiry - date.fromisoformat(day)).days / 365, m[1], m[2]) * SHARES


def third_friday(y: int, m: int) -> date:
    d = date(y, m, 15)
    return d + timedelta(days=(4 - d.weekday()) % 7)


def choose(prices: dict[str, Series], day: str) -> str:
    today = date.fromisoformat(day)
    y, m = today.year, today.month
    while (third_friday(y, m) - today).days < R.OPTION_MIN_DAYS:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    expiry = third_friday(y, m)
    spot, vxn, rate = _market(prices, day, "close")
    years, step = (expiry - today).days / 365, R.OPTION_STRIKE_STEP if spot > 100 else 1.0
    strikes = [k * step for k in range(int(spot * 0.5 / step), int(spot / step) + 1)]
    best = min(strikes, key=lambda k: abs(_N(_d1(spot, k, years, vxn, rate)[0]) - R.OPTION_DELTA))
    return f"{R.TREND_FUND} {expiry.isoformat()} C{best:g}"


def describe(symbol: str) -> str:
    fund, expiry, strike = parse(symbol)
    return f"{fund} ${strike:g} call expiring {expiry:%b} {expiry.day}, {expiry.year}"
