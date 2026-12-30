"""The emails during market hours: day-trade ideas the watcher just bought with pretend money, each with its exits."""

from __future__ import annotations

from datetime import datetime

IDEAS = {"momentum": "Chase strength", "rebound": "Buy the rebound", "breakout": "Morning breakout", "last_half_hour": "Last half hour"}
PASSED, FAILED = "worth a look", "not working"             # from the day_trade_score view
STALE_MINUTES, LAST_BUY_MINUTES, MOST = 25, 60, 8
TIMES = ("10:05", "11:15", "12:30", "13:45", "14:50", "15:57")          # New York time of each check. The last one reports exits
CLOSE, WAIT_HOURS, STAY_HOURS = "16:00", 4, 5.6                         # GitHub stops a job after 6 hours
CHASE = 0.25                                 # don't pay more than this part of the way to the target


def _key(t: dict) -> str:
    return f"<!-- idea {t['day']} {t['strategy']} {t['ticker']} -->"


def _money(x) -> str:
    return f"${float(x):,.2f}"


def _clock(now: datetime) -> str:
    return f"{now:%I:%M %p}".lstrip("0")


def write(trades: list[dict], tick: dict, scores: list[dict], now: datetime, sent: str, site: str) -> tuple[str, str] | None:
    """(title, text), or None if there is nothing new to say. `sent` is the text of the earlier emails."""
    left = (now.replace(hour=16, minute=0, second=0, microsecond=0) - now).total_seconds() / 60
    top = lambda t: float(t["buy_price"]) + CHASE * (float(t["target_price"]) - float(t["buy_price"]))
    price = lambda t: float(t["last_price"] or t["buy_price"])
    dropped = {s["strategy"] for s in scores if s.get("status") == FAILED}
    new = [t for t in trades if t["strategy"] in IDEAS and t["strategy"] not in dropped and t["status"] == "open" and _key(t) not in sent and t["stop_price"] and t["target_price"] and float(t["stop_price"]) < price(t) <= top(t)]
    chosen: dict[str, list[dict]] = {}
    for t in new if left >= LAST_BUY_MINUTES else []:
        if t["ticker"] in chosen or len(chosen) < MOST:
            chosen.setdefault(t["ticker"], []).append(t)
    done = [t for t in trades if t["status"] == "closed" and _key(t) in sent and _key(t).replace("idea", "done") not in sent]
    if not chosen and not done:
        return None

    names = ", ".join(list(chosen)[:4]) + ("..." if len(chosen) > 4 else "")
    parts = [f"{len(chosen)} possible buy{'s' if len(chosen) > 1 else ''}: {names}" if chosen else "", f"{len(done)} exit{'s' if len(done) > 1 else ''}" if done else ""]
    title = f"{_clock(now)}, {now:%b} {now.day}: {' and '.join(p for p in parts if p)} (practice)"

    text = [f"S&P 500 fund {float(tick['spy_change_pct']):+.2f}% today, fear level (VIX) {float(tick['vix'] or 0):.1f}, {float(tick['stocks_up_pct'] or 0):.0f}% of watched stocks up.", ""]
    marks = []
    if chosen:
        text += ["## Possible buys", "**Practice, with pretend money.** No idea below has passed its test yet." if not any(s.get("status") == PASSED for s in scores) else "Ideas that passed their test are marked ✓.", "",
                 "| Buy | Now | Pay at most | Exit if it falls to | Take profit at |", "|---|---|---|---|---|"]
        for ticker, ts in chosen.items():
            t = max(ts, key=lambda x: float(x["stop_price"]))              # the nearest exit when ideas agree
            text.append(f"| **{ticker}** | {_money(price(t))} | {_money(top(t))} | **{_money(t['stop_price'])}** | {_money(t['target_price'])} |")
        text += ["", "**Sell anything left by 3:55 PM New York time.** These are for today only.", "", "Why:"]
        for ticker, ts in chosen.items():
            text += [f"* **{ticker}:** " + "; ".join(f"{IDEAS[t['strategy']]}{' ✓' if any(s['strategy'] == t['strategy'] and s.get('status') == PASSED for s in scores) else ''}. {t['why_bought']}" for t in ts)]
        text.append("")
        marks += [_key(t) for ts in chosen.values() for t in ts]
    if done:
        text += ["## Exits from earlier emails", "| Stock | Bought | Sold | Result | Why |", "|---|---|---|---|---|",
                 *(f"| {t['ticker']} ({IDEAS[t['strategy']]}) | {_money(t['buy_price'])} | {_money(t['sell_price'])} | {float(t['return_pct']):+.2f}% | {t['why_sold']} |" for t in done), ""]
        marks += [_key(t).replace("idea", "done") for t in done]
    record = [s for s in scores if s["strategy"] in IDEAS and s.get("trades")]
    if record:
        text += ["## Their record so far", "| Idea | Days tested | Trades | Average trade | Against the S&P 500 |", "|---|---|---|---|---|",
                 *(f"| {IDEAS[s['strategy']]} | {s['days']} of 60 | {s['trades']} | {float(s['avg_pct']):+.2f}% | {float(s['avg_beat_spy'] or 0):+.2f}% |" for s in record), ""]
    text += ["Prices are from the bot's last check and move fast. This email can arrive late: if a price is above \"pay at most\" or at the exit, skip it.", "",
             f"[Live list]({site}) · Automatic message from fixed rules, not financial advice.", *marks]
    return title, "\n".join(text)
