"""Buy/sell signals: calendar maths, no peeking ahead, emails sent once, and a trade log that adds up."""

import json
import random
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
    calm = lambda a: [x for x in a if x["kind"] != "WARNING"]
    crash = {"crash": "2027-03-10", "rebound": "2027-10-05"}
    assert [a["kind"] for a in run("2027-03-01", **crash)] == ["START"]
    run("2027-03-31", **crash)
    a = run("2027-03-31", **crash)
    assert [(x["signal"], x["side"]) for x in calm(a)[1:]] == [("trend", "SELL")]
    assert [x["kind"] for x in a].count("WARNING") == 1
    a = run("2027-12-06", **crash)                          # months missed: only the current answer is news
    assert [(x["signal"], x["side"]) for x in calm(a)[2:]] == [("trend", "BUY"), ("calendar", "SELL")]     # reminder: the watch starts within a year
    for day in ("2028-04-03", "2028-06-20", "2028-07-03"):
        a = run(day, **crash)
    assert [(x["kind"], x["side"], x["event_date"]) for x in calm(a)[2:]] == [("SIGNAL", "BUY", ""), *[("HEADS_UP", "SELL", "2028-07-01")] * 3]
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
    clock = lambda: datetime(2028, 6, 21, 19, tzinfo=ET)
    cli.cmd_notify(tmp_path, clock)
    cli.cmd_notify(tmp_path, clock)
    assert len(posted) == 1 and "sell season starts" in posted[0]["title"] and "cc @Me" in posted[0]["body"]


def test_published_trade_log_is_complete_and_adds_up():
    store = cli.LocalStorage("site/data")
    rows, bt = store.read_csv("bot_trades_replay.csv"), json.loads(open("site/backtest.json").read())
    saved = store.read_json("bot_lessons.json")
    assert abs(sum(float(r["profit_usd"]) for r in rows) + saved["tbill_interest_usd"] - (bt["monthly"][-1]["total"] - 100000)) \
        < 0.02 * bt["monthly"][-1]["total"]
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


def test_shmita_plan_sells_on_the_signs_and_buys_back_on_the_rebound(run, tmp_path):
    crash = {"crash": "2028-10-10", "rebound": "2029-02-05"}
    look = lambda last, **kw: shmita.view(make(last, **kw), R.next_session(last), "stocks")
    assert look("2028-06-29", crash="2028-03-10")["phase"] == "before"          # the signs are on, but too early
    assert look("2028-07-03", crash="2028-03-10")["phase"] == "out"
    assert look("2028-10-31")["phase"] == "watching"
    v = look("2028-12-29", **crash)
    assert v["phase"] == "out" and v["buy_above"] > v["price"] and v["sold_on"] > "2028-10-10"
    back = look("2029-06-15", **crash)
    assert back["phase"] == "watching" and back["this_time"][0]["shares_after"] < 1     # a one-day crash cannot be dodged
    assert look("2030-09-30", crash="2030-06-10")["shmita_year"] == 5796         # the watch is over

    for d in ("2028-10-02", "2028-12-29", "2029-06-15"):
        run(d, **crash)
    alerts = cli.LocalStorage(tmp_path).read_csv("alerts.csv")
    assert [a["side"] for a in alerts if a["signal"] == "calendar" and a["kind"] == "SIGNAL"] == ["SELL", "BUY"]
    view = json.loads((tmp_path / "latest.json").read_text())
    assert all("Shmita plan" in message.body(a, view, "https://x/") for a in alerts)


def test_shmita_trades_never_use_later_prices():
    full = make("2009-12-31", "2007-11-12", "2009-01-05")
    lines = R.daily_lines(full)
    a, b = (d.isoformat() for d in R.watch_window(5768))
    (sold, back), *_ = R.daily_trades(full, lines, a, b)
    assert full.price[sold - 1] <= 0.9 * max(full.price[sold - 252:sold]) and full.price[sold - 2] > 0.9 * max(full.price[sold - 253:sold - 1])
    for last in (sold - 1, back - 1):                                            # the same answer with the future cut off
        short = make(full.days[last], "2007-11-12", "2009-01-05")
        assert R.daily_trades(short, R.daily_lines(short), a, b)[0][0] == sold
    assert full.price[back - 1] >= 1.2 * min(full.price[sold:back])


def test_buying_back_lower_means_more_shares():
    m = make("2024-12-31", "2008-02-11", "2010-01-04")
    i, j = m.on_or_after("2007-07-01"), m.on_or_after("2008-09-30")              # sold, then the market halved
    assert shmita.times_money(m, i, j) == pytest.approx(m.stocks[i] / m.stocks[j] * m.bills[j] / m.bills[i], rel=0.002)
    assert shmita.times_money(m, i, j) > 1.7
    assert next(p for p in shmita.average_path(m, 5789) if p["month"] == 7)["shmita"] == 100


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


def test_live_odds_match_a_plain_count():
    m = make("2024-12-31", "2020-03-10", "2020-10-05")
    g, n = R.daily_lines(m), len(m.days)
    got = shmita.live_odds(m, g)
    hit = [min(m.price[i:i + 253]) <= m.price[i] * 0.85 for i in range(n - 252)]
    none_on = [i for i in range(n - 252) if m.price[i] > g["high"][i] * 0.9 and m.price[i] >= g["avg"][i]]
    season = lambda i: any(a.isoformat() <= m.days[i] < b.isoformat() for a, b in (R.watch_window(h) for h in range(5747, 5796, 7)))
    want = [hit[i] for i in none_on if not season(i)]
    assert got["pct"]["0other"] == round(sum(want) / len(want) * 100)
    assert got["other"]["times"] + got["season"]["times"] >= 1


def test_warning_all_year_round_but_no_sale():
    m = make("2020-03-20", "2020-03-10")
    v, _ = cli.build_view(m, "2020-01-01")
    start = [{"id": "start", "kind": "START", "signal": "all", "side": "stocks/stocks", "based_on_close": "2020-01-02"}]
    got = cli.new_alerts(v, start, "now")
    assert [a["kind"] for a in got if a["signal"] == "calendar"] == ["WARNING"] and v["signals"]["calendar"]["state"] == "stocks"
    assert "warning, not a sell" in message.body(got[-1], v, "") and message.title(got[-1]).startswith("Warning")
    assert not [a for a in cli.new_alerts(v, start + got, "now") if a["kind"] == "WARNING"]


def test_plan_matches_a_separate_plain_rebuild():
    """The sell and buy-back days, worked out again the slow way on random markets."""
    for seed in range(12):
        rnd, m = random.Random(seed), make("2024-12-31")
        p = [100.0]
        for _ in m.days[1:]:
            p.append(p[-1] * (1 + rnd.gauss(0.0001, 0.013)))
        m = market.Market(m.days, p, p, m.bills, m.bill_rate)
        lines = R.daily_lines(m)
        for h in (5775, 5782):
            start, end = (d.isoformat() for d in R.watch_window(h))
            want, out, low = [], False, 0.0
            for i, d in enumerate(m.days):
                if not out and start <= d < end and p[i] <= 0.9 * max(p[max(0, i - 251):i + 1]) and p[i] < sum(p[i - 199:i + 1]) / 200 and i + 1 < len(m.days) and m.days[i + 1] < end and (not want or i >= want[-1][1]):
                    want.append([i + 1, None])
                    out, low = True, float("inf")
                elif out and i >= want[-1][0]:
                    low = min(low, p[i])
                    if d >= end or p[i] >= low * 1.2:
                        want[-1][1], out = (i if d >= end else i + 1), False
            assert [list(x) for x in R.daily_trades(m, lines, start, end)] == want


def test_trading_days_skip_weekends_and_holidays():
    after = lambda d: R.next_session(d).isoformat()
    assert [after(d) for d in ("2026-12-31", "2027-03-25", "2027-05-28", "2021-12-31", "2028-06-30")] == ["2027-01-04", "2027-03-29", "2027-06-01", "2022-01-03", "2028-07-03"]
    m = make("2027-05-28")                                         # Monday the 31st is Memorial Day, so May ended on the Friday
    assert R.month_ends(m)[-1] == len(m.days) - 1


def test_sell_season_ends_on_time():
    end = "2030-09-28"                                             # a Saturday: the last session is Friday the 27th, everything is back in on Monday the 30th
    out = make("2030-09-27", "2030-06-10")
    sold, back = R.daily_trades(out, R.daily_lines(out), "2028-07-01", end)[-1]
    assert sold < back == len(out.days)                           # the buy-back is known on Friday evening
    v, _ = cli.build_view(out, "2030-01-01")
    assert v["signals"]["calendar"]["state"] == "stocks" and v["shmita"]["phase"] == "before"
    day_before = make("2030-09-26", "2030-06-10")
    assert R.daily_trades(day_before, R.daily_lines(day_before), "2028-07-01", end)[-1][1] is None
    late = make("2030-09-27", "2030-09-27")                      # signs first come on at the last close: too late to sell
    assert late.price[-1] <= 0.9 * max(late.price[-252:]) and R.daily_trades(late, R.daily_lines(late), "2028-07-01", end) == []
    longer = make("2030-10-04", "2030-09-27")
    assert R.daily_trades(longer, R.daily_lines(longer), "2028-07-01", end) == []


def test_what_followed_a_sale_waits_for_the_whole_year():
    m = make("2024-12-31", "2020-03-10")
    i = m.on_or_after("2020-03-09")
    assert shmita.after(m, i) < -0.45 and shmita.after(m, len(m.days) - 100) is None


def test_one_wrong_price_is_not_a_crash():
    def series(closes):
        s = Series([f"2028-10-{d:02d}" for d in range(2, 2 + len(closes))], closes, closes, closes)
        return s
    fine, crash, typo = [100.0, 101.0, 100.5], [100.0, 101.0, 80.0], [100.0, 101.0, 10.0]
    market.check(series(fine), series(fine))
    market.check(series(crash), series([200.0, 202.0, 160.1]))                      # a real crash shows in both
    with pytest.raises(RuntimeError, match="do not agree"):
        market.check(series(typo), series(fine))


def test_a_long_market_shutdown_is_handled():
    m = make("2029-06-15", "2029-01-15")
    keep = [i for i, d in enumerate(m.days) if not "2028-10-10" <= d < "2029-01-15"]    # shut for three months, then half the price
    cut = market.Market(*[[x[i] for i in keep] for x in (m.days, m.price, m.stocks, m.bills)], m.bill_rate)
    v, _ = cli.build_view(cut, "2028-01-01")
    assert v["shmita"]["phase"] == "out" and v["shmita"]["sold_on"] == "2029-01-16" and v["signals"]["trend"]["state"] == "cash"
