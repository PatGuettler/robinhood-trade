"""
The six-month trial: five bots, $100,000 each, from the Autopilot's first trading day (2026-12-22) to 2027-06-22.
The other four started later, so their first days were filled in afterwards with the same rules, using only prices known at each moment.

This file also runs the shmita bot: the S&P 500 fund, or T-bills while the shmita plan says to be out.
"""

from __future__ import annotations

from fund.data import Series

EVE, START, END = "2026-12-21", "2026-12-22", "2027-06-22"
LIVE = "2026-12-31"                          # the first day the first four traded live; earlier trades of three of them were filled in
LIVE_V2 = "2027-01-04"                       # the same for version 2 of the 10% plan, added in the evening of 2026-12-31
MONEY, COST = 100_000.0, 0.001
STOCKS, CASH = "SPY", "BIL"
NAMES = {STOCKS: "S&P 500 fund", CASH: "T-bills"}


def _order(b: dict, out: bool) -> None:
    want = CASH if out else STOCKS
    b["next"] = None if (b["pos"] or {}).get("ticker") == want else {"ticker": want, "why": "the shmita plan says sell" if out else "the shmita plan says to be in stocks"}


def _step(b: dict, prices: dict[str, Series], day: str) -> None:
    p, n = b["pos"], b["next"]
    if p:
        b["cash"] += p["shares"] * prices[p["ticker"]].divs.get(day, 0.0)
    i = prices[n["ticker"]].at(day) if n else None
    if n and i is not None:
        if p:
            s = prices[p["ticker"]]
            price = s.open[s.upto(day) - 1]
            b["cash"] += p["shares"] * price * (1 - COST)
            b["trades"].append({"day": day, "side": "SELL", "ticker": p["ticker"], "price": round(price, 2), "amount": round(p["shares"] * price, 2), "gain_pct": round((price / p["paid"] - 1) * 100, 2), "why": n["why"]})
        price = prices[n["ticker"]].open[i]
        b["trades"].append({"day": day, "side": "BUY", "ticker": n["ticker"], "price": round(price, 2), "amount": round(b["cash"], 2), "why": n["why"]})
        b["pos"], b["cash"], b["next"] = {"ticker": n["ticker"], "shares": b["cash"] * (1 - COST) / price, "paid": price, "bought": day, "price": price}, 0.0, None
    if b["pos"]:
        s = prices[b["pos"]["ticker"]]
        b["pos"]["price"] = s.close[s.upto(day) - 1]
    b["last_day"] = day
    b["days"].append({"day": day, "value": round(value(b), 2)})


def value(b: dict) -> float:
    return b["cash"] + (b["pos"]["shares"] * b["pos"]["price"] if b["pos"] else 0)


def run(b: dict | None, prices: dict[str, Series], cal: list[str], out: bool) -> dict:
    """Catches up on every day since it last ran, then sets the next order. `out`: the shmita plan says to be out of stocks."""
    if not b:
        b = {"cash": MONEY, "pos": None, "next": None, "trades": [], "days": [], "last_day": EVE if EVE in cal else cal[-1]}
        _order(b, False)                                           # the plan said stocks on every day that was filled in
    for d in [d for d in cal if d > b["last_day"]]:
        if p := b["pos"]:
            for on, ratio in prices[p["ticker"]].splits.items():
                if on == d:
                    p.update(shares=p["shares"] * ratio, paid=p["paid"] / ratio, price=p["price"] / ratio)
        _step(b, prices, d)
    _order(b, out)
    return b


def show(b: dict, prices: dict[str, Series], day: str) -> dict:
    p, n = b["pos"], b["next"]
    exit_at = "The shmita plan's warning signs trigger" if p and p["ticker"] == STOCKS else "The shmita plan says to buy back"
    return {"as_of": day, "from": MONEY, "value": round(value(b), 2), "days": b["days"], "history": [{**t, "name": NAMES[t["ticker"]]} for t in b["trades"]],
            "holding": [{"ticker": p["ticker"], "name": NAMES[p["ticker"]], "bought": p["bought"], "paid": round(p["paid"], 2), "price": round(p["price"], 2), "value": round(p["shares"] * p["price"], 2),
                         "gain_pct": round((p["price"] / p["paid"] - 1) * 100, 2), "exit": exit_at}] if p else [],
            "next": n and {**n, "name": NAMES[n["ticker"]], "price": round(prices[n["ticker"]].close[prices[n["ticker"]].upto(day) - 1], 2)}}
