"""
Copies the bot's records to Supabase. GitHub Actions proves who it is with a short-lived token that
GitHub signs (supabase/functions/ingest), so no Supabase secret is stored anywhere.

The files on the paper-data branch stay the original record; Supabase is the copy the site reads and
that can be searched with SQL.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import requests

from paper.storage import LocalStorage

CONFIG = Path("site/assets/supabase.json")
AUDIENCE = "robinhood-trade-supabase"


def payload(signals: Path, fund: Path, site_data: Path) -> dict:
    s, f, d = LocalStorage(signals), LocalStorage(fund), LocalStorage(site_data)
    clean = lambda rows: [{k: None if v == "" else v for k, v in r.items()} for r in rows]
    docs = {"signals": s.read_json("latest.json"), "bot_lessons": d.read_json("bot_lessons.json"),
            "fund_summary": f.read_json("summary.json"), "fund_audit": f.read_json("audit.json"),
            "movers": s.read_json("movers.json"), "fund_state": f.read_json("state.json"),
            "engine": LocalStorage(signals.parent / "engine").read_json("latest.json"),
            "forensics": LocalStorage(signals.parent / "research").read_json("forensics.json")}
    docs |= {p.stem: json.loads(p.read_text()) for p in sorted((fund / "plans").glob("plan-*.json"))}
    return {"signal_days": clean(s.read_csv("daily.csv")), "signal_alerts": clean(s.read_csv("alerts.csv")),
            "signal_months": clean(s.read_csv("months.csv")), "signal_record": clean(s.read_csv("signal_record.csv")),
            "bot_trades": clean(s.read_csv("bot_trades.csv") + d.read_csv("bot_trades_replay.csv")),
            "engine_trades": clean(LocalStorage(signals.parent / "engine").read_csv("trades.csv")),
            "watchlist": clean(s.read_csv("watchlist.csv")), "fund_days": clean(f.read_csv("equity.csv")), "fund_journal": clean(f.read_csv("journal.csv")),
            "documents": {k: v for k, v in docs.items() if v is not None}}


def rows(path: str) -> list[dict]:
    """Reads from the public read-only side of the database."""
    c = json.loads(CONFIG.read_text())
    r = requests.get(f"{c['url']}/rest/v1/{path}", headers={"apikey": c["publishable_key"]}, timeout=20)
    r.raise_for_status()
    return r.json()


def _github_token() -> str:
    r = requests.get(os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"], params={"audience": AUDIENCE}, timeout=20,
                     headers={"Authorization": f"Bearer {os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}"})
    r.raise_for_status()
    return r.json()["value"]


def push(signals: Path, fund: Path, site_data: Path = Path("site/data")) -> int:
    if not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"):
        print("not running in GitHub Actions; nothing sent")
        return 0
    url = json.loads(CONFIG.read_text())["url"]
    r = requests.post(f"{url}/functions/v1/ingest", json=payload(signals, fund, site_data), timeout=60,
                      headers={"Authorization": f"Bearer {_github_token()}"})
    print(r.status_code, r.text[:500])
    return 0 if r.ok else 1
