"""
  python -m engine run    scan every market, update the pretend portfolios, decide what to hold next
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from engine import book, boost, brain, ledger, scan, spread, swing, targets, trial
from fund import data
from paper.storage import LocalStorage
from signals import cloud
from signals.movers import mix_out
from signals.study import SWITCH_COST

START_MONEY = 100_000.0
WAIT_DAYS = 6                                # after this many days without a new shmita check, go on with its last answer
FORMAT = 10                                  # raise when latest.json gains fields: the next run then rewrites it
SLOTS = {"stocks": 20, "funds": 5}
REVIEW_DAYS = 20                             # trading days between changes of the picks
NAMES = {"stocks": "Best stocks", "funds": "Best world funds", "mix": "Calendar mix",
         "autopilot": "Autopilot bot", "crowd": "Boomers",
         "momentum": "Day trade: chase strength", "rebound": "Day trade: buy the rebound", "breakout": "Day trade: morning breakout",
         "last_half_hour": "Day trade: last half hour"}
DAY_IDEAS = ("momentum", "rebound", "breakout", "last_half_hour")
NEEDED = {"stocks": 250, "funds": 250, "mix": 250, "autopilot": 250}               # the rest settle within a day: 60
DAY_COLS = ["day", "engine_value", "spy_value", *NAMES, "spy", "stock_share", "boost"]


def new_state() -> dict:
    return {"last_day": None, "since_review": 0, "base": START_MONEY, "value": START_MONEY, "spy_value": START_MONEY, "weights": {brain.CORE: 1.0},
            "books": {k: {"held": {}, "cash": 1.0, "want": None, "slots": n, "trades": []} for k, n in SLOTS.items()}}


def rebase(st: dict, log: list[dict]) -> float:
    """Every account started with $10,000 until 2026-12-30. Restates the record as if it had been START_MONEY; results in percent stay the same."""
    k = START_MONEY / st.get("base", 10_000.0)
    if k == 1:
        return k
    st["base"] = START_MONEY
    st["value"], st["spy_value"] = st["value"] * k, st["spy_value"] * k
    for r in log:
        r.update({c: round(float(r[c]) * k, 2) for c in ("engine_value", "spy_value")})
    boosted, options = st.get("boost"), st.get("spread")
    lists = [st.get("main", []), *(b["trades"] for b in st["books"].values()), boosted["book"]["trades"] if boosted else [], options["trades"] if options else []]
    for t in (t for x in lists for t in x):
        t["amount"] = round(t["amount"] * k, 2)
    if boosted:
        for g in [boosted["goal"], *boosted["goals"]]:
            g.update({c: round(g[c] * k, 2) for c in ("from", "target", "value") if c in g})
    if options:
        options["cash"] *= k
        if options["pos"]:
            options["pos"]["n"] = round(options["pos"]["n"] * k)
        for t in options["tries"]:
            t["value"] = round(t["value"] * k, 2)
        for t in options["trades"]:
            if "contracts" in t:
                t["contracts"] = round(t["contracts"] * k)
    return k


def outside(fund_dir: Path, rows=cloud.rows) -> dict[str, dict[str, float]]:
    """{source: {day: return in percent}} for everything that keeps its own record."""
    out: dict[str, dict[str, float]] = {k: {} for k in NAMES if k not in SLOTS and k != "mix"}
    eq = LocalStorage(fund_dir).read_csv("equity.csv")
    out["autopilot"] = {b["day"]: (float(b["total"]) / float(a["total"]) - 1) * 100 for a, b in zip(eq, eq[1:])}
    try:
        for r in rows("day_trade_days?order=day.desc&limit=1000"):
            if r["strategy"] in DAY_IDEAS:
                out[r["strategy"]][r["day"]] = float(r["avg_pct"])
        by: dict[str, list[float]] = {}
        for r in rows("crowd_calls?ret_1d=not.is.null&order=day.desc&limit=1000"):
            by.setdefault(r["day"], []).append(float(r["ret_1d"]))
        out["crowd"] = {d: sum(v) / len(v) for d, v in by.items()}
    except Exception as e:  # noqa: BLE001: these sources simply have no say today
        print("could not read the day-trade and crowd records:", e)
    return out


def run(root: Path, fund_dir: Path, signals_dir: Path, last: str, load=None, rows=cloud.rows) -> int:
    store, sig = LocalStorage(root), LocalStorage(signals_dir).read_json("latest.json")
    if not sig:
        raise RuntimeError("no market signals yet")
    st = store.read_json("state.json") or new_state()
    redo = (store.read_json("latest.json") or {}).get("format") != FORMAT
    if st["last_day"] and st["last_day"] >= last and not redo:
        print("already done for", last)
        return 0
    names = {**scan.listed_stocks(), **scan.FUNDS} if load is None else load[0]
    try:
        members = data.sp500()[0] if load is None else (*load, {}, {})[2]
    except Exception as e:  # noqa: BLE001: the 10% plan keeps its present list until the next run
        members = {}
        print("could not read the S&P 500 list:", e)
    since = date.fromisoformat(st["last_day"] or last) - timedelta(days=400)
    held = {t for b in st["books"].values() for t in [*b["held"], *(b["want"] or [])]}
    held |= boost.NEED
    wanted = set(names) | held | {brain.CORE, brain.CASH}
    plan = st.get("swing") or swing.new()
    second = st.get("swing2") or swing.new()
    also = {*members, *swing.ALWAYS, *targets.LIST, *plan["watch"], *plan["pos"], *second["watch"], *second["pos"]} if members or plan["pos"] else set()
    prices = data.fetch(wanted | spread.NEED | also, since, last) if load is None else load[1]
    cal = prices[brain.CORE].days
    today = cal[-1]
    if st["last_day"] and today < st["last_day"]:              # Yahoo blanks the last close for a while some nights
        raise RuntimeError(f"prices only reach {today}, but {st['last_day']} is already on record; nothing changed")
    if st["last_day"] == today and not redo:
        print("no new trading day")
        return 0
    if sig.get("as_of", today) < today and st["last_day"] and (date.fromisoformat(today) - date.fromisoformat(st["last_day"])).days < WAIT_DAYS:
        raise RuntimeError(f"the shmita check only reaches {sig['as_of']}; nothing changed, the next run tries again")      # a sell must not be missed
    if len(prices) < 0.7 * len(wanted) or not prices.get(brain.CASH) or any(t not in prices for t in held):
        raise RuntimeError(f"only {len(prices)} of {len(wanted)} prices arrived; nothing changed")

    log, other = store.read_csv("days.csv"), outside(fund_dir, rows)
    scale = rebase(st, log)
    other["crowd"] = {cal[cal.index(d) + 1]: v for d, v in other["crowd"].items() if d in cal[:-1]}      # a call pays off the next day
    if st["last_day"] is None:
        st["last_day"] = today
        st["since_review"] = REVIEW_DAYS                               # choose the first picks tonight
    # What the main money is in, and every change to it. It trades at the evening's closing prices.
    main = st.setdefault("main", [{"day": log[0]["day"] if log else st["last_day"], "side": "BUY", "ticker": k, "share": w, "amount": round(START_MONEY * w, 2),
                                   "price": round(book.quote(prices[k], log[0]["day"] if log else st["last_day"]), 2), "why": "the shmita plan says to be in stocks"}
                                  for k, w in st["weights"].items() if w and k in prices])
    grow = lambda t, a, b: (book.ratio(prices[t], a, b) - 1) * 100
    for d in [d for d in cal if d > st["last_day"]]:
        p = st["last_day"]
        got = {k: book.step(b, prices, p, d) for k, b in st["books"].items()}
        got |= {k: v[d] for k, v in other.items() if d in v}
        if "boost" in st:
            got["boost"] = boost.step(st["boost"], prices, p, d)
        spy, bills = grow(brain.CORE, p, d), grow(brain.CASH, p, d)
        away = mix_out(date.fromisoformat(d), st.get("shmita_out", False))
        got["mix"] = (bills if away else spy) - (SWITCH_COST * 100 if away != st.get("mix_away", away) else 0)
        st["mix_away"] = away
        pay = {brain.CORE: spy, brain.CASH: bills, **got}
        st["value"] *= 1 + sum(w * pay.get(k, 0) for k, w in st["weights"].items()) / 100
        st["spy_value"] *= 1 + spy / 100
        log.append({"day": d, "engine_value": round(st["value"], 2), "spy_value": round(st["spy_value"], 2), "spy": round(spy, 4),
                    "stock_share": st.get("in_stocks", 1.0), **{k: round(v, 4) for k, v in got.items()}})
        st["last_day"], st["since_review"] = d, st["since_review"] + 1

    stocks = scan.rank({t: s for t, s in prices.items() if t in names and t not in scan.FUNDS and t not in (brain.CORE, brain.CASH, *spread.NEED) and t not in boost.NEED}, today, stocks=True)
    funds = scan.rank({t: s for t, s in prices.items() if t in scan.FUNDS}, today)
    ranked = {"stocks": stocks, "funds": funds}
    swings = {k: {r["ticker"]: r["swing_pct"] for r in v} for k, v in ranked.items()}
    for k, b in st["books"].items():
        for t, p in b.get("pos", {}).items():                      # bought before targets existed (2026-12-30)
            if "target" not in p and t in swings[k]:
                p["target"] = round(book.target(swings[k][t]), 4)
    if st["since_review"] >= REVIEW_DAYS:
        for k, b in st["books"].items():
            b["sell"] = book.exits(b)
            b["want"] = book.choose([r for r in ranked[k] if r["ticker"] not in b["sell"]], b["held"], b["slots"])
            b["trades"] = b["trades"][-200:]
            b["targets"] = {t: round(book.target(swings[k][t]), 4) for t in b["want"] if t in swings[k]}
            b["reasons"] = {r["ticker"]: f"number {r['rank']} of {len(ranked[k]):,}: {r['year_pct']:+.0f}% over the past year with a steady price, and above its 200-day average" for r in ranked[k] if r["ticker"] in b["want"]}
        st["since_review"] = 0
    else:
        for b in st["books"].values():
            if b["want"] is None:
                b["sell"] = book.exits(b)

    # The autopilot and day-trade records are longer than this log only at the start, so judge on the log alone.
    judged = {}
    for k in NAMES:
        got = sorted(set(other.get(k, {})) & set(cal)) if k in other else [r["day"] for r in log if r.get(k) not in (None, "")]
        ret = other[k] if k in other else {r["day"]: float(r[k]) for r in log if r.get(k) not in (None, "")}
        before = lambda d: cal[cal.index(d) - 1]
        spy_on = {r["day"]: float(r["spy"]) for r in log} | {d: grow(brain.CORE, before(d), d) for d in got if d in cal[1:]}
        judged[k] = {"name": NAMES[k], **brain.verdict([ret[d] - spy_on[d] for d in got if d in spy_on], NEEDED.get(k, 60))}
    share = brain.stock_share(sig["signals"]["calendar"]["state"])
    weights = brain.decide(judged, 1.0) if share else {brain.CORE: 1.0, brain.CASH: 0.0}
    weights = {"boost": weights.pop(brain.CORE), **{k: w for k, w in weights.items() if k != brain.CASH}}      # boost moves to T-bills by itself
    st["shmita_out"] = share == 0
    old = st["weights"]
    moved = sum(abs(weights.get(k, 0) - old.get(k, 0)) for k in set(weights) | set(old))
    st["value"] *= 1 - moved * book.COST / 2
    st["weights"] = weights
    for k in sorted(set(weights) | set(old), key=lambda k: weights.get(k, 0) - old.get(k, 0)):        # sales first
        change = weights.get(k, 0) - old.get(k, 0)
        if abs(change) > 0.001 and k != "boost":                   # boost keeps its own list of trades
            main.append({"day": today, "side": "BUY" if change > 0 else "SELL", "ticker": k, "share": round(weights.get(k, 0), 2), "amount": round(abs(change) * st["value"], 2),
                         "price": round(book.quote(prices[k], today), 2) if k in prices else None,
                         "why": "moved to the plan that aims to double" if k in (brain.CORE, brain.CASH) else f"{NAMES.get(k, k)} {'earned' if change > 0 else 'lost'} its say"})
    st["main"] = main[-200:]
    if "boost" not in st:
        st["boost"] = boost.new(st["value"] * weights["boost"], today)
    seen = boost.decide(st["boost"], prices, today, st["value"], share == 0)
    st["in_stocks"] = 0.0 if (st["boost"]["book"]["want"] or list(st["boost"]["book"]["held"])) == [boost.CASH] else 1.0

    st["spread"] = spread.run(st.get("spread"), prices, [d for d in cal if d <= today], share == 0)

    st["sectors"] = (data.sectors() if load is None else (*load, {}, {}, {})[3]) or st.get("sectors") or {}
    ten = st.get("swing")
    if ten and members and trial.EVE in cal and ten["started"] > trial.EVE and not ten["trades"]:
        ten = None                                                 # it had not traded yet on 2026-12-30: start it with the trial
    st["swing"] = swing.run(ten, prices, cal, members, {**names, **members}, share == 0, trial.EVE if members else None, mixed=st["sectors"])
    if st["sectors"] and (st.get("swing2") or members):            # version 2: the same plan with two more rules for buying
        st["swing2"] = swing.run(st.get("swing2"), prices, cal, members, {**names, **members}, share == 0, trial.EVE, st["sectors"], mixed=st["sectors"])
    st["plan"] = trial.run(st.get("plan"), prices, cal, share == 0)

    picks = {}
    for k, b in st["books"].items():
        target = b["want"] if b["want"] is not None else [t for t in b["held"] if t not in b["sell"]]
        by = {r["ticker"]: r for r in ranked[k]}

        def show(t):
            p, r, price = b.get("pos", {}).get(t) if t in b["held"] else None, by.get(t, {}), book.quote(prices[t], today)
            return {"ticker": t, "name": names.get(t, ""), "price": round(price, 2), "year_pct": round(r["year_pct"], 1) if r else None, "rank": r.get("rank"),
                    "sell_below": round(book.exit_price(p, price), 2), "take_profit": (x := book.profit_price(p, price, (b.get("targets") or {}).get(t))) and round(x, 2), "new": t not in b["held"], "bought": p and p["bought"], "paid": p and p["paid"],
                    "gain_pct": round((p["now"] - 1) * 100, 1) if p else None,
                    "value": round(b["held"][t] * book.MONEY, 2) if t in b["held"] else None}

        leaving = sorted(set(b["held"]) - set(target))
        why = b.get("sell") or {}
        picks[k] = {"rows": [show(t) for t in target], "scanned": len(ranked[k]), "selling": leaving,
                    "exits": [{**show(t), "why": why.get(t, "no longer near the top")} for t in leaving],
                    "done": [t for t in b["trades"] if t["day"] == today], "history": [{**t, "name": names.get(t["ticker"], "")} for t in b["trades"][-200:]],
                    "value": round((sum(b["held"].values()) + b["cash"]) * book.MONEY, 2), "next_review_in": REVIEW_DAYS - st["since_review"], "changing": b["want"] is not None, "of": b["slots"]}
    boosted = boost.show(st["boost"], prices, today, st["value"], weights["boost"], seen)
    options = st["spread"].get("show")
    rows_, spy = store.read_csv("trades.csv"), prices[brain.CORE]
    for r in rows_ if scale != 1 else ():
        if r["account"] != "swing":                               # it always had $100,000
            r.update({c: round(float(r[c]) * scale, 4 if c == "quantity" else 2) for c in ("quantity", "amount_usd", "profit_usd") if r[c] not in ("", None)})
    for k, p in picks.items():
        held = {r["ticker"]: {**r, "exit": (f"reaches ${r['take_profit']:,.2f} for a profit, or " if r["take_profit"] else "") + f"closes under ${r['sell_below']:,.2f}"} for r in [*p["rows"], *p["exits"]] if r["gain_pct"] is not None}
        events = [{**t, "why": t.get("why") or "among the strongest and steadiest of the past year when the list was made"} if t["side"] == "BUY" else t for t in p["history"]]
        rows_ = ledger.update(rows_, k, NAMES[k], "stock" if k == "stocks" else "fund", events, held, spy, today)
    rows_ = ledger.update(rows_, "main", "Stay in the S&P 500", "fund", [t for t in st["main"] if t["ticker"] in (brain.CORE, brain.CASH)], {}, spy, today, at_close=True)
    exit_at = "a market is worth buying again" if boosted["holding"] and boosted["holding"][0]["ticker"] == boost.CASH else f"{boosted['pick']['name']} ({boosted['pick']['market']}) closes under ${boosted['pick']['sell_below']:,.2f}, or the money doubles"
    rows_ = ledger.update(rows_, "main", "Double it: strongest market, 3x fund", "fund", boosted["history"], {h["ticker"]: {**h, "exit": exit_at} for h in boosted["holding"]}, spy, today)
    lead = st["swing"].get("show")
    if lead:
        rows_ = ledger.update(rows_, "swing", "10% plan", "stock", lead["history"], {h["ticker"]: h for h in lead["holding"]}, spy, today, cost=swing.COST)
    lead2 = (st.get("swing2") or {}).get("show")
    if lead2:
        rows_ = ledger.update(rows_, "swing2", "10% v2", "stock", lead2["history"], {h["ticker"]: h for h in lead2["holding"]}, spy, today, cost=swing.COST)
    steady = trial.show(st["plan"], prices, today)
    rows_ = ledger.update(rows_, "shmita", "Shmita plan", "fund", steady["history"], {h["ticker"]: h for h in steady["holding"]}, spy, today, cost=trial.COST)
    if options:                                                   # their prices already include the cost of trading
        rows_ = ledger.update(rows_, "options", "Double it: S&P 500 options", "option", options["history"], {h["ticker"]: h for h in options["holding"]}, spy, today, cost=0)
    store.write_csv("trades.csv", rows_, ledger.COLS)
    moves = sorted(({"ticker": t, "name": n, "month_pct": round(m, 1)} for t, n in scan.FUNDS.items() if t in prices and (m := scan.month_gain(prices[t], today)) is not None),
                   key=lambda r: -r["month_pct"])
    store.write_csv("days.csv", log, DAY_COLS)
    store.write_json("state.json", st)
    store.write_json("latest.json", {
        "format": FORMAT, "base": START_MONEY, "as_of": today, "updated_at": datetime.now(data.ET).isoformat(timespec="seconds"), "looked_at": len(prices), "weights": weights,
        "changed": moved > 0.001, "stock_share": st["in_stocks"], "swing": lead, "swing2": lead2, "plan": steady, "trial": {"start": trial.START, "end": trial.END, "live": trial.LIVE, "live_v2": trial.LIVE_V2, "money": trial.MONEY}, "boost": boosted, "options": options, "trend": sig["signals"]["trend"]["state"], "shmita": sig["signals"]["calendar"]["state"],
        "sources": judged, "picks": picks, "strongest": moves[:4], "weakest": moves[-3:][::-1], "value": round(st["value"], 2), "spy_value": round(st["spy_value"], 2),
        "main": st["main"], "main_price": {k: round(book.quote(prices[k], today), 2) for k, w in weights.items() if w and k in prices},
        "since": log[0]["day"] if log else today, "days": [{k: r[k] for k in ("day", "engine_value", "spy_value")} for r in log[-500:]]})
    print(json.dumps({"as_of": today, "prices": len(prices), "stocks": len(stocks), "funds": len(funds), "weights": weights}))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m engine", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run"])
    ap.add_argument("--data-dir", default=".paper-data/engine")
    ap.add_argument("--fund-dir", default=".paper-data/fund")
    ap.add_argument("--signals-dir", default=".paper-data/signals")
    a = ap.parse_args()
    Path(a.data_dir).mkdir(parents=True, exist_ok=True)
    return run(Path(a.data_dir), Path(a.fund_dir), Path(a.signals_dir), data.last_complete_day(datetime.now(data.ET)))


if __name__ == "__main__":
    sys.exit(main())
