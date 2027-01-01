"""
  python -m whatif events                 the four bots through every invented event (about 1 minute)
  python -m whatif events "New pandemic"  only this one
  python -m whatif markets                Autopilot and changes to it, in 2,400 old, mixed, invented and 2027 markets (about 1 minute)
  python -m whatif plans                  safer versions of the 10% plan: 20 real years, then the invented events

Read only: it never changes a bot, a saved record or the site. Each run saves its numbers in .cache/whatif.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from multiprocessing import Pool
from statistics import mean, median, quantiles

from whatif import bots, data, markets
from whatif.events import EVENTS
from whatif.plans import PLANS, follow
from whatif.world import World

UNTIL = "2027-06-22"                          # the end of the trial
STARTS, HALF = 8, "2017-01-01"
CRASHES = {"2008": ("2007-10-09", "2009-03-31"), "2011": ("2011-07-07", "2011-12-30"), "2020": ("2020-02-19", "2020-06-30"), "2022": ("2022-01-03", "2022-12-30")}
CTX: dict = {}


def _future(job):
    return bots.one(CTX["world"], CTX["saved"], *job)


def _past(job):
    name, k = job
    prices, members = CTX["history"]
    cal = [d for d in prices["SPY"].days if d >= "2007-06-01"][k * 63 // STARTS:]
    b = follow(CTX["plans"][name], prices, cal, lambda d: members[d[:7]], CTX["sectors"])
    return name, k, [(r["day"], r["value"], r["spy"]) for r in b["days"]]


def _yearly(rows, i) -> float:
    years = (date.fromisoformat(rows[-1][0]) - date.fromisoformat(rows[0][0])).days / 365.25
    return ((rows[-1][i] / rows[0][i]) ** (1 / years) - 1) * 100


def score(rows, i=1) -> dict:
    part = lambda a, b: [r for r in rows if a <= r[0] <= b]
    out = {"a year": _yearly(rows, i), "to 2016": _yearly(part("0", HALF), i), "since 2017": _yearly(part(HALF, "9"), i), "worst fall": bots.fall([r[i] for r in rows])}
    year = [r[i] for r in rows][::21]
    out["losing years"] = mean(b < a for a, b in zip(year, year[12:])) * 100
    out["bad year"] = quantiles([(b / a - 1) * 100 for a, b in zip(year, year[12:])], n=20)[0]      # 1 year in 20 was worse
    return out | {k: bots.fall([r[i] for r in part(*v)]) for k, v in CRASHES.items()}


def table(head, rows) -> None:
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for r in rows:
        print("| " + " | ".join(x if isinstance(x, str) else f"{x:.1f}" for x in r) + " |")
    print()


def futures(names, times, plans, fresh=False, others=True) -> list[dict]:
    CTX["saved"] = data.now(fresh)
    CTX["world"] = World(CTX["saved"]["prices"], CTX["saved"]["sectors"], UNTIL)
    with Pool() as p:
        return p.map(_future, [(e, s, plans, others) for e in names for s in range(times)])


def cmd_events(a) -> None:
    names = [a.event] if a.event else list(EVENTS)
    res = futures(names, a.times, {"As it is": PLANS["As it is"]}, a.fresh)
    for r, c in zip(res, bots.crowds(res, CTX["saved"])):
        r.update(c)
        r["10% plan"] = r["plans"]["As it is"]
    cols = ["S&P 500", "10% plan", "Autopilot", "Shmita", *c]
    rows = []
    for e in names:
        x = [r for r in res if r["event"] == e]
        rows.append([e, *(f"{median(r[k][0] for r in x):+.0f} ({median(r[k][1] for r in x):.0f})" for k in cols), min(r["worst sale"] for r in x)])
    print(f"Middle of {a.times} versions, percent, with the worst fall on the way in brackets\n")
    table(["Event", *cols, "Worst sale of the 10% plan"], rows)
    (data.CACHE / "events.json").write_text(json.dumps(res))


def cmd_plans(a) -> None:
    CTX.update(history=data.history(a.fresh), plans=PLANS, sectors=data.now(a.fresh)["sectors"])
    with Pool() as p:
        past = p.map(_past, [(n, k) for n in PLANS for k in range(STARTS)], chunksize=1)
    keys = list(score(past[0][2]))
    avg = lambda rows, i=1: [mean(c) for c in zip(*(score(r, i).values() for r in rows))]
    print(f"Real prices, June 2007 on, average of {STARTS} start dates, percent. The crash columns are the worst fall in that crash\n")
    rows = [[n, *avg([r for m, _, r in past if m == n])] for n in PLANS]
    table(["Version", *keys], [["S&P 500 fund", *avg([r for m, _, r in past if m == "As it is"], 2)], *rows])
    res = futures(list(EVENTS), a.times, PLANS, others=False)
    print(f"Invented events, middle of {a.times} versions, percent\n")
    table(["Version", *EVENTS], [[n, *(f"{median(r['plans'][n][0] for r in res if r['event'] == e):+.0f} ({median(r['plans'][n][1] for r in res if r['event'] == e):.0f})" for e in EVENTS)] for n in PLANS])


def cmd_markets(a) -> None:
    for title, head, rows in markets.run(a.times * 15, a.seed, a.fresh):
        print(title + "\n")
        table(head, rows)


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m whatif", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["events", "plans", "markets"])
    ap.add_argument("event", nargs="?", choices=list(EVENTS))
    ap.add_argument("--times", type=int, default=40, help="versions of each event; `markets` makes 15 times as many of each kind")
    ap.add_argument("--seed", type=int, default=1, help="`markets`: another number gives other random markets")
    ap.add_argument("--fresh", action="store_true", help="download prices and holdings again")
    a = ap.parse_args()
    {"events": cmd_events, "plans": cmd_plans, "markets": cmd_markets}[a.command](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
