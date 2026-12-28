"""
The Shmita page: when to sell, when to buy back, which warning signs are on, and how both ways of doing it
turned out in every past cycle.

  july  sell on July 1 whatever happens (this is the calendar signal that sends emails)
  sign  inside the same window, wait until the trend alarm says cash too

The control is the same as in study.py: both ways are also tried in the other six years of the cycle.
"""

from __future__ import annotations

from datetime import date
from math import prod
from statistics import mean, median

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


def _dip(m: Market, i: int, j: int) -> dict:
    """Prices while out, against the sell price, and what one share turned into."""
    low = min(m.price[i:j + 1])
    return {"lowest_pct": round((low / m.price[i] - 1) * 100, 1), "buy_back_price_pct": round((m.price[j] / m.price[i] - 1) * 100, 1),
            "shares_after": round(times_money(m, i, j), 2)}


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


# "Sell in July" against what the averages say. Months count from January of the year the shmita starts.
GRID_SELL = range(3, 13)                     # March to December
GRID_BUY = range(12, 31)                     # that December to June two years after the shmita starts


def _month(h: int, k: int) -> str:
    return date(R.rosh_hashanah(h).year + (k - 1) // 12, (k - 1) % 12 + 1, 1).isoformat()


def times_money(m: Market, i: int, j: int) -> float:
    """Money after selling at i, earning T-bills and buying back at j, against never selling. 1.2 = 20% more shares."""
    return (m.bills[j] / m.bills[i]) / (m.stocks[j] / m.stocks[i]) * (1 - study.SWITCH_COST) ** 2


def averages(m: Market, cases: list[dict], nxt: int) -> dict:
    """Every sell month against every buy-back month, plus the average path of stocks through a cycle."""
    years = [c["shmita_year"] for c in cases]
    known = [h for h in years if _month(h, GRID_BUY[-1]) <= m.days[-1]]
    at = lambda h, k: m.on_or_after(_month(h, k))
    each = {(s, b): [times_money(m, at(h, s), at(h, b)) for h in known] for s in GRID_SELL for b in GRID_BUY if b > s}
    best = max(each, key=lambda p: prod(each[p]))
    # Fair test: for each cycle, use the dates that were best in all the OTHER cycles.
    unseen = [each[max(each, key=lambda p: prod(x for k, x in enumerate(each[p]) if k != n))][n] for n in range(len(known))]
    july = [times_money(m, *c["july"]) for c in cases]
    path = []
    for k in range(1, 34):
        level = lambda h: m.price[at(h, k)] / m.price[at(h, 7)] * 100
        other = [h for s in range(1, 7) for h in range(FIRST + s, nxt, 7) if _month(h, 1) >= m.days[0] and _month(h, 33) <= m.days[-1]]
        path.append({"month": k, "shmita": round(mean(level(h) for h in known if _month(h, 33) <= m.days[-1]), 1),
                     "other": round(mean(level(h) for h in other), 1)})
    summary = lambda xs: {"all": round(prod(xs), 2), "without_best": round(prod(xs) / max(xs), 2), "typical": round(median(xs), 2),
                          "helped": sum(x > 1 for x in xs), "times": len(xs),
                          "since_1959": round(prod(x for x, c in zip(xs, cases) if m.days[c["july"][0]] >= "1959"), 2)}
    return {"sell_months": list(GRID_SELL), "buy_months": list(GRID_BUY),
            "grid": [[round(prod(each[s, b]), 2) if (s, b) in each else None for b in GRID_BUY] for s in GRID_SELL],
            "best": {"sell": _month(nxt, best[0]), "buy_back": _month(nxt, best[1]), "sell_month": best[0], "buy_month": best[1],
                     **summary(each[best]), "unseen": round(prod(unseen), 2),
                     "unseen_without_best": round(prod(unseen) / max(unseen), 2)},
            "july": summary(july), "path": path}


CRASH = 0.20                                 # a fall of 20% or more from the starting price counts as a crash
CYCLE = range(-47, 37)                       # all 84 months of the cycle, counted like GRID_SELL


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

    # Where the biggest fall sat in each cycle, between January of the start year and three years later.
    falls = []
    for h in cycles:
        if _month(h, 1) < m.days[0] or _month(h, 37) > m.days[-1]:
            continue
        a, b = R.calendar_window(h)
        i = top = m.on_or_after(_month(h, 1))
        worst = (0.0, i, i)
        for t in range(i, m.on_or_after(_month(h, 37)) + 1):
            top = t if m.price[t] > m.price[top] else top
            worst = min(worst, (m.price[t] / m.price[top] - 1, top, t))
        d = m.days[worst[1]]
        falls.append({"top": d, "bottom": m.days[worst[2]], "fall_pct": round(worst[0] * 100, 1),
                      "began": "before" if d < a.isoformat() else "out" if d < b.isoformat() else "after"})
    return {"normal_pct": round(normal * 100, 1), "now": {**row(now), "month": today.replace(day=1).isoformat()}, "sell": row(7), "year_early": row(-5),
            "highest": row(max(CYCLE, key=rate)), "danger_from": _month(nxt, lo), "danger_to": _month(nxt, hi),
            "months": [row(k) for k in CYCLE], "falls": falls,
            "cycle_year": R.hebrew_year(today) % 7 or 7}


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
        "trend_state": trend_state, "averages": averages(m, by_shift[0], h), "outlook": outlook(m, today, h),
        "cases": [{"sold": m.days[c["july"][0]], "bought_back": m.days[c["july"][1]], "stocks_pct": c["stocks_pct"],
                   "tbills_pct": c["tbills_pct"], "july_gain": c["july_gain"], **_dip(m, *c["july"]), "sign_gain": c["sign_gain"],
                   "sign_sold": m.days[c["sign"][0]] if c["sign"] else ""} for c in by_shift[0]]}
