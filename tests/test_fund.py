"""Autopilot fund: simulated months of live runs on made-up prices, plus attempts to break the record."""

import copy
import json
import math
from datetime import date, datetime, timedelta

import pytest

from fund import __main__ as cli
from fund import data, options, rules as R, strategy
from fund.audit import audit
from fund.data import ET, Series
from fund.engine import Fund, new_state
from fund import report
from fund.report import scorecard
from signals.trades import trade_rows
from paper.storage import LocalStorage

STOCKS = [f"S{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(60)]
SPLIT_DAY, DIV_DAY = "2026-02-18", "2026-02-12"      # TQQQ splits, SPY pays a dividend
JUMPS = {"SAA": "2026-01-22", "SAB": "2026-01-22", "SAC": "2026-03-05"}
CRASH, REBOUND = "2026-03-20", "2026-04-15"          # QQQ falls below its average, then recovers


def weekdays(a, b):
    return [(a + timedelta(i)).isoformat() for i in range((b - a).days + 1) if (a + timedelta(i)).weekday() < 5]


DAYS = weekdays(date(2024, 6, 3), date(2026, 5, 29))


def world(as_of: str) -> dict[str, Series]:
    """What Yahoo would show on `as_of`: prices restated for splits that have happened by then."""
    out = {}
    for k, t in enumerate(R.core_symbols() + STOCKS):
        s = Series()
        for i, d in enumerate(DAYS):
            if d > as_of:
                break
            o = c = 100 * math.exp(0.0004 * (k % 5) * i)
            v = 1e6
            bad = CRASH <= d < REBOUND
            if t == "QQQ":
                o = c = 500 * math.exp(0.0006 * i) * (0.8 if bad else 1)
            elif t == "TQQQ":
                o = c = 60 * math.exp(0.0018 * i) * (0.45 if bad else 1) / (2 if as_of >= SPLIT_DAY else 1)
                s.splits = {SPLIT_DAY: 2.0} if as_of >= SPLIT_DAY else {}
            elif t == "IBIT":
                o = c = 40 + 8 * math.sin(i / 25)
            elif t in ("^VIX", "^VIX3M", "^VXN", "^IRX"):
                o = c = {"^VIX": 35 if bad else 15, "^VIX3M": 28 if bad else 18, "^VXN": 40 if bad else 20, "^IRX": 4}[t]
            elif t in R.REST_FUNDS and bad:
                o = c = c * 0.7                              # everything falls at once
            if t == "SPY":
                s.divs = {DIV_DAY: 1.0} if as_of >= DIV_DAY else {}
            elif t in JUMPS and d >= JUMPS[t]:
                o, c, v = c * 1.08, c * 1.10, 6e6 if d == JUMPS[t] else 1e6
                o = c if d > JUMPS[t] else o
            s.days.append(d)
            s.open.append(o)
            s.close.append(c)
            s.adj.append(c)
            s.volume.append(v)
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
    assert {r["type"] for r in journal} == {"START", "BUY", "SELL", "DIVIDEND", "SPLIT", "MOVE"}
    assert all(c["status"] == "pass" for c in store.read_json("audit.json")["checks"])
    trades = lambda sleeve: [(r["type"], r["day"]) for r in journal if r["sleeve"] == sleeve and
                             r["type"] in ("BUY", "SELL") and r["plan_id"][5:12] not in ("2026-02-02",)]
    # QQQ falls on the 20th: out at the next open (23rd). Back in the day after it recovers.
    assert ("SELL", "2026-03-23") in trades("turbo") and ("BUY", "2026-04-16") in trades("turbo")
    assert ("SELL", "2026-03-23") in trades("volatility") and ("SELL", "2026-03-23") in trades("options")
    assert {r["ticker"] for r in journal if r["sleeve"] == "breakouts" and r["ticker"]} - {*R.REST_FUNDS} == {*JUMPS, R.PARK}
    assert {r["ticker"] for r in journal if r["ticker"] == "SPY"} and \
        not [r for r in journal if r["ticker"] == "SPY" and r["sleeve"] == R.BENCHMARK and r["type"] == "SELL"]
    contracts = [float(r["qty"]) for r in journal if r["sleeve"] == "options" and r["type"] == "BUY" and r["ticker"] not in R.PARKED]
    assert contracts and all(q == int(q) and q >= 1 for q in contracts)


def test_split_is_not_a_crash(live):
    for d in [d for d in DAYS if "2026-02-10" <= d <= "2026-02-25"]:
        store = live(d)
    vals = [float(e["turbo"]) for e in load(store)[2]][1:]
    assert max(abs(b / a - 1) for a, b in zip(vals, vals[1:])) < 0.02


def test_breakouts_are_sold_after_twenty_days(live):
    for d in [d for d in DAYS if "2026-01-20" <= d <= "2026-02-27"]:
        store = live(d)
    j = [r for r in load(store)[1] if r["ticker"] == "SAA" and r["type"] in ("BUY", "SELL")]
    bought = [r["day"] for r in j if r["type"] == "BUY"][0]
    sold = [r["day"] for r in j if r["type"] == "SELL"][-1]
    assert bought == "2026-01-23" and DAYS.index(sold) - DAYS.index(bought) == R.BREAKOUT_HOLD_DAYS


def test_rebalance_only_moves_money(live):
    f = Fund(new_state(), world("2026-01-20"), "t")
    f.start("2026-01-20")
    f._write("2026-01-20", "bitcoin", "DIVIDEND", cash=50_000)       # a windfall in one sleeve
    total = sum(f.value(s) for s in R.SLEEVES)
    f._rebalance("2026-01-20", {}, "p")
    assert sum(f.value(s) for s in R.SLEEVES) == pytest.approx(total, abs=0.01)
    assert all(f.value(s) == pytest.approx(total / 5, abs=1) for s in R.SLEEVES)


def test_missed_runs_catch_up_without_backdating(live):
    live("2026-01-20")
    store = live("2026-03-10")                      # bot was down for seven weeks
    state, journal, equity, plans = load(store)
    assert len(equity) == len([d for d in DAYS if "2026-01-20" < d <= "2026-03-10"])
    assert [p["based_on_close"] for p in plans] == ["2026-01-20", "2026-03-10"]
    assert not [r for r in journal if r["ticker"] in JUMPS]          # never buys yesterday's news late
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
    (lambda st, j, e, p: st["sleeves"]["turbo"].update(cash=9999.0), "The money adds up"),
    (lambda st, j, e, p: p[0].update(created_at="2026-01-21T12:00:00-05:00"), "Every trade was announced first"),
    (lambda st, j, e, p: p[0]["orders"].append({"sleeve": "breakouts", "side": "BUY", "ticker": "SAD", "why": ""}), "Every pick follows the rules"),
    (lambda st, j, e, p: p[0]["signals"].update(nasdaq_vs_200day=0.9), "Every pick follows the rules"),
    (lambda st, j, e, p: e[-1].update(turbo="9000.00"), "The current value is right"),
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
    assert "Trade prices were right" in [c["title"] for c in r["checks"] if c["status"] == "fail"]


def test_option_prices_are_sane():
    v = options.call_value
    assert v(100, 100, 0.25, 0.2, 0.0) == pytest.approx(100 * 0.4 * 0.2 * 0.93 * 0.5, rel=0.02)   # textbook shortcut
    assert v(120, 100, 0, 0.2, 0.04) == 20 and v(80, 100, 0, 0.2, 0.04) == 0
    assert v(100, 80, 0.25, 0.2, 0.0) >= 20 and v(100, 90, 0.5, 0.2, 0) > v(100, 90, 0.25, 0.2, 0)
    assert options.third_friday(2027, 3) == date(2027, 3, 19)
    assert options.describe("QQQ 2027-03-19 C560") == "QQQ $560 call expiring Mar 19, 2027"


def test_an_option_is_swapped_before_it_expires():
    sig = strategy.signals(world("2026-01-20"), [], "2026-01-20")
    held = {s: {} for s in R.SLEEVES} | {"options": {"QQQ 2026-02-16 C600": 40}}
    todo = [(o["side"], o["ticker"]) for o in strategy.orders(sig, held, "2026-01-20") if o["sleeve"] == "options"]
    assert todo == [("SELL", "QQQ 2026-02-16 C600"), ("BUY", sig["option"])]


def bet(sleeve, ticker, price, qty=100.0):
    f = Fund(new_state(), world("2026-01-20"), "t")
    f.start("2026-01-20")
    f.st["last_plan_day"], f.st["last_rebalance"] = "2026-01-16", "2026-01"
    f._write("2026-01-20", sleeve, "BUY", ticker, qty=qty, price=price, cash=-1000)
    return f


def decided(f, sleeve, mark, ticker, day="2026-01-20"):
    f.st["marks"][ticker] = mark
    p = f.decide([], f"{day}T18:00:00-05:00") or {"orders": [], "signals": None, "held": None}
    return p, [(o["side"], o["ticker"], o["why"][:9]) for o in p["orders"] if o["sleeve"] == sleeve and o["ticker"] not in R.PARKED]


def test_stop_sells_then_waits_for_the_signal_to_reset():
    f = bet("volatility", "SVXY", 100.0)
    assert decided(f, "volatility", 81.0, "SVXY")[1] == []
    assert f.st["sleeves"]["volatility"]["exits"]["SVXY"] == {"price": 81.0, "stop": 80.0, "profit": None}
    plan, todo = decided(f, "volatility", 79.0, "SVXY")
    assert todo == [("SELL", "SVXY", "Stop loss")]
    assert strategy.orders(plan["signals"], plan["held"], "2026-01-20") == plan["orders"]      # the audit can repeat it
    f._write("2026-01-20", "volatility", "SELL", "SVXY", qty=-100, price=79, cash=7900)
    assert f.st["sleeves"]["volatility"]["entry"] == {} and decided(f, "volatility", 79.0, "SVXY")[1] == []       # still calm: wait
    calm, sig = strategy.signals, strategy.signals(f.px, [], "2026-01-20")
    try:
        strategy.signals = lambda *a: {**sig, "on": {**sig["on"], "volatility": False}}
        f.decide([], "x")
    finally:
        strategy.signals = calm
    assert ("BUY", "SVXY", "Market is") in decided(f, "volatility", 79.0, "SVXY")[1]           # it switched off and on again


def test_breakouts_take_profit_and_trend_bets_do_not():
    assert decided(bet("breakouts", "SAA", 100.0), "breakouts", 125.5, "SAA")[1] == [("SELL", "SAA", "Took prof")]
    assert decided(bet("breakouts", "SAA", 100.0), "breakouts", 124.0, "SAA")[1] == []
    assert decided(bet("breakouts", "SAA", 100.0), "breakouts", 74.0, "SAA")[1] == [("SELL", "SAA", "Stop loss")]
    f = bet("turbo", "TQQQ", 10.0)
    f.st["sleeves"]["turbo"]["cash"] = 0.0
    assert decided(f, "turbo", 90.0, "TQQQ")[1] == []


def test_a_stopped_option_is_not_bought_back():
    o = "QQQ 2026-06-19 C600"
    assert decided(bet("options", o, 100.0, 10), "options", 29.0, o)[1] == [("SELL", o, "Stop loss")]


def test_split_moves_the_stop_and_old_records_get_an_entry_price(live):
    f = bet("turbo", "TQQQ", 100.0)
    f._write("2026-01-20", "turbo", "SPLIT", "TQQQ", qty=100, price=2.0)
    f._write("2026-01-20", "turbo", "BUY", "TQQQ", qty=5, price=80, cash=-400)                  # a top-up keeps the first price
    assert f.st["sleeves"]["turbo"]["entry"] == {"TQQQ": 50.0}
    live("2026-01-20")
    store = live("2026-01-21")
    st = store.read_json("state.json")
    bought = st["sleeves"]["turbo"]["entry"]["TQQQ"]
    for sl in st["sleeves"].values():
        sl.pop("entry", None), sl.pop("exits", None)
    store.write_json("state.json", st)
    st = live("2026-01-22").read_json("state.json")
    assert st["sleeves"]["turbo"]["entry"]["TQQQ"] == bought and st["sleeves"]["turbo"]["exits"]["TQQQ"]["stop"] == pytest.approx(bought * 0.75, abs=0.001)
    assert store.read_json("audit.json")["overall"] == "pass"


def test_signals_never_see_the_future():
    for day in ("2026-01-22", "2026-03-20"):
        assert strategy.signals(world(day), STOCKS, day) == strategy.signals(world("2026-05-29"), STOCKS, day)


def test_delisted_stock_is_cashed_out():
    px = world("2026-01-20")
    f = Fund(new_state(), px, "t")
    f.start("2026-01-20")
    f._write("2026-01-20", "breakouts", "BUY", "SAA", qty=10, price=100, cash=-1000)
    f.st["marks"]["SAA"] = 100.0
    del px["SAA"]
    for d in [d for d in DAYS if d > "2026-01-20"][:R.DELISTED_AFTER_DAYS]:
        f.step(d)
    assert "SAA" not in f.st["sleeves"]["breakouts"]["pos"] and f.st["sleeves"]["breakouts"]["cash"] == 20_000


def test_verdict_rules():
    row = lambda d, t, b: {"day": d, "total": t, "benchmark": b}
    v = lambda *r: scorecard([row("2026-01-02", 100_000, 100_000), row(*r)])["verdict"]
    assert v("2026-06-01", 120_000, 90_000) == "Too early to tell"
    assert v("2027-02-01", 120_000, 110_000) == "Working"
    assert v("2027-02-01", 105_000, 110_000) == "Not working"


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
    assert len(posted) == 1 and "@Someone" in posted[0]["body"] and "BUY TQQQ" in posted[0]["title"] and "Yardstick" not in posted[0]["body"] and posted[0]["title"].count("GLD") == 1


def test_idle_cash_follows_rising_markets_and_hides_in_t_bills_when_all_fall(live):
    store = [live(d) for d in DAYS if "2026-01-05" <= d <= "2026-05-15"][-1]
    state, journal, _, plans = load(store)
    idle = [r for r in journal if r["ticker"] in R.PARKED and r["sleeve"] != R.BENCHMARK and r["type"] in ("BUY", "SELL")]
    held = lambda day: {t for t in R.PARKED if sum(float(r["qty"]) for r in idle if r["ticker"] == t and r["day"] <= day) > 1e-3}
    assert len(held("2026-02-20") - {R.PARK}) == 3 and R.PARK not in held("2026-02-20")            # three rising markets, nothing in T-bills
    assert held("2026-04-02") == {R.PARK}                                                # all fell on March 20: out by the next weekly check
    assert len(held("2026-05-15") - {R.PARK}) == 3                                       # and back in after the recovery
    reasons = {o["why"] for p in plans for o in p["orders"] if o["side"] == "SELL" and o["ticker"] in R.REST_FUNDS}
    assert "It closed below its 200-day average" in reasons
    bought = next(r for r in journal if r["ticker"] == "SAC" and r["type"] == "BUY")      # a stock is still a tenth of its bet
    assert 1700 < -float(bought["cash_delta"]) < 2600
    assert all(float(r["cash_after"]) >= 0 for r in journal)
    assert all(not {*R.PARKED} & {*s["days"], *s.get("entry", {})} for n, s in state["sleeves"].items() if n != R.BENCHMARK)
    assert all(s["cash"] < 0.05 * sum([s["cash"], *(q * state["marks"][t] for t, q in s["pos"].items())]) for s in state["sleeves"].values())       # little cash
    assert json.loads((store.root / "audit.json").read_text())["overall"] == "pass"
    px = world("2026-05-15")
    rows = trade_rows(journal, px, plans, "live", state["last_day"])
    resting = [r for r in rows if r["bet"] == "resting"]
    assert {r["ticker"] for r in resting} <= {*R.REST_FUNDS} and all(r["why_bought"] for r in resting)
    for r in resting:                                                                    # the market's own return, however much money flowed through
        p, last = px[r["ticker"]], r["sold_on"] or state["last_day"]
        assert r["return_pct"] == pytest.approx((p.close[p.at(last)] / p.open[p.at(r["bought_on"])] - 1) * 100, abs=.3)
    assert len({(r["ticker"], r["bought_on"]) for r in resting}) == len(resting)                  # one trade per market, whichever bets' money it is


def test_the_strongest_rising_markets_are_picked():
    m = lambda strength, gap: {"strength": strength, "vs_average": gap, "exit": 1.0}
    assert strategy.strongest({"SPY": m(.1, .02), "GLD": m(.3, .1), "TLT": m(-.1, .01), "DBC": m(.5, -.01), "EFA": m(.2, .1), "EEM": m(.05, .1)}) == ["GLD", "EFA", "SPY"]
    assert strategy.strongest({"SPY": m(-.1, -.1)}) == []
    day = "2026-01-20"
    now = strategy.market_readings(world(day), day)
    assert now == strategy.market_readings(world("2026-03-02"), day) and set(now) == set(R.REST_FUNDS)         # never sees the future


def test_the_nasdaq_trend_needs_a_clear_move_to_change(monkeypatch):
    px, day = world("2026-01-20"), "2026-01-20"
    for gap, was, up in ((0.01, False, False), (0.021, False, True), (-0.01, True, True), (-0.021, True, False)):
        monkeypatch.setattr(strategy, "_above_average", lambda s, d, n, gap=gap: (gap > 0, gap))
        sig = strategy.signals(px, [], day, was)
        assert (sig["on"]["turbo"], bool(sig["option"]), sig["nasdaq_was_up"]) == (up, up, was)


def sized(f, size, mark, day="2026-01-20"):
    """The Turbo orders when the Nasdaq-100's swings call for this size."""
    real = strategy.signals
    try:
        strategy.signals = lambda *a: {**real(*a), "nasdaq_swings": round(0.2 / size, 4), "turbo_size": size}
        f.st["marks"]["TQQQ"], f.st["last_day"] = mark, day
        p = f.decide([], f"{day}T18:00:00-05:00") or {"orders": []}
    finally:
        strategy.signals = real
    return p, [(o["side"], o["ticker"], o.get("part")) for o in p["orders"] if o["sleeve"] == "turbo" and o["ticker"] not in R.PARKED]


def test_turbo_gets_smaller_when_the_nasdaq_swings():
    f = bet("turbo", "TQQQ", 100.0)
    price = f.price("TQQQ", "2026-01-20", "open")
    f.st["sleeves"]["turbo"]["pos"]["TQQQ"], f.st["sleeves"]["turbo"]["cash"] = 120.0, 0.0             # all in
    assert sized(f, 0.9, price)[1] == []                                          # a small difference is left alone
    plan, todo = sized(f, 0.5, price)
    assert todo == [("SELL", "TQQQ", 0.5)] and not f.st["sleeves"]["turbo"].get("wait")
    assert strategy.orders(plan["signals"], plan["held"], "2026-01-20") == plan["orders"]             # the audit can repeat it
    assert "part of TQQQ" in report.title(plan) and "Part of TQQQ" in report.message(plan, {"verdict": "", "explanation": ""}, {}, None, "")
    f._trade("2026-01-20", {**plan, "orders": [o for o in plan["orders"] if o["sleeve"] == "turbo"], "rebalance": False})
    sl = f.st["sleeves"]["turbo"]
    assert sl["pos"]["TQQQ"] == pytest.approx(60) and "TQQQ" in sl["entry"] and sl["cash"] == pytest.approx(60 * price, rel=.01)
    f._rebalance("2026-01-20", {"TQQQ": price}, "x")                                     # the monthly top-up keeps the size too
    assert sl["pos"]["TQQQ"] > 61 and sl["pos"]["TQQQ"] * price == pytest.approx(0.5 * f.value("turbo", {"TQQQ": price}), rel=.02)
    assert sized(f, 1.0, price)[1][0][:2] == ("BUY", "TQQQ")                   # calm again: back to all in


def test_wobble_measures_the_last_twenty_days():
    s = Series(days=DAYS[:60], adj=[100 * 1.01 ** (i % 2) for i in range(60)])
    assert strategy.wobble(s, DAYS[59]) == pytest.approx(0.01 * 252 ** .5, rel=.02)
    s.adj[30] *= 2                                                                       # older than 20 days: forgotten
    assert strategy.wobble(s, DAYS[59]) == pytest.approx(0.01 * 252 ** .5, rel=.02)
