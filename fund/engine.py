"""
Paper brokerage. The same code runs live and in the backtest.

  * A plan made after one day's close trades at the NEXT market open after the
    moment the plan was written, plus slippage. A late run can never claim an
    earlier price.
  * Real dividends and splits are applied.
  * Every cash or share change is one journal row. Each row's hash covers the
    row before it, so editing history breaks the chain.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, time as dtime

from fund import rules as R
from fund import strategy
from fund.data import ET, Series

JOURNAL_COLS = ["seq", "day", "sleeve", "type", "ticker", "qty", "price", "cash_delta", "cash_after",
                "plan_id", "recorded_at", "hash"]
EQUITY_COLS = ["day", "total", "core", "rotation", "stocks", "benchmark"]


def row_hash(prev: str, row: dict) -> str:
    body = "|".join(str(row[c]) for c in JOURNAL_COLS if c != "hash")
    return hashlib.sha256(f"{prev}|{body}".encode()).hexdigest()


def new_state() -> dict:
    return {"started": None, "last_day": None, "last_decision_month": None, "seq": 0, "hash": "start",
            "sleeves": {}, "pending": None, "marks": {}, "missing": {}}


class Fund:
    def __init__(self, state: dict, prices: dict[str, Series], recorded_at: str = ""):
        self.st, self.px, self.now = state, prices, recorded_at
        self.journal: list[dict] = []
        self.equity: list[dict] = []

    # ── Bookkeeping ───────────────────────────────────────────────────────────

    def _write(self, day, sleeve, kind, ticker="", qty=0.0, price=0.0, cash=0.0, plan_id=""):
        sl = self.st["sleeves"].setdefault(sleeve, {"cash": 0.0, "pos": {}})
        qty, price, cash = round(qty, 6), round(price, 4), round(cash, 2)
        sl["cash"] = round(sl["cash"] + cash, 2)
        if ticker and kind in ("BUY", "SELL", "SPLIT"):
            q = round(sl["pos"].get(ticker, 0) + qty, 6)
            if q > 1e-6:
                sl["pos"][ticker] = q
            else:
                sl["pos"].pop(ticker, None)
        self.st["seq"] += 1
        # Fixed-width text, so the hash is identical after a round trip through CSV.
        row = {"seq": self.st["seq"], "day": day, "sleeve": sleeve, "type": kind, "ticker": ticker,
               "qty": f"{qty:.6f}", "price": f"{price:.4f}", "cash_delta": f"{cash:.2f}",
               "cash_after": f"{sl['cash']:.2f}", "plan_id": plan_id, "recorded_at": self.now}
        row["hash"] = self.st["hash"] = row_hash(self.st["hash"], row)
        self.journal.append(row)

    def start(self, day: str):
        self.st["started"] = self.st["last_day"] = day
        for s, share in {**R.SLEEVES, R.BENCHMARK: 1.0}.items():
            self._write(day, s, "START", cash=R.STARTING_CASH * share)

    def value(self, sleeve: str, price=None) -> float:
        sl = self.st["sleeves"][sleeve]
        price = price or self.st["marks"]
        return sl["cash"] + sum(q * price.get(t, self.st["marks"].get(t, 0)) for t, q in sl["pos"].items())

    def held(self) -> set[str]:
        return {t for sl in self.st["sleeves"].values() for t in sl["pos"]}

    # ── Processing days ───────────────────────────────────────────────────────

    def apply_splits(self, last_day: str):
        """
        Downloaded prices are already restated for every past split, so shares held from
        before are restated once, up front, before any new day is processed.
        """
        for t in sorted(self.held()):
            s = self.px.get(t)
            for d, ratio in sorted((s.splits if s else {}).items()):
                if self.st["last_day"] < d <= last_day:
                    for name, sl in self.st["sleeves"].items():
                        if t in sl["pos"]:
                            self._write(d, name, "SPLIT", t, qty=sl["pos"][t] * (ratio - 1), price=ratio)
                    if t in self.st["marks"]:
                        self.st["marks"][t] /= ratio

    def step(self, day: str):
        """One finished trading day: dividends, trades at the open, valuation at the close."""
        for name, sl in self.st["sleeves"].items():
            for t, q in sorted(sl["pos"].items()):
                amt = self.px[t].divs.get(day) if t in self.px else None
                if amt:
                    self._write(day, name, "DIVIDEND", t, qty=q, price=amt, cash=q * amt)
        plan = self.st["pending"]
        if plan:
            opens = datetime.combine(datetime.fromisoformat(day).date(), dtime(9, 30), ET)
            if opens > datetime.fromisoformat(plan["created_at"]):
                self._trade(day, plan)
                self.st["pending"] = None
        for t in sorted(self.held()):
            i = self.px[t].at(day) if t in self.px else None
            if i is not None:
                self.st["marks"][t] = self.px[t].close[i]
                self.st["missing"].pop(t, None)
            else:
                n = self.st["missing"][t] = self.st["missing"].get(t, 0) + 1
                if n >= R.DELISTED_AFTER_DAYS:      # bought out or delisted: cash out at the last price
                    for name, sl in self.st["sleeves"].items():
                        if t in sl["pos"]:
                            q, p = sl["pos"][t], self.st["marks"][t]
                            self._write(day, name, "SELL", t, qty=-q, price=p, cash=q * p, plan_id="delisted")
                    self.st["missing"].pop(t)
        self.st["marks"] = {t: p for t, p in self.st["marks"].items() if t in self.held()}
        v = {s: round(self.value(s), 2) for s in self.st["sleeves"]}
        self.equity.append({"day": day, "total": round(sum(v[s] for s in R.SLEEVES), 2), **v})
        self.st["last_day"] = day

    def _trade(self, day: str, plan: dict):
        opens = {}
        for t in self.held() | {t for w in plan["targets"].values() for t in w}:
            i = self.px[t].at(day) if t in self.px else None
            if i is not None:
                opens[t] = self.px[t].open[i]
        for name, target in plan["targets"].items():
            sl, total = self.st["sleeves"][name], self.value(name, opens)
            buys = []
            for t in sorted(set(sl["pos"]) | set(target)):
                if t not in opens:
                    continue                         # not trading today: leave it alone
                have, want = sl["pos"].get(t, 0) * opens[t], target.get(t, 0) * total
                if want and abs(want - have) <= R.RESIZE_BAND * want:
                    if len(target) == 1 and sl["cash"] > R.IDLE_CASH * total:
                        buys.append((t, sl["cash"]))
                    continue
                if want > have:
                    buys.append((t, want - have))
                else:
                    p = round(opens[t] * (1 - R.slippage(t)), 4)
                    q = sl["pos"][t] if not want else (have - want) / opens[t]
                    self._write(day, name, "SELL", t, qty=-q, price=p, cash=q * p, plan_id=plan["id"])
            need = sum(b for _, b in buys)
            scale = min(1.0, max(sl["cash"], 0) / need) if need else 0
            for t, dollars in buys:
                p = round(opens[t] * (1 + R.slippage(t)), 4)
                spend = min(dollars * scale, sl["cash"])
                if spend >= 1:
                    self._write(day, name, "BUY", t, qty=spend / p, price=p, cash=-spend, plan_id=plan["id"])

    # ── Deciding ──────────────────────────────────────────────────────────────

    def decision_due(self) -> bool:
        """At the start, then after the first trading day of each month (or the first run after it)."""
        return self.st["last_decision_month"] != self.st["last_day"][:7]

    def decide(self, members, created_at: str) -> dict:
        day = self.st["last_day"]
        etf = strategy.rotation_table(self.px, day)
        stk = strategy.stock_table(self.px, members, day)
        targets = {"core": {R.MARKET: 1.0}, "rotation": strategy.pick_rotation(etf),
                   "stocks": strategy.pick_stocks(stk, self.st["sleeves"]["stocks"]["pos"]),
                   R.BENCHMARK: {R.MARKET: 1.0}}
        plan = {"id": f"plan-{day}", "created_at": created_at, "based_on_close": day, "rules_id": R.rules_id(),
                "targets": targets, "held_before": sorted(self.st["sleeves"]["stocks"]["pos"]),
                "actions": self._actions(targets), "etf_ranking": etf, "stock_ranking": stk}
        self.st["pending"] = {k: plan[k] for k in ("id", "created_at", "targets")}
        self.st["last_decision_month"] = day[:7]
        return plan

    def _actions(self, targets: dict) -> list[dict]:
        """What the plan will do, in plain terms, at the latest prices."""
        out = []
        close = lambda t: self.px[t].close[-1] if t in self.px else self.st["marks"].get(t, 0)
        for name in R.SLEEVES:
            sl, total = self.st["sleeves"][name], self.value(name)
            for t in sorted(set(sl["pos"]) | set(targets[name])):
                have, want = sl["pos"].get(t, 0) * close(t), targets[name].get(t, 0) * total
                if not want:
                    do = "SELL ALL"
                elif not have:
                    do = "BUY"
                elif abs(want - have) <= R.RESIZE_BAND * want:
                    do = "HOLD"
                else:
                    do = "BUY MORE" if want > have else "TRIM"
                out.append({"sleeve": name, "ticker": t, "action": do, "last_price": round(close(t), 2),
                            "dollars": round(have if do in ("SELL ALL", "HOLD") else abs(want - have), 2),
                            "percent_of_sleeve": round(targets[name].get(t, 0) * 100, 1)})
        return out


def dump(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True)
