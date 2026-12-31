"""The engine: no peeking ahead, honest fills, and nobody gets money before passing the bar."""

import json
from datetime import date, timedelta

import pytest

from engine import __main__ as cli
from engine import book, brain, scan
from fund.data import Series

DAYS = [d.isoformat() for k in range(620) if (d := date(2026, 1, 1) + timedelta(k)).weekday() < 5]


def series(daily, n=len(DAYS), start=100.0, wobble=0.0):
    close = [start * (1 + daily) ** i * (1 + wobble * (i % 2)) for i in range(n)]
    return Series(DAYS[:n], [c * 0.99 for c in close], close, list(close), [1e7] * n)


def test_nobody_gets_money_before_passing_the_bar():
    good, luck = [0.2, 0.0] * 200, [3.0] + [-0.01, 0.01] * 150
    assert brain.verdict(good[:248], 250)["status"] == "testing"
    assert brain.verdict(good, 250)["status"] == "proven"
    assert brain.verdict(luck, 250)["status"] != "proven" and brain.verdict([-x for x in good], 250)["status"] == "not working"
    ok, no = {"status": "proven"}, {"status": "testing"}
    assert brain.decide({"a": no}, 1) == {"SPY": 1, "BIL": 0}
    assert brain.decide({"a": ok, "b": no}, 0.5) == {"SPY": 0.4, "BIL": 0.5, "a": 0.1}
    many = brain.decide({str(k): ok for k in range(8)}, 1)
    assert many["SPY"] == pytest.approx(0.2) and sum(many.values()) == pytest.approx(1)
    assert brain.decide({"a": ok}, brain.stock_share("cash")) == {"SPY": 0, "BIL": 1, "a": 0}


def test_rank_ignores_the_future_and_what_cannot_be_traded():
    px = {"UP": series(0.002), "SLOW": series(0.0005, wobble=0.01), "DOWN": series(-0.001), "PENNY": series(0.002, start=1), "NEW": series(0.002, 100)}
    day = DAYS[270]
    got = scan.rank(px, day)
    assert [r["ticker"] for r in got][0] == "UP" and {r["ticker"] for r in got} == {"UP", "SLOW", "DOWN"}
    assert not next(r for r in got if r["ticker"] == "DOWN")["ok"]
    cut = {t: Series(*(x[:271] for x in (s.days, s.open, s.close, s.adj, s.volume))) for t, s in px.items()}
    assert scan.rank(cut, day) == got



def test_buyout_targets_are_left_out():
    px = {"DEAL": series(0.0005), "OK": series(0.001, wobble=0.01)}
    assert [r["ticker"] for r in scan.rank(px, DAYS[270], stocks=True)] == ["OK"] and len(scan.rank(px, DAYS[270])) == 2


def test_orders_fill_at_the_next_open_and_pay_costs():
    px = {"A": series(0.0), "B": series(0.0)}
    b = {"held": {}, "cash": 1.0, "want": ["A"], "slots": 2, "trades": []}
    gain = book.step(b, px, DAYS[300], DAYS[301])                     # half in A, bought 1% under the close
    assert gain == pytest.approx((0.5 / 0.99 + 0.5 - 1) * 100, abs=0.06) and gain < (0.5 / 0.99 + 0.5 - 1) * 100
    assert b["held"].keys() == {"A"} and b["want"] is None and b["trades"][0]["side"] == "BUY"
    b["want"] = ["B"]
    book.step(b, px, DAYS[301], DAYS[302])
    assert b["held"].keys() == {"B"} and b["cash"] == pytest.approx(b["held"]["B"] * 0.99, rel=0.01)
    held = [{"ticker": t, "rank": k, "ok": True} for k, t in enumerate("CDEFGHB", 1)]
    assert book.choose(held, {"B"}, 2) == ["C", "D"] and book.choose(held, {"H"}, 2) == ["H", "C"]


def test_runs_every_evening_and_catches_up(tmp_path):
    def go(n, state="stocks", fresh=True):
        px = {t: series(k, n, wobble=0.004) for t, k in {"SPY": 0.0005, "BIL": 0.0001, "QQQ": 0.0004, "SMH": 0.0003, "UPRO": 0.0015, "TQQQ": 0.0012, "SOXL": 0.0009, "UP": 0.002, "MID": 0.001, "GLD": 0.0008, "UUP": -0.0005}.items()}
        (tmp_path / "s").mkdir(exist_ok=True)
        (tmp_path / "s/latest.json").write_text(json.dumps({"signals": {"trend": {"state": "stocks"}, "calendar": {"state": state}}}))
        (tmp_path / "e").mkdir(exist_ok=True)
        rows = lambda path: [{"strategy": "momentum", "day": DAYS[n - 1], "avg_pct": 1.0}] if "day_trade" in path else [{"day": DAYS[n - 2], "ret_1d": 2.0}]
        cli.run(tmp_path / "e", tmp_path / "f", tmp_path / "s", DAYS[n - 1], ({"UP": "Up Inc", "MID": "Mid", "GLD": "Gold", "UUP": "US dollar"}, px), rows)
        return json.loads((tmp_path / "e/latest.json").read_text())

    v = go(280)
    assert v["weights"] == {"boost": 1.0} and v["boost"]["next"]["buy"]["ticker"] == "UPRO" and v["days"] == [] and [r["ticker"] for r in v["picks"]["stocks"]["rows"]] == ["UP", "MID"]
    v = go(283, "cash")
    assert len(v["days"]) == 3 and v["boost"]["next"]["buy"]["ticker"] == "BIL" and v["stock_share"] == 0
    # What it holds, what it did and what the main money is in, in dollars
    assert [(t["side"], t["ticker"], t["day"]) for t in v["boost"]["history"]] == [("BUY", "UPRO", DAYS[280])]
    assert v["boost"]["holding"][0]["value"] == pytest.approx(v["value"], abs=0.02) and v["boost"]["next"]["sell"] == ["UPRO"] and v["boost"]["goal"]["target"] == pytest.approx(200000, rel=0.002)
    p = v["picks"]["stocks"]
    assert [(t["side"], t["ticker"], t["name"], t["amount"]) for t in p["history"]] == [("BUY", "UP", "Up Inc", 4999.5), ("BUY", "MID", "Mid", 4999.5)]         # 0.1% cost
    assert p["value"] == pytest.approx(100000, rel=0.01) and all(r["value"] == pytest.approx(5000, rel=0.03) and not r["new"] for r in p["rows"])
    assert v["sources"]["stocks"]["days"] == 3 and v["sources"]["crowd"]["days"] == 1 and v["sources"]["mix"]["days"] == 3
    assert v["value"] == pytest.approx(v["days"][-1]["engine_value"], rel=0.002)
    again = (tmp_path / "e/days.csv").read_text()
    (tmp_path / "e/latest.json").write_text("{}")                     # an old format is rewritten, but never from older prices
    with pytest.raises(RuntimeError):
        go(282, "cash")
    assert (tmp_path / "e/latest.json").read_text() == "{}"
    assert go(283, "cash")["picks"]["stocks"]["rows"]
    assert (tmp_path / "e/days.csv").read_text() == again


def test_a_bad_download_changes_nothing(tmp_path):
    (tmp_path / "latest.json").write_text(json.dumps({"signals": {}}))
    with pytest.raises(RuntimeError):
        cli.run(tmp_path, tmp_path, tmp_path, DAYS[300], ({str(k): "" for k in range(99)}, {"SPY": series(0, 301), "BIL": series(0, 301)}), lambda p: [])


def test_a_pick_is_sold_after_falling_from_its_high():
    s = series(0.0)
    path = [100.0] * 300 + [120, 130, 105, 103, 90] + [90.0] * (len(DAYS) - 305)
    px = {"A": Series(DAYS, path, path, path, s.volume), "B": s}
    b = {"held": {}, "cash": 1.0, "want": ["A", "B"], "slots": 2, "trades": []}
    out = {}
    for i in range(299, 306):
        book.step(b, px, DAYS[i - 1], DAYS[i])
        if "A" in b["held"]:
            out[i] = round(book.exit_price(b["pos"]["A"], path[i]), 2)
        b["sell"] = book.exits(b)
    assert out == {299: 80, 300: 96, 301: 104, 302: 104, 303: 104}               # rises with the high, never falls
    sale = b["trades"][-1]
    assert (sale["side"], sale["ticker"], sale["day"], sale["price"], sale["gain_pct"]) == ("SELL", "A", DAYS[304], 90, -10)
    assert set(b["held"]) == {"B"} and b["cash"] == pytest.approx(0.45, abs=0.01)


def test_moves_from_the_old_plan_without_using_known_prices(tmp_path):
    """The record saved before the main money aimed to double held the S&P 500 fund."""
    def go(n):
        px = {t: series(k, n, wobble=0.004) for t, k in {"SPY": 0.0005, "BIL": 0.0001, "QQQ": 0.0004, "SMH": 0.0003, "UPRO": 0.0015, "TQQQ": 0.0012, "SOXL": 0.0009, "UP": 0.002}.items()}
        cli.run(tmp_path / "e", tmp_path / "f", tmp_path / "s", DAYS[n - 1], ({"UP": "Up Inc"}, px), lambda path: [])
        return json.loads((tmp_path / "e/latest.json").read_text())
    for d in ("s", "e"):
        (tmp_path / d).mkdir()
    (tmp_path / "s/latest.json").write_text(json.dumps({"signals": {"trend": {"state": "stocks"}, "calendar": {"state": "stocks"}}}))
    old = cli.new_state() | {"last_day": DAYS[279], "main": [{"day": DAYS[279], "side": "BUY", "ticker": "SPY", "share": 1.0, "amount": 10000, "price": 100, "why": "x"}]}
    (tmp_path / "e/state.json").write_text(json.dumps(old))
    v = go(281)
    assert v["value"] == pytest.approx(v["spy_value"], rel=0.002) and v["boost"]["next"]["buy"]["ticker"] == "UPRO" and not v["boost"]["holding"]      # that day still belonged to the old plan
    assert [(t["side"], t["ticker"], t["day"]) for t in v["main"]] == [("BUY", "SPY", DAYS[279]), ("SELL", "SPY", DAYS[280])]
    v = go(282)
    assert v["boost"]["holding"][0]["bought"] == DAYS[281] and len(v["main"]) == 2


def test_takes_profit_at_the_target_and_not_before():
    px = {"A": series(0.01)}
    b = {"held": {}, "cash": 1.0, "want": ["A"], "slots": 1, "trades": [], "targets": {"A": book.target(1.0)}}
    assert book.target(1.0) == pytest.approx(1.116, abs=0.001) and book.target(3.0) > book.target(1.0)
    book.step(b, px, DAYS[300], DAYS[301])
    goal = book.profit_price(b["pos"]["A"], px["A"].close[301])
    assert goal == pytest.approx(px["A"].open[301] * book.target(1.0))
    for i in range(302, 320):
        b["sell"] = book.exits(b)
        assert bool(b["sell"]) == (px["A"].close[i - 1] >= goal)
        book.step(b, px, DAYS[i - 1], DAYS[i])
        if not b["held"]:
            break
    sale = b["trades"][-1]
    assert sale["side"] == "SELL" and "profit target" in sale["why"] and sale["gain_pct"] > 10 and sale["day"] == DAYS[i]


def test_the_record_moves_from_ten_thousand_to_a_hundred_thousand_once():
    st = cli.new_state() | {"value": 9675.0, "spy_value": 9878.0, "main": [{"amount": 10000.0}], "spread": {"cash": 100.0, "pos": {"n": 3}, "tries": [], "trades": [{"amount": 9900.0, "contracts": 3}]},
                            "boost": {"book": {"trades": [{"amount": 9948.8}]}, "goal": {"from": 9958.76, "target": 19917.51, "reached": ""}, "goals": []}, "swing": {"cash": 100000.0}}
    del st["base"]
    st["books"]["stocks"]["trades"] = [{"amount": 499.5}]
    log = [{"day": DAYS[0], "engine_value": "9675.0", "spy_value": "9878.0", "spy": "-0.9"}]
    for _ in range(2):                                               # the second time changes nothing
        cli.rebase(st, log)
        assert (st["value"], st["spy_value"], log[0]["engine_value"], log[0]["spy"]) == (96750, 98780, 96750, "-0.9")
        assert st["main"][0]["amount"] == 100000 and st["books"]["stocks"]["trades"][0]["amount"] == 4995 and st["boost"]["book"]["trades"][0]["amount"] == 99488
        assert st["boost"]["goal"] == {"from": 99587.6, "target": 199175.1, "reached": ""} and st["spread"]["cash"] == 1000 and st["spread"]["pos"]["n"] == 30 and st["spread"]["trades"][0]["contracts"] == 30
        assert st["swing"]["cash"] == 100000                         # it always had this much


def test_waits_for_a_fresh_shmita_check(tmp_path):
    px = {"UP": series(0.002), "SPY": series(0.0005), "BIL": series(0.0001), "QQQ": series(0.001), "SMH": series(0.0015), "UPRO": series(0.001), "TQQQ": series(0.002), "SOXL": series(0.003)}
    (tmp_path / "s").mkdir()

    def go(n, checked):
        cut = {t: Series(*(x[:n] for x in (s.days, s.open, s.close, s.adj, s.volume))) for t, s in px.items()}
        (tmp_path / "s/latest.json").write_text(json.dumps({"as_of": DAYS[checked - 1], "signals": {"trend": {"state": "stocks"}, "calendar": {"state": "stocks"}}}))
        cli.run(tmp_path / "e", tmp_path / "f", tmp_path / "s", DAYS[n - 1], ({"UP": "Up Inc"}, cut), lambda path: [])
        return json.loads((tmp_path / "e/latest.json").read_text())["as_of"]

    assert go(300, 300) == DAYS[299]
    with pytest.raises(RuntimeError, match="tries again"):
        go(301, 300)
    assert go(301, 301) == DAYS[300]                              # the next run has the check and catches up
    assert go(306, 301) == DAYS[305]                              # a week without one: carry on with the last answer
