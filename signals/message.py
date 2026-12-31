"""The plain-English emails."""

from __future__ import annotations

from datetime import date

from signals import rules as R


def nice(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d:%B} {d.day}, {d.year}"


def title(a: dict) -> str:
    name = R.NAMES.get(a["signal"], "")
    if a["kind"] == "START":
        return "Buy/sell emails are on. Right now: " + a["headline"]
    if a["kind"] == "HEADS_UP":
        return f"Coming up: {name}, {'sell season starts' if a['side'] == 'SELL' else 'sell season ends'} on {nice(a['event_date'])}"
    if a["kind"] == "WARNING":
        return f"Warning: both sell signs have triggered, {nice(a['based_on_close'])}"
    return f"{a['side']} signal: {name}, {nice(a['based_on_close'])}"


def _what(a: dict, view: dict) -> list[str]:
    s, sell = view["signals"], a["side"] == "SELL"
    if a["kind"] == "START":
        return ["You will get an email like this when a signal changes, about once a year, plus reminders before calendar dates.", ""]
    if a["signal"] == "trend":
        t = s["trend"]
        return [f"**The S&P 500 ended the month {abs(t['decided_gap_pct']):.1f}% {'below' if t['decided_gap_pct'] < 0 else 'above'} "
                "its 10-month average.**", "",
                "The rule says move from stocks to T-bills or cash." if sell else "The rule says move back into stocks.", ""]
    sh = view["shmita"]
    if a["kind"] == "WARNING":
        o = sh["odds"]
        return [f"**The S&P 500 closed at {sh['price']:,.0f}, more than 10% off its high and under its 200-day average.**", "",
                f"This is a warning, not a sell. Outside the shmita's sell season, stocks went on to fall another 15% in {o['other']['fell']} of {o['other']['times']} such times. "
                f"In sell season it was {o['season']['fell']} of {o['season']['times']}. Selling around the shmita more than doubled the money since 1959. Selling on these signs in every year made less than staying in.", ""]
    if a["kind"] == "HEADS_UP":
        return ([f"**From {nice(a['event_date'])}, warning signs mean sell.** Until then they are only warnings. Nothing to sell yet.", ""] if sell else
                [f"**The sell season ends on {nice(a['event_date'])}.** If you are still out of stocks then, the plan buys back that day.", ""])
    if sell:
        return ["**Move from stocks to T-bills or cash at the next open.**", "", "Stocks are 10% or more below their high and under their 200-day average, "
                "in the shmita's sell season.", ""]
    return ["**Move back into stocks at the next open.**", "", "Stocks have climbed 20% from their low, or the sell season has ended.", ""]


def track_record(name: str, view: dict) -> list[str]:
    s = view["signals"][name]
    f, h = s["follow"][1], s["hold"][1]
    return [f"**{R.NAMES[name]}:** selling helped {s['times_selling_helped']} of {s['times_sold']} times since 1928.", "",
            f"| Since {f['since'][:4]} | Following it | Never selling |", "|---|---|---|",
            f"| Per year | {f['yearly_pct']:.1f}% | {h['yearly_pct']:.1f}% |",
            f"| Worst drop | {f['worst_drop_pct']:.0f}% | {h['worst_drop_pct']:.0f}% |", ""]


def shmita_plan(view: dict) -> list[str]:
    s = view["shmita"]
    o, month = s["outlook"], lambda d: date.fromisoformat(d).strftime("%B %Y")
    chance = (f"**Crash watch:** from this point in the 7-year cycle, stocks fell 20% or more within a year in {o['now']['crashes']} of "
              f"{o['now']['times']} past cycles. For any random month it is {o['normal_pct']:.0f}%. "
              f"The riskiest months to be holding stocks begin around {month(o['danger_from'])} to {month(o['danger_to'])}.")
    w = s["daily"]
    now = {"before": f"The signs are checked every day. {'Both have triggered: a warning.' if s['sign_on'] else 'They have not both triggered.'} They mean sell from {nice(s['watch_from'])}, the start of sell season.",
           "watching": f"The plan is watching. It sells if the S&P 500 closes below {s['sell_below']:,.0f}.",
           "out": f"The plan is out of stocks. It buys back if the S&P 500 closes above {s['buy_above'] or 0:,.0f}, "
                  f"and no later than {nice(s['watch_until'])}."}[s["phase"]]
    return ["### Shmita plan", now, "", chance, "",
            f"In {w['times']} past cycles this plan ended with {w['all']:.1f} times the money of never selling. It helped in {w['helped']}, "
            f"but four crashes (1930, 1973, 2000 and 2007) made nearly all of it. Without them it is {w['without_four']:.2f} times.", ""]


def body(a: dict, view: dict, site: str) -> str:
    t, c = view["signals"]["trend"], view["signals"]["calendar"]
    out = _what(a, view)
    out += shmita_plan(view)
    out += ["### Where things stand", "| Signal | Says | Next |", "|---|---|---|",
            f"| {R.NAMES['trend']} | {t['state']} | {t['next']} |",
            f"| {R.NAMES['calendar']} | {c['state']} | {c['next']} |", "",
            "### How good are they?"]
    for name in ([a["signal"]] if a["signal"] in R.NAMES else R.NAMES):
        out += track_record(name, view)
    out += ["Before taxes. Selling in a normal account can mean a tax bill; in an IRA or 401(k) it does not.",
            f"\n[See the full record]({site}{'shmita' if a['signal'] == 'calendar' else 'signals'}.html) · Automatic message from fixed rules, not financial advice."]
    return "\n".join(out)
