"""
Checks the record without trusting the engine: re-adds every number, re-derives every
decision from its saved inputs, and compares trades with freshly downloaded prices.
"""

from __future__ import annotations

from datetime import date, datetime, time as dtime

from fund import options, strategy
from fund import rules as R
from fund.data import ET, Series
from fund.engine import row_hash

PRICE_TOL = 0.01          # vendors revise prices slightly
SCORE_TOL = 0.02


def _fresh_price(t: str, fresh: dict[str, Series], day: str, when: str) -> float | None:
    if R.is_option(t):
        return options.price(t, fresh, day, when)
    i = fresh[t].at(day) if t in fresh else None
    return None if i is None else getattr(fresh[t], when)[i]


def _signal_problems(plan: dict, fresh: dict[str, Series]) -> list[str]:
    """Measure the market again. Readings within a hair of a threshold may flip when a vendor revises prices."""
    old, day = plan["signals"], plan["based_on_close"]
    names = [b["ticker"] for b in old["breakouts"] if b["ticker"] in fresh]
    new, bad = strategy.signals(fresh, names, day, old["nasdaq_was_up"]), []
    for key, sleeve, line in (("nasdaq_vs_200day", "turbo", -R.TREND_BUFFER if old["nasdaq_was_up"] else R.TREND_BUFFER), ("vix_vs_3month", "volatility", 1),
                              ("bitcoin_vs_50day", "bitcoin", 0)):
        if abs(new[key] - old[key]) > SCORE_TOL or \
                (new["on"][sleeve] != old["on"][sleeve] and abs(old[key] - line) > 0.002):
            bad.append(f"{plan['id']}: {key} was {old[key]}, now {new[key]}")
    again = strategy.market_readings(fresh, old["markets_on"])
    for t, r in old["markets"].items():
        if t in again and any(abs(again[t][k] - r[k]) > SCORE_TOL for k in ("strength", "vs_average")):
            bad.append(f"{plan['id']}: the strength of {t} was {r['strength']}, now {again[t]['strength']}")
    gone = set(names) - {b["ticker"] for b in new["breakouts"]}
    close_call = {b["ticker"] for b in old["breakouts"] if b["volume"] < R.BREAKOUT_VOLUME * 1.05
                  or b["gap"] < R.BREAKOUT_GAP + .002 or b["gain"] < R.BREAKOUT_GAIN + .002}
    return bad + [f"{plan['id']}: {t} no longer looks like a breakout" for t in sorted(gone - close_call)]


def _check(title: str, how: str, bad: list, n: int) -> dict:
    return {"title": title, "how": how, "status": "fail" if bad else "pass" if n else "waiting",
            "checked": n, "problems": bad[:10]}


def audit(state: dict, journal: list[dict], equity: list[dict], plans: list[dict], fresh: dict[str, Series]) -> dict:
    checks = []

    prev, bad = "start", []
    for i, r in enumerate(journal, 1):
        h = row_hash(prev, r)
        if h != r["hash"] or int(r["seq"]) != i:
            bad.append(f"row {r['seq']} was changed, added or removed")
        prev = r["hash"]
    if state["hash"] != prev:
        bad.append("the account does not match the end of the journal")
    checks.append(_check("No past entry was edited", "Each entry carries a fingerprint of the one before it",
                         bad, len(journal)))

    cash, pos, bad = {}, {}, []
    for r in journal:
        s, k, t, q = r["sleeve"], r["type"], r["ticker"], float(r["qty"])
        p, d = float(r["price"]), float(r["cash_delta"])
        cash[s] = round(cash.get(s, 0) + d, 2)
        expect = {"BUY": -q * p, "SELL": -q * p, "DIVIDEND": q * p, "SPLIT": 0.0}.get(k, d)
        if abs(expect - d) > 0.02:
            bad.append(f"row {r['seq']}: {t} cash should change by {expect:.2f}, recorded {d:.2f}")
        if abs(cash[s] - float(r["cash_after"])) > 0.005 or cash[s] < -0.02:
            bad.append(f"row {r['seq']}: {s} cash is wrong")
        if k == "DIVIDEND" and abs(pos.get((s, t), 0) - q) > 1e-4:
            bad.append(f"row {r['seq']}: dividend on shares not owned")
        if k in ("BUY", "SELL", "SPLIT"):
            pos[(s, t)] = round(pos.get((s, t), 0) + q, 6)
            if pos[(s, t)] < -1e-5:
                bad.append(f"row {r['seq']}: sold more {t} than it owned")
    mine = {k: v for k, v in pos.items() if v > 1e-6}
    theirs = {(s, t): q for s, sl in state["sleeves"].items() for t, q in sl["pos"].items()}
    if mine.keys() != theirs.keys() or any(abs(mine[k] - theirs[k]) > 1e-4 for k in mine):
        bad.append("share counts do not match the journal")
    if abs(sum(float(r["cash_delta"]) for r in journal if r["type"] == "MOVE")) > 0.02:
        bad.append("money moved between sleeves does not cancel out")
    if any(abs(cash.get(s, 0) - sl["cash"]) > 0.005 for s, sl in state["sleeves"].items()):
        bad.append("cash does not match the journal")
    checks.append(_check("The money adds up", "Every balance is recomputed from the first dollar", bad, len(journal)))

    by_id, bad, n = {p["id"]: p for p in plans}, [], 0
    for r in journal:
        if r["type"] not in ("BUY", "SELL") or r["plan_id"] == "delisted":
            continue
        n += 1
        p = by_id.get(r["plan_id"])
        opened = datetime.combine(date.fromisoformat(r["day"]), dtime(9, 30), ET)
        if not p or datetime.fromisoformat(p["created_at"]) >= opened:
            bad.append(f"row {r['seq']}: {r['ticker']} has no plan written before the market opened")
    checks.append(_check("Every trade was announced first", "The plan's timestamp is before that day's market open",
                         bad, n))

    bad, n = [], 0
    for p in plans:
        n += 1
        if p["rules_id"] != R.rules_id():
            continue                                  # made under older rules; other checks still apply
        mine_then: dict = {}
        for r in journal:
            if r["day"] <= p["based_on_close"] and r["type"] in ("BUY", "SELL", "SPLIT") and r["sleeve"] in R.SLEEVES and r["ticker"] not in R.PARKED:
                k = (r["sleeve"], r["ticker"])
                mine_then[k] = round(mine_then.get(k, 0) + float(r["qty"]), 6)
        if {k for k, q in mine_then.items() if q > 1e-6} != {(s, t) for s, ts in p["held"].items() for t in ts}:
            bad.append(f"{p['id']}: holdings used for the decision were wrong")
        if strategy.orders(p["signals"], p["held"], p["based_on_close"]) != \
                [o for o in p["orders"] if o["sleeve"] != R.BENCHMARK]:
            bad.append(f"{p['id']}: orders do not follow from the signals")
        bad += _signal_problems(p, fresh)
    checks.append(_check("Every pick follows the rules", "Signals and orders are worked out again from new downloads",
                         bad, n))

    bad, n = [], 0
    for r in journal:
        if r["type"] not in ("BUY", "SELL") or r["plan_id"] == "delisted":
            continue
        px = _fresh_price(r["ticker"], fresh, r["day"], "open")
        if px is None:
            continue
        n += 1
        seen = datetime.fromisoformat(r["recorded_at"]).astimezone(ET).date().isoformat()
        for d, ratio in (fresh[r["ticker"]].splits.items() if r["ticker"] in fresh else ()):
            px *= ratio if d > seen else 1            # undo splits that happened after we recorded it
        sign = 1 if r["type"] == "BUY" else -1
        expect = px * (1 + sign * R.slippage(r["ticker"]))
        if abs(float(r["price"]) / expect - 1) > PRICE_TOL:
            bad.append(f"row {r['seq']}: {r['ticker']} at {r['price']}, market says {expect:.2f}")
    checks.append(_check("Trade prices were right", "Compared with newly downloaded opening prices (options: the estimate is redone)", bad, n))

    bad = []
    if equity:
        e = equity[-1]
        for s in state["sleeves"]:
            v, complete = cash.get(s, 0), True
            for (sl, t), q in mine.items():
                if sl == s:
                    px = _fresh_price(t, fresh, e["day"], "close")
                    complete &= px is not None
                    v += q * (px or 0)
            if complete and abs(v / float(e[s]) - 1) > PRICE_TOL:
                bad.append(f"{s} is recorded as {float(e[s]):.2f}, recomputed {v:.2f}")
        if abs(sum(float(e[s]) for s in R.SLEEVES) - float(e["total"])) > 0.02:
            bad.append("the total is not the sum of its parts")
    checks.append(_check("The current value is right", "Shares × fresh closing prices + cash", bad, len(equity[-1:])))

    return {"overall": "fail" if any(c["status"] == "fail" for c in checks) else "pass", "checks": checks}
