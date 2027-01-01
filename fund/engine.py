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
from datetime import date, datetime, time as dtime

from fund import options, strategy
from fund import rules as R
from fund.data import ET, Series

JOURNAL_COLS = ["seq", "day", "sleeve", "type", "ticker", "qty", "price", "cash_delta", "cash_after",
                "plan_id", "recorded_at", "hash"]
EQUITY_COLS = ["day", "total", *R.SLEEVES, R.BENCHMARK]


def row_hash(prev: str, row: dict) -> str:
    body = "|".join(str(row[c]) for c in JOURNAL_COLS if c != "hash")
    return hashlib.sha256(f"{prev}|{body}".encode()).hexdigest()


def new_state() -> dict:
    return {"started": None, "last_day": None, "last_plan_day": None, "last_rebalance": None, "seq": 0, "hash": "start",
            "sleeves": {}, "pending": None, "marks": {}, "missing": {}}


class Fund:
    def __init__(self, state: dict, prices: dict[str, Series], recorded_at: str = ""):
        self.st, self.px, self.now = state, prices, recorded_at
        self.journal: list[dict] = []
        self.equity: list[dict] = []

    # ── Bookkeeping ───────────────────────────────────────────────────────────

    def _write(self, day, sleeve, kind, ticker="", qty=0.0, price=0.0, cash=0.0, plan_id=""):
        sl = self.st["sleeves"].setdefault(sleeve, {"cash": 0.0, "pos": {}, "days": {}})
        qty, price, cash = round(qty, 6), round(price, 4), round(cash, 2)
        sl["cash"] = round(sl["cash"] + cash, 2)
        if ticker and kind in ("BUY", "SELL", "SPLIT"):
            q = round(sl["pos"].get(ticker, 0) + qty, 6)
            if ticker in R.PARKED and sleeve != R.BENCHMARK:      # idle money is not a bet: no age, no stop
                sl["pos"][ticker] = q
                if q <= 1e-6:
                    sl["pos"].pop(ticker)
            elif q > 1e-6:
                sl["pos"][ticker] = q
                sl["days"].setdefault(ticker, 0)
                entry = sl.setdefault("entry", {})            # the first price paid; its stop and profit prices count from here
                if kind == "BUY":
                    entry.setdefault(ticker, price)
                elif kind == "SPLIT" and ticker in entry:
                    entry[ticker] = round(entry[ticker] / price, 4)
            else:
                sl.setdefault("entry", {}).pop(ticker, None)
                sl["pos"].pop(ticker, None)
                sl["days"].pop(ticker, None)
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

    def price(self, t: str, day: str, when: str) -> float | None:
        if R.is_option(t):
            return options.price(t, self.px, day, when)
        i = self.px[t].at(day) if t in self.px else None
        return None if i is None else getattr(self.px[t], when)[i]

    # ── Processing days ───────────────────────────────────────────────────────

    def apply_splits(self, last_day: str):
        """
        Downloaded prices are already restated for every past split, so shares held from
        before are restated once, up front, before any new day is processed.
        """
        if any(self.st["last_day"] < d <= last_day for d in self.px[R.TREND_FUND].splits) and \
                any(R.is_option(t) for t in self.held()):
            raise RuntimeError("QQQ split while holding an option: the contract terms must be updated by hand")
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
            close = self.price(t, day, "close")
            if close is not None:
                self.st["marks"][t] = close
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
        for sl in self.st["sleeves"].values():
            sl["days"] = {t: n + 1 for t, n in sl["days"].items()}
        v = {s: round(self.value(s), 2) for s in self.st["sleeves"]}
        self.equity.append({"day": day, "total": round(sum(v[s] for s in R.SLEEVES), 2), **v})
        self.st["last_day"] = day

    def _trade(self, day: str, plan: dict):
        opens = {t: p for t in self.held() | {o["ticker"] for o in plan["orders"]}
                 if (p := self.price(t, day, "open")) is not None}
        for o in plan["orders"]:
            if o["side"] == "SELL" and o["ticker"] in opens:
                self._sell(day, o["sleeve"], o["ticker"], o.get("part", 1.0), opens, plan["id"])
        if plan["rebalance"]:
            if R.MARKET in opens:                     # the yardstick reinvests its dividends, to be a fair fight
                self._buy(day, R.BENCHMARK, R.MARKET, self.st["sleeves"][R.BENCHMARK]["cash"], opens, plan["id"])
            self._rebalance(day, opens, plan["id"])
        for o in plan["orders"]:
            t, name = o["ticker"], o["sleeve"]
            if o["side"] != "BUY" or t not in opens:
                continue
            total = self.value(name, opens)
            if name != R.BENCHMARK and t in R.PARKED:
                self._park(day, name, t, opens, plan["id"])
            elif R.is_option(t):
                cost = round(opens[t] * (1 + R.slippage(t)), 4)
                if cost <= 0:                         # markets were shut for weeks and it expired or became worthless
                    continue
                n = int(total * R.OPTION_SPEND / cost) or int(cost <= total * R.OPTION_MAX_SPEND)
                self._unpark(day, name, n * cost, opens, plan["id"])
                n = min(n, int(self.st["sleeves"][name]["cash"] / cost))
                self._buy(day, name, t, n * cost, opens, plan["id"], qty=n)
            else:
                want = total / R.BREAKOUT_SLOTS if name == "breakouts" else total * o.get("part", 1.0)
                self._unpark(day, name, want, opens, plan["id"])
                self._buy(day, name, t, want, opens, plan["id"])

    def _park(self, day, name, t, opens, plan_id):
        """Puts idle money in one market, a third at most. T-bills take all that is left."""
        sl = self.st["sleeves"][name]
        here = {x: q * opens[x] for x, q in sl["pos"].items() if x in R.PARKED and x in opens}
        idle = sl["cash"] + sum(here.values())
        want = sl["cash"] if t == R.PARK else idle / R.REST_TOP - here.get(t, 0)
        if want <= R.IDLE_CASH * self.value(name, opens):
            return
        if want > sl["cash"] and here.get(R.PARK):
            self._sell(day, name, R.PARK, min(1.0, (want - sl["cash"]) / (here[R.PARK] * (1 - R.slippage(R.PARK)))), opens, plan_id)
        self._buy(day, name, t, want, opens, plan_id)

    def _unpark(self, day, name, need, opens, plan_id):
        """Sells just enough of the idle money's funds for the sleeve to have `need` in cash."""
        sl = self.st["sleeves"][name]
        here = sorted(t for t in sl["pos"] if t in R.PARKED and t in opens)
        have = sum(sl["pos"][t] * opens[t] * (1 - R.slippage(t)) for t in here)
        short = need - sl["cash"]
        for t in here if have and short > 0 else []:
            self._sell(day, name, t, min(1.0, short / have), opens, plan_id)

    def _sell(self, day, name, t, share, opens, plan_id):
        q, p = self.st["sleeves"][name]["pos"].get(t, 0) * share, round(opens[t] * (1 - R.slippage(t)), 4)
        if q:
            self._write(day, name, "SELL", t, qty=-q, price=p, cash=q * p, plan_id=plan_id)

    def _buy(self, day, name, t, dollars, opens, plan_id, qty=None):
        p = round(opens[t] * (1 + R.slippage(t)), 4)
        spend = min(dollars, self.st["sleeves"][name]["cash"])
        if spend >= 1:
            self._write(day, name, "BUY", t, qty=spend / p if qty is None else qty, price=p, cash=-spend, plan_id=plan_id)

    def _rebalance(self, day, opens, plan_id):
        """Once a month, move money from sleeves that grew to sleeves that shrank. Options are never part-sold."""
        value = {s: self.value(s, opens) for s in R.SLEEVES}
        total = sum(value.values())
        gap = {s: value[s] - total * w for s, w in R.SLEEVES.items()}
        if max(abs(gap[s]) / (total * w) for s, w in R.SLEEVES.items()) < R.REBALANCE_BAND:
            return
        pool = 0.0
        for s in [s for s in R.SLEEVES if gap[s] > 1]:
            sl = self.st["sleeves"][s]
            self._unpark(day, s, gap[s], opens, plan_id)
            sellable = {t: q for t, q in sl["pos"].items() if t in opens and t not in R.PARKED and not R.is_option(t)}
            worth = sum(q * opens[t] for t, q in sellable.items())
            if sl["cash"] < gap[s] and worth:
                for t in sorted(sellable):
                    self._sell(day, s, t, min(1.0, (gap[s] - sl["cash"]) / worth), opens, plan_id)
            move = round(min(gap[s], sl["cash"]), 2)
            self._write(day, s, "MOVE", cash=-move, plan_id=plan_id)
            pool += move
        short = {s: -g for s, g in gap.items() if g < 0}
        left = round(pool, 2)
        for i, s in enumerate(short, 1):
            amt = left if i == len(short) else round(pool * short[s] / sum(short.values()), 2)
            left = round(left - amt, 2)
            self._write(day, s, "MOVE", cash=amt, plan_id=plan_id)
            fund = R.SWITCHES.get(s)
            if fund in self.st["sleeves"][s]["pos"] and fund in opens and \
                    self.st["sleeves"][s]["cash"] > R.IDLE_CASH * total * R.SLEEVES[s]:
                room = self.st.get("turbo_size", 1.0) * self.value(s, opens) - self.st["sleeves"][s]["pos"][fund] * opens[fund] if s == "turbo" else float("inf")
                self._buy(day, s, fund, room, opens, plan_id)

    # ── Deciding ──────────────────────────────────────────────────────────────

    def decision_due(self) -> bool:
        """After every trading day. After an outage only the latest day counts; missed ones are not replayed."""
        return self.st["last_plan_day"] != self.st["last_day"]

    @staticmethod
    def _on(sig: dict, sleeve: str) -> bool:
        return bool(sig["option"]) if sleeve == "options" else sig["on"].get(sleeve, True)

    def _exits(self, sig: dict):
        """Adds each holding's price, stop loss and profit target to the signals, so the plan holds all that was used to decide."""
        levels = {}
        for s, (stop, profit) in R.EXITS.items():
            sl = self.st["sleeves"][s]
            if not self._on(sig, s):
                sl["wait"] = False
            sl["exits"] = {t: {"price": round(self.st["marks"][t], 4), "stop": round(paid * (1 - stop), 4), "profit": round(paid * (1 + profit), 4) if profit else None}
                           for t, paid in sorted(sl.get("entry", {}).items()) if t in self.st["marks"]}
            if sl["exits"]:
                levels[s] = sl["exits"]
        sig["exits"], sig["waiting"] = levels, [s for s in R.EXITS if self.st["sleeves"][s].get("wait")]

    def decide(self, members, created_at: str) -> dict | None:
        """Plans for the next open, or None when there is nothing to do."""
        day = self.st["last_day"]
        was_up = self.st.get("trend", R.SWITCHES["turbo"] in self.st["sleeves"]["turbo"]["pos"])
        sig = strategy.signals(self.px, members, day, was_up)
        self.st["trend"] = sig["on"]["turbo"]
        turbo, fund = self.st["sleeves"]["turbo"], R.SWITCHES["turbo"]
        sig["turbo_now"] = round(turbo["pos"].get(fund, 0) * self.st["marks"].get(fund, 0) / max(self.value("turbo"), 1), 2)
        self.st["turbo_size"] = sig["turbo_size"]
        sig["idle"] = [s for s in R.SLEEVES if self.st["sleeves"][s]["cash"] > R.IDLE_CASH * self.value(s)]
        rest = self.st.get("resting")
        week = date.fromisoformat(day).strftime("%G-%V")
        if not rest or rest["week"] != week:              # the first close of each week
            rest = self.st["resting"] = {"week": week, "picked": day, "markets": strategy.market_readings(self.px, day)}
        sig["markets"], sig["markets_on"] = rest["markets"], rest["picked"]
        sig["parked"] = {s: sorted(t for t in self.st["sleeves"][s]["pos"] if t in R.PARKED) for s in R.SLEEVES}
        held = {s: dict(sorted(self.st["sleeves"][s]["days"].items())) for s in R.SLEEVES}
        self._exits(sig)
        todo = strategy.orders(sig, held, day)
        for o in todo:
            if o["side"] == "SELL" and o["ticker"] not in R.PARKED and o["sleeve"] != "breakouts" and self._on(sig, o["sleeve"]) and "days left" not in o["why"] and "part" not in o:
                self.st["sleeves"][o["sleeve"]]["wait"] = True          # stopped out while its signal was still on
        first = self.st["last_plan_day"] is None
        rebalance = not first and self.st["last_rebalance"] != day[:7]
        if first:                                     # the yardstick buys SPY once and holds it
            todo.append({"sleeve": R.BENCHMARK, "side": "BUY", "ticker": R.MARKET, "why": "Yardstick"})
        self.st["last_plan_day"], self.st["last_rebalance"] = day, day[:7]
        if not todo and not rebalance:
            return None
        plan = {"id": f"plan-{day}", "created_at": created_at, "based_on_close": day, "rules_id": R.rules_id(),
                "signals": sig, "held": held, "orders": todo, "rebalance": rebalance,
                "estimates": {o["ticker"]: round(self.price(o["ticker"], day, "close") or 0, 2) for o in todo}}
        self.st["pending"] = {k: plan[k] for k in ("id", "created_at", "orders", "rebalance")}
        return plan


def dump(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True)
