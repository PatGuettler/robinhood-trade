"""Scorecard and the plain-English email."""

from __future__ import annotations

from datetime import date

from fund import options
from fund import rules as R


def drawdown(vals) -> float:
    peak, worst = 0.0, 0.0
    for v in vals:
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    return worst * 100


def scorecard(equity: list[dict]) -> dict:
    if not equity:
        return {"verdict": "Not started", "explanation": "The first trades happen at the next market open."}
    tot, spy = ([R.STARTING_CASH] + [float(e[k]) for e in equity] for k in ("total", R.BENCHMARK))
    days = (date.fromisoformat(equity[-1]["day"]) - date.fromisoformat(equity[0]["day"])).days
    ret, sret = (x[-1] / x[0] * 100 - 100 for x in (tot, spy))
    where = f"{abs(ret - sret):.1f} points {'ahead of' if ret >= sret else 'behind'} the S&P 500"
    if days < R.JUDGE_AFTER_DAYS:
        v, why = "Too early to tell", f"It is {where}. The verdict comes in {R.JUDGE_AFTER_DAYS - days} days."
    else:
        v, why = ("Working" if ret > sret else "Not working"), f"It is {where}."
    return {"verdict": v, "explanation": why, "as_of": equity[-1]["day"], "started": equity[0]["day"], "days": days,
            "value": round(tot[-1], 2), "return_pct": round(ret, 2), "max_drawdown_pct": round(drawdown(tot), 2),
            "spy_value": round(spy[-1], 2), "spy_return_pct": round(sret, 2),
            "spy_max_drawdown_pct": round(drawdown(spy), 2)}


def _mine(plan: dict, side: str) -> list[dict]:
    """One line per fund for idle money, which several bets buy together. Top-ups of those are left out when there is other news."""
    out, seen = [], set()
    for o in plan["orders"]:
        if o["side"] != side or o["sleeve"] == R.BENCHMARK or o.get("quiet") or (o["ticker"] in R.PARKED and o["ticker"] in seen):
            continue
        seen.add(o["ticker"])
        out.append(o)
    return out


def worth_emailing(plan: dict) -> bool:
    return any(not o.get("quiet") for side in ("BUY", "SELL") for o in _mine(plan, side))      # parking idle cash is not news


def title(plan: dict) -> str:
    part = lambda side: ", ".join(("part of " if "part" in o and side == "SELL" else "") + o["ticker"] for o in _mine(plan, side))
    bits = [f"{word} {part(side)}" for word, side in (("SELL", "SELL"), ("BUY", "BUY")) if part(side)]
    return f"Paper trades for the open after {plan['based_on_close']}: " + " · ".join(bits)


def message(plan: dict, card: dict, names: dict, audit: dict | None, site: str) -> str:
    out = ["**Pretend money. Nothing for you to do**: the bot makes these trades on paper at the next market open.", ""]
    for side in ("SELL", "BUY"):
        rows = _mine(plan, side)
        if rows:
            out += [f"### {side.capitalize()}", "| What | About | Why |", "|---|---|---|"]
            for o in rows:
                t, est = o["ticker"], plan["estimates"].get(o["ticker"], 0)
                label = options.describe(t) if R.is_option(t) else f"{t}, {R.FUND_NAMES.get(t) or names.get(t, '')}"
                cost = f"${est:,.0f} a contract (estimate)" if R.is_option(t) else f"${est:,.2f} a share"
                out.append(f"| **{'Part of ' if 'part' in o and side == 'SELL' else ''}{label}** | {cost} | {o['why']} |")
            out.append("")
    if any(o["ticker"] == R.SWITCHES["volatility"] for o in _mine(plan, "BUY")):
        out += ["SVXY is the bot's short bet: it gains when market fear falls and can drop very fast when fear spikes.", ""]
    out += ["### Is it beating the S&P 500?", f"**{card['verdict']}.** {card['explanation']}", ""]
    if "value" in card:
        out += ["| | Bot | S&P 500 |", "|---|---|---|",
                f"| ${R.STARTING_CASH:,.0f} is now | ${card['value']:,.0f} | ${card['spy_value']:,.0f} |",
                f"| Return | {card['return_pct']:+.1f}% | {card['spy_return_pct']:+.1f}% |",
                f"| Worst drop | {card['max_drawdown_pct']:.1f}% | {card['spy_max_drawdown_pct']:.1f}% |", ""]
    if audit:
        bad = [c["title"] for c in audit["checks"] if c["status"] == "fail"]
        out.append("**Record check:** " + ("passed" if not bad else "PROBLEM: " + "; ".join(bad)) + ".")
    out.append(f"\n[Full record]({site}) · Rules `{plan['rules_id']}` · High-risk experiment, not financial advice.")
    return "\n".join(out)
