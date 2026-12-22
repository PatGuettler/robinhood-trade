"""Autopilot fund: a simulated multi-month live run on made-up prices, plus attempts to break the record."""

import copy
import json
import math
from datetime import date, datetime, timedelta

import pytest

from fund import __main__ as cli
from fund import data, rules as R, strategy
from fund.audit import audit
from fund.data import ET, Series
from fund.engine import Fund, new_state
from fund.report import scorecard
from paper.storage import LocalStorage

STOCKS = [f"S{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(60)]
SPLIT_DAY, DIV_DAY = "2026-02-18", "2026-02-12"


def weekdays(a, b):
    return [(a + timedelta(i)).isoformat() for i in range((b - a).days + 1) if (a + timedelta(i)).weekday() < 5]


DAYS = weekdays(date(2024, 6, 3), date(2026, 5, 29))


def world(as_of: str) -> dict[str, Series]:
    """What Yahoo would show on `as_of`: prices restated for splits that have happened by then."""
    out = {}
    for k, t in enumerate(R.etfs() + STOCKS):
        s = Series()
        for i, d in enumerate(DAYS):
            if d > as_of:
                break
            # different drifts and wobbles, so rankings change over time
            c = 100 * math.exp(0.0004 * (k % 9 - 3) * i + 0.15 * math.sin(i / 60 + k))
            if t == "SPY":
                s.splits = {SPLIT_DAY: 2.0} if as_of >= SPLIT_DAY else {}
                s.divs = {DIV_DAY: 1.0 / (2 if as_of >= SPLIT_DAY else 1)} if as_of >= DIV_DAY else {}
                c /= 2 if as_of >= SPLIT_DAY else 1
            s.days.append(d)
            s.open.append(c * 1.001)
            s.close.append(c)
            s.adj.append(c)
            s.volume.append(1e6)
        out[t] = s
    return out


@pytest.fixture
def live(tmp_path, monkeypatch):
    """Returns run(day, hour): one scheduled run at that wall-clock time."""
    def run(day, hour=18):
        now = datetime.fromisoformat(f"{day}T{hour:02d}:30:00").replace(tzinfo=ET)
        monkeypatch.setattr(data, "fetch", lambda syms, since, last, strict=False:
                            {t: s for t, s in world(last).items() if t in syms})
        monkeypatch.setattr(data, "sp500", lambda: ({t: f"{t} Inc" for t in STOCKS}, "test"))
        assert cli.cmd_run(tmp_path, clock=lambda: now) == 0
        return LocalStorage(tmp_path)
    return run


def load(store):
    return (store.read_json("state.json"), store.read_csv("journal.csv"), store.read_csv("equity.csv"),
            cli.load_plans(store.root))


def test_months_of_daily_runs_pass_the_audit(live):
    for d in [d for d in DAYS if "2026-01-20" <= d <= "2026-05-08"]:
        store = live(d)
        a = store.read_json("audit.json")
        assert a["overall"] == "pass", (d, a)
    state, journal, equity, plans = load(store)
    assert [p["based_on_close"] for p in plans] == ["2026-01-20", "2026-02-02", "2026-03-02", "2026-04-01", "2026-05-01"]
    kinds = {r["type"] for r in journal}
    assert kinds == {"START", "BUY", "SELL", "DIVIDEND", "SPLIT"}
    vals = [float(e["core"]) for e in equity]
    assert max(abs(b / a - 1) for a, b in zip(vals, vals[1:])) < 0.02      # the split is not a crash
    assert all(c["status"] == "pass" for c in store.read_json("audit.json")["checks"])


def test_missed_runs_catch_up_without_backdating(live):
    live("2026-01-20")
    store = live("2026-03-10")                      # bot was down for seven weeks
    state, journal, equity, plans = load(store)
    assert len(equity) == len([d for d in DAYS if "2026-01-20" < d <= "2026-03-10"])
    assert [p["based_on_close"] for p in plans] == ["2026-01-20", "2026-03-10"]
    assert store.read_json("audit.json")["overall"] == "pass"


def test_plan_written_after_the_open_waits_for_the_next_open(live):
    live("2026-01-21", hour=10)                     # 10:30: decides on the 20th's close, market already open
    store = live("2026-01-21")
    assert not [r for r in load(store)[1] if r["type"] == "BUY"]
    store = live("2026-01-22")
    assert {r["day"] for r in load(store)[1] if r["type"] == "BUY"} == {"2026-01-22"}


def test_running_twice_changes_nothing(live):
    live("2026-01-20"), live("2026-01-21")
    before = load(LocalStorage(live("2026-01-21").root))
    assert load(live("2026-01-21")) == before


@pytest.mark.parametrize("break_it,title", [
    (lambda st, j, e, p: j[6].update(price="1.0000"), "No past entry was edited"),
    (lambda st, j, e, p: j.pop(5), "No past entry was edited"),
    (lambda st, j, e, p: st["sleeves"]["core"].update(cash=9999.0), "The money adds up"),
    (lambda st, j, e, p: p[0].update(created_at="2026-01-21T12:00:00-05:00"), "Every trade was announced first"),
    (lambda st, j, e, p: p[0]["targets"].update(rotation={"GLD": 1.0}), "Every pick follows the rules"),
    (lambda st, j, e, p: p[0]["etf_ranking"][0].update(score=9.0), "Every pick follows the rules"),
    (lambda st, j, e, p: e[-1].update(core="9000.00"), "The current value is right"),
])
def test_audit_catches_tampering(live, break_it, title):
    live("2026-01-20")
    parts = copy.deepcopy(load(live("2026-01-21")))
    break_it(*parts)
    r = audit(*parts, world("2026-01-21"))
    assert title in [c["title"] for c in r["checks"] if c["status"] == "fail"]


def test_audit_catches_invented_prices(live):
    live("2026-01-20")
    parts = load(live("2026-01-21"))
    fake = world("2026-01-21")
    for s in fake.values():
        s.open = [o * 1.05 for o in s.open]
    r = audit(*parts, fake)
    assert "Trade prices were real" in [c["title"] for c in r["checks"] if c["status"] == "fail"]


def test_falling_markets_go_to_safety():
    table = [{"ticker": t, "score": s, "trend": tr} for t, s, tr in
             (("GLD", .2, .1), ("SPY", .1, -.01), ("TLT", -.1, .1), ("EFA", -.2, -.1), ("EEM", -.3, -.1))]
    assert strategy.pick_rotation(table) == {"GLD": 0.25, R.SAFE: 0.75}


def test_stock_is_kept_until_it_leaves_the_top_40():
    table = [{"ticker": t, "score": -i} for i, t in enumerate(STOCKS)]
    picks = strategy.pick_stocks(table, {STOCKS[39], STOCKS[40]})
    assert STOCKS[39] in picks and STOCKS[40] not in picks and len(picks) == 20


def test_signals_never_see_the_future():
    day, now, later = "2026-01-20", world("2026-01-20"), world("2026-05-29")
    assert strategy.stock_table(now, STOCKS, day) == strategy.stock_table(later, STOCKS, day)


def test_delisted_stock_is_cashed_out():
    px = world("2026-01-20")
    f = Fund(new_state(), px, "t")
    f.start("2026-01-20")
    f._write("2026-01-20", "stocks", "BUY", "SAA", qty=10, price=100, cash=-1000)
    f.st["marks"]["SAA"] = 100.0
    del px["SAA"]
    for d in [d for d in DAYS if d > "2026-01-20"][:R.DELISTED_AFTER_DAYS]:
        f.step(d)
    assert "SAA" not in f.st["sleeves"]["stocks"]["pos"] and f.st["sleeves"]["stocks"]["cash"] == 2000


def test_verdict_rules():
    row = lambda d, t, b: {"day": d, "total": t, "core": 4000, "rotation": 4000, "stocks": 2000, "benchmark": b}
    first = row("2026-01-02", 10000, 10000)
    v = lambda *rows: scorecard([first, *rows])["verdict"]
    assert v(row("2026-06-01", 12000, 9000)) == "Too early to tell"
    assert v(row("2027-02-01", 12000, 11000)) == "Working"
    assert v(row("2027-02-01", 10500, 11000)) == "Not working"
    assert v(row("2026-06-01", 9500, 7000), row("2027-02-01", 10950, 11000)) == "Working"


def test_each_plan_is_emailed_once(live, monkeypatch):
    store, posted = live("2026-01-20"), []

    class Resp:
        def __init__(self, j): self.j = j
        def raise_for_status(self): pass
        def json(self): return self.j

    def post(url, json, **k):
        posted.append({**json, "number": 1, "state": "open", "user": {"login": "github-actions[bot]"}, "html_url": "u"})
        return Resp(posted[-1])
    monkeypatch.setattr(cli.requests, "get", lambda *a, **k: Resp(posted))
    monkeypatch.setattr(cli.requests, "post", post)
    monkeypatch.setattr(cli.requests, "patch", lambda *a, **k: Resp({}))
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Someone/repo")
    cli.cmd_notify(store.root), cli.cmd_notify(store.root)
    assert len(posted) == 1 and "@Someone" in posted[0]["body"] and "to buy" in posted[0]["title"]
