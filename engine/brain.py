"""
Which sources have earned a say, and what to hold.

Everything starts in the S&P 500 fund, because the shmita plan is the only thing
tested so far that has beaten it, by timing it. A source gets money only
after its own live record passes a bar that was fixed on 2026-12-28, and loses it when the record no longer does.
"""

from __future__ import annotations

from statistics import mean, stdev

CORE, CASH = "SPY", "BIL"
SHARE, MAX_SHARE = 0.20, 0.80                # money for each proven source, and for all of them together
STEADY = 2.5                                 # average daily lead / day-to-day swing x sqrt(days). Luck rarely gets here


def verdict(lead: list[float], days_needed: int) -> dict:
    """`lead`: each day's return minus the S&P 500's, in percent, oldest first."""
    n, half = len(lead), len(lead) // 2
    steady = mean(lead) / stdev(lead) * n ** 0.5 if n > 2 and stdev(lead) > 0 else 0.0
    good = n >= days_needed and steady >= STEADY and mean(lead[:half]) > 0 and mean(lead[half:]) > 0
    return {"days": n, "days_needed": days_needed, "lead_pct": round(sum(lead), 2), "steadiness": round(steady, 2),
            "status": "proven" if good else "testing" if n < days_needed else "not proven" if mean(lead) > 0 else "not working"}


def stock_share(shmita: str) -> float:
    """The shmita plan decides alone: over 14 cycles it beat never selling. The trend alarm did not, so it only informs."""
    return 0.0 if shmita == "cash" else 1.0


def decide(sources: dict[str, dict], share: float) -> dict[str, float]:
    """{SPY / BIL / source: part of the money}"""
    proven = [k for k, s in sources.items() if s["status"] == "proven"]
    each = min(SHARE, MAX_SHARE / len(proven)) * share if proven else 0
    w = {k: each for k in proven}
    return {CORE: round(share - sum(w.values()), 4), CASH: round(1 - share, 4), **{k: round(v, 4) for k, v in w.items()}}
