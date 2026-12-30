"""
  python -m fund run        catch up on finished trading days, decide if due, audit the record
  python -m fund notify     open a GitHub issue for a new plan (GitHub emails it to the owner)
  python -m fund check      exit 1 if the last audit found a problem
  python -m fund backtest   replay the rules since 2007 -> site/backtest.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from fund import data
from fund import rules as R
from fund.audit import audit
from fund.engine import EQUITY_COLS, JOURNAL_COLS, Fund, dump, new_state
from fund.report import message, scorecard, title, worth_emailing
from paper.storage import LocalStorage


def load_plans(root: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((root / "plans").glob("plan-*.json"))]


def cmd_run(root: Path, clock=lambda: datetime.now(data.ET)) -> int:
    now = clock()
    store = LocalStorage(root)
    (root / "plans").mkdir(exist_ok=True)
    state = store.read_json("state.json") or new_state()
    last = data.last_complete_day(now)
    since = date.fromisoformat(state["last_day"] or last) - timedelta(days=R.HISTORY_DAYS)

    held = {t for sl in state["sleeves"].values() for t in sl["pos"]}
    pending = {o["ticker"] for o in (state["pending"] or {}).get("orders", [])}
    real = {t for t in held | pending if not R.is_option(t)}
    prices = data.fetch(real | set(R.core_symbols()), since, last, strict=True)
    missing = [t for t in R.core_symbols() if t not in prices]
    if missing:
        raise RuntimeError(f"no prices for {missing}")
    for name, sl in state["sleeves"].items():                 # bought before stop prices existed (2026-12-30)
        if "entry" not in sl:
            sl["entry"] = {t: float(next(r["price"] for r in reversed(store.read_csv("journal.csv")) if r["type"] == "BUY" and r["sleeve"] == name and r["ticker"] == t)) for t in sl["pos"]}
    f = Fund(state, prices, now.isoformat(timespec="seconds"))
    calendar = prices[R.MARKET].days
    if not state["started"]:
        f.start(calendar[-1])
    f.apply_splits(last)
    for d in [d for d in calendar if d > state["last_day"]]:
        f.step(d)

    plan = None
    if f.decision_due():
        names, source = data.sp500()
        prices.update(data.fetch(set(names) - set(prices), since, last))
        fresh = sum(1 for t in names if t in prices and prices[t].at(state["last_day"]) is not None)
        stale = [t for t in R.core_symbols() if prices[t].at(state["last_day"]) is None]
        if fresh < 0.9 * len(names) or stale:
            raise RuntimeError(f"prices incomplete ({fresh}/{len(names)} stocks, stale {stale}); will retry")
        # Stamped after the downloads: the plan can only trade at an open later than this.
        plan = f.decide(names, max(now, clock()).isoformat(timespec="seconds"))
        if plan:
            plan["members_source"] = source
            plan["names"] = {o["ticker"]: names[o["ticker"]] for o in plan["orders"] if o["ticker"] in names}
            store.write_text(f"plans/{plan['id']}.json", dump(plan))

    store.append_csv("journal.csv", f.journal, JOURNAL_COLS)
    store.append_csv("equity.csv", f.equity, EQUITY_COLS)
    store.write_text("state.json", dump(state))

    journal, equity, plans = store.read_csv("journal.csv"), store.read_csv("equity.csv"), load_plans(root)
    tickers = {r["ticker"] for r in journal if r["ticker"] and not R.is_option(r["ticker"])} | set(R.core_symbols())
    first = date.fromisoformat(state["started"]) - timedelta(days=R.HISTORY_DAYS)
    result = audit(state, journal, equity, plans, data.fetch(tickers, first, last))
    result["checked_at"] = now.isoformat(timespec="seconds")
    store.write_json("audit.json", result)
    store.write_json("summary.json", {**scorecard(equity), "updated_at": now.isoformat(timespec="seconds"),
                                      "rules_id": R.rules_id()})
    print(json.dumps({"last_day": state["last_day"], "days_processed": len(f.equity), "journal_rows": len(f.journal),
                      "new_plan": plan["id"] if plan else None, "audit": result["overall"],
                      "problems": [p for c in result["checks"] for p in c["problems"]]}, indent=2))
    return 0


def cmd_notify(root: Path) -> int:
    """Safe to run any number of times: a plan that already has an issue is skipped."""
    store = LocalStorage(root)
    state, plans = store.read_json("state.json"), load_plans(root)
    if not plans or not state["pending"] or state["pending"]["id"] != plans[-1]["id"]:
        print("no new plan to announce")
        return 0
    if not worth_emailing(plans[-1]):
        print("the plan only moves money between sleeves; no email")
        return 0
    plan, repo = plans[-1], os.environ.get("GITHUB_REPOSITORY", "owner/repo")
    owner, name = repo.split("/")
    text = message(plan, scorecard(store.read_csv("equity.csv")), plan.get("names", {}),
                   store.read_json("audit.json"), f"https://{owner.lower()}.github.io/{name}/fund.html")
    marker = f"<!-- {plan['id']} -->"
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print(title(plan) + "\n\n" + text)
        return 0
    api, h = f"https://api.github.com/repos/{repo}/issues", {"Authorization": f"Bearer {token}",
                                                             "Accept": "application/vnd.github+json"}
    r = requests.get(api, headers=h, params={"labels": "trade-plan", "state": "all", "per_page": 30}, timeout=20)
    r.raise_for_status()
    old = [i for i in r.json() if i["user"]["login"] == "github-actions[bot]"]
    if any(marker in (i["body"] or "") for i in old):
        print("already announced")
        return 0
    r = requests.post(api, headers=h, timeout=20, json={
        "title": title(plan), "labels": ["trade-plan"], "assignees": [owner],
        "body": f"{text}\n\ncc @{owner}\n{marker}"})
    r.raise_for_status()
    print("announced:", r.json()["html_url"])
    for i in old:
        if i["state"] == "open":
            requests.patch(f"{api}/{i['number']}", headers=h, json={"state": "closed"}, timeout=20)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m fund", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "notify", "check", "backtest"])
    ap.add_argument("--data-dir", default=os.environ.get("FUND_DATA_DIR", ".paper-data/fund"))
    ap.add_argument("--cache", help="backtest: keep downloaded prices in this file")
    a = ap.parse_args()
    root = Path(a.data_dir)
    if a.command == "run":
        return cmd_run(root)
    if a.command == "notify":
        return cmd_notify(root)
    if a.command == "check":              # last workflow step: turns a failed audit into a failed run
        return int(json.loads((root / "audit.json").read_text())["overall"] == "fail")
    from fund.backtest import run
    out = run(Path(a.cache) if a.cache else None)
    Path("site/backtest.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "monthly"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
