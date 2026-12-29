"""The main money: picks without peeking, fills at the next open, gets out when it should, and keeps a doubled account safe."""

from datetime import date, timedelta

import pytest

from engine import boost
from fund.data import Series

DAYS = [d.isoformat() for k in range(1100) if (d := date(2026, 1, 1) + timedelta(k)).weekday() < 5]


def line(*parts):
    """[(days, daily gain)] -> prices"""
    px, x = [], 100.0
    for n, g in parts:
        for _ in range(n):
            x *= 1 + g
            px.append(x)
    n = len(px)
    return Series(DAYS[:n], [p * 0.99 for p in px], px, list(px), [1e7] * n)


def world(spy, qqq, smh):
    out = {"SPY": spy, "QQQ": qqq, "SMH": smh}
    return out | {f: out[t] for t, (f, _) in boost.MARKETS.items()} | {"BIL": line((len(spy.days), 0.0001))}


def run(px, start, end, value=10_000.0, shmita=lambda d: False):
    b, v = boost.new(value, DAYS[start]), value
    boost.decide(b, px, DAYS[start], v, shmita(DAYS[start]))
    for i in range(start + 1, end):
        v *= 1 + boost.step(b, px, DAYS[i - 1], DAYS[i]) / 100
        boost.decide(b, px, DAYS[i], v, shmita(DAYS[i]))
    return b, v


FLAT, UP = line((700, 0.0002)), line((700, 0.001))


def test_buys_the_strongest_at_the_next_open():
    b = boost.new(10_000, DAYS[300])
    seen = boost.decide(b, world(FLAT, UP, FLAT), DAYS[300], 10_000, False)
    assert [r["market"] for r in seen][0] == "QQQ" and b["book"]["want"] == ["TQQQ"] and not b["book"]["held"]
    px = world(FLAT, UP, FLAT)
    boost.step(b, px, DAYS[300], DAYS[301])
    t = b["book"]["trades"][0]
    assert (t["side"], t["ticker"], t["day"], t["price"]) == ("BUY", "TQQQ", DAYS[301], round(UP.open[301], 2)) and "strongest" in t["why"]


def test_later_prices_change_nothing():
    cut = {k: Series(*(x[:301] for x in (s.days, s.open, s.close, s.adj, s.volume))) for k, s in world(FLAT, UP, FLAT).items()}
    assert boost.read(cut, DAYS[300]) == boost.read(world(FLAT, UP, FLAT), DAYS[300])


def test_switches_only_once_a_month_but_leaves_any_day():
    chips = line((320, 0.0), (380, 0.004))                                 # becomes the strongest in the middle of a month
    b, _ = run(world(FLAT, UP, chips), 300, 420)
    buys = [t for t in b["book"]["trades"] if t["side"] == "BUY"]
    assert [t["ticker"] for t in buys] == ["TQQQ", "SOXL"] and DAYS[DAYS.index(buys[1]["day"]) - 2][:7] != buys[1]["day"][:7]
    crash = line((330, 0.001), (40, -0.02), (330, 0.0))
    b, v = run(world(crash, crash, crash), 300, 360)
    sale = next(t for t in b["book"]["trades"] if t["side"] == "SELL")
    assert set(b["book"]["held"]) == {"BIL"} and "200-day" in sale["why"] and v > 7_000


def test_the_shmita_signal_comes_first():
    b, _ = run(world(UP, UP, UP), 300, 330, shmita=lambda d: d >= DAYS[310])
    assert set(b["book"]["held"]) == {"BIL"} and [t["day"] for t in b["book"]["trades"] if t["side"] == "SELL"] == [DAYS[311]]


def test_stops_at_double_and_starts_again_next_year():
    fast = line((280, 0.001), (420, 0.006))
    px = world(fast, fast, fast)
    b, v = run(px, 300, 500)
    assert b["goal"]["reached"] and set(b["book"]["held"]) == {"BIL"} and 20_000 <= v < 21_500
    b, v = run(px, 300, 600)
    assert len(b["goals"]) == 1 and b["goals"][0]["reached"] and b["goal"]["target"] == pytest.approx(2 * b["goal"]["from"], abs=0.02) and set(b["book"]["held"]) != {"BIL"}


def test_page_facts_add_up():
    px = world(FLAT, UP, FLAT)
    b, v = run(px, 300, 310)
    s = boost.show(b, px, DAYS[309], v, 1.0, boost.read(px, DAYS[309]))
    assert s["next"] is None and s["holding"][0]["value"] == pytest.approx(v, abs=0.01) and s["pick"]["sell_below"] < s["pick"]["price"]
    assert s["holding"][0]["gain_pct"] == pytest.approx((UP.close[309] / UP.open[301] - 1) * 100, abs=0.01)
