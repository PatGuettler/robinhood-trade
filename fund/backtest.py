"""
Replays the live engine over history, using the S&P 500 members of each date.

Some funds are younger than the test, so their earlier prices are rebuilt:
  TQQQ before 2010      3x QQQ's daily moves, minus borrowing costs and fees
  SVXY before Mar 2018  halved moves, because the fund halved its risk that month
  IBIT before 2024      Bitcoin itself, traded at the middle of each day's open and close
"""

from __future__ import annotations

import pickle
from datetime import date, datetime, time as dtime
from pathlib import Path

from fund import data
from fund import rules as R
from fund.engine import Fund, new_state
from fund.report import drawdown, worth_emailing

START = "2007-06-01"           # the volatility indexes start in 2006
SPLIT = "2017-01-01"


def _extend(real: data.Series | None, days, opens, closes, until: str) -> data.Series:
    """Rebuilt prices before `until`, scaled to join the real fund's prices from then on."""
    n = sum(1 for d in days if d < until)
    k = real.upto(until) if real else 0
    k = k - 1 if real and k and real.days[k - 1] == until else k
    scale = real.close[k] / closes[n] if real and n < len(days) else 1.0
    out = data.Series(days[:n], [x * scale for x in opens[:n]], [x * scale for x in closes[:n]])
    if real:
        out.days += real.days[k:]
        out.open += real.open[k:]
        out.close += real.close[k:]
    out.adj, out.volume = list(out.close), [0.0] * len(out.days)
    if real:                                          # dividends are only in the real fund's part
        out.divs = {d: a for d, a in real.divs.items() if d >= until}
    return out


def _moves(s: data.Series, factor: float, daily_cost) -> tuple[list[float], list[float]]:
    """A price path that moves `factor` times as much as `s` each day."""
    o, c, last = [], [], 100.0
    for i in range(len(s.days)):
        prev = s.adj[i - 1] if i else s.adj[0]
        gap, day = s.open[i] * s.adj[i] / s.close[i] / prev - 1, s.adj[i] / prev - 1
        o.append(last * max(1 + factor * gap, 0.01))
        last *= max(1 + factor * day - daily_cost(s.days[i]), 0.01)
        c.append(last)
    return o, c


def rebuild_young_funds(px: dict[str, data.Series], btc: data.Series):
    q, rate = px["QQQ"], px[R.RATE]
    yearly = lambda d: 2 * rate.close[max(rate.upto(d) - 1, 0)] / 100 + 0.0095
    px["TQQQ"] = _extend(px["TQQQ"], q.days, *_moves(q, 3, lambda d: yearly(d) / 252), "2010-02-12")
    v = px["SVXY"]
    px["SVXY"] = _extend(v, v.days, *_moves(v, 0.5, lambda d: 0.0), "2018-02-28")
    keep = [i for i, d in enumerate(btc.days) if px["SPY"].at(d) is not None]
    px["IBIT"] = _extend(px["IBIT"], [btc.days[i] for i in keep], [(btc.open[i] + btc.close[i]) / 2 for i in keep],
                         [btc.close[i] for i in keep], "2024-01-12")


def _stats(rows: list[dict], key: str) -> dict:
    v = [r[key] for r in rows]
    years = (date.fromisoformat(rows[-1]["day"]) - date.fromisoformat(rows[0]["day"])).days / 365.25
    return {"yearly_return": round(((v[-1] / v[0]) ** (1 / years) - 1) * 100, 1), "worst_drop": round(drawdown(v), 1)}


def replay(cache: Path | None = None) -> tuple[Fund, dict[str, data.Series], list[dict], list[float]]:
    """(the finished account, prices used, every plan, share of index members with prices each day)"""
    last = data.last_complete_day(datetime.now(data.ET))
    at, seen = data.sp500_history()
    if cache and cache.exists():
        prices = pickle.loads(cache.read_bytes())
    else:
        prices = data.fetch(seen | set(R.core_symbols()) | {"BTC-USD"}, date(2006, 1, 1), last)
        if cache:
            cache.write_bytes(pickle.dumps(prices))
    rebuild_young_funds(prices, prices["BTC-USD"])
    days = [d for d in prices[R.MARKET].days if d >= START]
    f = Fund(new_state(), prices, "backtest")
    f.start(days[0])
    coverage, plans = [], []
    for d in days:
        if d > days[0]:
            f.step(d)
        if f.decision_due():
            members = at(d)
            coverage.append(sum(1 for t in members if t in prices and prices[t].at(d) is not None) / len(members))
            plan = f.decide(members, datetime.combine(date.fromisoformat(d), dtime(18), data.ET).isoformat())
            plans += [plan] if plan else []
    return f, prices, plans, coverage


def run(cache: Path | None = None) -> dict:
    f, _, plans, coverage = replay(cache)
    eq, emails = f.equity, sum(worth_emailing(p) for p in plans)
    halves = {"all": eq, "2007-2016": [e for e in eq if e["day"] < SPLIT], "2017-now": [e for e in eq if e["day"] >= SPLIT]}
    years = {}
    for e in eq:
        years.setdefault(e["day"][:4], []).append(e)
    prev, table = {"total": R.STARTING_CASH, R.BENCHMARK: R.STARTING_CASH}, []
    for y, rows in years.items():
        table.append({"year": y, "fund": round((rows[-1]["total"] / prev["total"] - 1) * 100, 1),
                      "spy": round((rows[-1][R.BENCHMARK] / prev[R.BENCHMARK] - 1) * 100, 1)})
        prev = rows[-1]
    trades = [j for j in f.journal if j["type"] in ("BUY", "SELL") and j["sleeve"] != R.BENCHMARK]
    # Sleeves swap cash monthly, so judge each on trading gains alone.
    moved: dict = {}
    for j in f.journal:
        if j["type"] == "MOVE":
            moved[(j["day"], j["sleeve"])] = moved.get((j["day"], j["sleeve"]), 0) + float(j["cash_delta"])
    alone = []
    level = {s: 1.0 for s in R.SLEEVES}
    for a, b in zip(eq, eq[1:]):
        for s in R.SLEEVES:
            m = moved.get((b["day"], s), 0)
            level[s] *= (b[s] - min(m, 0)) / (a[s] + max(m, 0))
        alone.append({"day": b["day"], **level})
    return {"rules_id": R.rules_id(), "start": eq[0]["day"], "end": eq[-1]["day"],
            "results": {k: {s: _stats(v, s) for s in ("total", R.BENCHMARK)} for k, v in halves.items()},
            "sleeves": {s: {k: _stats([e for e in alone if lo <= e["day"] < hi], s) for k, lo, hi in
                            (("all", "0", "9"), ("2007-2016", "0", SPLIT), ("2017-now", SPLIT, "9"))} for s in R.SLEEVES},
            "years": table, "trades_per_year": round(len(trades) / (len(eq) / 252)), "emails_per_year": round(emails / (len(eq) / 252)),
            "member_coverage": {"first": round(coverage[0] * 100), "average": round(sum(coverage) / len(coverage) * 100)},
            "monthly": [{"day": e["day"], "total": e["total"], "benchmark": e[R.BENCHMARK]}
                        for e, n in zip(eq, eq[1:] + [None]) if n is None or n["day"][:7] != e["day"][:7]]}
