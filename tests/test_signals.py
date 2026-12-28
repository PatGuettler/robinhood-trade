"""Buy/sell signals: calendar maths, no peeking ahead, emails sent once, and a trade log that adds up."""

import json
import math
from datetime import date, datetime, timedelta

import pytest

from fund.data import ET, Series
from research import datasets as D
from signals import __main__ as cli
from signals import market, message, shmita, study, trades
from signals import rules as R


def make(end: str, crash: str = "9", rebound: str = "9") -> market.Market:
    """Weekday prices from 1990 that rise steadily, halve on `crash` and double back on `rebound`."""
    s, d, i = Series(), date(1990, 1, 1), 0
    while d.isoformat() <= end:
        if d.weekday() < 5:
            day = d.isoformat()
            s.days.append(day)
            s.close.append(1000 * math.exp(0.0003 * i) * (0.5 if crash <= day < rebound else 1))
            i += 1
        d += timedelta(1)
    s.open, s.adj, s.volume = s.close, s.close, [1.0] * len(s.days)
    return market.build(s, s, {"1990-01": 4.0, "2030-12": 4.0})


def test_hebrew_calendar_matches_the_published_table():
    for y, day in D.ROSH_HASHANAH_TABLE.items():
        assert R.rosh_hashanah(y).isoformat() == day
    assert R.next_shmita(date(2026, 12, 28)) == 5789
    assert R.next_shmita(date(2029, 1, 1)) == 5789        # still inside it
    assert R.calendar_window(5789) == (date(2028, 7, 1), date(2029, 9, 10))


def test_trend_sells_after_a_crash_and_never_uses_later_prices():
    m = make("2024-12-31", "2020-03-10", "2020-10-05")
    sw = [s for s in R.trend_switches(m) if s["decided"] >= "2020"]
    assert [(s["side"], s["decided"]) for s in sw] == [("SELL", "2020-03-31"), ("BUY", "2020-10-30")]
    for cut in ("2020-03-31", "2020-06-15", "2020-10-30"):
        short = make(cut, "2020-03-10", "2020-10-05")
        want = [(s["side"], s["decided"]) for s in R.trend_switches(m) if s["decided"] <= cut]
        assert [(s["side"], s["decided"]) for s in R.trend_switches(short)] == want


def test_sell_line_is_the_level_that_really_triggers():
    m = make("2021-06-15")
    line = R.trend_lines(m)["sell_below"]
    for factor, state in ((0.999, "cash"), (1.001, "stocks")):
        x = make("2021-06-30")
        i = len(x.days) - 1
        x.stocks[i] *= line * factor / x.price[i]
        assert R.trend_readings(x)[-1]["state"] == state


def test_study_scores_a_sell_correctly():
    m = make("2024-12-31", "2020-03-10", "2020-10-05")
    r = next(r for r in study.rounds(m, R.trend_switches(m)) if r["sold_on"] == "2020-04-01")
    assert r["bought_back_on"] == "2020-11-02" and r["selling_helped"] == "no" and r["stocks_did_pct"] > 100


@pytest.fixture
def run(tmp_path):
    def go(day, **kw):
        now = datetime.fromisoformat(f"{day}T18:30:00").replace(tzinfo=ET)
        assert cli.cmd_run(tmp_path, tmp_path / "nofund", tmp_path / "none.json", clock=lambda: now,
                           load=lambda last: make(last, **kw)) == 0
        return cli.LocalStorage(tmp_path).read_csv("alerts.csv")
    return go


def test_alerts_once_each_even_after_repeats_and_outages(run, tmp_path, monkeypatch):
    crash = {"crash": "2027-03-10", "rebound": "2027-10-05"}
    assert [a["kind"] for a in run("2027-03-01", **crash)] == ["START"]
    run("2027-03-31", **crash)
    a = run("2027-03-31", **crash)
    assert [(x["signal"], x["side"]) for x in a[1:]] == [("trend", "SELL")]
    a = run("2027-12-06", **crash)                          # months missed: only the current answer is news
    assert [(x["signal"], x["side"]) for x in a[2:]] == [("trend", "BUY"), ("calendar", "SELL")]
    for day in ("2028-04-03", "2028-06-20", "2028-06-30", "2028-07-03", "2029-06-13", "2029-09-07"):
        a = run(day, **crash)
    assert [(x["kind"], x["side"], x["event_date"]) for x in a[3:]] == [
        *[("HEADS_UP", "SELL", "2028-07-01")] * 3, ("SIGNAL", "SELL", "2028-07-01"),
        ("HEADS_UP", "BUY", "2029-09-10"), ("SIGNAL", "BUY", "2029-09-10")]
    view = json.loads((tmp_path / "latest.json").read_text())
    for x in a:
        assert message.title(x) and "Worst drop" in message.body(x, view, "https://x/")

    posted = []

    class Reply:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Me/repo")
    monkeypatch.setattr(cli.requests, "get", lambda *a, **k: Reply(posted))
    monkeypatch.setattr(cli.requests, "post", lambda *a, **k: posted.append(
        {**k["json"], "user": {"login": "github-actions[bot]"}}) or Reply({"html_url": "x"}))
    clock = lambda: datetime(2029, 9, 7, 19, tzinfo=ET)
    cli.cmd_notify(tmp_path, clock)
    cli.cmd_notify(tmp_path, clock)
    assert len(posted) == 1 and "BUY signal" in posted[0]["title"] and "cc @Me" in posted[0]["body"]


def test_published_trade_log_is_complete_and_adds_up():
    store = cli.LocalStorage("site/data")
    rows, bt = store.read_csv("bot_trades_replay.csv"), json.loads(open("site/backtest.json").read())
    assert abs(sum(float(r["profit_usd"]) for r in rows) - (bt["monthly"][-1]["total"] - 100000)) \
        < 0.02 * bt["monthly"][-1]["total"]
    saved = store.read_json("bot_lessons.json")
    closed = [r for r in rows if r["status"] == "closed"]
    assert sum(b["all"]["trades"] for b in saved["bets"].values()) == len(closed)


def test_trade_rows_merge_top_ups_and_trims():
    days = [f"2026-01-{d:02d}" for d in (5, 6, 7, 8, 9)]
    flat = lambda v: Series(days, [v] * 5, [v] * 5, [v] * 5, [1.0] * 5)
    px = {"SPY": flat(100.0), "QQQ": flat(100.0), "TQQQ": flat(10.0), "^VIX": flat(30.0)}
    j = lambda day, kind, q, cash: {"day": day, "sleeve": "turbo", "type": kind, "ticker": "TQQQ", "qty": q,
                                    "price": 10, "cash_delta": cash, "plan_id": "p"}
    plans = [{"id": "p", "based_on_close": "2026-01-05", "orders": []}]
    journal = [j(days[1], "BUY", 100, -1000), j(days[2], "BUY", 50, -500), j(days[2], "DIVIDEND", 150, 15),
               j(days[3], "SELL", -50, 500), j(days[4], "SELL", -100, 1100)]
    (r,) = trades.trade_rows(journal, px, plans, "live", days[4])
    assert (r["profit_usd"], r["cost_usd"], r["status"], r["fear_level"]) == (115, 1500, "closed", "scared")
    (r,) = trades.trade_rows(journal[:3], px, plans, "live", days[4])
    assert (r["profit_usd"], r["status"]) == (15, "open")


def test_cloud_copy_has_every_record_and_no_blank_strings(tmp_path):
    from signals import cloud
    s, f = cli.LocalStorage(tmp_path / "s"), cli.LocalStorage(tmp_path / "f")
    s.write_csv("bot_trades.csv", [{"source": "live", "sold_on": ""}], ["source", "sold_on"])
    f.write_csv("journal.csv", [{"seq": 1, "hash": "h"}], ["seq", "hash"])
    p = cloud.payload(s.root, f.root, tmp_path / "none")
    assert p["bot_trades"] == [{"source": "live", "sold_on": None}] and len(p["fund_journal"]) == 1
    assert p["documents"] == {}


def test_nothing_secret_is_in_the_supabase_files(monkeypatch):
    from signals import cloud
    text = "".join(p.read_text() for d in ("supabase", "site", "signals") for p in cloud.Path(d).rglob("*")
                   if p.suffix in (".ts", ".sql", ".toml", ".json", ".js", ".html", ".py"))
    assert "sb_secret_" not in text and "eyJhbGci" not in text and "postgresql://" not in text
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_URL", raising=False)
    assert cloud.push(cloud.Path("x"), cloud.Path("y")) == 0


def test_watchlist_uses_only_finished_days_and_drops_stocks_without_prices():
    from paper.marketdata import DailyBar
    from signals import watchlist
    days = [date(2026, 11, 2) + timedelta(i) for i in range(40)]
    bars = lambda swing: [DailyBar(d, 100, 100 + swing, 100 - swing, 100, 5e6) for d in days]
    spiked = bars(1) + [DailyBar(days[-1] + timedelta(1), 100, 900, 1, 500, 9e9)]      # tomorrow
    picks = watchlist.pick(days[-1], {"SPY": bars(1), "WILD": bars(5), "CALM": spiked, "GONE": bars(9)[:-3]})
    assert [p["ticker"] for p in picks] == ["SPY", "WILD", "CALM"] and picks[2]["range_pct"] == 2


def test_shmita_sign_waits_for_the_alarm_inside_the_window_only():
    phase = lambda m, day, state: shmita.view(m, date.fromisoformat(day), state)
    # The crash comes in the window: the sign is known the same evening, and stays on after a rebound.
    v = phase(make("2028-10-31", "2028-10-10"), "2028-11-01", "cash")
    assert (v["phase"], v["sign_came_on"], v["buy_back"]) == ("sold", "2028-10-31", "2029-09-10")
    assert phase(make("2029-06-15", "2028-10-10", "2029-02-05"), "2029-06-18", "stocks")["phase"] == "sold"
    # No crash: open season, but hold. A crash that is over before July 1 doesn't count.
    assert phase(make("2028-10-31"), "2028-11-01", "stocks")["phase"] == "waiting"
    assert phase(make("2028-10-31", "2027-10-10", "2028-02-07"), "2028-11-01", "stocks")["phase"] == "waiting"
    # An alarm already on by July 1 counts on July 1, not before.
    m = make("2028-06-30", "2028-03-10")
    assert phase(m, "2028-06-30", "cash")["phase"] == "before" and phase(m, "2028-07-03", "cash")["phase"] == "sold"
    assert phase(make("2029-09-10"), "2029-09-11", "stocks")["shmita_year"] == 5796


def test_shmita_past_cycles_match_a_hand_check():
    m = make("2024-12-31", "2007-11-12", "2010-01-04")
    c = next(c for c in shmita.past(m) if c["shmita_year"] == 5768)
    i, b = m.on_or_after("2007-12-03"), m.on_or_after("2008-09-30")
    assert c["sign"] == (i, b) and c["july"][0] == m.on_or_after("2007-07-01")
    assert c["sign_gain"] == round(m.growth("bills", i, b) - m.growth("stocks", i, b), 1)
    assert next(c for c in shmita.past(m) if c["shmita_year"] == 5775)["sign"] is None


def test_buying_back_lower_means_more_shares():
    m = make("2024-12-31", "2008-02-11", "2010-01-04")           # sold in July 2007, halved while out
    i, j = m.on_or_after("2007-07-01"), m.on_or_after("2008-09-30")
    assert shmita.times_money(m, i, j) == pytest.approx(m.stocks[i] / m.stocks[j] * m.bills[j] / m.bills[i], rel=0.002)
    assert shmita.times_money(m, i, j) > 1.7 and shmita._dip(m, i, j)["buy_back_price_pct"] < -40
    a = shmita.view(m, date(2025, 1, 2), "stocks")["averages"]
    assert a["best"]["all"] == max(v for row in a["grid"] for v in row if v) >= a["best"]["unseen"]
    assert next(p for p in a["path"] if p["month"] == 7)["shmita"] == 100


def test_outlook_points_at_the_crash_month_and_the_right_year():
    m = make("2024-12-31", "2008-02-11", "2010-01-04")
    o = shmita.view(m, date(2025, 1, 2), "stocks")["outlook"]
    at = {r["month"]: r for r in o["months"]}
    assert len(at) == 84 and o["now"]["month"] == "2025-01-01" and o["cycle_year"] == 3
    assert (o["sell"]["month"], o["year_early"]["month"]) == ("2028-07-01", "2027-07-01")
    assert at["2028-07-01"]["crashes"] == 1 and at["2027-01-01"]["crashes"] == 0   # July 2007 yes, January 2006 no
    assert o["danger_from"] <= o["highest"]["month"] <= o["danger_to"]
    after = shmita.view(make('2022-12-30'), date(2022, 9, 27), 'stocks')['outlook']   # the day after a shmita year ends
    assert after['now']['month'] == '2022-09-01' and after['cycle_year'] == 1
    assert [f["began"] for f in o["falls"] if f["top"][:4] in ("2007", "2008")] == ["out"]
