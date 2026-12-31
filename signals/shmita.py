"""
The Shmita page: is it time to sell, is it time to buy back, when is a crash likely, and how the plan did before.

  daily  the plan: watch for warning signs every day, sell on them, buy back on a rebound (rules.py). Sends emails
  july   the old fixed dates for comparison: sell July 1, buy back when the shmita year ends

The control: the same plan is also tried in the other six years of the cycle.
"""

from __future__ import annotations

from collections import deque
from datetime import date
from math import prod
from statistics import mean, median

from signals import rules as R
from signals import study
from signals.market import Market

FIRST = 5684                                 # Hebrew year of the first shmita that can be tested


def past(m: Market, lines: dict, shift: int = 0) -> list[dict]:
    """Every cycle whose watch has ended: the plan's trades and the fixed-date trade."""
    out = []
    for h in range(FIRST + shift, R.hebrew_year(date.fromisoformat(m.days[-1])) + 1, 7):
        a, b = (d.isoformat() for d in R.watch_window(h))
        i = m.on_or_after(a)
        if i <= R.HIGH_DAYS or b > m.days[-1]:
            continue
        out.append({"shmita_year": h, "from": i, "daily": R.daily_trades(m, lines, a, b),
                    "july": [tuple(m.on_or_after(d.isoformat()) for d in R.calendar_window(h))]})
    return out


def _way(m: Market, by_shift: list[list[dict]], way: str) -> dict:
    money = [[prod(times_money(m, i, j) for i, j in c[way]) for c in cases] for cases in by_shift]
    x, trades = money[0], [t for c in by_shift[0] for t in c[way]]
    return {**_summary(x, [m.days[c["from"]] for c in by_shift[0]]), "sold_in": sum(bool(c[way]) for c in by_shift[0]),
            "months_out": round(mean((date.fromisoformat(m.days[j]) - date.fromisoformat(m.days[i])).days for i, j in trades) / 30.44, 1) if trades else 0,
            "other_years": [round(prod(y), 2) for y in money[1:]], "follow": study.path(m, trades, "1959-01-01")}


def _summary(xs: list[float], starts: list[str]) -> dict:
    return {"all": round(prod(xs), 2), "without_best": round(prod(xs) / max(xs, default=1), 2), "without_four": round(prod(sorted(xs)[:-4]), 2), "typical": round(median(xs), 2) if xs else 1,
            "helped": sum(x > 1 for x in xs), "times": len(xs), "since_1959": round(prod(x for x, d in zip(xs, starts) if d >= "1959"), 2)}


def _trade(m: Market, lines: dict, i: int, j: int) -> dict:
    return {"sold": m.days[i], "bought_back": m.days[j], "price_pct": round((m.price[j] / m.price[i] - 1) * 100, 1),
            "days_out": (date.fromisoformat(m.days[j]) - date.fromisoformat(m.days[i])).days,
            "below_high_pct": round((m.price[i] / lines["high"][i] - 1) * 100, 1), "shares_after": round(times_money(m, i, j), 2)}


def after(m: Market, i: int) -> float | None:
    """The lowest close of the next 252 trading days, against the close of day i. None until all of them have passed."""
    return round(min(m.price[i + 1:i + 253]) / m.price[i] - 1, 4) if i + 252 < len(m.days) else None


def growth(m: Market, trades: list[tuple[int, int]], start: str) -> list[dict]:
    """What $10,000 became by the end of each year: following the plan, and never selling."""
    i0 = m.on_or_after(start)
    out, cash, plan = [{"year": int(start[:4]) - 1, "plan": 10000, "stayed": 10000}], bytearray(len(m.days) + 1), 10000.0
    for i, j in trades:
        for k in range(i + 1, min(j, len(m.days) - 1) + 1):
            cash[k] = 1
    for k in range(i0 + 1, len(m.days)):
        s = m.bills if cash[k] else m.stocks
        plan *= s[k] / s[k - 1] * (1 - study.SWITCH_COST if cash[k] != cash[k - 1] else 1)
        if k + 1 == len(m.days) or m.days[k][:4] != m.days[k + 1][:4]:
            out.append({"year": int(m.days[k][:4]), "plan": round(plan), "stayed": round(10000 * m.stocks[k] / m.stocks[i0])})
    return out


def signs(m: Market, trend_state: str, readings: list[dict]) -> list[dict]:
    """[{name, on, now, plan}]. The first two together are the sell signal; the rest is background."""
    g = R.daily_lines(m)
    p, high, avg = m.price[-1], g["high"][-1], g["avg"][-1]
    out = [{"name": "10% off the high", "on": p <= high * (1 - R.FALL), "plan": True,
            "now": f"{(1 - p / high) * 100:.1f}% below the highest close of the last year. Turns on at {high * (1 - R.FALL):,.0f}"},
           {"name": "Below the 200-day average", "on": p < avg, "plan": True,
            "now": f"{abs(p / avg - 1) * 100:.1f}% {'below' if p < avg else 'above'} it. The average is {avg:,.0f}"},
           {"name": "Trend alarm", "on": trend_state == "cash", "plan": False,
            "now": f"Checked at month end. Says {trend_state}. It has its own emails"}]
    by = {r["topic"]: r for r in readings}
    for topic in ("Jobs", "Interest rates", "Company debt"):
        if topic in by:
            out.append({"name": topic, "on": by[topic]["mood"] == "bad", "plan": False, "now": by[topic]["now"]})
    return out


def _month(h: int, k: int) -> str:
    return date(R.rosh_hashanah(h).year + (k - 1) // 12, (k - 1) % 12 + 1, 1).isoformat()


def times_money(m: Market, i: int, j: int) -> float:
    """Money after selling at i, earning T-bills and buying back at j, against never selling. 1.2 = 20% more shares."""
    return (m.bills[j] / m.bills[i]) / (m.stocks[j] / m.stocks[i]) * (1 - study.SWITCH_COST) ** 2


def average_path(m: Market, nxt: int) -> list[dict]:
    """The average S&P 500 level through a cycle, July 1 = 100, in shmita cycles and in all other years."""
    at = lambda h, k: m.on_or_after(_month(h, k))
    known = lambda h: _month(h, 1) >= m.days[0] and _month(h, 33) <= m.days[-1]
    groups = {"shmita": [h for h in range(FIRST, nxt, 7) if known(h)],
              "other": [h for s in range(1, 7) for h in range(FIRST + s, nxt, 7) if known(h)]}
    return [{"month": k, **{n: round(mean(m.price[at(h, k)] / m.price[at(h, 7)] * 100 for h in hs), 1) for n, hs in groups.items() if hs}}
            for k in range(1, 34)]


CRASH = 0.20                                 # a fall of 20% or more from the starting price counts as a crash
CYCLE = range(-47, 37)                       # all 84 months of the cycle, counted from January of the year the shmita starts


def outlook(m: Market, today: date, nxt: int) -> dict:
    """When is a crash likely? For each month of the 7-year cycle: how often stocks fell 20% within the next 12 months."""
    first = nxt - 7 * ((nxt - R.hebrew_year(date.fromisoformat(m.days[0]))) // 7)
    cycles, tally = range(first, nxt + 1, 7), {}
    for k in CYCLE:
        spans = [(m.on_or_after(_month(h, k)), m.on_or_after(_month(h, k + 12))) for h in cycles
                 if _month(h, k) >= m.days[0] and _month(h, k + 12) <= m.days[-1]]
        tally[k] = (sum(min(m.price[i:j + 1]) <= m.price[i] * (1 - CRASH) for i, j in spans), len(spans))
    normal = sum(a for a, _ in tally.values()) / max(1, sum(n for _, n in tally.values()))
    rate = lambda k: tally[k][0] / max(1, tally[k][1]) if k in tally else 0
    lo = hi = max(CYCLE, key=rate)
    while rate(lo - 1) >= 2 * normal > 0:
        lo -= 1
    while rate(hi + 1) >= 2 * normal > 0:
        hi += 1
    row = lambda k: {"month": _month(nxt, k), "crashes": tally[k][0], "times": tally[k][1]}
    now = (today.year - R.rosh_hashanah(nxt).year) * 12 + today.month
    now = (now - CYCLE[0]) % 84 + CYCLE[0]   # just after a shmita year, use the months that follow one
    return {"normal_pct": round(normal * 100, 1), "now": {**row(now), "month": today.replace(day=1).isoformat()}, "sell": row(7), "year_early": row(-5),
            "highest": row(max(CYCLE, key=rate)), "danger_from": _month(nxt, lo), "danger_to": _month(nxt, hi),
            "months": [row(k) for k in CYCLE],
            "cycle_year": R.hebrew_year(today) % 7 or 7}


def live_odds(m: Market, lines: dict) -> dict:
    """How often stocks fell another 15%+ within a year, by how many sell signs were on and whether it was sell season."""
    n, i0, season = len(m.days), m.on_or_after("1929-01-01"), bytearray(len(m.days))
    for h in range(R.next_shmita(date.fromisoformat(m.days[0])) - 7, R.hebrew_year(date.fromisoformat(m.days[-1])) + 8, 7):
        a, b = (m.on_or_after(d.isoformat()) for d in R.watch_window(h))
        season[a:b] = b"\1" * (b - a)
    low, ahead = [0.0] * n, deque()
    for i in range(n - 1, -1, -1):                                 # lowest close of the next 252 days
        while ahead and ahead[0] > i + 252:
            ahead.popleft()
        low[i] = m.price[ahead[0]] if ahead else m.price[i]
        while ahead and m.price[ahead[-1]] >= m.price[i]:
            ahead.pop()
        ahead.append(i)
    got = {f"{k}{s}": [0, 0] for k in range(3) for s in ("season", "other")}
    for i in range(i0, n - 252):
        on = (m.price[i] <= lines["high"][i] * (1 - R.FALL)) + (m.price[i] < lines["avg"][i])
        c = got[f"{on}{'season' if season[i] else 'other'}"]
        c[0] += low[i] <= m.price[i] * 0.85
        c[1] += 1
    # Each time both signs came on after 60 quiet days counts once
    first = [i for i in range(i0, n - 252) if lines["sell"][i] and not any(lines["sell"][max(0, i - 60):i])]
    case = lambda s: {"fell": sum(low[i] <= m.price[i] * 0.85 for i in first if season[i] == s), "times": sum(season[i] == s for i in first)}
    return {"pct": {k: round(a / b * 100) if b else None for k, (a, b) in got.items()}, "days": got, "through": m.days[max(0, n - 253)], "season": case(1), "other": case(0)}


def view(m: Market, today: date, trend_state: str) -> dict:
    """`today` is the next trading day, so the answer is what to hold from then on."""
    h = R.next_shmita(today)
    if today < R.watch_window(h - 7)[1]:     # the watch goes on for a year after the shmita year ends
        h -= 7
    start, end = R.watch_window(h)
    lines = R.daily_lines(m)
    by_shift = [past(m, lines, k) for k in range(7)]
    now = R.daily_trades(m, lines, start.isoformat(), end.isoformat())
    every = [t for c in by_shift[0] for t in c["daily"]] + [(i, len(m.days) - 1 if j is None else j) for i, j in now if i < len(m.days)]
    out = bool(now) and (now[-1][1] is None or now[-1][1] < now[-1][0])
    price, high, avg = m.price[-1], lines["high"][-1], lines["avg"][-1]
    low = min(m.price[min(now[-1][0], len(m.days) - 1):]) if out else None
    day = lambda i: m.days[i] if i < len(m.days) else today.isoformat()
    nxt = h if today < R.rosh_hashanah(h + 1) else h + 7
    return {
        "phase": "before" if today < start else "out" if out else "watching", "shmita_year": h,
        "watch_from": start.isoformat(), "watch_until": end.isoformat(), "starts": R.rosh_hashanah(h).isoformat(),
        "ends": R.rosh_hashanah(h + 1).isoformat(), "last_watch_ended": R.rosh_hashanah(h - 5).isoformat(),
        "last_ended": R.rosh_hashanah(h - 6).isoformat(), "price": round(price, 2),
        "sell_below": round(min(high * (1 - R.FALL), avg), 0), "sign_on": lines["sell"][-1],
        "sold_on": day(now[-1][0]) if out else "", "buy_above": round(low * (1 + R.REBOUND), 0) if out else None,
        "this_time": [_trade(m, lines, i, j) for i, j in now if j is not None and i < j < len(m.days)],
        "high": round(high, 2), "avg": round(avg, 2), "odds": live_odds(m, lines),
        # The first sale of each past cycle: days into sell season, how far ahead of staying in the whole cycle ended, and what stocks did after the sale.
        # Those are different questions: in 1987 stocks fell 20% the next day, but the cycle ended only 6% ahead.
        "first_sales": [{"days": (date.fromisoformat(m.days[c["daily"][0][0]]) - R.watch_window(c["shmita_year"])[0]).days,
                         "gain": round(prod(times_money(m, i, j) for i, j in c["daily"]) - 1, 3),
                         "sold": m.days[c["daily"][0][0]], "fell": after(m, c["daily"][0][0]), "next_day": round(m.price[c["daily"][0][0] + 1] / m.price[c["daily"][0][0]] - 1, 4)} for c in by_shift[0] if c["daily"]],
        "daily": _way(m, by_shift, "daily"), "july": _way(m, by_shift, "july"), "hold": study.path(m, [], "1959-01-01"),
        "path": average_path(m, nxt),
        "growth": {y: growth(m, every, f"{y}-01-01") for y in ("1930", "1959", "1990") if m.days[0] < y}, "outlook": outlook(m, today, nxt),
        "cycles": [{"year": m.days[c["from"]][:4], "trades": [_trade(m, lines, i, j) for i, j in c["daily"]],
                    "stayed": round(10000 * (stay := m.stocks[(e := m.on_or_after(R.watch_window(c["shmita_year"])[1].isoformat()))] / m.stocks[c["from"]])),
                    "plan": round(10000 * stay * prod(times_money(m, i, j) for i, j in c["daily"])), "until": m.days[e][:4],
                    "shares_after": round(prod(times_money(m, i, j) for i, j in c["daily"]), 2),
                    "july_shares_after": round(times_money(m, *c["july"][0]), 2)} for c in by_shift[0]]}
