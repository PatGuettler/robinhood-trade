"""Picks the stocks the day-trading experiment watches next session, using only prices from before it."""

from __future__ import annotations

from datetime import date, timedelta

from paper import scanner

# Always watched: the big index funds and the most traded companies. Volatile stocks fill the rest.
CORE = "SPY QQQ IWM DIA SMH XLF XLE XLK TLT GLD AAPL MSFT NVDA AMZN GOOGL META TSLA AVGO AMD NFLX".split()
SIZE = 100
RULES = {"min_price": 5, "min_avg_dollar_volume": 50e6, "scan_size": SIZE}
COLS = ["ticker", "based_on_close", "source", "avg_volume", "range_pct", "change_before_pct", "volume_before", "reason"]


def pick(day: date, daily: dict) -> list[dict]:
    """`day` is the last finished session."""
    after = day + timedelta(1)
    scan = [p for p in scanner.pick_for_day(after, daily, RULES) if p["ticker"] not in CORE]
    picks = [{"ticker": t, "source": "always", "reason": "Always watched"} for t in CORE] + scan
    out = []
    for p in picks:
        prior = [d for d in daily.get(p["ticker"], []) if d.day < after]
        m = scanner._metrics(prior)
        if not m or prior[-1].day != day:            # halted, delisted or no data
            continue
        out.append({"ticker": p["ticker"], "based_on_close": day.isoformat(), "source": p["source"],
                    "avg_volume": round(m["dollar_volume"] / m["price"]), "range_pct": round(m["range_pct"], 3),
                    "change_before_pct": round(m["prev_change"], 2), "volume_before": round(m["rel_volume"], 2),
                    "reason": p["reason"]})
    return out[:SIZE]


def build(day: date) -> list[dict]:
    names = sorted(set(scanner.load_universe()) | set(CORE))
    daily = scanner.daily_history(names, day - timedelta(days=75), day)
    return pick(max(d.day for d in daily["SPY"]), daily)     # `day` may be a weekend or a holiday
