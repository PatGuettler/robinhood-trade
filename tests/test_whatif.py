"""The what-if tool: invented days follow the event, the live 10% plan is copied exactly, and nothing leaks back into it."""

import json
import math
import random
import subprocess
from pathlib import Path

import pytest

from engine import swing
from fund.data import Series
from fund.engine import Fund, new_state
from whatif import plans
from whatif.events import EVENTS, GROUPS
from whatif.plans import Plan, follow
from whatif.world import World, sessions

DAYS = sessions("2025-06-30", "2026-12-30")


def series(seed: int, move: float, drift: float = 0.0004) -> Series:
    rnd, x, c = random.Random(seed), 100.0, []
    for _ in DAYS:
        x *= math.exp(rnd.gauss(drift, move))
        c.append(x)
    return Series(list(DAYS), [v * .999 for v in c], c, list(c), [1e6] * len(c), {}, {}, [v * 1.02 for v in c], [v * .98 for v in c])


@pytest.fixture(scope="module")
def prices():
    px = {f"S{k}": series(k, .02 + k / 4000) for k in range(130)}
    return px | {t: series(900 + i, .01) for i, t in enumerate(("SPY", "QQQ", "SMH", "BIL", "TQQQ", "UPRO", "SOXL", "SVXY", "IBIT", "GLD"))} | \
        {t: Series(list(DAYS), [v] * len(DAYS), [v] * len(DAYS), [v] * len(DAYS), [0.0] * len(DAYS), {}, {}, [v] * len(DAYS), [v] * len(DAYS)) for t, v in {"^VIX": 16.0, "^VIX3M": 18.0, "^VXN": 20.0, "^IRX": 4.0}.items()}


@pytest.fixture(scope="module")
def world(prices):
    return World(prices, {"S1": ("Financials", "Banks")}, "2027-06-22")


def test_every_event_builds_a_sound_future(world, prices):
    assert all(g in GROUPS for w in EVENTS.values() for g, *_ in w.get("tilt", []))
    for name, w in EVENTS.items():
        px, days, ev = world.future(name, 1)
        assert len(days) + w.get("shut", 0) == len(world.cal) and px["SPY"].days == DAYS + days
        s, last = px["SPY"].close, prices["SPY"].close[-1]
        for k, level in w["path"].items():                                            # the market passes through every level asked for
            if ev + k <= len(days):
                assert s[len(DAYS) + ev + k - 1] / last == pytest.approx(level, rel=.002), (name, k)
        for t in ("S5", "TQQQ", "^VIX"):
            assert all(l <= min(o, c) + 1e-9 and h >= max(o, c) - 1e-9 and l > 0 for o, h, l, c in zip(px[t].open, px[t].high, px[t].low, px[t].close))
        assert px["S5"].close[:len(DAYS)] == prices["S5"].close                        # the past is not touched
    a, b = (world.future("New pandemic", s)[0]["S5"].close for s in (3, 3))
    assert a == b != world.future("New pandemic", 4)[0]["S5"].close


def test_as_it_is_matches_the_live_plan_exactly(prices):
    members = [t for t in prices if t[0] == "S" and t[1:].isdigit()]
    cal, live = DAYS[260:], swing.new()
    swing.decide(live, prices, members, cal[0])
    for d in cal[1:]:
        swing.step(live, prices, d)
        swing.decide(live, prices, members, d)
    copy = follow(Plan(), prices, cal, lambda d: members, {})
    assert copy["trades"] == live["trades"] and copy["days"] == live["days"] and len(live["trades"]) > 30
    before = (swing.STOP, swing.choose)
    for p in plans.PLANS.values():
        b = follow(p, prices, cal, lambda d: members, {})
        assert b["cash"] >= -1e-6 and (swing.STOP, swing.choose) == before


def test_the_tested_version_2_is_the_live_one(prices):
    members, cal, sectors, live = {t: t for t in prices if t[0] == "S" and t[1:].isdigit()}, DAYS[260:], {}, None
    sectors = {t: ("Tech" if k % 3 else "Energy", "") for k, t in enumerate(sorted(members))}
    for k in range(260, len(DAYS)):
        live = swing.run(live, prices, DAYS[:k + 1], members, {}, False, sectors={t: s for t, (s, _) in sectors.items()})
    tested = follow(plans.PLANS["Jumpy market, and at most 4 per sector (v2)"], prices, cal, lambda d: members, sectors)
    assert tested["trades"] == live["trades"] and tested["days"] == live["days"] and len(live["trades"]) > 15
    assert live["trades"] != follow(Plan(), prices, cal, lambda d: members, sectors)["trades"]


def test_half_the_money_is_half_the_risk_for_what_it_already_owns(prices):
    members, cal = [t for t in prices if t[0] == "S" and t[1:].isdigit()], DAYS[260:]
    own = lambda: follow(Plan(), prices, cal[:40], lambda d: members, {})
    full, half = (follow(Plan(share=s), {t: x for t, x in prices.items() if t != "BIL"}, cal[40:41], lambda d: members, {}, own()) for s in (1, .5))
    worth = swing.value(own())
    assert half["days"][-1]["value"] - worth == pytest.approx((full["days"][-1]["value"] - worth) / 2, abs=.02)


def test_no_buying_in_a_jumpy_market(prices):
    members = [t for t in prices if t[0] == "S" and t[1:].isdigit()]
    cal, calm = DAYS[260:], prices["SPY"]
    c = calm.close[:300] + [calm.close[299] * (.95 if k % 2 else 1.0) for k in range(len(DAYS) - 300)]
    px = {**prices, "SPY": Series(calm.days, c, c, c, calm.volume, {}, {}, c, c)}
    wild = {d for d in cal if plans.jumpy(px["SPY"], d) > .25}
    b = follow(Plan(fear=.25), px, cal, lambda d: members, {})
    after = {cal[i + 1] for i, d in enumerate(cal[:-1]) if d in wild}
    bought = {t["day"] for t in b["trades"] if t["side"] == "BUY"}
    assert after and bought and not bought & after
    assert any(t["day"] in after for t in b["trades"] if t["side"] == "SELL")              # it still sells


def test_a_worthless_option_is_not_bought(monkeypatch, prices):
    f = Fund(new_state(), prices)
    f.start(DAYS[-2])
    monkeypatch.setattr(f, "price", lambda t, day, when: 0.0)
    f._trade(DAYS[-1], {"id": "x", "rebalance": False, "orders": [{"sleeve": "options", "side": "BUY", "ticker": "QQQ 2027-03-19 C 500", "why": ""}]})
    assert not f.st["sleeves"]["options"]["pos"]


def test_the_crowd_runs_in_node(world):
    px, days, _ = world.future("New pandemic", 1)
    pick = {t: [getattr(px[t], k)[-len(days):] for k in ("open", "low", "high", "close")] for t in ("SPY", "S1", "S2", "S3")}
    r = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(Path("whatif/crowd.mjs"))], text=True, capture_output=True,
                       input=json.dumps({"held": [], "total": 100000, "futures": [{"days": days, "prices": pick}]}))
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)[0]
    assert len(got) == 3 and all(-100 < v[0] < 500 and v[1] <= 0 for v in got.values())
