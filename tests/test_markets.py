"""The fast copy of Autopilot and the 2027 calendar, without downloads."""

from datetime import date

import numpy as np
import pytest

from whatif import markets as M


def flat(n=3, days=460, **change):
    zero = np.zeros((n, days))
    w = {k: zero.copy() for k in ("Q", "Q_open", "S", "S_open", "B", "B_open", "stocks", "M")}
    return {**w, "rate": zero + .04, "vix": zero + 20, "vix3": zero + 18, "vxn": zero + 22, **change}


def test_nothing_happens_so_it_only_earns_interest():
    gain, fall = M.score(M.autopilot(flat()))
    assert gain == pytest.approx(3.4, abs=.4) and (fall == 0).all()


def test_turbo_follows_a_climb_and_shrinks_when_it_swings():
    calm = flat(Q=np.full((3, 460), .001))
    assert (M.autopilot(calm)[:, -1] > M.autopilot(flat())[:, -1] * 1.05).all()
    wild = flat(Q=.001 + .03 * np.where(np.arange(460) % 2, 1, -1) * np.ones((3, 1)))
    jumpy, steady = (np.diff(np.log(M.autopilot(wild, wobble=x))).std() for x in (.2, None))
    assert jumpy < steady
    assert np.array_equal(M.autopilot(calm, wobble=.2), M.autopilot(calm, wobble=None))               # calm: all in either way


def test_half_size_halves_the_risk():
    w = flat(stocks=np.zeros((3, 460)), B=np.random.default_rng(1).normal(.004, .03, (3, 460)))
    full, half = (M.score(M.autopilot(w, all_bets=x))[1] for x in (1., .5))
    assert (half > full).all() and (half < 0).all()


def test_the_calendar_is_sound():
    for name, (chance, (first, last), hits) in M.EVENTS.items():
        assert 0 < chance < 1 and "2027-01-01" <= first <= last <= "2027-12-31", name
        assert date.fromisoformat(first) and all(what in "MQB" and over > 0 and 0 <= back <= 1 and slow > 0 for what, _, _, over, back, slow in hits), name
