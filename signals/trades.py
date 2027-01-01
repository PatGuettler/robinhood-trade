"""
Every trade the bot made, one row each, with the market conditions known BEFORE it bought,
and a search for conditions where its trades went better or worse than usual.
"""

from __future__ import annotations

from datetime import date
from math import sqrt
from statistics import mean, pstdev

from fund import options, strategy
from fund import rules as FR
from fund.data import Series
from signals import rules as R

COLS = ["source", "status", "bet", "ticker", "bought_on", "sold_on", "days_held", "return_pct", "sp500_same_days_pct",
        "beat_sp500_by", "profit_usd", "cost_usd", "worst_moment_pct", "best_moment_pct", "why_bought", "why_sold",
        "weekday_bought", "sp500_trend", "fear_level", "vix", "nasdaq_vs_200day_pct", "shmita_year", "jump_pct",
        "volume_times_normal"]
HALF = "2017-01-01"
MIN_TRADES = 15                              # in each half, before a pattern is shown at all


def _price(t: str, px: dict[str, Series], day: str, when: str) -> float | None:
    if FR.is_option(t):
        return options.price(t, px, day, when)
    i = px[t].at(day) if t in px else None
    return None if i is None else getattr(px[t], when)[i]


def _conditions(t: str, sleeve: str, px: dict[str, Series], day: str) -> dict:
    """What was known at the close of `day`, the evening the trade was decided."""
    out = {"weekday_bought": "", "sp500_trend": "", "fear_level": "", "vix": "", "nasdaq_vs_200day_pct": "",
           "shmita_year": "yes" if R.hebrew_year(date.fromisoformat(day)) % 7 == 0 else "no",
           "jump_pct": "", "volume_times_normal": ""}
    if px[FR.MARKET].at(day) is not None:
        out["sp500_trend"] = "up" if strategy._above_average(px[FR.MARKET], day, FR.TREND_DAYS)[0] else "down"
    if px[FR.TREND_FUND].at(day) is not None:
        out["nasdaq_vs_200day_pct"] = round(strategy._above_average(px[FR.TREND_FUND], day, FR.TREND_DAYS)[1] * 100, 1)
    v = _price(FR.VIX, px, day, "close")
    if v:
        out |= {"vix": round(v, 1), "fear_level": "calm" if v < 16 else "normal" if v < 24 else "scared"}
    if sleeve == "breakouts":
        for b in strategy.breakouts(px, [t], day):
            out |= {"jump_pct": round(b["gain"] * 100, 1), "volume_times_normal": round(b["volume"], 1)}
    return out


def trade_rows(journal: list[dict], px: dict[str, Series], plans: list[dict], source: str, last_day: str) -> list[dict]:
    """A trade runs from the first share bought until none are left. Monthly top-ups and trims stay inside it."""
    why = {(p["id"], o["sleeve"], o["ticker"], o["side"]): o["why"] for p in plans for o in p["orders"]}
    made = {p["id"]: p["based_on_close"] for p in plans}
    live, out = {}, []

    def finish(t, sleeve, tr, day, reason):
        value = 0.0
        if not reason:
            p = _price(t, px, day, "close")
            value = tr["qty"] * (tr["last"] if p is None else p)
        cost, profit = tr["cost"], tr["back"] + value - tr["cost"]
        spy, path = px[FR.MARKET], []
        a, b = spy.at(tr["day"]), spy.upto(day) - 1
        first = _price(t, px, tr["day"], "open")
        for d in spy.days[a:b + (0 if reason else 1)] if first else []:
            p = _price(t, px, d, "close")
            path += [(p / first - 1) * 100] if p else []
        # Like the trade: open to open when sold, open to the latest close while still held.
        start = spy.adj[a] * spy.open[a] / spy.close[a]
        end = spy.adj[b] * (spy.open[b] / spy.close[b] if reason else 1)
        ret, market = profit / cost * 100, (end / start - 1) * 100
        if sleeve == "resting" and first:                    # money flows in and out of it every few days, so its return is the market's own, less the cost of trading it
            own, i, j = px[t], px[t].at(tr["day"]), px[t].upto(day) - 1
            ret = (own.adj[j] * (own.open[j] / own.close[j] if reason else 1) / (own.adj[i] * own.open[i] / own.close[i]) * (1 - FR.slippage(t)) / (1 + FR.slippage(t)) - 1) * 100
        out.append({"source": source, "status": "closed" if reason else "open", "bet": sleeve, "ticker": t,
                    "bought_on": tr["day"], "sold_on": day if reason else "",
                    "days_held": (date.fromisoformat(day) - date.fromisoformat(tr["day"])).days,
                    "return_pct": round(ret, 2), "sp500_same_days_pct": round(market, 2),
                    "beat_sp500_by": round(ret - market, 2), "profit_usd": round(profit, 2), "cost_usd": round(cost, 2),
                    "worst_moment_pct": round(min(path + [0]), 1), "best_moment_pct": round(max(path + [0]), 1),
                    "why_bought": tr["why"], "why_sold": reason, **tr["when"],
                    "weekday_bought": date.fromisoformat(tr["day"]).strftime("%A")})

    for r in journal:
        s, t, kind = r["sleeve"], r["ticker"], r["type"]
        if s == FR.BENCHMARK or t in ("", FR.PARK):        # T-bills hold idle cash; they are not a bet
            continue
        k = ("resting", t) if t in FR.REST_FUNDS else (s, t)   # idle money of all the bets together
        q, cash = float(r["qty"]), float(r["cash_delta"])
        tr = live.get(k)
        if kind == "BUY":
            if not tr:
                decided = made.get(r["plan_id"], r["day"])
                tr = live[k] = {"day": r["day"], "qty": 0.0, "cost": 0.0, "back": 0.0, "last": float(r["price"]),
                                     "why": why.get((r["plan_id"], s, t, "BUY"), ""), "when": _conditions(t, s, px, decided)}
            tr["qty"], tr["cost"] = tr["qty"] + q, tr["cost"] - cash
        elif tr and kind in ("SELL", "DIVIDEND", "SPLIT"):
            tr["back"] += cash
            tr["qty"] += q if kind != "DIVIDEND" else 0
            tr["last"] = float(r["price"]) if kind == "SELL" else tr["last"]
            if kind == "SELL" and tr["qty"] < 1e-4:
                reason = why.get((r["plan_id"], s, t, "SELL")) or \
                    ("Delisted or bought out" if r["plan_id"] == "delisted" else "Monthly rebalance")
                finish(t, k[0], tr, r["day"], reason)
                del live[k]
    for (s, t), tr in live.items():
        finish(t, s, tr, last_day, "")
    return sorted(out, key=lambda x: (x["bought_on"], x["bet"], x["ticker"]))


def interest(journal: list[dict], px: dict[str, Series], day: str) -> float:
    """What the T-bills holding idle cash earned, after trading costs."""
    rows = [r for r in journal if r["ticker"] == FR.PARK]
    return sum(float(r["cash_delta"]) for r in rows) + sum(float(r["qty"]) for r in rows if r["type"] in ("BUY", "SELL")) * (_price(FR.PARK, px, day, "close") or 0)


# ── What went well and badly ──────────────────────────────────────────────────

def _bucket(v, edges: list[tuple[float, str]]) -> str:
    return "" if v == "" else next(name for top, name in edges if float(v) < top)


INF = float("inf")
QUESTIONS = {                                # fixed in advance, so nothing here was tuned to look good
    "S&P 500 trend when bought": lambda r: r["sp500_trend"],
    "Market fear when bought": lambda r: r["fear_level"],
    "Weekday bought": lambda r: r["weekday_bought"],
    "Shmita year": lambda r: r["shmita_year"],
    "Nasdaq vs its 200-day average": lambda r: _bucket(r["nasdaq_vs_200day_pct"], [
        (0, "below"), (5, "0-5% above"), (10, "5-10% above"), (INF, "10%+ above")]),
    "Size of the jump": lambda r: _bucket(r["jump_pct"], [(8, "under 8%"), (12, "8-12%"), (INF, "over 12%")]),
    "Trading volume": lambda r: _bucket(r["volume_times_normal"], [
        (5, "3-5x normal"), (8, "5-8x normal"), (INF, "over 8x normal")]),
}


def summary(rows: list[dict]) -> dict:
    x = [r["beat_sp500_by"] for r in rows]
    wins = [r["return_pct"] for r in rows if r["return_pct"] > 0]
    losses = [r["return_pct"] for r in rows if r["return_pct"] <= 0]
    return {"trades": len(rows), "won_pct": round(100 * len(wins) / len(rows)),
            "average_return_pct": round(mean(r["return_pct"] for r in rows), 2),
            "average_win_pct": round(mean(wins), 1) if wins else 0, "average_loss_pct": round(mean(losses), 1) if losses else 0,
            "beat_sp500_by": round(mean(x), 2), "average_days_held": round(mean(r["days_held"] for r in rows))}


def lessons(rows: list[dict]) -> dict:
    """
    For each bet, compares trades inside a condition with that bet's other trades. A pattern "holds up"
    only if the gap points the same way in both halves of history and is too big to be ordinary luck.
    """
    rows = [r for r in rows if r["status"] == "closed"]
    bets, patterns = {}, []
    for bet in [*FR.SLEEVES, "resting"]:
        mine = [r for r in rows if r["bet"] == bet]
        if not mine:
            continue
        bets[bet] = {"all": summary(mine)} | {k: summary(h) for k, h in (
            ("before_2017", [r for r in mine if r["bought_on"] < HALF]),
            ("since_2017", [r for r in mine if r["bought_on"] >= HALF])) if h}
        for question, answer in QUESTIONS.items():
            for a in sorted({answer(r) for r in mine} - {""}):
                gaps, enough = [], True
                for part in (mine, [r for r in mine if r["bought_on"] < HALF], [r for r in mine if r["bought_on"] >= HALF]):
                    x = [r["beat_sp500_by"] for r in part if answer(r) == a]
                    y = [r["beat_sp500_by"] for r in part if answer(r) not in (a, "")]
                    enough &= min(len(x), len(y)) >= MIN_TRADES
                    if not enough:
                        break
                    gaps.append((mean(x) - mean(y), sqrt(pstdev(x) ** 2 / len(x) + pstdev(y) ** 2 / len(y))))
                if not enough:
                    continue
                (gap, err), (g1, _), (g2, _) = gaps
                solid = g1 * g2 > 0 and err > 0 and abs(gap / err) > 2
                patterns.append({"bet": bet, "question": question, "answer": a,
                                 **summary([r for r in mine if answer(r) == a]), "better_than_other_trades_by": round(gap, 2),
                                 "before_2017": round(g1, 2), "since_2017": round(g2, 2), "holds_up": solid})
    patterns.sort(key=lambda p: (not p["holds_up"], -abs(p["better_than_other_trades_by"])))
    return {"bets": bets, "patterns": patterns, "patterns_checked": len(patterns),
            "expected_by_luck": round(len(patterns) * 0.05)}
