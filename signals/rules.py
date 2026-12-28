"""
The two signals that can send a BUY or SELL email. Pure functions of past prices and the calendar.

  trend     At each month's end: SELL when the S&P 500 (with dividends) is 2%+ below its average of the
            last 10 month-ends, BUY when it is 2%+ above. In between, keep the last answer.
  calendar  The shmita plan. From July 1 before a shmita year until a year after it ends, checked at every close:
            SELL when the S&P 500 is 10%+ below its one-year high and under its 200-day average,
            BUY when it is 20%+ above its lowest close since the sale. Sells again if the signs come back.

Every signal is judged as if you traded at the close of the day AFTER the trend decision, or on the
first trading day on or after a calendar date.
"""

from __future__ import annotations

from collections import deque
from datetime import date, timedelta

from signals.market import Market

TREND_MONTHS = 10
TREND_BAND = 0.02
CALENDAR_SELL = (7, 1)                       # month, day the watch starts
# The usual definitions of a correction (10% down), a downtrend (200 days) and a new bull market (20% up).
# Nearly every nearby setting also worked (docs/SIGNALS.md), so these are not a lucky pick.
FALL, AVERAGE_DAYS, REBOUND = 0.10, 200, 0.20
HIGH_DAYS = 252
HEADS_UP_DAYS = {"SELL": (365, 90, 14), "BUY": (14,)}         # reminders before the watch starts and ends
NAMES = {"trend": "Trend alarm", "calendar": "Shmita plan"}


# ── Hebrew calendar ───────────────────────────────────────────────────────────

def _elapsed(y: int) -> int:
    months = (235 * y - 234) // 19
    day = 29 * months + (12084 + 13753 * months) // 25920
    return day + 1 if 3 * (day + 1) % 7 < 3 else day


def rosh_hashanah(y: int) -> date:
    """First day of Hebrew year `y`. Checked in the tests against the table in research.datasets."""
    a, b, c = _elapsed(y - 1), _elapsed(y), _elapsed(y + 1)
    return date.fromordinal(b - 1373427 + (2 if c - b == 356 else 1 if b - a == 382 else 0))


def hebrew_year(d: date) -> int:
    y = d.year + 3761
    return y if d >= rosh_hashanah(y) else y - 1


def next_shmita(d: date) -> int:
    """Hebrew year of the shmita year that is running or comes next."""
    y = hebrew_year(d)
    return y + (-y % 7)


def calendar_window(shmita: int) -> tuple[date, date]:
    """The old fixed dates (sell, buy back), kept to compare the plan with."""
    return date(rosh_hashanah(shmita).year, *CALENDAR_SELL), rosh_hashanah(shmita + 1)


# ── Signals: each returns its switches, oldest first ──────────────────────────

def month_ends(m: Market) -> list[int]:
    """Index of the last trading day of every finished month."""
    out = [i for i in range(len(m.days) - 1) if m.days[i][:7] != m.days[i + 1][:7]]
    last = date.fromisoformat(m.days[-1])
    nxt = last + timedelta(1)
    while nxt.weekday() > 4:
        nxt += timedelta(1)
    return out + [len(m.days) - 1] if nxt.month != last.month else out


def trend_readings(m: Market) -> list[dict]:
    """One row per month-end: how far stocks are from their average, and the answer from then on."""
    ends, state, out = month_ends(m), "stocks", []
    for k in range(TREND_MONTHS - 1, len(ends)):
        avg = sum(m.stocks[i] for i in ends[k + 1 - TREND_MONTHS:k + 1]) / TREND_MONTHS
        gap = m.stocks[ends[k]] / avg - 1
        state = "stocks" if gap > TREND_BAND else "cash" if gap < -TREND_BAND else state
        out.append({"i": ends[k], "day": m.days[ends[k]], "gap": gap, "state": state})
    return out


def trend_switches(m: Market) -> list[dict]:
    out, state = [], "stocks"
    for r in trend_readings(m):
        if r["state"] != state:
            state = r["state"]
            out.append({"signal": "trend", "side": "BUY" if state == "stocks" else "SELL", "decided": r["day"],
                        "i": r["i"] + 1})
    return out


def watch_window(shmita: int) -> tuple[date, date]:
    """(first day to act on warning signs, day everything is back in stocks)"""
    return date(rosh_hashanah(shmita).year, *CALENDAR_SELL), rosh_hashanah(shmita + 2)


def daily_lines(m: Market) -> dict:
    """For every day: the highest close of the last year, the 200-day average, and whether both say sell."""
    p, high, avg, top, total = m.price, [], [], deque(), 0.0
    for i, x in enumerate(p):
        while top and p[top[-1]] <= x:
            top.pop()
        top.append(i)
        if top[0] <= i - HIGH_DAYS:
            top.popleft()
        total += x - (p[i - AVERAGE_DAYS] if i >= AVERAGE_DAYS else 0)
        high.append(p[top[0]])
        avg.append(total / min(i + 1, AVERAGE_DAYS))
    return {"high": high, "avg": avg,
            "sell": [x <= h * (1 - FALL) and x < a and i >= AVERAGE_DAYS for i, (x, h, a) in enumerate(zip(p, high, avg))]}


def daily_trades(m: Market, lines: dict, start: str, end: str) -> list[tuple[int, int | None]]:
    """[(sell, buy back)] as day indexes, each at the close after the sign. `None` or len(days): not there yet."""
    n, out, i = len(m.days), [], m.on_or_after(start)
    stop = m.on_or_after(end)                               # first day on or after the end, or n
    while i < min(stop, n):
        if not lines["sell"][i]:
            i += 1
            continue
        sold, low, back = i + 1, float("inf"), None
        for k in range(sold, n):
            low = min(low, m.price[k])
            if k >= stop:
                back = k
            elif m.price[k] >= low * (1 + REBOUND):
                back = k + 1
            if back is not None:
                break
        out.append((sold, back))
        if back is None:
            break
        i = back
    return out


def calendar_switches(m: Market) -> list[dict]:
    out, lines = [], daily_lines(m)
    for y in range(next_shmita(date.fromisoformat(m.days[0])), hebrew_year(date.fromisoformat(m.days[-1])) + 8, 7):
        for sold, back in daily_trades(m, lines, *(d.isoformat() for d in watch_window(y))):
            for side, i in (("SELL", sold), ("BUY", back)):
                if i is not None:
                    out.append({"signal": "calendar", "side": side, "decided": m.days[min(i, len(m.days)) - 1], "i": i})
    return out


def switches(m: Market) -> dict[str, list[dict]]:
    return {"trend": trend_switches(m), "calendar": calendar_switches(m)}


def state_of(sw: list[dict]) -> str:
    return "cash" if sw and sw[-1]["side"] == "SELL" else "stocks"


def trend_lines(m: Market) -> dict:
    """The S&P 500 levels at which THIS month's close would mean SELL or BUY."""
    ends = [i for i in month_ends(m) if m.days[i][:7] < m.days[-1][:7]][1 - TREND_MONTHS:]
    past, n, now = sum(m.stocks[i] for i in ends), TREND_MONTHS, m.stocks[-1]
    level = lambda band: (1 + band) * past / (n - 1 - band) * m.price[-1] / now
    return {"sell_below": round(level(-TREND_BAND), 0), "buy_above": round(level(TREND_BAND), 0),
            "gap_pct": round((now / ((past + now) / n) - 1) * 100, 2)}


def next_calendar_event(today: date) -> dict:
    """The next day the shmita watch starts (SELL side) or ends (BUY side)."""
    y = next_shmita(today) - 7
    for shmita in (y, y + 7, y + 14):
        for side, day in zip(("SELL", "BUY"), watch_window(shmita)):
            if day > today:
                return {"side": side, "date": day.isoformat(), "days": (day - today).days, "shmita_year": shmita}
    raise AssertionError("unreachable")
