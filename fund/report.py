"""Scorecard and the plain-English email."""

from __future__ import annotations

from datetime import date

from fund import rules as R


def drawdown(vals) -> float:
    peak, worst = 0.0, 0.0
    for v in vals:
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    return worst * 100


def _yearly(end: float, days: int) -> float:
    return ((end / R.STARTING_CASH) ** (365 / days) - 1) * 100 if days > 0 else 0.0


def scorecard(equity: list[dict]) -> dict:
    if not equity:
        return {"verdict": "Not started", "explanation": "The first trades happen at the next market open."}
    tot, spy = ([R.STARTING_CASH] + [float(e[k]) for e in equity] for k in ("total", R.BENCHMARK))
    days = (date.fromisoformat(equity[-1]["day"]) - date.fromisoformat(equity[0]["day"])).days
    ret, sret = (x[-1] / x[0] * 100 - 100 for x in (tot, spy))
    dd, sdd = drawdown(tot), drawdown(spy)
    gap = _yearly(tot[-1], days) - _yearly(spy[-1], days)
    if days < R.JUDGE_AFTER_DAYS:
        left = R.JUDGE_AFTER_DAYS - days
        v, why = "Too early to tell", f"The first judgement comes in {left} days. Shorter results are mostly luck."
    elif gap >= 0:
        v, why = "Working", f"It is ahead of the S&P 500 by {gap:.1f} points a year."
    elif gap >= -R.JUDGE_RETURN_GAP and dd <= R.JUDGE_DRAWDOWN_RATIO * sdd:
        v, why = "Working", (f"It trails the S&P 500 by {-gap:.1f} points a year, but its worst drop was "
                             f"{dd:.0f}% against {sdd:.0f}%.")
    else:
        v, why = "Not working", f"It trails the S&P 500 by {-gap:.1f} points a year without enough extra safety."
    return {"verdict": v, "explanation": why, "as_of": equity[-1]["day"], "started": equity[0]["day"], "days": days,
            "value": round(tot[-1], 2), "return_pct": round(ret, 2), "max_drawdown_pct": round(dd, 2),
            "spy_value": round(spy[-1], 2), "spy_return_pct": round(sret, 2), "spy_max_drawdown_pct": round(sdd, 2),
            "sleeves": {s: {"value": float(equity[-1][s]),
                            "return_pct": round((float(equity[-1][s]) / (R.STARTING_CASH * w) - 1) * 100, 2)}
                        for s, w in R.SLEEVES.items()}}


def title(plan: dict) -> str:
    a = plan["actions"]
    b = len({x["ticker"] for x in a if x["action"].startswith("BUY")})
    s = len({x["ticker"] for x in a if x["action"] in ("SELL ALL", "TRIM")})
    return f"Paper trade plan {plan['based_on_close']}: {b} to buy, {s} to sell"


def _describe(t: str, names: dict) -> str:
    return R.ROTATION_ETFS.get(t) or ("Short-term Treasuries (safe)" if t == R.SAFE else names.get(t, ""))


def message(plan: dict, card: dict, names: dict, audit: dict | None, site: str) -> str:
    a = plan["actions"]
    out = ["**Pretend money only. Nothing for you to do**: the bot makes these trades on paper at the next market open.",
           ""]
    for head, kinds in (("Sell", ("SELL ALL", "TRIM")), ("Buy", ("BUY", "BUY MORE"))):
        rows = [x for x in a if x["action"] in kinds]
        if rows:
            out += [f"### {head}", "| What | Company or fund | About | Last price | Part of |", "|---|---|---|---|---|"]
            out += [f"| {x['action'].capitalize()} **{x['ticker']}** | {_describe(x['ticker'], names)} | "
                    f"${x['dollars']:,.0f} | ${x['last_price']:,.2f} | {R.SLEEVE_NAMES[x['sleeve']]} |" for x in rows]
            out.append("")
    hold = sorted({x["ticker"] for x in a if x["action"] == "HOLD"})
    if hold:
        out += [f"**Keep:** {', '.join(hold)}", ""]
    safe = plan["targets"]["rotation"].get(R.SAFE, 0)
    if safe:
        out += [f"**Playing defense:** {safe:.0%} of the rotation money is in short-term Treasuries, because "
                "not enough markets are rising.", ""]
    out.append("### Is it working?")
    if "value" in card:
        out += [f"**{card['verdict']}.** {card['explanation']}", "",
                "| | Bot | Just holding the S&P 500 |", "|---|---|---|",
                f"| ${R.STARTING_CASH:,.0f} is now | ${card['value']:,.2f} | ${card['spy_value']:,.2f} |",
                f"| Return | {card['return_pct']:+.1f}% | {card['spy_return_pct']:+.1f}% |",
                f"| Worst drop | {card['max_drawdown_pct']:.1f}% | {card['spy_max_drawdown_pct']:.1f}% |", ""]
    else:
        out += [f"**{card['verdict']}.** {card['explanation']}", ""]
    if audit:
        bad = [c["title"] for c in audit["checks"] if c["status"] == "fail"]
        out.append("**Record check:** " + ("passed" if not bad else "PROBLEM: " + "; ".join(bad)) + ".")
    out.append(f"\n[Full record]({site}) · Rules `{plan['rules_id']}` · Experiment, not financial advice.")
    return "\n".join(out)
