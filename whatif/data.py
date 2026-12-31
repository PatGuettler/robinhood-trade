"""Real prices and the bots' real saved holdings. Kept in .cache/whatif (not in the repo); `--fresh` downloads them again."""

from __future__ import annotations

import json
import pickle
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

from fund import data
from fund import rules as FR
from signals import cloud

CACHE = Path(".cache/whatif")
FUNDS = {"SPY", "QQQ", "BIL", "UPRO", "TQQQ", "SMH", "SOXL", "GLD", "ARM"}
TALKED = {"IONQ", "RGTI", "QBTS", "GME", "AMC", "MSTR", "PLTR", "NVDA", "TSLA", "AMD", "SOFI", "RIVN", "HOOD", "COIN", "AAPL", "META", "GOOGL", "MU", "AVGO", "INTC", "LMT", "XOM"}   # what crowds like
FROM = date(2006, 1, 3)


def _keep(name: str, fresh: bool, make):
    """Only this program writes these files, so reading them back is safe."""
    f = CACHE / name
    if f.exists() and not fresh:
        return pickle.loads(f.read_bytes())
    CACHE.mkdir(parents=True, exist_ok=True)
    got = make()
    f.write_bytes(pickle.dumps(got))
    return got


def _saved(path: str) -> dict:
    """A record from the paper-data branch."""
    subprocess.run(["git", "fetch", "-q", "origin", "paper-data"], check=True)
    return json.loads(subprocess.run(["git", "show", f"FETCH_HEAD:{path}"], check=True, capture_output=True, text=True).stdout)


def now(fresh: bool = False) -> dict:
    """Everything the four bots need to go on from today."""
    def make():
        engine, fund, crowd = _saved("engine/state.json"), _saved("fund/state.json"), cloud.rows("crowd_trades?select=*&status=eq.open")
        cash = cloud.rows("crowd_days?select=total&order=day.desc&limit=1")[0]["total"]
        members, _ = data.sp500()
        sectors = {data._ticker(r[0]): (r[2], r[3]) for r in data._table(data.SP500_WIKI, "Symbol")[1:]}
        held = {t for x in fund["sleeves"].values() for t in x["pos"]}
        if any(FR.is_option(t) for t in held):
            print("Autopilot holds an option: it is priced with the invented fear index, so its result is rough")
        want = {*members, *FR.core_symbols(), *FUNDS, *TALKED, *engine["swing"]["pos"], *engine["swing"]["watch"], *(x["ticker"] for x in crowd), *(t for t in held if not FR.is_option(t))}
        last = engine["last_day"]
        prices = data.fetch(want, date.fromisoformat(last) - timedelta(420), last)
        return {"prices": {t: s for t, s in prices.items() if s.days[-1] == last}, "members": set(members), "sectors": sectors, "engine": engine, "fund": fund, "crowd": crowd, "crowd_total": float(cash)}
    return _keep("now.pkl", fresh, make)


def history(fresh: bool = False) -> tuple[dict, dict]:
    """(prices since 2006 of every past and present S&P 500 stock Yahoo still has, {month: the members then})"""
    def make():
        at, seen = data.sp500_history()
        prices = data.fetch(seen | FUNDS, FROM, data.last_complete_day(datetime.now(data.ET)))
        return prices, {d[:7]: sorted(at(d)) for d in prices["SPY"].days}
    return _keep("history.pkl", fresh, make)
