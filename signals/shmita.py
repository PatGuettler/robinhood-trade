"""
The Shmita page: when to sell, when to buy back, which warning signs are on, and how both ways of doing it
turned out in every past cycle.

  july  sell on July 1 whatever happens (this is the calendar signal that sends emails)
  sign  inside the same window, wait until the trend alarm says cash too

The control is the same as in study.py: both ways are also tried in the other six years of the cycle.
"""

from __future__ import annotations

from datetime import date
from statistics import mean

from signals import rules as R
from signals import study
from signals.market import Market

FIRST = 5684                                 # Hebrew year of the first shmita that can be tested


def past(m: Market, shift: int = 0) -> list[dict]:
    reads, out = R.trend_readings(m), []
    for h in range(FIRST + shift, R.hebrew_year(date.fromisoformat(m.days[-1])) + 1, 7):
        a, b = R.calendar_window(h)
        if a.isoformat() < reads[0]["day"] or b.isoformat() > m.days[-1]:
            continue
        i, j, s = m.on_or_after(a.isoformat()), m.on_or_after(b.isoformat()), R.sign_trade(m, h, reads)
        gain = lambda x, y: round(m.growth("bills", x, y) - m.growth("stocks", x, y), 1)
        out.append({"shmita_year": h, "july": (i, j), "sign": s, "stocks_pct": round(m.growth("stocks", i, j), 1),
                    "tbills_pct": round(m.growth("bills", i, j), 1), "july_gain": gain(i, j), "sign_gain": gain(*s) if s else 0.0})
    return out


def _way(m: Market, by_shift: list[list[dict]], way: str) -> dict:
    real, avg = by_shift[0], [mean(c[f"{way}_gain"] for c in cases) for cases in by_shift]
    sold = [c for c in real if c[way]]
    return {"times": len(real), "times_sold": len(sold), "times_selling_helped": sum(c[f"{way}_gain"] > 0 for c in sold),
            "average_gain": round(avg[0], 1), "best_gain": max(c[f"{way}_gain"] for c in real),
            "worst_gain": min(c[f"{way}_gain"] for c in real), "rank_of_7": 1 + sum(x > avg[0] for x in avg[1:]),
            "follow": study.path(m, [c[way] for c in sold], "1959-01-01")}


def signs(m: Market, trend_state: str, readings: list[dict]) -> list[dict]:
    """[{name, on, now, tested}]. Only the trend alarm was tested together with the shmita calendar."""
    high = max(m.price[-252:])
    drop = (1 - m.price[-1] / high) * 100
    lines = R.trend_lines(m)
    out = [{"name": "Trend alarm", "on": trend_state == "cash", "tested": True,
            "now": f"S&P 500 is {abs(lines['gap_pct']):.1f}% {'below' if lines['gap_pct'] < 0 else 'above'} its 10-month average. "
                   f"{'It turns off' if trend_state == 'cash' else 'It turns on'} if a month ends "
                   f"{'above ' + format(lines['buy_above'], ',.0f') if trend_state == 'cash' else 'below ' + format(lines['sell_below'], ',.0f')}"},
           {"name": "Stocks well off their high", "on": drop >= 10, "tested": False,
            "now": f"{drop:.1f}% below the highest close of the last year. Turns on at 10%"}]
    by = {r["topic"]: r for r in readings}
    for topic in ("Jobs", "Interest rates", "Company debt"):
        if topic in by:
            out.append({"name": topic, "on": by[topic]["mood"] == "bad", "tested": False, "now": by[topic]["now"]})
    return out


def view(m: Market, today: date, trend_state: str) -> dict:
    h = R.next_shmita(today)
    sell, buy = R.calendar_window(h)
    if today >= buy:                         # cannot happen: next_shmita moves on when a shmita year ends
        raise AssertionError("shmita window is in the past")
    s = R.sign_trade(m, h) if today >= sell else None
    by_shift = [past(m, k) for k in range(7)]
    day = lambda i: m.days[min(i, len(m.days) - 1)]
    return {
        "phase": "before" if today < sell else "sold" if s else "waiting",
        "sign_came_on": day(s[0]) if s else "", "shmita_year": h, "sell": sell.isoformat(), "buy_back": buy.isoformat(),
        "starts": R.rosh_hashanah(h).isoformat(), "ends": buy.isoformat(),
        "last_buy_back": R.rosh_hashanah(h - 6).isoformat(),
        "july": _way(m, by_shift, "july"), "sign": _way(m, by_shift, "sign"), "hold": study.path(m, [], "1959-01-01"),
        "trend_state": trend_state,
        "cases": [{"sold": m.days[c["july"][0]], "bought_back": m.days[c["july"][1]], "stocks_pct": c["stocks_pct"],
                   "tbills_pct": c["tbills_pct"], "july_gain": c["july_gain"], "sign_gain": c["sign_gain"],
                   "sign_sold": m.days[c["sign"][0]] if c["sign"] else ""} for c in by_shift[0]]}
