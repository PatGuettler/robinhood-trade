"""Runs the real code of the four bots through one invented future, an evening at a time, from what they own today."""

from __future__ import annotations

import copy
import json
import subprocess
from datetime import date, datetime, time
from pathlib import Path

import numpy as np

from engine import trial
from fund.data import ET
from fund.engine import Fund
from whatif.data import TALKED
from whatif.plans import Plan, follow
from whatif.world import World

CROWD = Path(__file__).with_name("crowd.mjs")


def fall(values) -> float:
    """The worst drop from a high, in percent."""
    v = np.array(values)
    return float((v / np.maximum.accumulate(v) - 1).min() * 100)


def _result(values, start) -> list[float]:
    return [round((values[-1] / start - 1) * 100, 2), round(fall([start, *values]), 2)]


def one(world: World, saved: dict, event: str, seed: int, plans: dict[str, Plan], others: bool = True) -> dict:
    prices, days, _ = world.future(event, seed)
    out = {"event": event, "seed": seed, "days": days, "plans": {}}
    spy = prices["SPY"].close[-len(days) - 1:]
    out["S&P 500"] = _result(spy[1:], spy[0])
    for name, plan in plans.items():
        b = copy.deepcopy(saved["engine"]["swing"])
        worth, sold = b["cash"] + sum(p["shares"] * p["price"] for p in b["pos"].values()), len(b["trades"])
        b = follow(plan, prices, days, lambda d: saved["members"], saved["sectors"], b)
        out["plans"][name] = _result([r["value"] for r in b["days"][-len(days):]], worth)
        if name == "As it is":
            out["worst sale"] = min([t["gain_pct"] for t in b["trades"][sold:] if t["side"] == "SELL"] or [0])
    if not others:
        return out
    shmita = trial.run(copy.deepcopy(saved["engine"]["plan"]), prices, days, False)        # before July 2028 its plan never sells
    out["Shmita"] = _result([r["value"] for r in shmita["days"][-len(days):]], trial.value(saved["engine"]["plan"]))
    f = Fund(copy.deepcopy(saved["fund"]), prices, "whatif")
    start = sum(f.value(s) for s in f.st["sleeves"] if s != "benchmark")
    for d in days:
        f.step(d)
        if f.decision_due():
            f.decide(saved["members"], datetime.combine(date.fromisoformat(d), time(18), ET).isoformat())
    out["Autopilot"] = _result([r["total"] for r in f.equity], start)
    n = len(days)
    out["crowd"] = {t: [[round(x, 4) for x in getattr(prices[t], k)[-n:]] for k in ("open", "low", "high", "close")] for t in {"SPY", *TALKED, *(x["ticker"] for x in saved["crowd"])} if t in prices}
    return out


def crowds(results: list[dict], saved: dict) -> list[dict]:
    """The crowd bot is written in TypeScript, so Node runs it."""
    task = {"held": saved["crowd"], "total": saved["crowd_total"], "futures": [{"days": r["days"], "prices": r.pop("crowd")} for r in results]}
    r = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(CROWD)], input=json.dumps(task), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)
