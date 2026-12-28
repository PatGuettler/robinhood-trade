"""Other market signs: right dates, no peeking ahead, and a score that agrees with a day-by-day replay."""

from datetime import date, timedelta

import numpy as np
import pytest
from test_signals import make

from signals import movers as M
from signals.study import SWITCH_COST


def fake(end="2024-12"):
    months = [f"{y}-{k:02d}" for y in range(1960, 2025) for k in range(1, 13) if f"{y}-{k:02d}" <= end]
    return {s: {d: 5 + np.sin(i / 9 + len(s)) for i, d in enumerate(months)} for s in M.SERIES}


def cut(f, day):
    """Only what had been published by `day`."""
    known = lambda s, k: date(int(k[:4]), int(k[5:]), 1) + timedelta(M.SERIES[s]) <= day
    return {s: {k: v for k, v in rows.items() if known(s, k)} for s, rows in f.items()}


def test_calendar_dates():
    assert M.september(date(2027, 9, 30)) and not M.september(date(2027, 10, 1))
    assert M.election_summer(date(2030, 5, 1)) and not M.election_summer(date(2028, 6, 1))
    assert [M.holy_days(date(2026, 9, d)) for d in (11, 12, 21, 22)] == [False, True, True, False]
    full = M.CALENDAR["moon"][2]
    assert full(date(2025, 1, 13)) and full(date(2025, 11, 5)) and not full(date(2025, 1, 29))
    assert M.next_change(M.september, date(2026, 12, 28)) == {"on": True, "date": "2027-09-01"}


def test_signs_never_use_later_prices_or_figures():
    whole = M.signs(make("2024-12-31", "2020-03-10", "2020-10-05"), fake())
    for day in ("2020-03-17", "2020-11-16"):
        short = make(day, "2020-03-10", "2020-10-05")
        got = M.signs(short, cut(fake(), date.fromisoformat(day)))
        for k, s in got.items():
            np.testing.assert_array_equal(s["out"], whole[k]["out"][:len(short.days)], err_msg=k)


def test_score_matches_a_replay():
    m = make("2024-12-31", "2020-03-10", "2020-10-05")
    x = np.zeros(len(m.days))
    i, j = m.on_or_after("2020-03-09"), m.on_or_after("2020-03-12")
    x[i:j] = 1
    r = M.score(m, x)
    lead = m.bills[j - 1] / m.bills[i - 1] / (m.stocks[j - 1] / m.stocks[i - 1]) * (1 - SWITCH_COST) ** 2
    assert r["money"] == pytest.approx(lead, abs=0.01) and (r["times"], r["helped"]) == (1, 1) and r["luck_pct"] < 1
    assert M.score(m, np.zeros(len(m.days)))["money"] == 1


def test_view_is_complete():
    v = M.view(make("2024-12-31", "2020-03-10", "2020-10-05"), fake(), date(2025, 1, 1))
    assert v["tested"] == 28 and len(v["quarters"]) == 16 and sum(q["now"] for q in v["quarters"]) == 1
    assert v["buys"][0]["name"] == "Any day" and {c["name"] for c in v["compare"]} == {"Shmita plan", "Calendar mix"}
    assert not v["mix_out"] and M.mix_out(date(2027, 9, 3), False) and M.mix_out(date(2027, 1, 4), True)
