"""
Other signs like the shmita: well-known calendar patterns and money signs, all tested the same way.

Each sign says when to be out of stocks and in T-bills. Rules are the textbook ones, written down before
looking at results. A sign that is read from data is acted on at the close of the day after it was
published. Economic figures are today's revised ones, which flatters them a little. See docs/MOVERS.md.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np

from fund import data
from research import feeds as F
from signals import rules as R
from signals.market import Market
from signals.study import SWITCH_COST

# FRED series and how many days after the start of its month each figure is certainly out
SERIES = {"GS10": 32, "TB3MS": 32, "FEDFUNDS": 32, "BAA": 32, "AAA": 32, "UNRATE": 40, "CPIAUCSL": 46, "WTISPLC": 45, "PERMIT": 50,
          "INDPRO": 48, "M2SL": 57, "ICSA": 38, "UMCSENT": 32}
START = "1929-01-01"
LUCK = 0.05
HELD, MIXED, FAILED = "held up", "mixed", "failed"
FULL_MOON, MOON = date(2000, 1, 21).toordinal() + 0.2, 29.53059
PROPERTY_TOP, PROPERTY_YEARS = date(2007, 10, 9).toordinal(), 18.6
WINDOWS = ("1930", "1960", "1990", "2007")


def load_series() -> dict[str, dict[str, float]]:
    def one(s):
        for attempt in range(4):
            try:
                got = F._fetch_one_fred(s)
                if len(got) > 300:
                    return s, got
            except Exception as e:  # noqa: BLE001: retried, then raised below
                print(s, e)
            time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"no data for {s}")
    with ThreadPoolExecutor(max_workers=4) as ex:
        return dict(ex.map(one, SERIES))


# ── Calendar signs: is this day one to be out? ────────────────────────────────

def september(d: date) -> bool:
    return d.month == 9


def election_summer(d: date) -> bool:
    """May to September of the year between two presidential elections (2026, 2030...)"""
    return d.year % 4 == 2 and 5 <= d.month <= 9


def holy_days(d: date) -> bool:
    return 0 <= (d - R.rosh_hashanah(d.year + 3761)).days <= 9


def early_term(d: date) -> bool:
    """The first 21 months after a presidential inauguration year begins"""
    return d.year % 4 == 1 or (d.year % 4 == 2 and d.month <= 9)


CALENDAR = {
    "september": ("Skip September", "Out for September, every year", september),
    "summer": ("Skip the midterm summer", "Out May to September of midterm election years", election_summer),
    "holy": ("Sell Rosh Hashanah, buy Yom Kippur", "An old Wall Street saying. Out for those 10 days", holy_days),
    "may": ("Sell in May", "Out from May to October", lambda d: 5 <= d.month <= 10),
    "term": ("Early presidential term", "Out for the first 21 months of a president's term", early_term),
    "decade": ("Start of a decade", "Out in years ending in 0, 1 or 2", lambda d: d.year % 10 <= 2),
    "moon": ("Full moon", "Out the week around each full moon", lambda d: abs((d.toordinal() - FULL_MOON + MOON / 2) % MOON - MOON / 2) <= 3.7),
    "property": ("18.6-year property cycle", "Out for 2 years after each top, counted back from 2007",
                 lambda d: any(0 < d.toordinal() - PROPERTY_TOP - k * PROPERTY_YEARS * 365.25 <= 730 for k in range(-5, 3)))}


def shmita_watch(d: date) -> bool:
    h = R.next_shmita(d)
    return any(a <= d < b for a, b in (R.watch_window(h), R.watch_window(h - 7)))


# Risky windows. Inside one, the shmita plan's own warning signs say when to sell and buy back.
WINDOWED = {"term_signs": ("Warning signs early in a president's term", "Shmita plan's signs, in a term's first 21 months", early_term),
            "double": ("Shmita and a new term together", "The same signs, only when both windows are open", lambda d: early_term(d) and shmita_watch(d))}


def next_change(fn, today: date) -> dict:
    """When a calendar sign next turns on, or off if it is on."""
    on, d = fn(today), today
    for _ in range(366 * 25):
        d += timedelta(1)
        if fn(d) != on:
            return {"on": not on, "date": d.isoformat()}
    raise AssertionError("unreachable")


# ── Signs read from data ──────────────────────────────────────────────────────

def _lag(v, k):
    return np.r_[np.full(k, np.nan), v[:-k]]


def _avg(v, k):
    c = np.cumsum(np.r_[0.0, v])
    return np.r_[np.full(k - 1, np.nan), (c[k:] - c[:-k]) / k]


def _when(flag, *needs):
    """1 / 0, and unknown where an input is missing."""
    out = np.asarray(flag, float)
    for x in needs:
        out = np.where(np.isnan(x), np.nan, out)
    return out


def signs(m: Market, fred: dict[str, dict[str, float]]) -> dict[str, dict]:
    """{id: {name, what, out (for the return INTO each day), now}}. NaN before its data starts."""
    n, days = len(m.days), [date.fromisoformat(d) for d in m.days]
    o, p = np.array([d.toordinal() for d in days]), np.array(m.price)
    tomorrow = days[-1] + timedelta(1)
    out: dict[str, dict] = {}

    def add(key, name, what, at_close):
        """`at_close[i]` is known at the close of day i, traded a day later."""
        out[key] = {"name": name, "what": what, "out": np.r_[np.full(2, np.nan), at_close[:-2]], "now": bool(at_close[-1] == 1)}

    for key, (name, what, fn) in CALENDAR.items():
        out[key] = {"name": name, "what": what, "out": np.array([float(fn(d)) for d in days]), "now": fn(tomorrow), "next": next_change(fn, tomorrow)}
    for key, sw, name, what in (("shmita", R.calendar_switches(m), "Shmita plan", "Warning signs around a shmita year"),
                                ("trend", R.trend_switches(m), "Trend alarm", "S&P 500 below its 10-month average")):
        x = np.zeros(n)
        for s in sw:
            x[s["i"] + 1:] = s["side"] == "SELL"
        out[key] = {"name": name, "what": what, "out": x, "now": R.state_of(sw) == "cash"}
    lines = R.daily_lines(m)
    for key, (name, what, fn) in WINDOWED.items():
        x, on = np.zeros(n), [fn(d) for d in days] + [fn(tomorrow)]
        opens = [i for i in range(n) if on[i] and (i == 0 or not on[i - 1])]
        for i in opens:
            stop = next((k for k in range(i, n + 1) if not on[k]), n)
            for a, b in R.daily_trades(m, lines, m.days[i], m.days[stop] if stop < n else "9999"):
                x[a + 1:n if b is None else b + 1] = 1
        out[key] = {"name": name, "what": what, "out": x, "now": bool(x[-1] == 1 and on[-1]), "next": {**next_change(fn, tomorrow), "watch": True}}
    ends: dict[str, float] = {d[:7]: x for d, x in zip(m.days, m.price)}
    out["january"] = {"name": "After a bad January", "what": "Out until New Year if January fell",
                      "out": np.array([float(d.month > 1 and ends.get(f"{d.year}-01", 1e9) < ends.get(f"{d.year - 1}-12", 0)) for d in days]),
                      "now": tomorrow.month > 1 and ends.get(f"{tomorrow.year}-01", 1e9) < ends.get(f"{tomorrow.year - 1}-12", 0)}

    def series(s):
        got = sorted(fred[s].items())
        return np.array([date(int(k[:4]), int(k[5:]), 1).toordinal() + SERIES[s] for k, _ in got]), np.array([v for _, v in got])

    def spread(t):
        i = np.searchsorted(t, o, side="right") - 1
        return lambda flag: np.where(i >= 0, np.asarray(flag, float)[np.maximum(i, 0)], np.nan)

    def macro(key, s, name, what, fn):
        t, v = series(s)
        add(key, name, what, spread(t)(fn(v)))

    year = lambda v: v / _lag(v, 12) - 1
    both = {k: v for k, v in fred["TB3MS"].items() if k in fred["GS10"]}
    t, ten = series("GS10")
    gap = ten[-len(both):] - np.array([both[k] for k in sorted(both)])
    t = t[-len(both):]
    add("curve", "Upside-down interest rates", "10-year bonds pay less than T-bills", spread(t)(gap < 0))
    after = np.zeros(len(gap))
    for k in range(1, len(gap)):
        if gap[k] >= 0 > gap[k - 1]:
            after[k:k + 12] = 1
    add("uncurve", "After rates turn right side up", "The year after the sign above ends", spread(t)(after))
    macro("hikes", "FEDFUNDS", "Fed raising rates", "Up 1 point or more in a year", lambda v: _when(v - _lag(v, 12) >= 1, _lag(v, 12)))
    macro("cuts", "FEDFUNDS", "Fed cutting rates", "Down 1 point or more in a year", lambda v: _when(v - _lag(v, 12) <= -1, _lag(v, 12)))
    t, baa = series("BAA")
    debt = baa[-len(fred["AAA"]):] - series("AAA")[1]
    add("debt", "Company debt stress", "Weak companies pay 0.3 points more than a year ago", spread(t[-len(debt):])(_when(debt - _lag(debt, 12) >= 0.3, _lag(debt, 12))))
    t, u = series("UNRATE")
    u3 = _avg(u, 3)
    low = np.array([u3[k - 12:k].min() if k >= 15 else np.nan for k in range(len(u))])
    add("jobs", "Recession alarm (jobs)", "Unemployment 0.5 points off its low", spread(t)(_when(u3 - low >= 0.5, low)))
    rising = spread(t)(_when(u > _avg(u, 12), _avg(u, 12)))
    add("rising", "Unemployment rising", "Above its 12-month average", rising)
    macro("inflation", "CPIAUCSL", "High inflation", "Prices up over 5% in a year", lambda v: _when(year(v) > 0.05, year(v)))
    macro("oil", "WTISPLC", "Oil shock", "Oil up 50% or more in a year", lambda v: _when(year(v) > 0.5, year(v)))
    macro("homes", "PERMIT", "Home building slump", "Permits down 20% in a year", lambda v: _when(year(v) < -0.2, year(v)))
    macro("factories", "INDPRO", "Factory slump", "Making less than a year ago", lambda v: _when(year(v) < 0, year(v)))
    macro("claims", "ICSA", "Layoffs rising", "Jobless claims up 20% in a year", lambda v: _when(year(v) > 0.2, year(v)))
    macro("mood", "UMCSENT", "Gloomy shoppers", "Mood down 20% in a year", lambda v: _when(year(v) < -0.2, year(v)))
    macro("money", "M2SL", "Money supply shrinking", "Less than a year ago", lambda v: _when(year(v) < 0, year(v)))
    m50, m200 = _avg(p, 50), _avg(p, 200)
    add("cross", "Death cross", "50-day average below the 200-day", _when(m50 < m200, m200))
    r = np.r_[0, np.diff(np.log(p))]
    swing = np.sqrt(_avg(r * r, 21) * 252)
    add("swings", "Wild swings", "Moves of 25%+ a year", _when(swing > 0.25, swing))
    lagged = np.r_[np.full(2, np.nan), rising[:-2]]
    out["both"] = {"name": "Trend and jobs both bad", "what": "Trend alarm on while unemployment rises",
                   "out": _when((out["trend"]["out"] == 1) & (lagged == 1), lagged), "now": bool(out["trend"]["now"] and rising[-1] == 1)}
    return out


# ── Scoring ───────────────────────────────────────────────────────────────────

def score(m: Market, x: np.ndarray, since: str = START) -> dict:
    """Money against staying in, in total, in each half and since 1990, and how often random dates do as well."""
    a = max(m.on_or_after(since), int(np.argmax(~np.isnan(x))))
    y, s, b = np.nan_to_num(x[a:]), np.log(np.array(m.stocks)), np.log(np.array(m.bills))
    extra = (np.r_[0, np.diff(b)] - np.r_[0, np.diff(s)])[a:]
    extra[0] = 0                                                   # money goes in at the close of the first day
    turn = np.abs(np.diff(np.r_[0, y])) * SWITCH_COST
    lead, half = np.cumsum(extra * y - turn), len(y) // 2
    late = max(0, m.on_or_after("1990-01-01") - a)
    starts, stops = np.where(np.diff(np.r_[0, y]) == 1)[0], np.where(np.diff(np.r_[y, 0]) == -1)[0]
    shifts = np.fft.irfft(np.fft.rfft(extra) * np.conj(np.fft.rfft(y)), len(y))      # the same pattern started on every other day
    path = np.cumsum(np.where(y == 1, extra, 0) + np.r_[0, np.diff(s)][a:] * 1.0)
    times = lambda v: round(float(np.exp(v)), 2)
    got = {"since": m.days[a][:4], "times": len(starts), "helped": sum(extra[i:j + 1].sum() > 0 for i, j in zip(starts, stops)), "out_pct": round(float(y.mean()) * 100),
           "money": times(lead[-1]), "first_half": times(lead[half]), "second_half": times(lead[-1] - lead[half]), "since_1990": times(lead[-1] - lead[late]),
           "worst_drop_pct": round(float((1 - np.exp(path - np.maximum.accumulate(path))).max()) * 100), "luck_pct": round(float((shifts >= (extra * y).sum() - 1e-9).mean()) * 100, 1)}
    good = min(got["first_half"], got["second_half"], got["since_1990"]) > 1 and got["luck_pct"] < LUCK * 100
    return {**got, "helped": int(got["helped"]), "verdict": HELD if good else MIXED if got["money"] > 1 else FAILED}


def quarters(m: Market, today: date) -> list[dict]:
    """Average gain in each quarter of a presidential term, year 1 being the one after the election."""
    last: dict[tuple[int, int], int] = {}
    for i, d in enumerate(m.days):
        last[int(d[:4]), (int(d[5:7]) - 1) // 3] = i
    got: dict[int, list[float]] = {k: [] for k in range(16)}
    keys = sorted(last)
    for a, b in zip(keys, keys[1:]):
        if b[0] >= 1929 and b != (today.year, (today.month - 1) // 3):
            got[(b[0] - 1) % 4 * 4 + b[1]].append(m.growth("stocks", last[a], last[b]))
    now = (today.year - 1) % 4 * 4 + (today.month - 1) // 3
    return [{"year": k // 4 + 1, "quarter": k % 4 + 1, "avg_pct": round(float(np.mean(v)), 1), "up": sum(x > 0 for x in v), "times": len(v), "now": k == now} for k, v in got.items()]


def buys(m: Market, fred: dict[str, dict[str, float]]) -> list[dict]:
    """Signs people buy on: what stocks did over the next 12 months, counting each sign at most once a year."""
    p, s = np.array(m.price), np.array(m.stocks)
    n, a = len(p), max(1, m.on_or_after(START))
    high = np.array(R.daily_lines(m)["high"])
    back = lambda k: np.r_[np.zeros(k), p[k:] / p[:-k] - 1]
    days = [date.fromisoformat(d) for d in m.days]
    table = lambda s_: np.array([fred[s_].get((d.replace(day=1) - timedelta(20 if SERIES[s_] <= 32 or d.day > 9 else 40)).strftime("%Y-%m"), np.nan) for d in days])
    midterm = np.array([d.year % 4 == 2 and d.month == 10 for d in days])
    tests = [("Midterm election autumn", "October 1 of a midterm year", midterm), ("Sudden rally", "Up 15% in a month", back(21) > 0.15),
             ("High unemployment", "6% or more out of work", table("UNRATE") >= 6), ("Gloomy shoppers", "Mood index under 60", table("UMCSENT") < 60),
             ("Panic", "Swings over 40% a year", np.sqrt(np.nan_to_num(_avg(np.r_[0, np.diff(np.log(p))] ** 2, 21)) * 252) > 0.4),
             ("Down 20%", "From the high of the past year", p <= high * 0.8), ("Down 30%", "From the high of the past year", p <= high * 0.7),
             ("One-day crash", "Down 5% or more in a day", back(1) <= -0.05)]
    year = lambda i: (s[min(i + 253, n - 1)] / s[min(i + 1, n - 1)] - 1) * 100
    every = np.array([year(i) for i in range(a, n - 254)])
    rng, out = np.random.default_rng(0), []
    for name, what, on in tests:
        hits, last = [], -999
        for i in range(a, n):
            if on[i] and i - last >= 252:
                hits.append(i)
                last = i
        got = np.array([year(i) for i in hits if i < n - 254])
        if len(got) < 5:
            continue
        lucky = rng.choice(every, (4000, len(got))).mean(axis=1)
        out.append({"name": name, "what": what, "times": len(got), "up": int((got > 0).sum()), "avg_pct": round(float(got.mean()), 1), "worst_pct": round(float(got.min())),
                    "luck_pct": round(float((lucky >= got.mean()).mean()) * 100, 1), "last": m.days[hits[-1]], "active": bool(hits[-1] > n - 253),
                    "so_far_pct": round(float(s[-1] / s[min(hits[-1] + 1, n - 1)] - 1) * 100, 1)})
    return [{"name": "Any day", "what": "For comparison", "times": len(every), "up": int((every > 0).sum()), "avg_pct": round(float(every.mean()), 1),
             "worst_pct": round(float(every.min())), "luck_pct": None, "last": "", "active": False, "so_far_pct": None}] + sorted(out, key=lambda r: r["luck_pct"])


COUNTRIES = {"^N225": "Japan", "^GSPTSE": "Canada", "^FTSE": "United Kingdom", "^HSI": "Hong Kong", "^GDAXI": "Germany", "^AXJO": "Australia",
             "^BVSP": "Brazil", "^KS11": "South Korea", "^STOXX50E": "Euro area", "^IXIC": "US Nasdaq", "^RUT": "US small companies"}
DIVIDENDS = 0.025                            # a year, added to indexes that leave them out. The German one includes them


def load_world(last_day: str) -> dict[str, data.Series]:
    return data.fetch(COUNTRIES, date(1965, 1, 1), last_day)


def world(m: Market, prices: dict[str, data.Series]) -> list[dict]:
    """The shmita plan on other markets, with the same rules, and in the other six years of the cycle."""
    out = []
    for t, name in COUNTRIES.items():
        s = prices.get(t)
        if not s or len(s.days) < 252 * 10:
            continue
        o = np.array([date.fromisoformat(d).toordinal() for d in s.days])
        grow = np.array(s.close) / s.close[0] * np.exp((0 if t == "^GDAXI" else DIVIDENDS) * (o - o[0]) / 365.25)
        there = Market(s.days, s.close, list(grow), [m.bills[max(0, m.upto(d))] for d in s.days], m.bill_rate)
        lines, money, last = R.daily_lines(there), [], R.hebrew_year(date.fromisoformat(s.days[-1])) + 8
        for shift in range(7):
            x = np.zeros(len(s.days))
            for h in range(5684 + shift, last, 7):
                for a, b in R.daily_trades(there, lines, *(d.isoformat() for d in R.watch_window(h))):
                    x[a + 1:len(x) if b is None else b + 1] = 1
            money.append(score(there, x)["money"])
        out.append({"name": name, "since": s.days[0][:4], "money": money[0], "rank": 1 + sum(k > money[0] for k in money[1:]), "other_years": round(float(np.exp(np.mean(np.log(money[1:])))), 2)})
    return sorted(out, key=lambda r: -r["money"])


def mix_out(d: date, shmita_out: bool) -> bool:
    """The practice mix: the shmita plan, plus the two calendar signs that held up in every period."""
    return shmita_out or september(d) or election_summer(d)


def view(m: Market, fred: dict[str, dict[str, float]], today: date, abroad: dict[str, data.Series] | None = None) -> dict:
    got = signs(m, fred)
    rows = [{"id": k, "name": s["name"], "what": s["what"], "now": bool(s["now"]), "next": s.get("next"), **score(m, s["out"])} for k, s in got.items()]
    order = {HELD: 0, MIXED: 1, FAILED: 2}
    rows.sort(key=lambda r: (order[r["verdict"]], -r["money"]))
    mix = np.max([got[k]["out"] for k in ("shmita", "september", "summer")], axis=0)
    compare = [{"name": name, **{y: score(m, x, f"{y}-01-01")["money"] for y in WINDOWS if m.days[0] < y}} for name, x in (("Shmita plan", got["shmita"]["out"]), ("Calendar mix", mix))]
    return {"as_of": m.days[-1], "signs": rows, "quarters": quarters(m, today), "buys": buys(m, fred), "compare": compare,
            "mix_out": mix_out(today, got["shmita"]["now"]), "tested": len(rows), "world": world(m, abroad or {})}
