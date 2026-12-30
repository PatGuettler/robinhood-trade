"""Market-hours emails: every buy has an exit, nothing is sent twice, and late or failed ideas are left out."""

from datetime import datetime, timedelta

import requests

from fund.data import ET
from signals import __main__ as cli
from signals import alerts

NOW = datetime(2026, 12, 29, 12, 17, tzinfo=ET)
TICK = {"at": (NOW - timedelta(minutes=4)).isoformat(), "day": "2026-12-29", "spy": 740, "spy_change_pct": 0.2, "vix": 15.5, "stocks_up_pct": 61}


def trade(t, strategy="rebound", **k):
    return {"strategy": strategy, "ticker": t, "day": "2026-12-29", "status": "open", "bought_at": NOW.isoformat(), "buy_price": 100.0, "stop_price": 98.0, "target_price": 104.0,
            "last_price": 100.5, "why_bought": "Down 2% but climbing", "sell_price": None, "return_pct": None, "why_sold": None, **k}


def score(strategy="rebound", status="testing"):
    return {"strategy": strategy, "days": 1, "trades": 25, "avg_pct": -0.06, "avg_beat_spy": -0.1, "status": status}


def test_each_buy_has_an_exit_and_a_most_to_pay():
    title, text = alerts.write([trade("AAA"), trade("AAA", "breakout", stop_price=99.0)], TICK, [score()], NOW, "", "https://x/")
    assert title == "12:17 PM, Dec 29: 1 possible buy: AAA (practice)"
    assert "| **AAA** | $100.50 | $101.00 | **$99.00** | $104.00 |" in text and "3:55 PM" in text and "Practice" in text


def test_bad_ideas_are_left_out():
    ran, fell, no_exit = trade("RAN", last_price=102.0), trade("FELL", last_price=97.5), trade("NONE", stop_price=None)
    assert alerts.write([ran, fell, no_exit], TICK, [], NOW, "", "") is None
    assert alerts.write([trade("FLIP", "coin_flip")], TICK, [], NOW, "", "") is None             # random picks are only a yardstick
    assert alerts.write([trade("AAA")], TICK, [score(status="not working")], NOW, "", "") is None
    assert alerts.write([trade("AAA")], TICK, [], NOW.replace(hour=15, minute=10), "", "") is None
    assert len(alerts.write([trade(f"T{i}") for i in range(30)], TICK, [], NOW, "", "")[1].split("Take profit at |")[1].split("\n\n")[0].split("\n")) == alerts.MOST + 2


def test_never_twice_and_exits_follow():
    _, first = alerts.write([trade("AAA")], TICK, [], NOW, "", "")
    assert alerts.write([trade("AAA")], TICK, [], NOW, first, "") is None
    closed = trade("AAA", status="closed", sell_price=98.0, return_pct=-2.05, why_sold="Stop loss")
    title, second = alerts.write([closed, trade("BBB", status="closed", sell_price=104, return_pct=4, why_sold="Hit its target")], TICK, [], NOW, first, "")
    assert "1 exit" in title and "| -2.05% | Stop loss |" in second and "BBB" not in second             # BBB was never emailed
    assert alerts.write([closed], TICK, [], NOW, first + second, "") is None


def test_quiet_when_closed(capsys):
    old = {**TICK, "at": (NOW - timedelta(hours=2)).isoformat()}
    for tick in ([], [old], [{**TICK, "day": "2026-12-28"}]):
        assert cli.cmd_intraday(lambda: NOW, lambda path, tick=tick: tick if "ticks" in path else 1 / 0) == 0
    assert "closed" in capsys.readouterr().out


def on_duty(start, check=lambda: 0, in_charge=lambda t: True):
    """Runs the watch on a pretend clock. Returns (exit code, times it checked, time it stopped)."""
    t, seen = [start], []
    def look():
        seen.append(f"{t[0]:%H:%M}")
        return check()
    code = cli.cmd_watch(lambda: t[0], lambda s: t.__setitem__(0, t[0] + timedelta(seconds=s)), look, lambda: in_charge(t[0]))
    return code, seen, f"{t[0]:%H:%M}"


def test_one_run_covers_the_day_and_a_late_one_catches_up():
    assert on_duty(NOW.replace(hour=10, minute=0))[:2] == (0, ["10:05", "11:15", "12:30", "13:45", "14:50"])         # leaves before GitHub's 6 hours
    assert on_duty(NOW.replace(hour=12, minute=17))[:2] == (0, ["12:17", "12:30", "13:45", "14:50", "15:57"])
    for early_or_late in (NOW.replace(hour=2), NOW.replace(hour=16, minute=18), NOW.replace(day=27)):
        assert on_duty(early_or_late)[1] == []


def test_a_second_run_waits_and_then_takes_over():
    assert on_duty(NOW.replace(hour=11, minute=0), in_charge=lambda t: t.hour >= 13)[1] == ["13:00", "13:45", "14:50", "15:57"]


def test_a_failed_check_is_tried_again():
    tries = iter([requests.ConnectionError(), 0])
    def check():
        x = next(tries, 0)
        if x:
            raise x
        return 0
    code, seen, _ = on_duty(NOW.replace(hour=14, minute=50), check)
    assert code == 0 and seen == ["14:50", "14:51", "15:57"]
    assert on_duty(NOW.replace(hour=15, minute=50), lambda: 1)[0] == 1
