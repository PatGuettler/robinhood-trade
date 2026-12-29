"""The email after every trading day: the big picture, practice buys and exits, the shmita, trends and dates ahead."""

from __future__ import annotations

from datetime import date

from signals.message import nice

SOON_DAYS, NEAR_EXIT = 21, 7                 # a date this close, a price this many percent above its exit
KINDS = {"stocks": "stock", "funds": "world fund"}


def _short(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _pct(x: float, digits: int = 1) -> str:
    return f"{x:+.{digits}f}%"


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    clean = lambda c: str(c).replace("|", "/")
    return [f"| {' | '.join(head)} |", "|" + "---|" * len(head), *(f"| {' | '.join(map(clean, r))} |" for r in rows), ""]


def write(view: dict, engine: dict | None, movers: dict | None, site: str) -> tuple[str, str]:
    today, sh, trend = view["as_of"], view["shmita"], view["signals"]["trend"]
    fresh = bool(engine) and engine["as_of"] == today and "strongest" in engine
    movers = movers if movers and movers["as_of"] == today else None
    picks = engine["picks"] if fresh else {}
    proven = lambda k: engine["sources"][k]["status"] == "proven"
    buys = [(k, r) for k, p in picks.items() for r in p["rows"] if r["new"]]
    exits = [(k, r) for k, p in picks.items() for r in p["exits"]]
    out = sh["phase"] == "out"

    todo = [t for t in (_n(len(buys), "buy") if buys else "", _n(len(exits), "exit") if exits else "") if t]
    title = f"{_short(today)}: {'be in T-bills or cash' if out else 'stay in stocks'}. " + (f"Practice: {', '.join(todo)}" if todo else "No buys or exits")

    text = [f"## {'Be in T-bills or cash' if out else 'Stay in stocks'}",
            "The shmita plan's warning signs are on." if out else "The shmita plan sees no reason to sell.", ""]
    text += _table(["Trend", "Now"], [
        ["S&P 500", f"{view['sp500']:,.0f}, {_pct(view['sp500_day_pct'], 2)} today, {_pct(view['sp500_month_pct'])} in a month"],
        ["Trend alarm", f"Says {trend['state']}. {trend['next']}"],
        *([["Strongest this month", ", ".join(f"{r['name']} {_pct(r['month_pct'])}" for r in engine["strongest"])],
           ["Weakest this month", ", ".join(f"{r['name']} {_pct(r['month_pct'])}" for r in engine["weakest"])]] if fresh else [])])

    text += ["## Buys and exits"]
    if not fresh:
        text += ["Tonight's scan of all stocks did not finish, so there are no new buys or exits. It tries again overnight.", ""]
    else:
        if not all(proven(k) for k in picks):
            text += ["**Practice, with pretend money.** These picks have not proved they beat the S&P 500 fund.", ""]
        if buys:
            text += ["**Buy at the next open**", ""]
            text += _table(["Buy", "Company or market", "Last price", "Exit below"], [[f"**{r['ticker']}**", r["name"], f"${r['price']:,.2f}", f"${r['sell_below']:,.2f}"] for _, r in buys])
        if exits:
            text += ["**Sell at the next open**", ""]
            text += _table(["Sell", "Last price", "Result", "Why"], [[f"**{r['ticker']}**", f"${r['price']:,.2f}", _pct(r["gain_pct"]) if r["gain_pct"] is not None else "", r["why"]] for _, r in exits])
        if not buys and not exits:
            text += ["Nothing to buy or sell. " + " ".join(f"The {KINDS[k]} list is reviewed again in {_n(p['next_review_in'], 'trading day')}." for k, p in list(picks.items())[:1]), ""]
        near = sorted((((r["price"] / r["sell_below"] - 1) * 100, r) for p in picks.values() for r in p["rows"] if not r["new"] and r["price"] < r["sell_below"] * (1 + NEAR_EXIT / 100)), key=lambda x: x[0])
        if near:
            text += ["**Close to an exit**", ""]
            text += _table(["Holding", "Last price", "Exit below", "Result so far"], [[r["ticker"], f"${r['price']:,.2f}", f"${r['sell_below']:,.2f}", _pct(r["gain_pct"] or 0)] for _, r in near])
        text += ["The exit moves up as a price rises: it is always 20% under the highest close since buying.", ""]

    o, year = sh["outlook"], lambda d: date.fromisoformat(d).strftime("%B %Y")
    days = (date.fromisoformat(sh["watch_from"]) - date.fromisoformat(today)).days
    text += ["## Shmita"]
    text += {"before": [f"* **Sell watch starts {nice(sh['watch_from'])}**, in {days:,} days. Nothing to sell before then."],
             "watching": [f"* **The sell watch is on.** Sell if the S&P 500 closes below **{sh['sell_below']:,.0f}**. It is at {sh['price']:,.0f}, {(sh['price'] / sh['sell_below'] - 1) * 100:.1f}% above."],
             "out": [f"* **Out of stocks.** Buy back if the S&P 500 closes above **{sh['buy_above'] or 0:,.0f}**. It is at {sh['price']:,.0f}."]}[sh["phase"]]
    if sh["phase"] == "before":
        text += [f"* If the watch were on today, it would sell below {sh['sell_below']:,.0f}. The S&P 500 is at {sh['price']:,.0f}."]
    text += [f"* **Crash odds from here:** {o['now']['crashes']} of {o['now']['times']} past cycles fell 20% within a year. Any random month: {o['normal_pct']:.0f}%.",
             f"* **Riskiest months:** around {year(o['danger_from'])} to {year(o['danger_to'])}.", ""]

    if movers:
        held = [s for s in movers["signs"] if s["verdict"] == "held up"]
        on = [s["name"] for s in held if s["now"]]
        ahead = sorted((s["next"]["date"], s["name"]) for s in held if (s.get("next") or {}).get("on"))
        now = next(i for i, q in enumerate(movers["quarters"]) if q["now"])
        q = movers["quarters"][(now + 1) % 16]
        text += ["## Other signs", f"* **On now:** {', '.join(on) if on else 'none'} (of {len(held)} that held up in tests)."]
        for d, name in ahead[:2]:
            left = (date.fromisoformat(d) - date.fromisoformat(today)).days
            text += [f"* **{'Coming up: ' if left <= SOON_DAYS else ''}{nice(d)}:** {name}{f', in {left} days' if left <= SOON_DAYS else ''}."]
        text += [f"* **Next quarter:** went up {q['up']} of {q['times']} times at this point of the election cycle.", ""]

    if fresh:
        good = [s["name"] for s in engine["sources"].values() if s["status"] == "proven"]
        lead = (engine["value"] / engine["spy_value"] - 1) * 100
        text += ["## Is the bot working?",
                 f"Its $10,000 of pretend money is now ${engine['value']:,.0f}, {_pct(lead)} against the S&P 500 since {nice(engine['since'])}. "
                 f"{', '.join(good) + ' passed the test' if good else 'None'} of its {len(engine['sources'])} sources {'' if good else 'has passed the test '}so far.", ""]
    text += [f"[Today]({site}) · [Engine]({site}engine.html) · [Shmita]({site}shmita.html) · [Signs]({site}signs.html)", "",
             "Automatic message from fixed rules, not financial advice. To stop these, unsubscribe at the bottom of this email or tell Claude."]
    return title, "\n".join(text)
