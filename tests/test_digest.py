"""The daily email: says what to do, once per trading day, and never passes practice off as proven."""

import json
from datetime import date

import pytest
from test_movers import fake
from test_signals import make

from signals import __main__ as cli
from signals import digest, movers


def row(t, **k):
    return {"ticker": t, "name": f"{t} | Inc", "price": 100.0, "sell_below": 80.0, "new": False, "gain_pct": 5.0, **k}


def engine(day, stocks=(), exits=(), status="testing"):
    p = {"rows": list(stocks), "exits": list(exits), "next_review_in": 7}
    return {"as_of": day, "picks": {"stocks": p, "funds": {"rows": [], "exits": [], "next_review_in": 7}}, "value": 10100, "spy_value": 10000, "since": day,
            "sources": {k: {"name": k, "status": status} for k in ("stocks", "funds")}, "strongest": [{"name": "Gold", "month_pct": 5.0}], "weakest": [{"name": "Oil", "month_pct": -5.0}]}


@pytest.fixture(scope="module")
def view():
    return cli.build_view(make("2024-12-31", "2020-03-10", "2020-10-05"), "2024-12-31")[0]


def test_buys_and_exits_are_listed(view):
    e = engine(view["as_of"], [row("NEW", new=True), row("OLD", sell_below=96.0)], [row("BAD", gain_pct=-12.0, why="fell 20% from its high")])
    other = movers.view(make("2024-12-31"), fake(), date(2025, 1, 1))
    next(s for s in other["signs"] if s["id"] == "september")["verdict"] = "held up"
    v = {**view, "shmita": {**view["shmita"], "first_sales": [{"days": 100, "gain": 0.5}, {"days": 300, "gain": 0.3}, {"days": 500, "gain": -0.1}]}}
    title, text = digest.write(v, e, other, "https://x/", [{"strategy": "rebound", "trades": 4, "avg_pct": 0.5}, {"strategy": "coin_flip", "trades": 4, "avg_pct": 0.1}])
    assert title == "Dec 31: stay in stocks. Practice: 1 buy, 1 exit"
    for want in ("| **NEW** | NEW / Inc | $100.00 |  | $80.00 |", "| **BAD** | $100.00 | -12.0% | fell 20% from its high |", "Close to its loss exit", "| OLD |",
                 "Practice, with pretend money", "Sell if it closes under", "no sell-off signal", "from July 1, 2028", "Sell season:** July 2028 to September 2030", "September 1, 2025", "Next quarter", "4 trades, average +0.50%", "April 2029", "overlap"):
        assert want in text, want


def test_main_money_goal_order_and_exit(view):
    pick = {"market": "SPY", "name": "S&P 500", "sell_below": 733.25, "price": 738.58}
    order = {"buy": {"ticker": "UPRO", "name": "3x S&P 500 fund", "price": 110.0}, "sell": [], "why": "it was the strongest"}
    e = engine(view["as_of"]) | {"boost": {"goal": {"target": 20000, "by": "2027-12-29", "reached": ""}, "holding": [], "next": order, "pick": pick}}
    title, text = digest.write(view, e, None, "https://x/")
    for want in ("$10,100 of $20,000** by December 29, 2027", "buy 3x S&P 500 fund (UPRO), last $110.00", "sell if S&P 500 (SPY) closes under $733.25"):
        assert want in text, want
    assert title.endswith("3x fund: buy UPRO")
    e["boost"] |= {"holding": [{"ticker": "BIL", "name": "T-bills", "gain_pct": 0.1}], "next": None}
    assert "**Exit:**" not in digest.write(view, e, None, "https://x/")[1]


def test_options_order_and_exit(view):
    leg = {"ticker": "SPY 2027-12-17 C755/C820", "price": 31.55, "why": "stocks rise in most years"}
    e = engine(view["as_of"]) | {"options": {"value": 10000, "goal": 20000, "holding": [], "next": {"side": "BUY", **leg}}}
    title, text = digest.write(view, e, None, "https://x/")
    assert title.endswith("Options: buy") and "buy SPY 2027-12-17 C755/C820, about $31.55" in text and "$10,000 of $20,000" in text
    e["options"] |= {"next": None, "holding": [{"name": "S&P 500 options", "gain_pct": 4.0, "doubles_at": 820, "zero_at": 755}]}
    assert "**Exit:** when SPY nears $820" in digest.write(view, e, None, "https://x/")[1]


def test_falls_after_a_sale_are_counted_by_what_stocks_did_not_by_what_the_plan_earned():
    sale = lambda days, gain, fell: {"days": days, "gain": gain, "fell": fell}
    sh = {"first_sales": [sale(1, 1.2, -0.40), sale(117, -0.03, -0.02), sale(472, 0.06, -0.208), sale(420, -0.15, -0.02), sale(500, 0.3, None)]}
    assert digest.after_sales(sh) == {"first": (1, 2), "later": (1, 2)}          # 1987 (day 472) was a real crash with a small gain; the unfinished one waits


def test_quiet_and_broken_days(view):
    title, text = digest.write(view, engine(view["as_of"]), None, "https://x/")
    assert title.endswith("No buys or exits") and "reviewed again in 7 trading days" in text
    _, text = digest.write(view, engine("2024-12-30", [row("NEW", new=True)]), None, "https://x/")
    assert "did not finish" in text and "NEW" not in text
    assert "Practice, with" not in digest.write(view, engine(view["as_of"], status="proven"), None, "https://x/")[1]


@pytest.mark.parametrize("day,phase,want", [("2022-03-01", "watching", "What they would mean now:** sell"), ("2022-03-20", "out", "Buy back if the S&P 500 closes above")])
def test_shmita_phases(day, phase, want):
    v = cli.build_view(make(day, "2022-03-10"), day)[0]
    title, text = digest.write(v, None, None, "https://x/")
    assert v["shmita"]["phase"] == phase and want in text and ("be in T-bills" in title) == (phase == "out")


def test_sent_once_per_trading_day(tmp_path, monkeypatch, view):
    sent = []

    class Answer:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data

    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Me/bot")
    monkeypatch.setattr(cli.requests, "get", lambda *a, **k: Answer([{"body": s["body"], "user": {"login": "github-actions[bot]"}} for s in sent if s["labels"] == [k["params"]["labels"]]]))
    monkeypatch.setattr(cli.requests, "post", lambda *a, json, **k: (sent.append(json), Answer({"html_url": "u"}))[1])
    (tmp_path / "signals").mkdir()
    (tmp_path / "signals/latest.json").write_text(json.dumps(view))
    for _ in range(2):
        assert cli.cmd_daily(tmp_path / "signals") == 0
    assert len(sent) == 1 and sent[0]["labels"] == ["daily"] and sent[0]["assignees"] == ["Me"]


def test_profit_targets_are_in_the_email(view):
    e = engine(view["as_of"], [row("NEW", new=True, take_profit=118.0), row("HIGH", price=117.0, take_profit=118.0)])
    _, text = digest.write(view, e, None, "https://x/")
    assert "| **NEW** | NEW / Inc | $100.00 | $118.00 | $80.00 |" in text and "| HIGH | $117.00 | $118.00 |" in text and "is the good exit" in text


def test_the_ten_percent_plan_comes_first_with_every_price(view):
    day = view["as_of"]
    watch = [{"ticker": t, "name": t, "price": 95.0, "buy_at": 90.0, "away_pct": away, "order": order, "take_profit": 99.0, "sell_below": 72.0} for t, away, order in (("NEAR", 5.6, True), ("NOW", 0, True), ("FAR", 9.9, False))]
    plan = {"value": 101000.0, "from": 100000, "spy_value": 100500.0, "since": day, "slots": 20, "sales": 1, "wins": 1, "watch": watch,
            "holding": [{"ticker": "CUT", "price": 70.0, "gain_pct": -22.0, "selling": "stop loss: it closed 22% under the price paid"}],
            "history": [{"day": day, "side": "SELL", "ticker": "WON", "price": 110.0, "gain_pct": 10.0, "why": "reached its 10% gain"}]}
    title, text = digest.write(view, engine(day) | {"swing": plan}, None, "https://x/")
    assert "10% plan: 2 buy prices" in title and text.index("## The 10% plan") < text.index("## Side test")
    for want in ("**$101,000**, +1.0%", "| Sold **WON** | $110.00 | +10.0% |", "| **CUT** | $70.00 | -22.0% | stop loss", "| **NEAR** | $95.00 | $90.00 or less | $99.00 | $72.00 |", "| **NOW** | $95.00 | the open |"):
        assert want in text, want
    assert "FAR" not in text


def test_the_crowd_account_lists_todays_trades_and_what_it_owns(view):
    day = view["as_of"]
    t = lambda ticker, **k: {"ticker": ticker, "status": "open", "bought_at": "2020-01-02T15:00:00+00:00", "buy_price": 10, "why_bought": "Reddit says it goes up", "sold_at": None, "sell_price": None, "return_pct": 5, "why_sold": None,
                             "profit_usd": 500, "last_price": 10.5, "target_price": 11, "stop_price": 8} | k
    _, text = digest.write(view, engine(day), None, "https://x/", (), [t("NEW", bought_at=f"{day}T15:10:00+00:00"), t("GONE", status="closed", sold_at=f"{day}T16:10:00+00:00", sell_price=11, return_pct=9.8, profit_usd=980, why_sold="It reached its profit price")])
    for want in ("**$101,480**, +1.5%", "Owns 1 of 10", "| Bought **NEW** | $10.00 |", "| Sold **GONE** | $11.00 | +9.8% | It reached", "| **NEW** | $10.50 | +5.0% | $11.00 | $8.00 |"):
        assert want in text, want
    assert "crowd account" not in digest.write(view, engine(day), None, "https://x/")[1]
