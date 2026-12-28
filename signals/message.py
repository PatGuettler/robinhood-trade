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
        return f"Coming up: {name} says {a['side']} on {nice(a['event_date'])}"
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
    return [f"**The calendar rule says {'move from stocks to T-bills or cash' if sell else 'move back into stocks'} "
            f"on {nice(a['event_date'])}.**", "",
            f"The next shmita year runs {nice(s['calendar']['shmita_starts'])} to {nice(s['calendar']['shmita_ends'])}.", ""]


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
    if s["phase"] == "before":
        return ["### Shmita plan", chance, ""]
    j, w = s["july"], s["sign"]
    now = (f"The trend alarm came on during the shmita window ({nice(s['sign_came_on'])}), so **both ways of following the calendar say be "
           f"out until {nice(s['buy_back'])}**, even if the trend alarm turns off first." if s["phase"] == "sold" else
           "The trend alarm has not come on yet. **The patient way says keep your stocks until it does.**")
    return ["### Shmita plan", now, "", chance, "",
            f"In {j['times']} past cycles, selling on July 1 gained {j['average_gain']:+.1f} points on average against staying in stocks. "
            f"Waiting for the trend alarm gained {w['average_gain']:+.1f}, and never sold in {w['times'] - w['times_sold']} of them.", ""]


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
