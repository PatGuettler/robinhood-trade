"""
Safer versions of the 10% plan, for testing only. Each one runs the live plan's own code (engine/swing.py) and then changes the orders it
set, so the live bot is never touched and `as it is` gives exactly its results.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import log, sqrt

from engine import swing
from fund.data import Series

BENCH = "SPY"


@dataclass(frozen=True)
class Plan:
    trend: int = 0               # under the S&P 500's average of this many days: stop buying
    leave: bool = False          # ...and sell everything too
    stop: float = swing.STOP
    share: float = 1.0           # part of the money it may use
    skip: int = 0                # leave out this many of the jumpiest stocks from the watch list
    brake: int = 0               # this many stop losses within 10 days: no buying for 20 days
    fear: float = 0.0            # no buying while the S&P 500 moves more than this (yearly, 20 days)
    fear_days: int = 20          # days it measures that over
    pace: int = 0                # buys a day at most
    sector: int = 0              # stocks from one sector at most
    bills: bool = False          # waiting money earns T-bill interest


PLANS = {
    "As it is": Plan(),
    "Stop buying under the 200-day average": Plan(trend=200),
    "Sell all under the 200-day average": Plan(trend=200, leave=True),
    "Tighter stop loss, 10%": Plan(stop=.10),
    "Wider stop loss, 30%": Plan(stop=.30),
    "Use half the money": Plan(share=.5),
    "Calmer stocks": Plan(skip=100),
    "Pause after 4 stop losses in 10 days": Plan(brake=4),
    "Stop buying when the market is jumpy": Plan(fear=.25),
    "Same, stricter limit": Plan(fear=.20),
    "Same, looser limit": Plan(fear=.30),
    "Jumpy market, and at most 4 per sector": Plan(fear=.25, sector=4),
    "At most 2 buys a day": Plan(pace=2),
    "At most 4 stocks per sector": Plan(sector=4),
    "Waiting money in T-bills": Plan(bills=True),
}


def falling(spy: Series, day: str, n: int) -> bool:
    i = spy.at(day)
    return i is not None and i + 1 >= n and spy.adj[i] < sum(spy.adj[i + 1 - n:i + 1]) / n


def jumpy(spy: Series, day: str, n: int = 20) -> float:
    """How much the S&P 500 has moved from day to day over n days, as a yearly rate. About 0.12 is calm, 0.25 is a scare, 0.80 was March 2020."""
    i = spy.at(day)
    return sqrt(sum(log(spy.adj[k] / spy.adj[k - 1]) ** 2 for k in range(i + 1 - n, i + 1)) / n * 252) if i and i >= n else 0.0


def _choose(plan: Plan):
    """The live watch list, or the next 100 after the `skip` jumpiest."""
    if not plan.skip:
        return swing.choose

    def pick(prices, members, day):
        moves = {t: swing.swing(s, i) for t in members if (s := prices.get(t)) and (i := s.at(day)) is not None and i >= swing.HISTORY and s.close[i] > swing.MIN_PRICE}
        return sorted(moves, key=lambda t: (-moves[t], t))[plan.skip:plan.skip + swing.WATCH]
    return pick


def adjust(b: dict, plan: Plan, prices: dict[str, Series], day: str, sectors: dict) -> None:
    """Changes tonight's orders the way `plan` says."""
    spy, buys = prices[BENCH], [o for o in b["orders"] if o["side"] == "BUY"]
    down = plan.trend and falling(spy, day, plan.trend)
    if plan.brake:
        recent = [r["day"] for r in b["days"][-10:]] if b.get("days") else []
        if recent and sum(t["side"] == "SELL" and t["why"].startswith("stop loss") and t["day"] >= recent[0] for t in b["trades"][-80:]) >= plan.brake:
            b["rest"] = 20
        elif b.get("rest"):
            b["rest"] -= 1
    if down or b.get("rest") or (plan.fear and jumpy(spy, day, plan.fear_days) > plan.fear):
        buys = []
    if plan.sector:
        count, kept = {}, []
        for t in b["pos"]:
            count[sectors.get(t, (t,))[0]] = count.get(sectors.get(t, (t,))[0], 0) + 1
        for o in buys:
            k = sectors.get(o["ticker"], (o["ticker"],))[0]
            if count.get(k, 0) < plan.sector:
                kept.append(o)
                count[k] = count.get(k, 0) + 1
        buys = kept
    if plan.pace:
        buys = buys[:plan.pace]
    sells = [o for o in b["orders"] if o["side"] == "SELL"]
    if down and plan.leave:
        sells = [{**o, "limit": None, "why": "the market is under its long average"} for o in sells]
    b["orders"] = sells + buys


def follow(plan: Plan, prices: dict[str, Series], cal: list[str], members, sectors: dict, state: dict | None = None) -> dict:
    """Trades every day of `cal`. `members`: the S&P 500 on a given day. Settings of engine/swing.py are put back afterwards."""
    b, bills, live = state or swing.new(), prices.get("BIL"), (swing.STOP, swing.choose)
    locked = swing.value(b) * (1 - plan.share)                     # kept out of the plan, also from what it already owns
    b["cash"] *= plan.share
    for p in b["pos"].values():
        p["shares"] *= plan.share
    first = not state
    swing.STOP, swing.choose = plan.stop, _choose(plan)
    try:
        for k, d in enumerate(cal):
            if k or not first:
                swing.step(b, prices, d)
                if (plan.bills or locked) and bills and (i := bills.at(d)):
                    up = bills.adj[i] / bills.adj[i - 1]
                    b["cash"] *= up if plan.bills else 1
                    locked *= up
                b["days"][-1]["value"] += locked
            swing.decide(b, prices, members(d), d)
            adjust(b, plan, prices, d, sectors)
    finally:
        swing.STOP, swing.choose = live
    return b
