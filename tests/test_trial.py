"""The six-month trial: every bot starts on the same day, and the days filled in afterwards use only what was known then."""

from datetime import date, timedelta

from engine import swing, trial
from fund.data import Series
from signals import digest

DAYS = [d.isoformat() for k in range(730) if (d := date(2025, 6, 2) + timedelta(k)).weekday() < 5]
E = DAYS.index(trial.EVE)


def series(close):
    c = [float(close(i)) for i in range(len(DAYS))]
    o = [c[0], *c[:-1]]
    return Series(DAYS, o, c, c, [1e7] * len(c), {}, {}, [max(a, b) for a, b in zip(o, c)], [min(a, b) for a, b in zip(o, c)])


def test_the_shmita_bot_holds_stocks_and_moves_to_t_bills_when_told():
    px = {"SPY": series(lambda i: 700 + (i - E) * 10), "BIL": series(lambda i: 90)}
    b = trial.run(None, px, DAYS[:E + 4], False)
    assert [(t["day"], t["ticker"], t["price"]) for t in b["trades"]] == [(trial.START, "SPY", 700.0)] and [d["day"] for d in b["days"]] == DAYS[E + 1:E + 4]
    assert abs(trial.value(b) - 100_000 * 0.999 * 730 / 700) < 0.01 and trial.run(b, px, DAYS[:E + 4], False)["days"] == b["days"]
    b = trial.run(b, px, DAYS[:E + 5], True)
    v = trial.show(b, px, DAYS[E + 4])
    assert v["next"]["ticker"] == "BIL" and v["holding"][0]["ticker"] == "SPY"
    b = trial.run(b, px, DAYS[:E + 6], True)
    assert [t["side"] for t in b["trades"]] == ["BUY", "SELL", "BUY"] and b["pos"]["ticker"] == "BIL" and b["next"] is None and b["trades"][1]["why"] == "the shmita plan says sell"


def test_filling_in_the_first_days_gives_the_same_trades_as_running_live():
    wave = lambda k: lambda i: 100 + 8 * ((i * k) % 7 - 3) / 3 - (12 if i > E + 2 else 0) + (25 if i > E + 5 else 0)
    px = {"SPY": series(lambda i: 700), "A": series(wave(2)), "B": series(wave(3)), "C": series(wave(5))}
    members, live = {"A": "", "B": "", "C": ""}, None
    for k in range(E, E + 9):
        live = swing.run(live, px, DAYS[:k + 1], members, {}, False)
    late = swing.run(None, px, DAYS[:E + 9], members, {}, False, trial.EVE)
    assert late["trades"] == live["trades"] and len(live["trades"]) > 3 and late["started"] == trial.EVE and len(late["days"]) == 8 and late["orders"] == live["orders"]


def test_the_email_ranks_the_four_bots():
    e = {"trial": {"start": trial.START, "end": trial.END, "money": 100_000.0}, "plan": {"value": 98_800.0}}
    import json
    from pathlib import Path
    view = json.loads(Path("site/data/signals/latest.json").read_text())
    plan = {"value": 101_500.0, "from": 100_000, "spy_value": 99_000.0, "since": trial.EVE, "slots": 20, "sales": 0, "wins": 0, "watch": [], "holding": [], "history": [], "days": [{}] * 6}
    base = {"as_of": view["as_of"], "strongest": [], "weakest": [], "picks": {}, "sources": {}, "value": 1.0, "spy_value": 1.0, "since": "2026-12-28"}
    _, text = digest.write(view, base | e | {"swing": plan}, None, "https://x/", (), [{"ticker": "BB", "status": "open", "bought_at": "2020-01-01", "sold_at": None, "profit_usd": -500, "last_price": 1, "return_pct": -5, "target_price": 2, "stop_price": 1}], 100_485.34)
    rows = [l for l in text.splitlines() if l.startswith("| **") and "$" in l][:4]
    assert "six-month trial: day 6" in text and [r.split("**")[1] for r in rows] == ["10% plan", "Autopilot", "Boomers", "Shmita plan"] and "| $98,800 | -1.20% |" in rows[3]
    v2 = {**plan, "value": 101_000.0, "v2": {"jumpy_pct": 27.0, "limit_pct": 25, "paused": True, "per_sector": 4}}
    _, text = digest.write(view, base | e | {"swing": plan, "swing2": v2}, None, "https://x/")
    assert "Five bots" in text and "| **10% v2** | $101,000 | +1.00% |" in text and "Buying is paused.** The market's jumpiness is 27%. Buying stops above 25%." in text
    assert text.count("Buying is paused") == 1 and text.index("## The 10% plan\n") < text.index("## 10% v2")
