"""Replays the live engine over history, using the S&P 500 members of each date."""

from __future__ import annotations

import pickle
from datetime import date, datetime, time as dtime
from pathlib import Path

from fund import data
from fund import rules as R
from fund.engine import Fund, new_state
from fund.report import drawdown

START = "2007-06-01"           # first date every ETF has 12 months of history
SPLIT = "2017-01-01"


def _stats(rows: list[dict], key: str) -> dict:
    v = [r[key] for r in rows]
    years = (date.fromisoformat(rows[-1]["day"]) - date.fromisoformat(rows[0]["day"])).days / 365.25
    return {"yearly_return": round(((v[-1] / v[0]) ** (1 / years) - 1) * 100, 1), "worst_drop": round(drawdown(v), 1)}


def run(cache: Path | None = None) -> dict:
    last = data.last_complete_day(datetime.now(data.ET))
    at, seen = data.sp500_history()
    if cache and cache.exists():
        prices = pickle.loads(cache.read_bytes())
    else:
        prices = data.fetch(seen | set(R.etfs()), date(2006, 1, 1), last)
        if cache:
            cache.write_bytes(pickle.dumps(prices))
    days = [d for d in prices[R.MARKET].days if d >= START]
    f = Fund(new_state(), prices, "backtest")
    f.start(days[0])
    coverage = []
    for d in days:
        if d > days[0]:
            f.step(d)
        if f.decision_due():
            members = at(d)
            coverage.append(sum(1 for t in members if t in prices and prices[t].at(d) is not None) / len(members))
            f.decide(members, datetime.combine(date.fromisoformat(d), dtime(18), data.ET).isoformat())
    eq = f.equity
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
    return {"rules_id": R.rules_id(), "start": eq[0]["day"], "end": eq[-1]["day"],
            "results": {k: {s: _stats(v, s) for s in ("total", *R.SLEEVES, R.BENCHMARK)} for k, v in halves.items()},
            "years": table, "trades_per_year": round(len(trades) / (len(eq) / 252)),
            "member_coverage": {"first": round(coverage[0] * 100), "average": round(sum(coverage) / len(coverage) * 100)},
            "monthly": [{"day": e["day"], "total": e["total"], "benchmark": e[R.BENCHMARK]}
                        for e, n in zip(eq, eq[1:] + [None]) if n is None or n["day"][:7] != e["day"][:7]]}
