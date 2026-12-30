"""One lasting row for every trade: what was bought, why, when it sells, and how it ended. A finished trade never changes again."""

from __future__ import annotations

from datetime import date

from engine import book
from fund.data import Series

COLS = ["id", "account", "strategy", "ticker", "name", "kind", "status", "opened_on", "buy_price", "quantity", "amount_usd", "why_bought", "sells_when",
        "closed_on", "sell_price", "why_sold", "last_price", "profit_usd", "return_pct", "sp500_same_days_pct", "beat_sp500_by", "days_held", "updated_on"]


def _spy(spy: Series, a: str, b: str | None, today: str, at_close: bool) -> float:
    """The S&P 500 fund over the same days: open to open, or to the latest close while still held."""
    f = lambda d, close: spy.adj[(i := spy.upto(d) - 1)] * (1 if close else spy.open[i] / spy.close[i])
    return (f(b or today, at_close or not b) / f(a, at_close) - 1) * 100


def update(old: list[dict], account: str, strategy: str, kind: str, events: list[dict], held: dict[str, dict], spy: Series, today: str, cost: float = book.COST, at_close: bool = False) -> list[dict]:
    """
    `events`: the account's buys and sales, oldest first. `held`: {ticker: {price, gain_pct, exit}} for what it still owns.
    Results include trading costs. Returns all rows, `old` ones first.
    """
    rows = {r["id"]: r for r in old}
    live: dict[str, dict] = {r["ticker"]: r for r in old if r["account"] == account and r["status"] == "open"}

    def finish(r, end, price, gain, why):
        ret, market = ((1 + gain / 100) * (1 - cost) / (1 + cost) - 1) * 100, _spy(spy, r["opened_on"], end, today, at_close)
        r.update(status="closed" if end else "open", closed_on=end or "", sell_price=price if end else "", last_price=price, why_sold=why, profit_usd=round(float(r["amount_usd"]) * ret / 100, 2),
                 return_pct=round(ret, 2), sp500_same_days_pct=round(market, 2), beat_sp500_by=round(ret - market, 2), days_held=(date.fromisoformat(end or today) - date.fromisoformat(r["opened_on"])).days, updated_on=today)

    for e in events:
        t = e["ticker"]
        if e["side"] == "BUY":
            key = f"{account}:{t}:{e['day']}"
            if key not in rows:
                rows[key] = live[t] = {"id": key, "account": account, "strategy": strategy, "ticker": t, "name": e.get("name", ""), "kind": kind, "status": "open", "opened_on": e["day"], "buy_price": e["price"],
                                       "quantity": e.get("contracts") or (round(e["amount"] / e["price"], 4) if e["price"] else ""), "amount_usd": e["amount"], "why_bought": e.get("why", ""), "sells_when": ""}
        elif t in live and e["day"] >= live[t]["opened_on"]:
            r = live.pop(t)
            gain = e.get("gain_pct")
            finish(r, e["day"], e["price"], ((e["price"] or 0) / float(r["buy_price"]) - 1) * 100 if gain is None else gain, e.get("why", ""))
    for t, r in live.items():
        if t in held:
            r["sells_when"] = held[t].get("exit", "")
            finish(r, None, held[t]["price"], held[t]["gain_pct"], "")
    return list(rows.values())
