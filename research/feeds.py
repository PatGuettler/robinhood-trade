"""
Live zero-key market, macro, positioning, and attention data adapters.

Sources:
  - Yahoo Finance daily OHLCV (^GSPC, ^SP500TR, ETFs, equities)
  - FRED Public CSVs (GS10, TB3MS, BAA, FEDFUNDS, CPIAUCSL, SAHMREALTIME)
  - CFTC Commitments of Traders Socrata API (6dca-aqww.json, +3d Friday lag)
  - Wikimedia Pageviews REST API (post-Reddit retail attention velocity)
  - News velocity (GDELT 2.0 w/ Google News RSS fallback)
  - Crypto 24/7 Perpetual Funding Rate (OKX / Deribit / Binance public endpoints)
  - Optional env hooks: NASDAQ_DATA_LINK_API_KEY (RTAT10), X_BEARER_TOKEN ($TICKER)
"""

from __future__ import annotations

import csv
import io
import math
import os
import random
import time
import xml.etree.ElementTree as ET_XML
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

from fund.data import ET
from research.models import rolling_zscore

UA_BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
UA_RESEARCH = {"User-Agent": "TradeBotRegimeResearch/1.0 (https://github.com/PatGuettler/robinhood-trade)"}

FRED_SERIES: dict[str, str] = {
    "GS10": "gs10",
    "TB3MS": "tb3ms",
    "BAA": "baa",
    "FEDFUNDS": "fedfunds",
    "CPIAUCSL": "cpi",
    "SAHMREALTIME": "sahm",
}

CFTC_MARKETS: list[tuple[str, str, str]] = [
    ("sp500_fut", "S&P 500 E-Mini Futures", "E-MINI S&P 500"),
    ("nasdaq_fut", "Nasdaq-100 E-Mini Futures", "NASDAQ-100"),
    ("crude_oil", "WTI Crude Oil Futures", "CRUDE OIL, LIGHT SWEET"),
    ("gold_fut", "COMEX Gold Futures", "GOLD - COMMODITY EXCHANGE"),
    ("ust_10y", "10Y U.S. Treasury Note Futures", "UST 10Y NOTE"),
    ("btc_cme", "CME Bitcoin Futures", "BITCOIN"),
]


@dataclass
class OHLCVSeries:
    days: list[str] = field(default_factory=list)
    open: list[float] = field(default_factory=list)
    high: list[float] = field(default_factory=list)
    low: list[float] = field(default_factory=list)
    close: list[float] = field(default_factory=list)
    adj: list[float] = field(default_factory=list)
    volume: list[float] = field(default_factory=list)


# ── 1. Yahoo Finance Daily OHLCV & S&P 500 Wealth Splice ─────────────────────

def fetch_yahoo_one(symbol: str, start: date, last_day: str) -> OHLCVSeries | None:
    params = {
        "interval": "1d",
        "period1": int(datetime.combine(start, dtime(0), ET).timestamp()),
        "period2": int(time.time()) + 86400,
    }
    day_fn = lambda t: datetime.fromtimestamp(t, tz=timezone.utc).astimezone(ET).date().isoformat()
    for attempt in range(3):
        try:
            r = requests.get(
                f"https://query{attempt % 2 + 1}.finance.yahoo.com/v8/finance/chart/{quote(symbol)}",
                params=params,
                headers=UA_BROWSER,
                timeout=20,
            )
            if r.status_code in (400, 404):
                return None
            r.raise_for_status()
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            adj_raw = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
            s = OHLCVSeries()
            for i, ts in enumerate(res.get("timestamp") or []):
                d = day_fn(ts)
                o, h, lo, c, a = q["open"][i], q["high"][i], q["low"][i], q["close"][i], adj_raw[i]
                if None in (o, h, lo, c, a) or min(o, h, lo, c, a) <= 0 or d > last_day or (s.days and d <= s.days[-1]):
                    continue
                s.days.append(d)
                s.open.append(float(o))
                s.high.append(float(h))
                s.low.append(float(lo))
                s.close.append(float(c))
                s.adj.append(float(a))
                s.volume.append(float(q["volume"][i] or 0.0))
            return s if s.days else None
        except Exception:  # noqa: BLE001
            time.sleep(1.0 * (attempt + 1))
    return None


def fetch_yahoo_many(symbols: list[str], start: date, last_day: str) -> dict[str, OHLCVSeries]:
    uniq = sorted(set(symbols))
    with ThreadPoolExecutor(max_workers=8) as ex:
        pairs = list(ex.map(lambda sym: (sym, fetch_yahoo_one(sym, start, last_day)), uniq))
    return {sym: ser for sym, ser in pairs if ser is not None and ser.days}


def fetch_sp500_daily_wealth(last_day: str) -> tuple[list[str], list[float]]:
    """
    Continuous daily S&P 500 wealth index from 1959 to `last_day`,
    splicing ^GSPC (1959-1987) with ^SP500TR total-return daily changes (1988+).
    """
    got = fetch_yahoo_many(["^GSPC", "^SP500TR"], date(1959, 1, 1), last_day)
    gspc = got.get("^GSPC")
    if not gspc or len(gspc.days) < 500:
        raise RuntimeError("Could not download ^GSPC history from Yahoo Finance")
    tr = got.get("^SP500TR")
    tr_ret: dict[str, float] = {}
    if tr and len(tr.days) > 2:
        for i in range(1, len(tr.days)):
            tr_ret[tr.days[i]] = tr.adj[i] / tr.adj[i - 1] - 1.0

    wealth = [100.0]
    for i in range(1, len(gspc.days)):
        d = gspc.days[i]
        r = tr_ret.get(d, gspc.adj[i] / gspc.adj[i - 1] - 1.0)
        wealth.append(wealth[-1] * (1.0 + r))
    return gspc.days, wealth


# ── 2. FRED Public Macro CSVs (No API Key) ───────────────────────────────────

def _fetch_one_fred(series_id: str) -> dict[str, float]:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    r = requests.get(url, headers=UA_RESEARCH, timeout=20)
    r.raise_for_status()
    by_ym: dict[str, float] = {}
    for row in csv.reader(io.StringIO(r.text)):
        if len(row) < 2 or not row[0] or row[0].startswith("DATE") or row[0].startswith("observation"):
            continue
        try:
            by_ym[row[0][:7]] = float(row[1])
        except ValueError:
            continue
    return by_ym


def fetch_fred_monthly() -> dict[str, dict[str, float]]:
    """Returns {YYYY-MM: {gs10, tb3ms, baa, fedfunds, cpi, sahm}} forward-filled cleanly."""
    with ThreadPoolExecutor(max_workers=6) as ex:
        fetched = dict(ex.map(lambda kv: (kv[1], _fetch_one_fred(kv[0])), FRED_SERIES.items()))

    all_yms = sorted({ym for series in fetched.values() for ym in series if ym >= "1958-01"})
    out: dict[str, dict[str, float]] = {}
    # Sahm Rule real-time series begins in 1959/1960; default 0.0 prior to first print
    last_vals: dict[str, float | None] = {col: (0.0 if col == "sahm" else None) for col in FRED_SERIES.values()}

    for ym in all_yms:
        for col, series in fetched.items():
            if ym in series:
                last_vals[col] = series[ym]
        if all(v is not None for v in last_vals.values()):
            out[ym] = {col: float(v) for col, v in last_vals.items() if v is not None}
    return out


# ── 3. CFTC Commitments of Traders (Socrata JSON API — Free, +3d Lag) ────────

def _fetch_one_cot(market_id: str, label: str, query_sub: str) -> dict | None:
    url = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
    params = {
        "$where": f"upper(market_and_exchange_names) like '%{query_sub.upper()}%'",
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": "120",
    }
    try:
        r = requests.get(url, params=params, headers=UA_RESEARCH, timeout=18)
        r.raise_for_status()
        rows = r.json()
        if not rows:
            return None
    except Exception:  # noqa: BLE001
        return None

    by_friday: dict[str, list[float]] = {}
    cols = [
        "nonrept_positions_long_all", "nonrept_positions_short_all",
        "comm_positions_long_all", "comm_positions_short_all",
        "noncomm_positions_long_all", "noncomm_positions_short_all",
        "open_interest_all",
    ]
    for item in rows:
        raw_dt = str(item.get("report_date_as_yyyy_mm_dd", ""))[:10]
        if len(raw_dt) != 10:
            continue
        # Tuesday report date + 3 days => Friday 3:30 PM ET public release date
        fri = (date.fromisoformat(raw_dt) + timedelta(days=3)).isoformat()
        acc = by_friday.setdefault(fri, [0.0] * 7)
        for idx, c in enumerate(cols):
            try:
                acc[idx] += float(item.get(c, 0.0) or 0.0)
            except (TypeError, ValueError):
                pass

    fridays = sorted(d for d, v in by_friday.items() if v[6] > 0)
    if len(fridays) < 12:
        return None

    retail_pct: list[float] = []
    pro_pct: list[float] = []
    comm_pct: list[float] = []
    spec_pct: list[float] = []
    for d in fridays:
        nr_l, nr_s, cm_l, cm_s, nc_l, nc_s, oi = by_friday[d]
        retail_pct.append(((nr_l - nr_s) / oi) * 100.0)
        comm_pct.append(((cm_l - cm_s) / oi) * 100.0)
        spec_pct.append(((nc_l - nc_s) / oi) * 100.0)
        # Large Speculators / Managed Money vs Small Non-Reportable Traders
        pro_pct.append(((nc_l - nc_s) / oi) * 100.0)

    ret_diff = [0.0] + [retail_pct[i] - retail_pct[i - 1] for i in range(1, len(retail_pct))]
    pro_diff = [0.0] + [pro_pct[i] - pro_pct[i - 1] for i in range(1, len(pro_pct))]
    z_ret = rolling_zscore(ret_diff, window=20, min_periods=8)
    z_pro = rolling_zscore(pro_diff, window=20, min_periods=8)

    tail = min(26, len(fridays))
    history = [
        {
            "date": fridays[-tail + k],
            "retail_net_pct": round(retail_pct[-tail + k], 2),
            "spec_pro_net_pct": round(spec_pct[-tail + k], 2),
            "comm_hedger_net_pct": round(comm_pct[-tail + k], 2),
            "z_retail": round(z_ret[-tail + k], 2),
            "z_pro": round(z_pro[-tail + k], 2),
        }
        for k in range(tail)
    ]
    return {
        "id": market_id,
        "label": label,
        "as_of_release": fridays[-1],
        "open_interest": int(by_friday[fridays[-1]][6]),
        "retail_net_pct": round(retail_pct[-1], 2),
        "spec_pro_net_pct": round(spec_pct[-1], 2),
        "comm_hedger_net_pct": round(comm_pct[-1], 2),
        "z_retail": round(z_ret[-1], 2),
        "z_pro": round(z_pro[-1], 2),
        "divergence": round(z_ret[-1] - z_pro[-1], 2),
        "history": history,
    }


def fetch_cftc_cot_suite() -> list[dict]:
    with ThreadPoolExecutor(max_workers=6) as ex:
        items = list(ex.map(lambda m: _fetch_one_cot(*m), CFTC_MARKETS))
    return [x for x in items if x is not None]


# ── 4. Wikimedia Pageviews, News Velocity, Crypto Perp & Optional Hooks ──────

def fetch_wikimedia_attention(article: str, end_day: date, days: int = 45) -> dict:
    start_dt = end_day - timedelta(days=days)
    # Handle already-escaped titles like S%26P_500 vs plain titles
    clean = article if "%" in article else quote(article.replace(" ", "_"), safe="")
    url = (
        f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        f"en.wikipedia/all-access/user/{clean}/daily/"
        f"{start_dt.strftime('%Y%m%d')}/{end_day.strftime('%Y%m%d')}"
    )
    try:
        r = requests.get(url, headers=UA_RESEARCH, timeout=10)
        if r.status_code != 200:
            return {"topic": article, "latest_views": 0, "z_wiki": 0.0, "sparkline": []}
        items = r.json().get("items") or []
        if len(items) < 7:
            return {"topic": article, "latest_views": 0, "z_wiki": 0.0, "sparkline": []}
        views = [float(i.get("views", 0)) for i in items]
        logs = [math.log1p(max(0.0, v)) for v in views]
        zs = rolling_zscore(logs, window=20, min_periods=7)
        return {
            "topic": article.replace("%26", "&").replace("_", " "),
            "as_of": f"{items[-1]['timestamp'][:4]}-{items[-1]['timestamp'][4:6]}-{items[-1]['timestamp'][6:8]}",
            "latest_views": int(views[-1]),
            "avg_20d_views": int(sum(views[-20:]) / min(20, len(views))),
            "z_wiki": round(zs[-1], 2),
            "sparkline": [int(v) for v in views[-21:]],
        }
    except Exception:  # noqa: BLE001
        return {"topic": article, "latest_views": 0, "z_wiki": 0.0, "sparkline": []}


def fetch_news_velocity(query: str, end_day: date) -> dict:
    """
    Tries GDELT 2.0 DOC timelinevolraw first (short timeout); falls back to
    Google News RSS daily item velocity so transient GDELT SSL timeouts never stall runs.
    """
    try:
        r = requests.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={"query": query, "mode": "timelinevolraw", "format": "json", "timespan": "14d"},
            headers=UA_RESEARCH,
            timeout=5,
        )
        if r.status_code == 200:
            tl = r.json().get("timeline") or []
            pts = (tl[0].get("data") or []) if tl else []
            if len(pts) >= 7:
                vals = [float(p.get("value", 0.0)) for p in pts]
                zs = rolling_zscore(vals, window=14, min_periods=6)
                return {"source": "GDELT 2.0", "z_news": round(zs[-1], 2), "latest_count": round(vals[-1], 1)}
    except Exception:  # noqa: BLE001
        pass

    try:
        r = requests.get(
            "https://news.google.com/rss/search",
            params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
            headers=UA_RESEARCH,
            timeout=7,
        )
        if r.status_code == 200:
            root = ET_XML.fromstring(r.text)
            counts = {
                (end_day - timedelta(days=k)).isoformat(): 0.0
                for k in range(13, -1, -1)
            }
            for pub in root.findall(".//item/pubDate"):
                if not pub.text:
                    continue
                try:
                    d_iso = parsedate_to_datetime(pub.text).date().isoformat()
                    if d_iso in counts:
                        counts[d_iso] += 1.0
                except Exception:  # noqa: BLE001
                    continue
            vals = [counts[d] for d in sorted(counts)]
            if sum(vals) > 0:
                zs = rolling_zscore(vals, window=14, min_periods=6)
                return {"source": "Google News RSS", "z_news": round(zs[-1], 2), "latest_count": int(vals[-1])}
    except Exception:  # noqa: BLE001
        pass
    return {"source": "unavailable", "z_news": 0.0, "latest_count": 0}


def fetch_crypto_funding() -> dict:
    """
    24/7 BTC perpetual funding rate fingerprint.
    Tries OKX public swap history first (globally accessible from US runners), then Binance.
    """
    try:
        r = requests.get(
            "https://www.okx.com/api/v5/public/funding-rate-history",
            params={"instId": "BTC-USDT-SWAP", "limit": "90"},
            headers=UA_RESEARCH,
            timeout=10,
        )
        if r.status_code == 200:
            data = r.json().get("data") or []
            if len(data) >= 15:
                # OKX returns newest first; 3 funding intervals/day
                by_day: dict[str, list[float]] = {}
                for item in reversed(data):
                    ts = int(item["fundingTime"]) / 1000.0
                    d = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
                    by_day.setdefault(d, []).append(float(item["fundingRate"]))
                days = sorted(by_day)
                daily_rate = [sum(by_day[d]) / len(by_day[d]) for d in days]
                zs = rolling_zscore(daily_rate, window=20, min_periods=7)
                ann_pct = daily_rate[-1] * 3.0 * 365.0 * 100.0
                return {
                    "symbol": "BTC-USDT-SWAP",
                    "source": "OKX Perpetual Swap",
                    "as_of": days[-1],
                    "funding_rate_8h_bps": round(daily_rate[-1] * 10_000.0, 2),
                    "annualized_funding_pct": round(ann_pct, 2),
                    "z_retail": round(zs[-1], 2),
                    "z_pro": round(-0.6 * zs[-1], 2),
                }
    except Exception:  # noqa: BLE001
        pass

    try:
        r = requests.get(
            "https://fapi.binance.com/fapi/v1/fundingRate",
            params={"symbol": "BTCUSDT", "limit": "120"},
            headers=UA_RESEARCH,
            timeout=8,
        )
        if r.status_code == 200:
            rows = r.json()
            if len(rows) >= 15:
                by_day = {}
                for item in rows:
                    d = datetime.fromtimestamp(int(item["fundingTime"]) / 1000.0, tz=timezone.utc).date().isoformat()
                    by_day.setdefault(d, []).append(float(item["fundingRate"]))
                days = sorted(by_day)
                daily_rate = [sum(by_day[d]) / len(by_day[d]) for d in days]
                zs = rolling_zscore(daily_rate, window=20, min_periods=7)
                return {
                    "symbol": "BTCUSDT",
                    "source": "Binance Perp",
                    "as_of": days[-1],
                    "funding_rate_8h_bps": round(daily_rate[-1] * 10_000.0, 2),
                    "annualized_funding_pct": round(daily_rate[-1] * 3.0 * 365.0 * 100.0, 2),
                    "z_retail": round(zs[-1], 2),
                    "z_pro": round(-0.6 * zs[-1], 2),
                }
    except Exception:  # noqa: BLE001
        pass

    return {
        "symbol": "BTC-PERP",
        "source": "unavailable",
        "as_of": "",
        "funding_rate_8h_bps": 0.0,
        "annualized_funding_pct": 0.0,
        "z_retail": 0.0,
        "z_pro": 0.0,
    }


def fetch_nasdaq_rtat10() -> list[dict]:
    """Optional free Nasdaq Data Link NDAQ/RTAT10 Top-10 U.S. retail flow table."""
    key = os.environ.get("NASDAQ_DATA_LINK_API_KEY", "").strip()
    if not key:
        return []
    try:
        r = requests.get(
            "https://data.nasdaq.com/api/v3/datatables/NDAQ/RTAT10.json",
            params={"api_key": key},
            headers=UA_RESEARCH,
            timeout=12,
        )
        if r.status_code != 200:
            return []
        dt_obj = r.json().get("datatable") or {}
        cols = [c["name"] for c in dt_obj.get("columns") or []]
        rows = [dict(zip(cols, vals)) for vals in (dt_obj.get("data") or [])]
        rows.sort(key=lambda x: str(x.get("date", "")), reverse=True)
        latest_dt = rows[0].get("date") if rows else None
        return [row for row in rows if row.get("date") == latest_dt][:10]
    except Exception:  # noqa: BLE001
        return []


def fetch_x_cashtag_z(ticker: str) -> float | None:
    token = os.environ.get("X_BEARER_TOKEN", "").strip()
    if not token:
        return None
    try:
        r = requests.get(
            "https://api.twitter.com/2/tweets/counts/recent",
            headers={"Authorization": f"Bearer {token}"},
            params={"query": f"${ticker} -is:retweet", "granularity": "day"},
            timeout=10,
        )
        if r.status_code != 200:
            return None
        counts = [float(d.get("tweet_count", 0)) for d in (r.json().get("data") or [])]
        if len(counts) < 4:
            return None
        return round(rolling_zscore(counts, window=len(counts), min_periods=3)[-1], 2)
    except Exception:  # noqa: BLE001
        return None


# ── 5. Deterministic Offline Synthetic Feeds (for fast unit tests & CI) ──────

def synthetic_bundle(last_day: str = "2026-12-24", seed: int = 42) -> dict:
    """Offline 1959-2026 synthetic macro + OHLCV + COT + attention bundle."""
    rng = random.Random(seed)
    d0 = date(1959, 1, 2)
    d1 = date.fromisoformat(last_day)
    sp_days: list[str] = []
    sp_wealth: list[float] = []
    w = 100.0
    cur = d0
    idx = 0
    while cur <= d1:
        if cur.weekday() < 5:
            t_yrs = idx / 252.0
            stress = (
                math.sin(2.0 * math.pi * t_yrs / 8.2) < -0.78
                or "1973-10" <= cur.isoformat()[:7] <= "1974-09"
                or "2000-09" <= cur.isoformat()[:7] <= "2002-09"
                or "2007-11" <= cur.isoformat()[:7] <= "2009-02"
                or "2022-01" <= cur.isoformat()[:7] <= "2022-10"
            )
            mu = -0.0007 if stress else 0.00048
            sd = 0.0165 if stress else 0.008
            w *= max(0.2, 1.0 + rng.gauss(mu, sd))
            sp_days.append(cur.isoformat())
            sp_wealth.append(w)
            idx += 1
        cur += timedelta(days=1)

    yms = sorted({d[:7] for d in sp_days})
    fred: dict[str, dict[str, float]] = {}
    cpi = 29.0
    for k, ym in enumerate(yms):
        stress_m = 1.0 if ("2008" in ym or "2022" in ym or "2001" in ym or "1974" in ym) else 0.0
        tb = max(0.05, min(13.0, 4.1 + 1.9 * math.sin(2.0 * math.pi * k / 140.0) + rng.gauss(0, 0.2)))
        term = 1.3 - 2.0 * stress_m + rng.gauss(0, 0.3)
        gs10 = max(0.6, tb + term)
        baa = gs10 + max(1.0, 1.8 + 1.7 * stress_m + rng.gauss(0, 0.18))
        ff = max(0.05, tb + 0.15 + rng.gauss(0, 0.15))
        cpi *= 1.0 + (0.03 + 0.02 * stress_m) / 12.0
        sahm = max(-0.1, 0.06 + 0.85 * stress_m + rng.gauss(0, 0.08))
        fred[ym] = {"gs10": gs10, "tb3ms": tb, "baa": baa, "fedfunds": ff, "cpi": cpi, "sahm": sahm}

    # Build 90 days of synthetic OHLCV for test tickers
    recent_days = sp_days[-90:]
    all_syms = [
        "SPY", "QQQ", "TQQQ", "SVXY", "IBIT", "SGOV", "EFA", "EEM", "GLD", "BTC-USD",
        "LMT", "RTX", "CCL", "RCL", "AAL", "USO", "PICK", "ILF", "HYG", "HERZ",
        "NVDA", "SMH", "AVGO", "TSM", "XLU", "SOXL", "XLE", "UUP", "JETS", "TLT",
    ]
    ohlcv_map: dict[str, OHLCVSeries] = {}
    for sym in all_syms:
        s = OHLCVSeries()
        px = 100.0 + (abs(hash(sym)) % 150)
        for i, d in enumerate(recent_days):
            jump = 0.055 if (sym in ("HERZ", "SOXL") and i == len(recent_days) - 2) else 0.0
            fade = -0.035 if (sym in ("HERZ", "SOXL") and i == len(recent_days) - 1) else 0.0
            pro_push = 0.014 if (sym in ("USO", "PICK", "QQQ") and i >= len(recent_days) - 6) else 0.0
            o = px * (1.0 + jump + rng.gauss(0, 0.004))
            c = o * (1.0 + fade + pro_push + rng.gauss(0.0005, 0.009))
            hi = max(o, c) * (1.0 + abs(rng.gauss(0, 0.006)))
            lo = min(o, c) * (1.0 - abs(rng.gauss(0, 0.006)))
            vol = 2_000_000 * (3.8 if jump else 1.0 + abs(rng.gauss(0, 0.25)))
            px = c
            s.days.append(d)
            s.open.append(o)
            s.high.append(hi)
            s.low.append(lo)
            s.close.append(c)
            s.adj.append(c)
            s.volume.append(vol)
        ohlcv_map[sym] = s

    cot = [
        {
            "id": mid,
            "label": lbl,
            "as_of_release": last_day,
            "open_interest": 420_000,
            "retail_net_pct": 4.2,
            "spec_pro_net_pct": -6.8,
            "comm_hedger_net_pct": 2.6,
            "z_retail": 1.45,
            "z_pro": -1.15,
            "divergence": 2.6,
            "history": [
                {"date": recent_days[-26 + k], "retail_net_pct": 2.0 + 0.1 * k, "spec_pro_net_pct": -3.0 - 0.12 * k,
                 "comm_hedger_net_pct": 1.0, "z_retail": 0.9, "z_pro": -0.8}
                for k in range(26)
            ],
        }
        for mid, lbl, _ in CFTC_MARKETS
    ]
    return {
        "sp_days": sp_days,
        "sp_wealth": sp_wealth,
        "fred": fred,
        "ohlcv": ohlcv_map,
        "cot": cot,
        "crypto": {
            "symbol": "BTC-USDT-SWAP",
            "source": "Synthetic Perp",
            "as_of": last_day,
            "funding_rate_8h_bps": 1.25,
            "annualized_funding_pct": 13.69,
            "z_retail": 0.85,
            "z_pro": -0.51,
        },
    }
