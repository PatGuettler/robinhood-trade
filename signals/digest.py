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


FELL = -0.15                                 # stocks closed at least 15% lower within a year of the sale


def after_sales(sh: dict) -> dict:
    """Did stocks really fall another 15% after the first sale of each past season? Split by sales in its first year and later."""
    done = [x for x in sh["first_sales"] if x.get("fell") is not None]
    count = lambda late: (sum(x["fell"] <= FELL for x in done if (x["days"] > 365) == late), sum((x["days"] > 365) == late for x in done))
    return {"first": count(False), "later": count(True)}


def write(view: dict, engine: dict | None, movers: dict | None, site: str, day_trades: list[dict] = (), crowd: list[dict] = (), auto: float | None = None) -> tuple[str, str]:
    today, sh, trend = view["as_of"], view["shmita"], view["signals"]["trend"]
    fresh = bool(engine) and engine["as_of"] == today and "strongest" in engine
    movers = movers if movers and movers["as_of"] == today else None
    picks = engine["picks"] if fresh else {}
    proven = lambda k: engine["sources"][k]["status"] == "proven"
    buys = [(k, r) for k, p in picks.items() for r in p["rows"] if r["new"]]
    exits = [(k, r) for k, p in picks.items() for r in p["exits"]]
    out = sh["phase"] == "out"

    order, bet = ((engine.get(k) or {}).get("next") if fresh else None for k in ("boost", "options"))
    todo = [t for t in (_n(len(buys), "buy") if buys else "", _n(len(exits), "exit") if exits else "") if t]
    plan = engine.get("swing") if fresh else None
    title = f"{_short(today)}: {'be in T-bills or cash' if out else 'stay in stocks'}. " + (". ".join(([f"10% plan: {_n(sum(w['order'] for w in plan['watch']), 'buy price')}"] if plan and any(w["order"] for w in plan["watch"]) else []) + ([f"3x fund: buy {order['buy']['ticker']}"] if order else []) + ([f"Options: {bet['side'].lower()}"] if bet else []) + ([f"Practice: {', '.join(todo)}"] if todo else [])) or "No buys or exits")

    text = [f"## {'Be in T-bills or cash' if out else 'Stay in stocks'}",
            "The shmita plan's warning signs have triggered." if out else "The shmita plan sees no reason to sell.", ""]
    text += _table(["Trend", "Now"], [
        ["S&P 500", f"{view['sp500']:,.0f}, {_pct(view['sp500_day_pct'], 2)} today, {_pct(view['sp500_month_pct'])} in a month"],
        ["Trend alarm", f"Says {trend['state']}. {trend['next']}"],
        *([["Strongest this month", ", ".join(f"{r['name']} {_pct(r['month_pct'])}" for r in engine["strongest"])],
           ["Weakest this month", ", ".join(f"{r['name']} {_pct(r['month_pct'])}" for r in engine["weakest"])]] if fresh else [])])

    if plan and engine.get("trial") and plan.get("days"):
        t, worth = engine["trial"], {"10% plan": plan["value"], "Shmita plan": engine["plan"]["value"]}
        worth |= {"10% v2": engine["swing2"]["value"]} if engine.get("swing2") else {}
        worth |= {"Boomers": 100_000 + sum(float(x["profit_usd"]) for x in crowd)} if crowd else {}
        worth |= {"Autopilot": auto} if auto else {}
        text += [f"## The six-month trial: day {len(plan['days'])}", f"{'Five' if engine.get('swing2') else 'Four'} bots, ${t['money']:,.0f} of pretend money each, from {nice(t['start'])} to {nice(t['end'])}.", ""]
        text += _table(["Bot", "Worth", "Since the start"], [[f"**{k}**", f"${v:,.0f}", _pct((v / t["money"] - 1) * 100, 2)] for k, v in sorted(worth.items(), key=lambda x: -x[1])])
    for name, plan in (("The 10% plan", plan), ("10% v2", engine.get("swing2") if fresh else None)):
        if not plan:
            continue
        extra = plan.get("v2")
        done = [t for t in plan["history"] if t["day"] == today]
        money = lambda x: f"${x:,.2f}"
        text += [f"## {name}", f"The same plan, but it owns at most {extra['per_sector']} stocks from one sector and stops buying when the market is too jumpy. Pretend money." if extra else
                 "Buy at or under the 20-day average price, sell at a 10% gain, cut the loss at 20%. Pretend money.", "",
                 f"* **${plan['value']:,.0f}**, {_pct((plan['value'] / plan['from'] - 1) * 100)} since {nice(plan['since'])}. The S&P 500: {_pct((plan['spy_value'] / plan['from'] - 1) * 100)}.",
                 f"* **Owns {len(plan['holding'])}** of {plan['slots']} at most. {_n(plan['sales'], 'sale')} so far, {plan['wins']} for a profit.",
                 *([f"* **{'Buying is paused' if extra['paused'] else 'Buying as normal'}.** The market's jumpiness is {extra['jumpy_pct']:.0f}%. Buying stops above {extra['limit_pct']}%."] if extra else []), ""]
        if done:
            text += ["**Traded today**", ""] + _table(["Trade", "Price", "Result", "Why"], [[f"{'Bought' if t['side'] == 'BUY' else 'Sold'} **{t['ticker']}**", money(t["price"]), _pct(t["gain_pct"]) if t["side"] == "SELL" else "", t["why"]] for t in done])
        cut = [h for h in plan["holding"] if h["selling"]]
        if cut:
            text += ["**Sell at the next open**", ""] + _table(["Sell", "Last price", "Result", "Why"], [[f"**{h['ticker']}**", money(h["price"]), _pct(h["gain_pct"]), h["selling"]] for h in cut])
        if any(w["order"] for w in plan["watch"]):
            text += ["**Buy prices for the next trading day**", ""] + _table(["Stock", "Now", "Buy at", "Take profit at", "Cut the loss under"],
                [[f"**{w['ticker']}**", money(w["price"]), f"{money(w['buy_at'])} or less" if w["away_pct"] else "the open", money(w["take_profit"]), money(w["sell_below"])] for w in plan["watch"] if w["order"]])
    if crowd:
        day = lambda t, k: str(t[k] or "")[:10]              # trades happen in market hours, when the UTC day is the New York day
        total, held = 100_000 + sum(float(t["profit_usd"]) for t in crowd), [t for t in crowd if t["status"] == "open"]
        text += ["## Boomers", "Buys what people on Reddit, StockTwits and other sites are hopeful about. Pretend money.", "",
                 f"* **${total:,.0f}**, {_pct(total / 1000 - 100)} since the start. Owns {len(held)} of 10 at most.", ""]
        moves = [("Bought", t, float(t["buy_price"]), "", t["why_bought"]) for t in crowd if day(t, "bought_at") == today] + \
                [("Sold", t, float(t["sell_price"]), _pct(float(t["return_pct"])), t["why_sold"]) for t in crowd if day(t, "sold_at") == today]
        if moves:
            text += ["**Traded today**", ""] + _table(["Trade", "Price", "Result", "Why"], [[f"{what} **{t['ticker']}**", f"${price:,.2f}", result, why] for what, t, price, result, why in moves])
        if held:
            text += _table(["Owns", "Now", "Result", "Take profit at", "Stop loss"], [[f"**{t['ticker']}**", f"${float(t['last_price']):,.2f}", _pct(float(t["return_pct"])), f"${float(t['target_price']):,.2f}", f"${float(t['stop_price']):,.2f}"] for t in held])
    if fresh and engine.get("boost"):
        b, g = engine["boost"], engine["boost"]["goal"]
        owns = ", ".join(f"{h['name']} ({h['ticker']}), {_pct(h['gain_pct'])}" for h in b["holding"]) or "nothing yet"
        text += ["## Side test: double with a 3x fund", f"* **${engine['value']:,.0f} of ${g['target']:,.0f}** by {nice(g['by'])}. " + ("The goal is reached, so it stays in T-bills." if g["reached"] else "Pretend money, high risk on purpose."), f"* **Owns:** {owns}."]
        if b["next"]:
            n = b["next"]
            text += [f"* **Next open:** " + (f"sell {', '.join(n['sell'])}, " if n["sell"] else "") + f"buy {n['buy']['name']} ({n['buy']['ticker']}), last ${n['buy']['price']:,.2f}. Why: {n['why']}."]
        if (b["next"] or {"buy": {"ticker": (b["holding"] or [{"ticker": "BIL"}])[0]["ticker"]}})["buy"]["ticker"] != "BIL":
            text += [f"* **Exit:** sell if {b['pick']['name']} ({b['pick']['market']}) closes under ${b['pick']['sell_below']:,.2f}. It is at ${b['pick']['price']:,.2f}. That level moves a little each day."]
            text += [f"* **Take profit:** sell when {h['ticker']} nears ${h['take_profit']:,.2f}. The money has doubled there." for h in b["holding"] if h.get("take_profit")]
        text += [""]
    if fresh and engine.get("options"):
        o = engine["options"]
        text += ["## Side test: options", f"* **${o['value']:,.0f} of ${o['goal']:,.0f}.** Pretend money. Prices are estimates."]
        text += [f"* **Owns:** {h['name']}, {_pct(h['gain_pct'])}. **Exit:** when SPY nears ${h['doubles_at']} and the money doubles, or on its last day. **Stop loss:** when the pair is worth ${h.get('stop_price') or 0:,.2f} a share or less. Under ${h['zero_at']} at the end, it is worth almost nothing." for h in o["holding"]]
        if o["next"]:
            text += [f"* **Next open:** {o['next']['side'].lower()} {o['next']['ticker']}, about ${o['next']['price']:,.2f} a share. Why: {o['next']['why']}."]
        text += [""]
    text += ["## Side test: stock and fund picks"]
    if not fresh:
        text += ["Tonight's scan of all stocks did not finish, so there are no new buys or exits. It tries again overnight.", ""]
    else:
        if not all(proven(k) for k in picks):
            text += ["**Practice, with pretend money.** These picks have not proved they beat the S&P 500 fund.", ""]
        if buys:
            text += ["**Buy at the next open**", ""]
            text += _table(["Buy", "Company or market", "Last price", "Take profit at", "Sell if it closes under"], [[f"**{r['ticker']}**", r["name"], f"${r['price']:,.2f}", f"${r['take_profit']:,.2f}" if r.get("take_profit") else "", f"${r['sell_below']:,.2f}"] for _, r in buys])
        if exits:
            text += ["**Sell at the next open**", ""]
            text += _table(["Sell", "Last price", "Result", "Why"], [[f"**{r['ticker']}**", f"${r['price']:,.2f}", _pct(r["gain_pct"]) if r["gain_pct"] is not None else "", r["why"]] for _, r in exits])
        if not buys and not exits:
            text += ["No practice picks to buy or sell. " + " ".join(f"The {KINDS[k]} list is reviewed again in {_n(p['next_review_in'], 'trading day')}." for k, p in list(picks.items())[:1]), ""]
        high = [r for p in picks.values() for r in p["rows"] if not r["new"] and r.get("take_profit") and r["price"] > r["take_profit"] * (1 - NEAR_EXIT / 100)]
        if high:
            text += ["**Close to its profit target**", ""]
            text += _table(["Holding", "Last price", "Take profit at", "Result so far"], [[r["ticker"], f"${r['price']:,.2f}", f"${r['take_profit']:,.2f}", _pct(r["gain_pct"] or 0)] for r in high])
        near = sorted((((r["price"] / r["sell_below"] - 1) * 100, r) for p in picks.values() for r in p["rows"] if not r["new"] and r["price"] < r["sell_below"] * (1 + NEAR_EXIT / 100)), key=lambda x: x[0])
        if near:
            text += ["**Close to its loss exit**", ""]
            text += _table(["Holding", "Last price", "Sell if it closes under", "Result so far"], [[r["ticker"], f"${r['price']:,.2f}", f"${r['sell_below']:,.2f}", _pct(r["gain_pct"] or 0)] for _, r in near])
        if any(p["rows"] for p in picks.values()):
            text += ["**\"Take profit at\"** is the good exit. If the stock ends a day at or above that price, sell it the next morning. The bot sells there too. It is set by how much the stock normally moves. "
                     "In tests about 3 in 10 picks got there.", ""]
            text += ["**\"Sell if it closes under\"** is the exit that limits a loss. If the stock ends a day below that price, sell it the next morning. It limits the loss to about 20%, "
                     "and it moves up as the stock rises, to protect gains.", ""]

    o, year = sh["outlook"], lambda d: date.fromisoformat(d).strftime("%B %Y")
    text += ["## Shmita"]
    gap = (sh["price"] / sh["sell_below"] - 1) * 100
    if sh["phase"] == "out":
        text += [f"* **{'Sell at the next open' if sh['sold_on'] > today else 'Out of stocks'}.** Buy back if the S&P 500 closes above **{sh['buy_above'] or 0:,.0f}**. It is at {sh['price']:,.0f}."]
    else:
        text += ["* **Checked again today: " + ("both sell signs have triggered.**" if sh["sign_on"] else "no sell-off signal.**") + (
            f" The signs trigger if the S&P 500 closes below **{sh['sell_below']:,.0f}**. It is at {sh['price']:,.0f}, {gap:.1f}% above." if not sh["sign_on"] else f" The S&P 500 is at {sh['price']:,.0f}.")]
        text += [f"* **What they would mean now:** {'sell' if sh['phase'] == 'watching' else 'a warning, not a sell. They mean sell in the shmita sell season, from ' + nice(sh['watch_from'])}."]
    (a, b), (c, d) = after_sales(sh)["first"], after_sales(sh)["later"]
    if sh["phase"] != "out":
        text += [f"* **Sell season:** {year(sh['watch_from'])} to {year(sh['watch_until'])}." + (f" Sales in its first year were followed by another 15% fall {a} of {b} times, later ones {c} of {d}. Late signs count too: in 1987 they came one trading day before Black Monday." if b and d else "")]
    text += [f"* **Crash odds from here:** {o['now']['crashes']} of {o['now']['times']} past cycles fell 20% within a year. Any random month: {o['normal_pct']:.0f}%.",
             f"* **Riskiest months:** around {year(o['danger_from'])} to {year(o['danger_to'])}.", ""]

    if movers:
        both = next((s for s in movers["signs"] if s["id"] == "double"), None)
        if both:
            text[-1:] = [f"* **Watch hardest {'now' if not both['next']['on'] else 'from ' + nice(both['next']['date'])}:** that is when the shmita and a new president's term overlap. Selling on the signs then helped {both['helped']} of {both['times']} times."]
        text += [""]
        held = [s for s in movers["signs"] if s["verdict"] == "held up"]
        on = [s["name"] for s in held if s["now"]]
        ahead = sorted((s["next"]["date"], s["name"]) for s in held if (s.get("next") or {}).get("on") and not s["next"].get("watch"))
        now = next(i for i, q in enumerate(movers["quarters"]) if q["now"])
        q = movers["quarters"][(now + 1) % 16]
        text += ["## Other signs", f"* **Active now:** {', '.join(on) if on else 'none'} (of {len(held)} that held up in tests)."]
        for d, name in ahead[:2]:
            left = (date.fromisoformat(d) - date.fromisoformat(today)).days
            text += [f"* **{'Coming up: ' if left <= SOON_DAYS else ''}{nice(d)}:** {name}{f', in {left} days' if left <= SOON_DAYS else ''}."]
        text += [f"* **Next quarter:** went up {q['up']} of {q['times']} times at this point of the election cycle.", ""]

    ideas = [t for t in day_trades if t["strategy"] != "coin_flip"]
    if ideas:
        n = sum(t["trades"] for t in ideas)
        flip = next((float(t["avg_pct"]) for t in day_trades if t["strategy"] == "coin_flip"), None)
        text += ["## Today's day trades (practice)", f"{n} trades, average {_pct(sum(float(t['avg_pct']) * t['trades'] for t in ideas) / n, 2)}"
                 + (f". Buying at random made {_pct(flip, 2)}." if flip is not None else "."), ""]
    if fresh:
        good = [s["name"] for s in engine["sources"].values() if s["status"] == "proven"]
        lead = (engine["value"] / engine["spy_value"] - 1) * 100
        text += ["## Is the bot working?",
                 f"Its 3x fund test started with ${engine.get('base', 10000):,.0f} of pretend money and is now ${engine['value']:,.0f}, {_pct(lead)} against the S&P 500 since {nice(engine['since'])}. "
                 f"{', '.join(good) + ' passed the test' if good else 'None'} of its {len(engine['sources'])} sources {'' if good else 'has passed the test '}so far.", ""]
    text += [f"[Today]({site}) · [Portfolio]({site}bot.html) · [Every trade]({site}trades.html) · [Engine]({site}engine.html) · [Shmita]({site}shmita.html) · [Signs]({site}shmita.html#signs)", "",
             "Automatic message from fixed rules, not financial advice. To stop these, unsubscribe at the bottom of this email or tell Claude."]
    return title, "\n".join(text)
