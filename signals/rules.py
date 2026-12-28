"""
The two signals that can send a BUY or SELL email. Pure functions of past prices and the calendar.

  trend     At each month's end: SELL when the S&P 500 (with dividends) is 2%+ below its average of the
            last 10 month-ends, BUY when it is 2%+ above. In between, keep the last answer.
  calendar  SELL on July 1 before a shmita year starts, BUY when the shmita year ends.

Every signal is judged as if you traded at the close of the day AFTER the trend decision, or on the
first trading day on or after a calendar date.
"""

from __future__ import annotations

from datetime import date, timedelta

from signals.market import Market

TREND_MONTHS = 10
TREND_BAND = 0.02
CALENDAR_SELL = (7, 1)                       # month, day
HEADS_UP_DAYS = {"SELL": (365, 90, 14), "BUY": (90, 14)}      # reminders before each calendar date
NAMES = {"trend": "Trend alarm", "calendar": "Shmita calendar"}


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
    """(sell date, buy-back date)"""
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


def calendar_switches(m: Market) -> list[dict]:
    out, last = [], m.days[-1]
    y = next_shmita(date.fromisoformat(m.days[0]))
    while True:
        for side, day in zip(("SELL", "BUY"), calendar_window(y)):
            if day.isoformat() > last:
                return out
            out.append({"signal": "calendar", "side": side, "decided": day.isoformat(),
                        "i": m.on_or_after(day.isoformat())})
        y += 7


def sign_trade(m: Market, shmita: int, reads: list[dict] | None = None) -> tuple[int, int] | None:
    """
    The patient version of the calendar rule: inside the same window, sell only once the trend alarm says cash too,
    then stay out until the shmita year ends. (sell, buy back) indexes; None if the sign never came.
    """
    a, b = (m.on_or_after(d.isoformat()) for d in calendar_window(shmita))
    for r in reads or trend_readings(m):
        # `r` counts if it is the answer in force on July 1, or a later one before the buy-back date.
        nxt = month_after(r["day"])
        if r["state"] == "cash" and nxt >= calendar_window(shmita)[0].isoformat()[:7] and (r["i"] + 1 < b or b == len(m.days)):
            return max(a, r["i"] + 1), b
    return None


def month_after(day: str) -> str:
    y, mo = int(day[:4]), int(day[5:7])
    return f"{y + mo // 12}-{mo % 12 + 1:02d}"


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
    y = next_shmita(today)
    for shmita in (y, y + 7):
        for side, day in zip(("SELL", "BUY"), calendar_window(shmita)):
            if day > today:
                return {"side": side, "date": day.isoformat(), "days": (day - today).days, "shmita_year": shmita}
    raise AssertionError("unreachable")
