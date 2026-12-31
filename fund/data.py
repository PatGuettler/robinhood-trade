"""Free daily prices (Yahoo) and S&P 500 membership (Wikipedia, with a fallback list)."""

from __future__ import annotations

import csv
import html
import io
import re
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
SP500_WIKI = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
SP500_CHANGES = "https://en.wikipedia.org/wiki/Historical_components_of_the_S%26P_500"
SP500_CSV = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"


@dataclass
class Series:
    """Daily bars. Open/close are split-adjusted; `adj` also includes dividends (used for signals)."""
    days: list[str] = field(default_factory=list)
    open: list[float] = field(default_factory=list)
    close: list[float] = field(default_factory=list)
    adj: list[float] = field(default_factory=list)
    volume: list[float] = field(default_factory=list)
    divs: dict[str, float] = field(default_factory=dict)
    splits: dict[str, float] = field(default_factory=dict)
    high: list[float] = field(default_factory=list)
    low: list[float] = field(default_factory=list)

    def upto(self, day: str) -> int:
        """Number of bars on or before `day`."""
        return bisect_right(self.days, day)

    def at(self, day: str) -> int | None:
        i = self.upto(day) - 1
        return i if i >= 0 and self.days[i] == day else None


def last_complete_day(now: datetime) -> str:
    """Latest date whose session is certainly over."""
    now = now.astimezone(ET)
    d = now.date() if now.time() >= dtime(16, 20) else now.date() - timedelta(days=1)
    return d.isoformat()


def parse_chart(x: dict, last_day: str) -> Series:
    day = lambda t: datetime.fromtimestamp(t, tz=timezone.utc).astimezone(ET).date().isoformat()
    q = x["indicators"]["quote"][0]
    adj = x["indicators"]["adjclose"][0]["adjclose"]
    s = Series()
    for i, t in enumerate(x.get("timestamp") or []):
        d, o, c, a = day(t), q["open"][i], q["close"][i], adj[i]
        if None in (o, c, a) or min(o, c, a) <= 0 or d > last_day or (s.days and d <= s.days[-1]):
            continue
        s.days.append(d)
        s.open.append(float(o))
        s.close.append(float(c))
        s.adj.append(float(a))
        s.volume.append(float(q["volume"][i] or 0))
        h, lo = ((q.get(k) or [None] * (i + 1))[i] for k in ("high", "low"))
        s.high.append(float(max(o, c, h or 0)))
        s.low.append(float(min(o, c, lo or o)))
    ev = x.get("events") or {}
    s.divs = {day(e["date"]): float(e["amount"]) for e in (ev.get("dividends") or {}).values()}
    s.splits = {day(e["date"]): float(e["numerator"]) / float(e["denominator"])
                for e in (ev.get("splits") or {}).values() if e.get("denominator")}
    return s


def yahoo(symbol: str, start: date, last_day: str) -> Series | None:
    params = {"interval": "1d", "events": "div,splits",
              "period1": int(datetime.combine(start, dtime(0), ET).timestamp()),
              "period2": int(time.time()) + 86400}
    err: Exception | None = None
    for attempt in range(4):
        try:
            r = requests.get(f"https://query{attempt % 2 + 1}.finance.yahoo.com/v8/finance/chart/{quote(symbol)}",
                             params=params, headers=UA, timeout=25)
            if r.status_code in (400, 404):
                return None
            r.raise_for_status()
            return parse_chart(r.json()["chart"]["result"][0], last_day)
        except Exception as e:  # noqa: BLE001 — retried, then raised below
            err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Yahoo {symbol}: {err}")


def fetch(symbols, start: date, last_day: str, strict: bool = False) -> dict[str, Series]:
    """
    Prices for many symbols. With `strict`, any failed download stops the run (the next
    run catches up), so a network problem can never look like a delisted stock.
    """
    failed: list[str] = []

    def one(s):
        try:
            return s, yahoo(s, start, last_day)
        except Exception as e:  # noqa: BLE001
            failed.append(str(e))
            return s, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        out = {s: v for s, v in ex.map(one, sorted(set(symbols))) if v and v.days}
    if failed and strict:
        raise RuntimeError(failed[0])
    if failed:
        print(f"{len(failed)} downloads failed, e.g. {failed[0]}")
    return out


# ── S&P 500 membership ────────────────────────────────────────────────────────

def _rows(page: str) -> list[list[str]]:
    clean = lambda c: html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
    return [[clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
            for r in re.findall(r"<tr.*?</tr>", page, re.S)]


def _table(url: str, header: str) -> list[list[str]]:
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    for t in re.findall(r"<table.*?</table>", r.text, re.S):
        rows = _rows(t)
        if rows and rows[0] and rows[0][0] == header:
            return rows
    raise RuntimeError(f"no '{header}' table at {url}")


def _ticker(s: str) -> str | None:
    s = s.strip().upper().replace(".", "-")
    return s if re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", s) else None


def sp500() -> tuple[dict[str, str], str]:
    """({ticker: company}, source)."""
    try:
        rows = _table(SP500_WIKI, "Symbol")[1:]
        out = {_ticker(r[0]): r[1] for r in rows if len(r) > 1 and _ticker(r[0])}
        if len(out) > 450:
            return out, "wikipedia"
        raise RuntimeError(f"only {len(out)} tickers parsed")
    except Exception as e:  # noqa: BLE001
        print(f"Wikipedia list failed ({e}); using the fallback list")
    r = requests.get(SP500_CSV, headers=UA, timeout=30)
    r.raise_for_status()
    out = {_ticker(x["Symbol"]): x["Security"] for x in csv.DictReader(io.StringIO(r.text)) if _ticker(x["Symbol"])}
    if len(out) < 450:
        raise RuntimeError("could not load the S&P 500 list")
    return out, "github-dataset"


def sectors() -> dict[str, str]:
    """{ticker: sector} of today's S&P 500 members, or {} when the list cannot be read."""
    try:
        rows = _table(SP500_WIKI, "Symbol")
        k = rows[0].index("GICS Sector")
        out = {_ticker(r[0]): r[k] for r in rows[1:] if len(r) > k and _ticker(r[0]) and r[k]}
        return out if len(out) > 450 else {}
    except Exception as e:  # noqa: BLE001: the caller keeps the last list
        print("could not read the sectors:", e)
        return {}


def sp500_history():
    """(function day -> members at that time, every ticker ever seen). Used by the backtest only."""
    cur = set(sp500()[0])
    events = []
    for r in _table(SP500_CHANGES, "Effective Date")[2:]:
        try:
            d = datetime.strptime(r[0], "%B %d, %Y").date().isoformat()
        except (ValueError, IndexError):
            continue
        events.append((d, _ticker(r[1]), _ticker(r[3]) if len(r) > 3 else None))
    events.sort(key=lambda e: e[0], reverse=True)
    spans, members = [], set(cur)                # newest first: (valid from, members)
    for d, added, removed in events:
        spans.append((d, frozenset(members)))
        members = (members - {added}) | ({removed} if removed else set())
    spans.append(("0000", frozenset(members)))

    def at(day: str) -> frozenset:
        return next(m for d, m in spans if d <= day)

    return at, set().union(*(m for d, m in spans if d >= "2007"), at("2007-01-01"))
