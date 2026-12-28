"""
How often was each signal right, and how does "sell in July" do in each possible year?

The control: the same dates are tested in all 7 years of the cycle. If the shmita year were nothing
special, it would still come first one time in seven by luck.
"""

from __future__ import annotations

from datetime import date
from statistics import mean, median

from signals import rules as R
from signals.market import Market

SWITCH_COST = 0.0005
SINCE = ("1929-01-01", "1959-01-01", "1990-01-01")


def rounds(m: Market, sw: list[dict]) -> list[dict]:
    """Each SELL up to its BUY (or today). Being out helped if T-bills beat stocks over that time."""
    out, last = [], len(m.days) - 1
    for k, s in enumerate(sw):
        if s["side"] != "SELL" or s["i"] > last:
            continue
        b = sw[k + 1] if k + 1 < len(sw) and sw[k + 1]["i"] <= last else None
        j = b["i"] if b else last
        st, tb = m.growth("stocks", s["i"], j), m.growth("bills", s["i"], j)
        out.append({"signal": s["signal"], "sold_on": m.days[s["i"]], "bought_back_on": m.days[j] if b else "",
                    "days_out": (date.fromisoformat(m.days[j]) - date.fromisoformat(m.days[s["i"]])).days,
                    "stocks_did_pct": round(st, 1), "tbills_did_pct": round(tb, 1),
                    "points_gained_by_selling": round(tb - st, 1), "selling_helped": "yes" if tb > st else "no"})
    return out


def path(m: Market, spans: list[tuple[int, int]], since: str) -> dict:
    """Follow a signal: in T-bills during `spans` (index pairs), in stocks otherwise."""
    start = m.on_or_after(since)
    out = bytearray(len(m.days))
    for a, b in spans:
        for i in range(a + 1, min(b, len(m.days) - 1) + 1):
            out[i] = 1
    v = peak = 1.0
    worst = 0.0
    for i in range(start + 1, len(m.days)):
        s = m.bills if out[i] else m.stocks
        v *= s[i] / s[i - 1] * (1 - SWITCH_COST if out[i] != out[i - 1] else 1)
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    years = (date.fromisoformat(m.days[-1]) - date.fromisoformat(m.days[start])).days / 365.25
    return {"since": m.days[start], "yearly_pct": round((v ** (1 / years) - 1) * 100, 2),
            "worst_drop_pct": round(worst * 100, 1), "ten_thousand_became": round(10000 * v)}


def spans_of(m: Market, sw: list[dict]) -> list[tuple[int, int]]:
    out = []
    for k, s in enumerate(sw):
        if s["side"] == "SELL":
            out.append((s["i"], sw[k + 1]["i"] if k + 1 < len(sw) else len(m.days) - 1))
    return out


def record(m: Market, sw: list[dict]) -> dict:
    done = [r for r in rounds(m, sw) if r["bought_back_on"]]
    return {"times_sold": len(done), "times_selling_helped": sum(r["selling_helped"] == "yes" for r in done),
            "follow": [path(m, spans_of(m, sw), d) for d in SINCE],
            "hold": [path(m, [], d) for d in SINCE]}


# ── "Sell in July of WHICH year?" ─────────────────────────────────────────────

def plans() -> list[dict]:
    """Each plan maps the Hebrew number of a (would-be) shmita year to (sell, buy back)."""
    start = lambda h: R.rosh_hashanah(h)
    july = lambda h, k: date(start(h).year + k, 7, 1)
    return [
        {"id": "july_year_before", "dates": lambda h: (july(h, -1), july(h, 0))},
        {"id": "july_before_start", "dates": lambda h: R.calendar_window(h)},
        {"id": "shmita_only", "dates": lambda h: (start(h), start(h + 1))},
        {"id": "july_near_end", "dates": lambda h: (july(h, 1), date(start(h).year + 2, 1, 1))},
    ]


def july_study(m: Market, today: date) -> list[dict]:
    first, last, nxt, out = m.days[0], m.days[-1], R.next_shmita(today), []

    def spans(dates, shift):
        got = []
        for h in range(5684 + shift, nxt + 14, 7):
            a, b = (d.isoformat() for d in dates(h))
            if a >= first and b <= last:
                got.append((h, m.on_or_after(a), m.on_or_after(b)))
        return got

    for p in plans():
        real = spans(p["dates"], 0)
        extra = [mean(m.growth("bills", a, b) - m.growth("stocks", a, b) for _, a, b in spans(p["dates"], k))
                 for k in range(7)]
        st = [m.growth("stocks", a, b) for _, a, b in real]
        tb = [m.growth("bills", a, b) for _, a, b in real]
        sell, buy = p["dates"](nxt)
        out.append({
            "id": p["id"], "sell": sell.isoformat(), "buy_back": buy.isoformat(), "times": len(real),
            "times_selling_helped": sum(t > s for s, t in zip(st, tb)),
            "stocks_average_pct": round(mean(st), 1), "stocks_typical_pct": round(median(st), 1),
            "tbills_average_pct": round(mean(tb), 1), "rank_of_7": 1 + sum(e > extra[0] for e in extra[1:]),
            "follow": [path(m, [(a, b) for _, a, b in real], d) for d in SINCE],
            "cases": [{"sold": m.days[a], "bought_back": m.days[b], "stocks_pct": round(s, 1), "tbills_pct": round(t, 1)}
                      for (_, a, b), s, t in zip(real, st, tb)]})
    return out
