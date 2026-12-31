"""The options account and the lasting list of trades: no peeking, whole contracts, right payouts, and finished trades stay as they were."""

from datetime import date, timedelta

import pytest

from engine import ledger, spread
from fund.data import Series

DAYS = [d.isoformat() for k in range(900) if (d := date(2026, 1, 2) + timedelta(k)).weekday() < 5]


def flat(x, n=len(DAYS)):
    return Series(DAYS[:n], [x] * n, [x] * n, [x] * n, [0] * n)


def world(path, vol=20.0):
    px = [path(i) for i in range(len(DAYS))]
    return {"SPY": Series(DAYS, [p * 0.999 for p in px], px, list(px), [1e7] * len(px)), "^VIX1Y": flat(vol), "^IRX": flat(4.0)}


def go(px, days, shmita=lambda d: False):
    b = spread.new()
    for k in range(days):
        b = spread.run(b, px, DAYS[:10 + k], shmita(DAYS[9 + k]))
    return b


def test_the_goal_needs_the_upper_price_and_whole_contracts():
    px = world(lambda i: 700)
    p = spread.pick(px, DAYS[9], 100_000)
    assert date.fromisoformat(p["expiry"]).weekday() == 4 and 330 < (date.fromisoformat(p["expiry"]) - date.fromisoformat(DAYS[9])).days <= 365
    b = go(px, 2)
    n, paid = b["pos"]["n"], b["pos"]["paid"]
    assert isinstance(n, int) and b["cash"] >= 0 and b["cash"] + n * 100 * (p["high"] - p["low"]) >= 195_000 and abs(p["low"] / 700 - 1) <= 0.03
    assert b["trades"][0]["day"] == DAYS[10] and b["trades"][0]["amount"] == pytest.approx(n * 100 * paid, abs=1)
    # A price is worth less when sold than when bought, and dearer options cost more
    assert spread.to_sell(p, px, DAYS[9]) < spread.to_buy(p, px, DAYS[9]) and spread.call(700, 700, 1, 0.3, 0.04) > spread.call(700, 700, 1, 0.2, 0.04)
    assert spread.call(700, 600, 0, 0.2, 0.04) == 100


def test_rising_market_doubles_and_falling_market_loses_it():
    up, down = go(world(lambda i: 700 * 1.001 ** i), 262), go(world(lambda i: 700 * 0.999 ** i), 262)
    assert up["tries"][0]["doubled"] and up["tries"][0]["value"] >= 199_000 and up["trades"][1]["day"] <= up["trades"][0]["ticker"].split()[1]
    assert not down["tries"][0]["doubled"] and 25_000 < down["tries"][0]["value"] < 31_000 and down["trades"][1]["why"].startswith("stop loss")
    assert down["cash"] <= 100_000 and len(down["trades"]) >= 2                       # the next try starts with a fresh $100,000


def test_the_stop_sells_at_the_shown_price_and_a_crash_can_go_past_it():
    px = world(lambda i: 700 * 0.999 ** i)
    b, shown = spread.new(), None
    for k in range(300):
        b = spread.run(b, px, DAYS[:10 + k], False)
        if b["order"] and b["order"]["side"] == "SELL":
            assert spread.to_sell(b["pos"], px, DAYS[9 + k]) <= shown + 0.01
            break
        if b["pos"]:
            shown = spread.stop_price(b)
            assert spread.to_sell(b["pos"], px, DAYS[9 + k]) > shown - 0.01
    assert "70%" in b["order"]["why"] and shown > 0
    crash = go(world(lambda i: 700 if i < 40 else 350), 60)
    assert crash["tries"][0]["value"] < 10_000                                        # it can only sell at the next open


def test_never_uses_later_prices_and_waits_when_prices_are_missing():
    px = world(lambda i: 700 + i % 7)
    cut = {t: Series(*(x[:60] for x in (s.days, s.open, s.close, s.adj, s.volume))) for t, s in px.items()}
    assert spread.run(None, px, DAYS[:60], False)["order"] == spread.run(None, cut, DAYS[:60], False)["order"]
    b = go(px, 5)
    before = dict(b)
    assert spread.run(b, {k: v for k, v in px.items() if k != "^VIX1Y"}, DAYS[:20], False) == before
    assert spread.run(b, px, DAYS[:30], False)["last_day"] == DAYS[29]                 # catches up later


def test_the_shmita_signal_sells_and_keeps_out():
    b = go(world(lambda i: 700), 12, shmita=lambda d: d >= DAYS[15])
    assert b["pos"] is None and b["order"] is None and "shmita" in b["trades"][-1]["why"] and len(b["trades"]) == 2


def test_ledger_pairs_trades_and_never_rewrites_finished_ones():
    spy = world(lambda i: 700 + i)["SPY"]
    buy = {"day": DAYS[10], "side": "BUY", "ticker": "A", "name": "A Inc", "price": 50.0, "amount": 500.0, "why": "strong"}
    rows = ledger.update([], "stocks", "Best stocks", "stock", [buy], {"A": {"price": 55.0, "gain_pct": 10.0, "exit": "closes under $44"}}, spy, DAYS[20])
    (r,) = rows
    assert (r["status"], r["quantity"], r["why_bought"], r["sells_when"]) == ("open", 10, "strong", "closes under $44")
    assert r["return_pct"] == pytest.approx(9.78, abs=0.01) and r["profit_usd"] == pytest.approx(48.9, abs=0.01)          # after 0.1% each way
    sell = {"day": DAYS[21], "side": "SELL", "ticker": "A", "price": 45.0, "gain_pct": -10.0, "why": "fell 20% from its high", "amount": 450}
    saved = [{k: str(v) for k, v in r.items()}]                                      # as read back from the file
    (r,) = ledger.update(saved, "stocks", "Best stocks", "stock", [buy, sell], {}, spy, DAYS[22])
    assert (r["status"], r["closed_on"], r["sell_price"], r["why_sold"]) == ("closed", DAYS[21], 45.0, "fell 20% from its high") and r["return_pct"] < -10
    done = dict(r)
    again = {**buy, "day": DAYS[30], "price": 60.0}
    rows = ledger.update([r], "stocks", "Best stocks", "stock", [buy, sell, again], {"A": {"price": 60.0, "gain_pct": 0.0}}, spy, DAYS[31])
    assert rows[0] == done and rows[1]["opened_on"] == DAYS[30] and rows[1]["status"] == "open"
    assert ledger.update(rows, "funds", "x", "fund", [], {}, spy, DAYS[31]) == rows and set(rows[0]) == set(ledger.COLS)
