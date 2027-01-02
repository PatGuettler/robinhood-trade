"""The 10% plan: orders fill only when the real day reached them, losses are cut, and nothing is decided with later prices."""

import json
from collections import Counter
from datetime import date, timedelta

import pytest

from engine import swing, targets
from fund.data import Series

DAYS = [d.isoformat() for k in range(700) if (d := date(2025, 1, 2) + timedelta(k)).weekday() < 5]
N = 300                                      # the first day the plan runs


def series(close, start=0):
    """Flat days at the given closes: each opens at the last close, so moves happen inside the day."""
    c = [float(close(i)) for i in range(len(DAYS))]
    o = [c[0], *c[:-1]]
    return Series(DAYS[start:], o[start:], c[start:], c[start:], [1e7] * (len(c) - start), {}, {}, [max(a, b) for a, b in zip(o, c)][start:], [min(a, b) for a, b in zip(o, c)][start:])


def path(*points):
    """100 with a 1% wobble until N, then the given closes, then flat."""
    return lambda i: (100 if i % 2 else 99) if i < N else points[min(i - N, len(points) - 1)]


def go(px, days, members=None, shmita=False, b=None, first=N - 1):
    for k in range(first, first + days):
        b = swing.run(b, px, DAYS[:k + 1], members or {t: t for t in px if t != "SPY"}, {}, shmita)
    return b


def world(**k):
    return {"SPY": series(lambda i: 500), **{t: series(f) for t, f in k.items()}}


def test_buys_at_the_average_sells_the_gain_and_waits_for_the_next_chance():
    b = go(world(A=path(95, 100, 110, 112, 112, 100, 101)), 7)
    assert [(t["side"], t["price"]) for t in b["trades"]] == [("BUY", 99.5), ("SELL", 109.45), ("BUY", 101.1)]       # 99.5: the average of the 20 closes before
    (buy, sale, again) = b["trades"]
    assert (buy["day"], sale["day"], again["day"]) == (DAYS[N], DAYS[N + 2], DAYS[N + 5]) and sale["gain_pct"] == 10 and "20-day average price of $99.50" in buy["why"] and "10%" in sale["why"]
    share = 100_000 / swing.SLOTS
    assert buy["amount"] == share and b["show"]["wins"] == 1 and b["show"]["sales"] == 1
    b = go(world(A=path(95, 100, 110, 112)), 4)                      # in cash after the sale, and the next buy price is the average, not today's price
    assert b["cash"] == pytest.approx(100_000 + share * (0.999 * 0.999 * 1.1 - 1), rel=1e-6)
    w = b["show"]["watch"][0]
    assert w["buy_at"] == pytest.approx(sum(world(A=path(95, 100, 110, 112))["A"].close[N - 17:N + 3]) / 20, abs=0.01) and w["buy_at"] < w["price"] and w["vs_average_pct"] > 9


def test_a_loser_is_cut_at_the_next_open_and_a_stock_over_its_average_is_not_bought():
    px = world(A=path(89, 80, 71, 60, 60), CALM=path(101, 102, 103, 104, 105))
    b = go(px, 4)
    sell = [o for o in b["orders"] if o["side"] == "SELL"]
    assert [t["ticker"] for t in b["trades"]] == ["A"] and sell[0]["limit"] is None and sell[0]["why"] == "stop loss: it closed 29% under the price paid"
    assert b["show"]["holding"][0]["selling"] and b["show"]["holding"][0]["sell_below"] == 79.6
    b = go(px, 1, b=b, first=N + 3)
    assert b["trades"][-1]["price"] == 71 and b["trades"][-1]["gain_pct"] == pytest.approx(-28.64, abs=0.01)


def test_gaps_fill_at_the_open_not_at_a_price_that_never_traded():
    px = world(A=path(100, 100, 100))
    a = px["A"]
    a.open[N], a.low[N], a.close[N], a.high[N] = 80, 79, 82, 83
    a.open[N + 1], a.high[N + 1], a.close[N + 1], a.low[N + 1] = 95, 96, 94, 93
    b = go(px, 3)
    assert [(t["side"], t["price"]) for t in b["trades"]] == [("BUY", 80), ("SELL", 95)]


def test_never_more_than_twenty_and_never_more_money_than_it_has():
    px = world(**{f"S{k}": path(89 - k / 10, 88, 87) for k in range(40)})
    b = go(px, 4)
    assert len(b["pos"]) == swing.SLOTS and 0 <= b["cash"] < 100 and sum(o["side"] == "BUY" for o in b["orders"]) == 0


def test_orders_never_use_later_prices():
    px = world(**{f"S{k}": path(*(100 + 9 * ((i * (k + 3)) % 5 - 2) for i in range(40))) for k in range(30)})
    cut = lambda s, n: Series(*(x[:n] for x in (s.days, s.open, s.close, s.adj, s.volume)), {}, {}, s.high[:n], s.low[:n])
    whole, part = go(px, 25), None
    for k in range(N - 1, N + 24):
        part = go({t: cut(s, k + 1) for t, s in px.items()}, 1, b=part, first=k)
    assert whole["orders"] == part["orders"] and whole["trades"] == part["trades"] and len(whole["trades"]) > 20
    late = go(px, 1)
    late = swing.run(late, px, DAYS[:N + 24], {t: t for t in px if t != "SPY"}, {}, False)      # missed runs change nothing
    assert late["trades"] == whole["trades"] and late["orders"] == whole["orders"]


def test_waits_when_prices_are_missing_and_gives_up_on_a_stock_that_is_gone():
    px = world(A=path(89, 88, 88), B=path(100, 99))
    b = go(px, 3)
    without = {t: s for t, s in px.items() if t != "A"}
    assert "A" in b["pos"] and swing.run(b, without, DAYS[:N + 3], {"B": "B"}, {}, False)["last_day"] == DAYS[N + 1]
    b = swing.run(b, without, DAYS[:N + 30], {"B": "B"}, {}, False)
    assert "A" not in b["pos"] and [t for t in b["trades"] if t["ticker"] == "A"][-1]["why"] == "it stopped trading"


def test_split_dividend_and_shmita():
    px = world(A=path(89, 88, 88, 88))
    b = go(px, 3)
    worth, paid = swing.value(b), b["pos"]["A"]["paid"]
    half = series(lambda i: path(89, 88, 88, 88)(i) / 2)
    half.splits, half.divs = {DAYS[N + 2]: 2.0}, {DAYS[N + 2]: 1.0}
    shares = b["pos"]["A"]["shares"]
    b = go({**px, "A": half}, 1, b=b, first=N + 2)
    assert b["pos"]["A"]["paid"] == paid / 2 and swing.value(b) == pytest.approx(worth + 2 * shares * 1.0)
    b = go({**px, "A": half}, 1, b=b, first=N + 3, shmita=True)
    assert [o["side"] for o in b["orders"]] == ["SELL"] and "shmita" in b["orders"][0]["why"]


def test_watches_the_stocks_that_move_most():
    px = {f"S{k:03}": series(lambda i, k=k: 100 + (k / 20 if i % 2 else 0)) for k in range(130)} | {"ARM": series(lambda i: 100), "NEW": series(lambda i: 100 + 30 * (i % 2), start=N - 50)}
    got = swing.choose(px, {t: t for t in px}, DAYS[N])
    assert len(got) == swing.WATCH and got[:2] == ["ARM", "S129"] and "NEW" not in got and "S010" not in got


def test_version_2_stops_buying_in_a_jumpy_market_but_still_sells():
    px = world(A=path(95, 100, 110, 112, 112, 100, 101))
    sectors = {"A": "Tech"}
    run = lambda px, n: [b := None] and [b := swing.run(b, px, DAYS[:k + 1], {"A": "A"}, {}, False, sectors=sectors) for k in range(N - 1, N - 1 + n)][-1]
    calm = run(px, 7)
    assert [t["side"] for t in calm["trades"]] == ["BUY", "SELL", "BUY"] and calm["show"]["v2"] == {"jumpy_pct": 0.0, "limit_pct": 25, "paused": False, "per_sector": 4}
    wild = {**px, "SPY": series(lambda i: 500 if i < N or i % 2 else 460)}                  # the market swings 8% a day from the first buy on
    b = run(wild, 7)
    assert [t["side"] for t in b["trades"]] == ["BUY", "SELL"] and b["show"]["v2"]["paused"] and not any(w["order"] for w in b["show"]["watch"])
    assert "v2" not in go(px, 2)["show"]


def test_version_2_owns_at_most_four_of_a_sector():
    px = world(**{f"S{k}": path(89 - k / 10, 88, 87) for k in range(12)})
    sectors, b = {f"S{k}": "Tech" if k < 8 else "Energy" for k in range(11)}, None            # S11 has no known sector
    for k in range(N - 1, N + 4):
        b = swing.run(b, px, DAYS[:k + 1], {t: t for t in px if t != "SPY"}, {}, False, sectors=sectors)
    held = [sectors.get(t, t) for t in b["pos"]]
    assert held.count("Tech") == 4 and held.count("Energy") == 3 and held.count("S11") == 1


# ── Half of the stocks come from the researched list (engine/targets.py) ──

LIST = {**{f"T{k}": ("tech", "trusted") for k in range(5)}, **{f"B{k}": ("bio", "trusted") for k in range(4)}, **{f"P{k}": ("peptide", "trusted") for k in range(4)},
        "TX": ("tech", "high risk"), "BX": ("bio", "high risk"), "BY": ("bio", "high risk"), "PX": ("peptide", "high risk")}
OTHERS = {f"O{k}": ("Energy", "Utilities", "Materials", "Industrials")[k % 4] for k in range(14)}


@pytest.fixture
def mix(monkeypatch):
    monkeypatch.setattr(targets, "LIST", {t: {"group": g, "risk": r, "about": "a reason"} for t, (g, r) in LIST.items()})
    monkeypatch.setattr(targets, "SINCE", DAYS[N - 1])
    sectors = {**OTHERS, "CHIP": "Information Technology"}
    px = world(**{t: path(95, 95) for t in (*LIST, *OTHERS, "CHIP")})
    return lambda days, b=None, first=N - 1, px=px, v2=False: [b := swing.run(b, px, DAYS[:k + 1], {t: t for t in sectors}, {}, False, sectors=sectors if v2 else None, mixed=sectors) for k in range(first, first + days)][-1]


def test_half_of_the_account_is_researched_and_split_over_the_groups(mix):
    b = mix(2)
    own = set(b["pos"])
    assert own & {*LIST} == {"T0", "T1", "T2", "TX", "B0", "B1", "BX", "P0", "P1", "PX"}                   # in the list's order, one high-risk stock per group
    assert len(own) == 20 and len(own & {*OTHERS}) == 10 and "CHIP" not in b["watch"]                  # other tech stocks are left to the list
    why = next(t["why"] for t in b["trades"] if t["ticker"] == "BX")
    assert why.startswith("Biotech, high risk: a reason. Bought at or under its 20-day average price of $")
    row = next(w for w in b["show"]["watch"] if w["ticker"] == "T3")
    assert (row["group"], row["risk"], row["about"]) == ("tech", "trusted", "a reason") and b["show"]["picked"] == targets.PICKED


def test_version_2_keeps_its_sector_limit_for_the_other_half(mix):
    b = mix(2, v2=True)
    assert len({*b["pos"]} & {*LIST}) == 10 and len({*b["pos"]} & {*OTHERS}) == 10
    assert max(Counter(OTHERS[t] for t in b["pos"] if t in OTHERS).values()) <= swing.PER_SECTOR


def test_starting_the_list_changes_no_earlier_trade_and_sells_nothing(mix, monkeypatch):
    monkeypatch.setattr(targets, "SINCE", "2099-01-01")
    b = mix(3)
    assert "half" not in b and not {*b["pos"]} & {*LIST}
    before = {k: json.dumps(b[k]) for k in ("trades", "days", "pos", "cash")}
    monkeypatch.setattr(targets, "SINCE", DAYS[N + 1])
    b = mix(1, b, N + 1)                                              # the same evening once more, now with the list
    assert before == {k: json.dumps(b[k]) for k in before} and b["half"]
    assert not [o for o in b["orders"] if o["side"] == "SELL" and o["limit"] is None]
    bought = [o["ticker"] for o in b["orders"] if o["side"] == "BUY"]
    assert bought and {*bought} <= {*LIST} and len(bought) + len(b["pos"]) <= 20                       # only the researched half has room


def test_a_target_that_hit_its_stop_loss_is_not_bought_again_at_once(mix):
    px = world(**{t: path(95, 95) for t in (*LIST, *OTHERS) if t != "P0"}, P0=path(95, 60, 60))
    b = mix(4, px=px)
    assert "P0" not in b["pos"] and {"P2"} <= {*b["pos"]} | {o["ticker"] for o in b["orders"] if o["side"] == "BUY"}
    b = mix(3, b, N + 3, px)
    assert "P0" not in {o["ticker"] for o in b["orders"] if o["side"] == "BUY"}


def test_the_researched_list_itself():
    count_ = Counter((x["group"], x["risk"]) for x in targets.LIST.values())
    assert len(targets.LIST) == targets.HALF == swing.WATCH / 2 and sum(targets.SPOTS.values()) == swing.SLOTS / 2
    assert all(count_[g, r] >= 4 for g in targets.SPOTS for r in ("trusted", "high risk"))
    assert not {"INSM", "RYTM", "ZS"} & {*targets.LIST}                # being bought by other companies, so their prices barely move
