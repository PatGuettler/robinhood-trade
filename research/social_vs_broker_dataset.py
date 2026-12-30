"""
Multi-Source Empirical Dataset Builder: Social/News Retail Flow vs. Real Stock-Broker Flow.

Builds a point-in-time, outcome-labeled LLM training suite (`llm_training/`) teaching
an LLM to distinguish trades driven by people reading news, Reddit, X/Twitter,
YouTube, Facebook, and viral lookups from trades driven by real stock brokers and
institutional desks analyzing audited SEC filings, XBRL fundamentals, lit/closing
order flow, options skew, and regulated futures positioning.

Ten Verifiable Point-in-Time Data Streams:
  [Retail / Social / Viral Media Side]
  1. Wikimedia Daily Pageviews (2020-2026 causal 60d z-score of viral household lookups)
  2. Reddit Share-of-Talk Surge (ApeWisdom + Supabase crowd_now / crowd_calls)
  3. YouTube Finfluencer Scanner (recent upload velocity, views, clickbait/hype title %)
  4. StockTwits & Cross-Platform Cashtag Stream (bull/bear skew, tip/fear/vibe mix,
     explicit citations & links to X/Twitter, YouTube, Reddit, Facebook, TikTok, Discord)
  5. Mainstream & Social-Echo News (Google News RSS + HackerNews Algolia, stale-news lag)

  [Real Stock-Broker / Institutional Desk Side]
  6. SEC EDGAR Point-in-Time XBRL Fundamentals (`filed <= as_of`: YoY revenue growth,
     operating margin, net income/OCF profitability, cash/debt, YoY share dilution %)
  7. SEC EDGAR Material Corporate & Insider Filings (`filingDate <= as_of`: Form 8-K
     Items 2.02/1.01, 10-Q/10-K, S-3/424B5 dilution shelves, Form 144 insider sales,
     Form 4 insider activity, SC 13D/13G 5%+ institutional block accumulation)
  8. FINRA RegSHO Daily Archive (2020-2026 `CNMSshvolYYYYMMDD.txt`: off-exchange TRF
     wholesaler share vs. lit exchange share, dealer short ratio, short-exempt %)
  9. CBOE Options & Tail-Risk Microstructure (2020-2026 `VIX9D/VIX` short-dated retail
     option fever, `VIX/VIX3M` term structure, `SKEW` institutional tail-put hedging, `VVIX`)
 10. CFTC Traders in Financial Futures (`gpe5-46if`, +4d Friday-release lag: Regulated
     Dealers/Brokers + Asset Managers in Full-Size E-Mini vs. Non-Reportable Retail in
     Micro E-Mini S&P 500, Nasdaq-100, and Russell 2000 futures)
"""

from __future__ import annotations

import csv
import io
import json
import math
import random
import re
import threading
import time
import xml.etree.ElementTree as ET_XML
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlparse

import requests

from research import feeds as F
from research.forensics import (
    LEVERAGED_RETAIL_ETFS,
    NAME_TRAP_TICKERS,
    fetch_intraday_session_clock,
    fetch_live_social_and_calls,
)

UA_SEC = {
    "User-Agent": "PatGuettlerTradeBotResearch pat.guettler.research@gmail.com",
    "Accept-Encoding": "gzip, deflate",
}
UA_WEB = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
}

# Polite SEC EDGAR rate limiter (<= 7 req/sec, well below SEC's 10 req/sec limit)
_SEC_LOCK = threading.Lock()
_SEC_LAST_TS = 0.0


def _sec_get_json(url: str, timeout: int = 15) -> dict | None:
    global _SEC_LAST_TS
    with _SEC_LOCK:
        now = time.monotonic()
        wait = 0.145 - (now - _SEC_LAST_TS)
        if wait > 0:
            time.sleep(wait)
        _SEC_LAST_TS = time.monotonic()
    try:
        r = requests.get(url, headers=UA_SEC, timeout=timeout)
        if r.status_code == 200:
            return r.json()
    except Exception:
        return None
    return None


# ── Curated 52-Stock Balanced Universe (Social/Viral Retail vs. Institutional Core) ──
# Tuple: (ticker, company_name, sector_etf, wikipedia_article, archetype_group)
UNIVERSE_SPECS: list[tuple[str, str, str, str, str]] = [
    # Viral / Meme / Finfluencer / Retail-Heavy Equities (26)
    ("GME", "GameStop Corp.", "XLY", "GameStop", "social_heavy"),
    ("AMC", "AMC Entertainment", "XLY", "AMC_Theatres", "social_heavy"),
    ("DJT", "Trump Media & Technology", "XLC", "Trump_Media_%26_Technology_Group", "social_heavy"),
    ("GPRO", "GoPro Inc.", "XLY", "GoPro", "social_heavy"),
    ("XRX", "Xerox Holdings", "XLK", "Xerox", "social_heavy"),
    ("PLUG", "Plug Power Inc.", "XLI", "Plug_Power", "social_heavy"),
    ("LCID", "Lucid Group", "XLY", "Lucid_Motors", "social_heavy"),
    ("RIVN", "Rivian Automotive", "XLY", "Rivian", "social_heavy"),
    ("SOFI", "SoFi Technologies", "XLF", "SoFi", "social_heavy"),
    ("PLTR", "Palantir Technologies", "XLK", "Palantir_Technologies", "social_heavy"),
    ("HOOD", "Robinhood Markets", "XLF", "Robinhood_Markets", "social_heavy"),
    ("COIN", "Coinbase Global", "XLF", "Coinbase", "social_heavy"),
    ("MSTR", "Strategy (MicroStrategy)", "XLK", "MicroStrategy", "social_heavy"),
    ("MARA", "MARA Holdings", "XLK", "MARA_Holdings", "social_heavy"),
    ("RIOT", "Riot Platforms", "XLK", "Riot_Platforms", "social_heavy"),
    ("IONQ", "IonQ Inc.", "XLK", "IonQ", "social_heavy"),
    ("SMCI", "Super Micro Computer", "SMH", "Supermicro", "social_heavy"),
    ("CVNA", "Carvana Co.", "XLY", "Carvana", "social_heavy"),
    ("UPST", "Upstart Holdings", "XLF", "Upstart_Holdings", "social_heavy"),
    ("SNAP", "Snap Inc.", "XLC", "Snap_Inc.", "social_heavy"),
    ("ROKU", "Roku Inc.", "XLC", "Roku,_Inc.", "social_heavy"),
    ("PTON", "Peloton Interactive", "XLY", "Peloton_Interactive", "social_heavy"),
    ("BYND", "Beyond Meat", "XLP", "Beyond_Meat", "social_heavy"),
    ("SPCE", "Virgin Galactic", "XLI", "Virgin_Galactic", "social_heavy"),
    ("BB", "BlackBerry Ltd.", "XLK", "BlackBerry_Limited", "social_heavy"),
    ("RDDT", "Reddit Inc.", "XLC", "Reddit", "social_heavy"),
    # Institutional / Broker-Desk Core Equities Across Sectors (26)
    ("AAPL", "Apple Inc.", "XLK", "Apple_Inc.", "broker_core"),
    ("MSFT", "Microsoft Corp.", "XLK", "Microsoft", "broker_core"),
    ("NVDA", "NVIDIA Corp.", "SMH", "Nvidia", "broker_core"),
    ("AMZN", "Amazon.com Inc.", "XLY", "Amazon_(company)", "broker_core"),
    ("GOOGL", "Alphabet Inc.", "XLC", "Alphabet_Inc.", "broker_core"),
    ("META", "Meta Platforms", "XLC", "Meta_Platforms", "broker_core"),
    ("TSLA", "Tesla Inc.", "XLY", "Tesla,_Inc.", "broker_core"),
    ("AVGO", "Broadcom Inc.", "SMH", "Broadcom", "broker_core"),
    ("AMD", "Advanced Micro Devices", "SMH", "AMD", "broker_core"),
    ("TSM", "Taiwan Semiconductor", "SMH", "TSMC", "broker_core"),
    ("LLY", "Eli Lilly and Co.", "XLV", "Eli_Lilly_and_Company", "broker_core"),
    ("UNH", "UnitedHealth Group", "XLV", "UnitedHealth_Group", "broker_core"),
    ("JPM", "JPMorgan Chase", "XLF", "JPMorgan_Chase", "broker_core"),
    ("GS", "Goldman Sachs", "XLF", "Goldman_Sachs", "broker_core"),
    ("BRK-B", "Berkshire Hathaway", "XLF", "Berkshire_Hathaway", "broker_core"),
    ("XOM", "Exxon Mobil", "XLE", "ExxonMobil", "broker_core"),
    ("CVX", "Chevron Corp.", "XLE", "Chevron_Corporation", "broker_core"),
    ("LMT", "Lockheed Martin", "XLI", "Lockheed_Martin", "broker_core"),
    ("RTX", "RTX Corporation", "XLI", "RTX_Corporation", "broker_core"),
    ("CAT", "Caterpillar Inc.", "XLI", "Caterpillar_Inc.", "broker_core"),
    ("DE", "Deere & Company", "XLI", "John_Deere", "broker_core"),
    ("COST", "Costco Wholesale", "XLP", "Costco", "broker_core"),
    ("WMT", "Walmart Inc.", "XLP", "Walmart", "broker_core"),
    ("HD", "Home Depot", "XLY", "The_Home_Depot", "broker_core"),
    ("TGT", "Target Corp.", "XLY", "Target_Corporation", "broker_core"),
    ("DTE", "DTE Energy", "XLU", "DTE_Energy", "broker_core"),
]

SECTOR_ETFS = ["SPY", "QQQ", "IWM", "SMH", "XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLC"]

# Temporal splits with 1-month (>20 trading-day) purge gaps preventing 20d forward outcome leakage
TRAIN_END = "2024-05-31"
VAL_START = "2024-07-01"
VAL_END = "2025-10-31"
TEST_START = "2025-12-01"

AGENT_SYSTEM_PROMPT = (
    "You are an institutional equity microstructure and fundamental desk analyst. "
    "Given point-in-time signals across social media (Reddit, X/Twitter, YouTube, "
    "Facebook/viral lookups, news headlines) and institutional broker data (SEC EDGAR "
    "8-K/10-Q/S-3/Form-144 filings, audited XBRL revenue/margins/share dilution, FINRA "
    "off-exchange TRF vs. lit exchange routing, RegSHO short-exempt volume, CBOE VIX9D/SKEW "
    "options regime, CFTC Dealer/Asset-Manager vs. Micro-Retail futures, and intraday/closing "
    "execution tape), determine whether the move is driven by non-professional retail traders "
    "acting on noisy/bad data or by real stock brokers acting on fundamental/institutional data. "
    "Respond strictly in valid JSON matching the TradeBot forensic decision schema."
)


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def _split_for_day(day: str, max_outcome_day: str) -> str | None:
    """Assigns temporal split with 1-month purge gaps between train/val and val/test."""
    if day > max_outcome_day:
        return "live"
    if day <= TRAIN_END:
        return "train"
    if TRAIN_END < day < VAL_START:
        return None  # 20-trading-day purge gap
    if VAL_START <= day <= VAL_END:
        return "val"
    if VAL_END < day < TEST_START:
        return None  # 20-trading-day purge gap
    return "test"


# ── 1. SEC EDGAR Point-in-Time Filings & Audited XBRL Fundamentals ───────────

def fetch_sec_ticker_to_cik() -> dict[str, str]:
    data = _sec_get_json("https://www.sec.gov/files/company_tickers.json")
    if not data:
        return {}
    out: dict[str, str] = {}
    for item in data.values():
        sym = str(item.get("ticker") or "").upper().strip()
        cik = str(item.get("cik_str") or "").strip()
        if sym and cik.isdigit():
            padded = cik.zfill(10)
            out[sym] = padded
            out[sym.replace("-", ".")] = padded
            out[sym.replace(".", "-")] = padded
    return out


def _extract_xbrl_series(facts_root: dict, taxonomy: str, tags: list[str], unit_prefer: str) -> list[dict]:
    tax = facts_root.get("facts", {}).get(taxonomy, {})
    merged: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for tag in tags:
        units = tax.get(tag, {}).get("units", {})
        arr = units.get(unit_prefer)
        if not arr and units:
            arr = next(iter(units.values()))
        for row in arr or []:
            filed = str(row.get("filed") or "")
            end = str(row.get("end") or "")
            start = str(row.get("start") or "")
            val = row.get("val")
            if not filed or not end or val is None or filed < "2018-01-01":
                continue
            key = (filed, start, end)
            if key in seen:
                continue
            seen.add(key)
            merged.append({"filed": filed, "start": start, "end": end, "val": float(val)})
    merged.sort(key=lambda r: (r["filed"], r["end"]))
    return merged


def fetch_sec_company_bundle(cik: str) -> dict:
    """Downloads point-in-time filing history and key XBRL fundamental series for one CIK."""
    filings: list[dict] = []
    sub = _sec_get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if sub:
        rec = sub.get("filings", {}).get("recent", {})
        forms = rec.get("form") or []
        fdates = rec.get("filingDate") or []
        items_list = rec.get("items") or [[]] * len(forms)
        for fm, fd, it in zip(forms, fdates, items_list):
            if fd and fd >= "2019-06-01":
                it_str = ",".join(str(x) for x in it) if isinstance(it, list) else str(it or "")
                filings.append({"filingDate": str(fd), "form": str(fm).upper(), "items": it_str})
        # Fetch first overflow archive if recent filings don't reach 2020-01-01
        if fdates and min(fdates) > "2020-01-01":
            extra_files = sub.get("filings", {}).get("files") or []
            if extra_files and extra_files[0].get("name"):
                arch = _sec_get_json(f"https://data.sec.gov/submissions/{extra_files[0]['name']}")
                if arch:
                    for fm, fd, it in zip(
                        arch.get("form") or [],
                        arch.get("filingDate") or [],
                        arch.get("items") or [[]] * len(arch.get("form") or []),
                    ):
                        if fd and fd >= "2019-06-01":
                            it_str = ",".join(str(x) for x in it) if isinstance(it, list) else str(it or "")
                            filings.append({"filingDate": str(fd), "form": str(fm).upper(), "items": it_str})
    filings.sort(key=lambda r: r["filingDate"])

    jf = _sec_get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json") or {}
    revs = _extract_xbrl_series(
        jf,
        "us-gaap",
        [
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "RevenuesNetOfInterestExpense",
        ],
        "USD",
    )
    op_inc = _extract_xbrl_series(
        jf,
        "us-gaap",
        [
            "OperatingIncomeLoss",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        ],
        "USD",
    )
    net_inc = _extract_xbrl_series(jf, "us-gaap", ["NetIncomeLoss"], "USD")
    ocf = _extract_xbrl_series(jf, "us-gaap", ["NetCashProvidedByUsedInOperatingActivities"], "USD")
    cash = _extract_xbrl_series(
        jf,
        "us-gaap",
        [
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ],
        "USD",
    )
    debt = _extract_xbrl_series(
        jf,
        "us-gaap",
        ["LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
        "USD",
    )
    shares = _extract_xbrl_series(
        jf, "dei", ["EntityCommonStockSharesOutstanding"], "shares"
    ) + _extract_xbrl_series(jf, "us-gaap", ["CommonStockSharesOutstanding"], "shares")
    shares.sort(key=lambda r: (r["filed"], r["end"]))

    return {
        "cik": cik,
        "filings": filings,
        "revs": revs,
        "op_inc": op_inc,
        "net_inc": net_inc,
        "ocf": ocf,
        "cash": cash,
        "debt": debt,
        "shares": shares,
    }


def _days_between(d1: str, d2: str) -> int:
    return (date.fromisoformat(d2) - date.fromisoformat(d1)).days


def point_in_time_sec_snapshot(bundle: dict | None, as_of: str) -> dict:
    """Computes strictly causal SEC filing + XBRL fundamental features known on `as_of`."""
    empty = {
        "has_sec_data": False,
        "has_8k_or_10q_catalyst_3d": False,
        "has_earnings_8k_3d": False,
        "dilution_filing_30d": False,
        "form144_insider_sale_30d": 0,
        "form4_insider_filings_30d": 0,
        "inst_13d_13g_45d": 0,
        "revenue_yoy_pct": None,
        "operating_margin_pct": None,
        "profitable_ops": None,
        "cash_to_debt_ratio": None,
        "share_dilution_yoy_pct": None,
    }
    if not bundle:
        return empty

    d_asof = date.fromisoformat(as_of)
    d_3 = (d_asof - timedelta(days=4)).isoformat()
    d_30 = (d_asof - timedelta(days=30)).isoformat()
    d_45 = (d_asof - timedelta(days=45)).isoformat()

    has_cat = False
    has_earn = False
    dil_shelf = False
    f144 = 0
    f4 = 0
    f13 = 0

    for row in bundle.get("filings") or []:
        fd = row["filingDate"]
        if fd > as_of:
            break
        if fd < d_45:
            continue
        fm = row["form"]
        items = row.get("items") or ""
        if fd >= d_3 and (fm in ("8-K", "8-K/A", "10-Q", "10-K", "20-F", "6-K")):
            has_cat = True
            if "2.02" in items or fm in ("10-Q", "10-K", "20-F"):
                has_earn = True
        if fd >= d_30:
            if fm in ("S-3", "S-3ASR", "S-3/A", "424B5", "424B3", "S-1", "S-1/A", "F-3"):
                dil_shelf = True
            elif fm in ("144", "144/A"):
                f144 += 1
            elif fm in ("4", "4/A"):
                f4 += 1
        if "13D" in fm or "13G" in fm:
            f13 += 1

    # Filter XBRL series strictly by `filed <= as_of`
    def pit_duration(series: list[dict], qtr_only: bool = True) -> list[dict]:
        out = []
        for r in series:
            if r["filed"] > as_of or not r["start"]:
                continue
            dur = _days_between(r["start"], r["end"])
            if qtr_only and 70 <= dur <= 110:
                out.append(r)
            elif not qtr_only and 340 <= dur <= 385:
                out.append(r)
        out.sort(key=lambda x: (x["end"], x["filed"]))
        return out

    def pit_instant(series: list[dict]) -> list[dict]:
        out = [r for r in series if r["filed"] <= as_of]
        out.sort(key=lambda x: (x["end"], x["filed"]))
        return out

    q_rev = pit_duration(bundle.get("revs") or [], qtr_only=True)
    if len(q_rev) < 2:
        q_rev = pit_duration(bundle.get("revs") or [], qtr_only=False)
    rev_yoy = None
    latest_rev = None
    if q_rev:
        cur = q_rev[-1]
        latest_rev = cur["val"]
        # Find prior period ~365 days earlier
        cands = [r for r in q_rev[:-1] if 320 <= _days_between(r["end"], cur["end"]) <= 410 and r["val"] > 0]
        if cands:
            rev_yoy = round((cur["val"] / cands[-1]["val"] - 1.0) * 100.0, 1)

    q_op = pit_duration(bundle.get("op_inc") or [], qtr_only=True) or pit_duration(bundle.get("op_inc") or [], qtr_only=False)
    op_margin = None
    if q_op and latest_rev and latest_rev >= 10e6:
        op_margin = round(_clamp((q_op[-1]["val"] / latest_rev) * 100.0, -200.0, 100.0), 1)

    q_ni = pit_duration(bundle.get("net_inc") or [], qtr_only=True) or pit_duration(bundle.get("net_inc") or [], qtr_only=False)
    q_ocf = pit_duration(bundle.get("ocf") or [], qtr_only=False) or pit_duration(bundle.get("ocf") or [], qtr_only=True)
    profitable = None
    if q_ni or q_ocf:
        ni_ok = q_ni[-1]["val"] > 0 if q_ni else False
        ocf_ok = q_ocf[-1]["val"] > 0 if q_ocf else False
        margin_ok = op_margin is None or op_margin > -5.0
        profitable = bool((ni_ok or ocf_ok) and margin_ok)

    inst_cash = pit_instant(bundle.get("cash") or [])
    inst_debt = pit_instant(bundle.get("debt") or [])
    cash_debt = None
    if inst_cash:
        c_val = max(0.0, inst_cash[-1]["val"])
        d_val = max(1e6, inst_debt[-1]["val"]) if inst_debt and inst_debt[-1]["val"] > 0 else 1e6
        cash_debt = round(min(25.0, c_val / d_val), 2)

    inst_sh = [r for r in pit_instant(bundle.get("shares") or []) if r["val"] > 1e5]
    sh_dil = None
    if len(inst_sh) >= 2:
        cur_s = inst_sh[-1]
        prev_s = [r for r in inst_sh[:-1] if 250 <= _days_between(r["end"], cur_s["end"]) <= 500]
        if prev_s:
            sh_dil = round(_clamp((cur_s["val"] / prev_s[-1]["val"] - 1.0) * 100.0, -50.0, 400.0), 1)

    has_any = bool(bundle.get("filings") or q_rev or inst_sh)
    return {
        "has_sec_data": has_any,
        "has_8k_or_10q_catalyst_3d": has_cat,
        "has_earnings_8k_3d": has_earn,
        "dilution_filing_30d": dil_shelf,
        "form144_insider_sale_30d": f144,
        "form4_insider_filings_30d": f4,
        "inst_13d_13g_45d": f13,
        "revenue_yoy_pct": rev_yoy,
        "operating_margin_pct": op_margin,
        "profitable_ops": profitable,
        "cash_to_debt_ratio": cash_debt,
        "share_dilution_yoy_pct": sh_dil,
    }


# ── 2. CBOE Options Volatility & Tail-Risk History (2020-2026) ───────────────

def _parse_cboe_csv(url: str, value_col_idx: int) -> dict[str, float]:
    out: dict[str, float] = {}
    try:
        r = requests.get(url, headers=UA_WEB, timeout=12)
        if r.status_code != 200:
            return out
        for row in csv.reader(io.StringIO(r.text)):
            if len(row) <= value_col_idx:
                continue
            ds = row[0].strip()
            if "/" not in ds:
                continue
            parts = ds.split("/")
            if len(parts) != 3:
                continue
            mm, dd, yyyy = parts[0].zfill(2), parts[1].zfill(2), parts[2].strip()
            if len(yyyy) == 4 and yyyy >= "2019":
                try:
                    out[f"{yyyy}-{mm}-{dd}"] = float(row[value_col_idx])
                except ValueError:
                    continue
    except Exception:
        return out
    return out


def fetch_cboe_options_regime_history(vix_daily: dict[str, float]) -> dict[str, dict]:
    """Downloads CBOE VIX9D (retail short-option fever), VIX3M, SKEW (pro tail hedge), VVIX."""
    specs = [
        ("vix9d", "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX9D_History.csv", 4),
        ("vix3m", "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv", 4),
        ("skew", "https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv", 1),
        ("vvix", "https://cdn.cboe.com/api/global/us_indices/daily_prices/VVIX_History.csv", 1),
    ]
    with ThreadPoolExecutor(max_workers=4) as ex:
        loaded = dict(ex.map(lambda s: (s[0], _parse_cboe_csv(s[1], s[2])), specs))

    all_days = sorted(set(vix_daily) | set(loaded["vix9d"]) | set(loaded["skew"]))
    by_day: dict[str, dict] = {}
    last = {"vix": 18.0, "vix9d": 17.5, "vix3m": 19.5, "skew": 135.0, "vvix": 88.0}
    for d in all_days:
        if d in vix_daily and vix_daily[d] > 0:
            last["vix"] = vix_daily[d]
        for k in ("vix9d", "vix3m", "skew", "vvix"):
            if d in loaded[k] and loaded[k][d] > 0:
                last[k] = loaded[k][d]
        by_day[d] = {
            "vix": round(last["vix"], 2),
            "vix9d": round(last["vix9d"], 2),
            "vix3m": round(last["vix3m"], 2),
            "vix9d_to_vix": round(last["vix9d"] / max(5.0, last["vix"]), 3),
            "vix_to_vix3m": round(last["vix"] / max(5.0, last["vix3m"]), 3),
            "cboe_skew": round(last["skew"], 1),
            "cboe_vvix": round(last["vvix"], 1),
        }
    return by_day


# ── 3. CFTC Traders in Financial Futures (TFF: Brokers/AssetMgr vs Micro-Retail) ──

def fetch_cftc_tff_history() -> tuple[list[str], dict[str, dict]]:
    """
    Fetches weekly CFTC TFF (`gpe5-46if`) positioning for Full-Size E-Mini S&P 500 (13874A)
    and Micro E-Mini S&P 500 (13874U), shifted +4 calendar days past Tuesday report date
    so Tuesday positioning is never visible before Friday 3:30 PM ET release.
    """
    url = (
        "https://publicreporting.cftc.gov/resource/gpe5-46if.json?"
        "$where=cftc_contract_market_code%20in(%2713874A%27,%2713874U%27)"
        "%20AND%20report_date_as_yyyy_mm_dd%3E=%272019-11-01%27"
        "&$order=report_date_as_yyyy_mm_dd%20ASC&$limit=2000"
    )
    by_vis_day: dict[str, dict] = {}
    try:
        r = requests.get(url, headers=UA_WEB, timeout=15)
        if r.status_code != 200:
            return [], {}
        grouped: dict[str, dict[str, dict]] = {}
        for row in r.json():
            rep_d = str(row.get("report_date_as_yyyy_mm_dd") or "")[:10]
            code = str(row.get("cftc_contract_market_code") or "")
            if len(rep_d) == 10 and code in ("13874A", "13874U"):
                vis_d = (date.fromisoformat(rep_d) + timedelta(days=4)).isoformat()
                grouped.setdefault(vis_d, {})[code] = row

        last_micro_retail = 0.0
        for vis_d in sorted(grouped):
            pair = grouped[vis_d]
            if "13874U" in pair:
                m = pair["13874U"]
                moi = max(1.0, float(m.get("open_interest_all") or 1.0))
                last_micro_retail = (
                    (float(m.get("nonrept_positions_long_all") or 0) - float(m.get("nonrept_positions_short_all") or 0))
                    / moi
                    * 100.0
                )
            if "13874A" in pair:
                e = pair["13874A"]
                oi = max(1.0, float(e.get("open_interest_all") or 1.0))
                dealer_net = (
                    (float(e.get("dealer_positions_long_all") or 0) - float(e.get("dealer_positions_short_all") or 0))
                    / oi
                    * 100.0
                )
                asset_mgr_net = (
                    (float(e.get("asset_mgr_positions_long") or 0) - float(e.get("asset_mgr_positions_short") or 0))
                    / oi
                    * 100.0
                )
                lev_net = (
                    (float(e.get("lev_money_positions_long") or 0) - float(e.get("lev_money_positions_short") or 0))
                    / oi
                    * 100.0
                )
                nonrept_net = (
                    (float(e.get("nonrept_positions_long_all") or 0) - float(e.get("nonrept_positions_short_all") or 0))
                    / oi
                    * 100.0
                )
                broker_inst = dealer_net + asset_mgr_net
                retail_blend = 0.5 * (nonrept_net + last_micro_retail)
                by_vis_day[vis_d] = {
                    "broker_dealer_net_pct": round(dealer_net, 2),
                    "asset_mgr_inst_net_pct": round(asset_mgr_net, 2),
                    "lev_fund_net_pct": round(lev_net, 2),
                    "emini_retail_net_pct": round(nonrept_net, 2),
                    "micro_emini_retail_net_pct": round(last_micro_retail, 2),
                    "retail_minus_broker_inst_pct": round(retail_blend - broker_inst, 2),
                }
    except Exception:
        return [], {}
    keys = sorted(by_vis_day)
    return keys, by_vis_day


def lookup_pit_dict(sorted_keys: list[str], mapping: dict[str, dict], day: str, default: dict) -> dict:
    if not sorted_keys:
        return default
    idx = bisect_right(sorted_keys, day) - 1
    if idx < 0:
        return default
    return mapping[sorted_keys[idx]]


# ── 4. Wikimedia 2020-2026 Viral Household Lookup Velocity ───────────────────

def fetch_wikimedia_causal_z(article: str, start_day: str = "20200101", end_day: str = "20261229") -> dict[str, tuple[int, float]]:
    """Returns {YYYY-MM-DD: (daily_views, causal_60d_zscore)} with zero future lookahead."""
    url = (
        f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        f"en.wikipedia/all-access/user/{article}/daily/{start_day}/{end_day}"
    )
    out: dict[str, tuple[int, float]] = {}
    try:
        r = requests.get(url, headers=UA_SEC, timeout=12)
        if r.status_code != 200:
            return out
        items = r.json().get("items") or []
        views_hist: list[float] = []
        for it in items:
            ts = str(it.get("timestamp") or "")[:8]
            if len(ts) != 8:
                continue
            d_iso = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"
            v = int(it.get("views") or 0)
            lv = math.log1p(max(0, v))
            if len(views_hist) >= 20:
                win = views_hist[-60:]
                mu = sum(win) / len(win)
                var = sum((x - mu) ** 2 for x in win) / max(1, len(win) - 1)
                sd = math.sqrt(var) if var > 1e-6 else 0.25
                z = _clamp((lv - mu) / sd, -4.0, 12.0)
            else:
                z = 0.0
            out[d_iso] = (v, round(z, 2))
            views_hist.append(lv)
    except Exception:
        return out
    return out


# ── 5. Historical FINRA RegSHO Daily Batch Downloader ────────────────────────

def _fetch_one_finra_day(day_iso: str, target_set: set[str]) -> tuple[str, dict[str, dict]]:
    ymd = day_iso.replace("-", "")
    url = f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{ymd}.txt"
    per_sym: dict[str, dict] = {}
    try:
        r = requests.get(url, headers=UA_WEB, timeout=12)
        if r.status_code != 200 or "ShortVolume" not in r.text[:140]:
            return day_iso, per_sym
        for line in r.text.splitlines()[1:]:
            parts = line.strip().split("|")
            if len(parts) < 5:
                continue
            sym = parts[1].strip().upper()
            if sym not in target_set:
                continue
            sv = float(parts[2] or 0)
            ev = float(parts[3] or 0)
            tv = float(parts[4] or 0)
            if tv > 0:
                per_sym[sym] = {
                    "trf_vol": tv,
                    "dealer_short_pct": round(sv / tv * 100.0, 1),
                    "short_exempt_pct": round(ev / tv * 100.0, 2),
                }
    except Exception:
        return day_iso, per_sym
    return day_iso, per_sym


def fetch_finra_for_days(days_iso: list[str], target_syms: set[str]) -> dict[str, dict[str, dict]]:
    unique_days = sorted(set(days_iso))
    with ThreadPoolExecutor(max_workers=10) as ex:
        pairs = list(ex.map(lambda d: _fetch_one_finra_day(d, target_syms), unique_days))
    return {d: m for d, m in pairs if m}


# ── 6. Live Multi-Platform Social / Video / News Channel Scanners ────────────

_CLICKBAIT_RE = re.compile(
    r"\b(10x|100x|short\s*squeeze|moass|urgent|buy\s*now|massive|explode|exploding|"
    r"millionaire|prediction|next\s+nvidia|roaring\s*kitty|insane|huge|moon|crash|warning)\b|"
    r"[!]{2,}|[🚨🚀🔥💥💎🤑]",
    re.I,
)

_CHANNEL_CITE_PATTERNS = {
    "reddit_wsb": re.compile(r"\b(reddit|wsb|wallstreetbets|r/stocks|apewisdom)\b", re.I),
    "x_twitter": re.compile(r"\b(twitter|x\.com|fintwit|tweet|roaring\s*kitty|elon)\b", re.I),
    "youtube": re.compile(r"\b(youtube|youtuber|youtu\.be|video)\b", re.I),
    "facebook_tiktok_discord": re.compile(r"\b(facebook|fb|tiktok|discord|instagram|telegram)\b", re.I),
    "tv_news": re.compile(r"\b(cnbc|cramer|bloomberg|fox\s*business|wsj|reuters|headline)\b", re.I),
}


def _parse_views(text: str) -> int:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else 0


def fetch_youtube_finfluencer_signal(ticker: str) -> dict:
    """Scans YouTube search results for `<TICKER> stock` finfluencer velocity & clickbait."""
    empty = {"yt_videos": 0, "yt_recent_7d": 0, "yt_views_sum": 0, "yt_clickbait_pct": 0.0, "yt_samples": []}
    try:
        q = quote(f"{ticker} stock")
        r = requests.get(f"https://www.youtube.com/results?search_query={q}", headers=UA_WEB, timeout=10)
        if r.status_code != 200:
            return empty
        m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text)
        if not m:
            return empty
        data = json.loads(m.group(1))
        vids: list[tuple[str, str, str, int]] = []

        def walk(o):
            if len(vids) >= 18:
                return
            if isinstance(o, dict):
                if "videoRenderer" in o:
                    vr = o["videoRenderer"]
                    title = "".join(x.get("text", "") for x in vr.get("title", {}).get("runs", [])).strip()
                    pub = str(vr.get("publishedTimeText", {}).get("simpleText") or "")
                    views = _parse_views(str(vr.get("viewCountText", {}).get("simpleText") or ""))
                    chan = "".join(x.get("text", "") for x in vr.get("ownerText", {}).get("runs", [])).strip()
                    if title:
                        vids.append((title, chan, pub, views))
                else:
                    for v in o.values():
                        walk(v)
            elif isinstance(o, list):
                for item in o:
                    walk(item)

        walk(data)
        if not vids:
            return empty
        recent = 0
        cb = 0
        views_sum = 0
        for title, _, pub, vw in vids:
            p_low = pub.lower()
            m_day = re.search(r"(\d+)\s*(?:day|d\b)", p_low)
            is_sub_day = any(u in p_low for u in ("minute", "hour", "h ago", "min ago"))
            if not any(old in p_low for old in ("month", "year", "week")) and (
                is_sub_day or (m_day and int(m_day.group(1)) <= 7)
            ):
                recent += 1
                views_sum += vw
            upper_letters = sum(1 for c in title if c.isalpha() and c.isupper())
            alpha_letters = max(1, sum(1 for c in title if c.isalpha()))
            if _CLICKBAIT_RE.search(title) or (alpha_letters >= 12 and upper_letters / alpha_letters >= 0.55):
                cb += 1
        samples = [f"{t[:70]} ({ch[:24]}, {pub})" for t, ch, pub, _ in vids[:2]]
        return {
            "yt_videos": len(vids),
            "yt_recent_7d": recent,
            "yt_views_sum": views_sum,
            "yt_clickbait_pct": round(cb / len(vids) * 100.0, 1),
            "yt_samples": samples,
        }
    except Exception:
        return empty


def fetch_stocktwits_multichannel(ticker: str) -> dict:
    """Extracts cashtag bull/bear mood, tip/fear/vibe mix, and cross-platform social citations."""
    from research.forensics import FEAR_RE, TIP_RE, VIBE_RE

    empty = {
        "st_msgs": 0,
        "st_bull_pct": 50.0,
        "st_tip_pct": 0.0,
        "st_fear_pct": 0.0,
        "st_vibe_pct": 0.0,
        "cited_channels": [],
    }
    try:
        r = requests.get(
            f"https://api.stocktwits.com/api/2/streams/symbol/{quote(ticker)}.json",
            headers=UA_WEB,
            timeout=9,
        )
        if r.status_code != 200:
            return empty
        msgs = (r.json().get("messages") or [])[:30]
        if not msgs:
            return empty
        bull = bear = tip = fear = vibe = 0
        chans: set[str] = set()
        for m in msgs:
            body = str(m.get("body") or "")
            sent = ((m.get("entities") or {}).get("sentiment") or {}).get("basic")
            if sent == "Bullish":
                bull += 1
            elif sent == "Bearish":
                bear += 1
            if TIP_RE.search(body):
                tip += 1
            if FEAR_RE.search(body):
                fear += 1
            if VIBE_RE.search(body):
                vibe += 1
            for cname, cre in _CHANNEL_CITE_PATTERNS.items():
                if cre.search(body):
                    chans.add(cname)
            for lk in m.get("links") or []:
                host = urlparse(str(lk.get("url") or "")).netloc.lower()
                if "twitter.com" in host or "x.com" in host:
                    chans.add("x_twitter")
                elif "youtube.com" in host or "youtu.be" in host:
                    chans.add("youtube")
                elif "reddit.com" in host:
                    chans.add("reddit_wsb")
                elif any(s in host for s in ("facebook.com", "tiktok.com", "discord", "instagram.com")):
                    chans.add("facebook_tiktok_discord")
                elif host:
                    chans.add("news_link")
        n = len(msgs)
        b_pct = round(bull / (bull + bear) * 100.0, 1) if (bull + bear) >= 3 else 50.0
        return {
            "st_msgs": n,
            "st_bull_pct": b_pct,
            "st_tip_pct": round(tip / n * 100.0, 1),
            "st_fear_pct": round(fear / n * 100.0, 1),
            "st_vibe_pct": round(vibe / n * 100.0, 1),
            "cited_channels": sorted(chans),
        }
    except Exception:
        return empty


def fetch_news_social_echo(ticker: str, company_name: str) -> dict:
    """Checks Google News RSS & HN Algolia for headline count and social-media echo headlines."""
    empty = {"news_7d": 0, "social_echo_headlines": 0, "hn_hits": 0, "sample_headline": ""}
    try:
        q = quote(f'"{ticker}" stock OR "{company_name.split()[0]}" stock when:7d')
        r = requests.get(
            f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en",
            headers=UA_WEB,
            timeout=9,
        )
        cnt = 0
        echo = 0
        top_h = ""
        if r.status_code == 200 and r.text.lstrip().startswith("<"):
            root = ET_XML.fromstring(r.text)
            for item in root.findall("./channel/item")[:25]:
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                cnt += 1
                if not top_h:
                    top_h = title[:110]
                if re.search(r"\b(reddit|wallstreetbets|twitter|x\.com|youtube|tiktok|facebook|meme|retail\s+traders|roaring\s+kitty)\b", title, re.I):
                    echo += 1
        hn = 0
        rh = requests.get(
            f"https://hn.algolia.com/api/v1/search_by_date?query={quote(ticker + ' stock')}&tags=story&hitsPerPage=5",
            headers=UA_WEB,
            timeout=6,
        )
        if rh.status_code == 200:
            hn = int(rh.json().get("nbHits") or 0)
        return {"news_7d": cnt, "social_echo_headlines": echo, "hn_hits": min(999, hn), "sample_headline": top_h}
    except Exception:
        return empty


# ── 7. Scoring, Regime Classification & Ground-Truth Forward Outcomes ────────

def classify_episode(feat: dict) -> dict:
    """
    Scores an episode on:
      - social_news_bad_data_score (0..100): retail social/video/news/lookup hype + off-exchange/gap-fade/dilution
      - broker_real_data_score     (0..100): SEC audited fundamentals/8-K + lit/closing execution + sector/CFTC
    Returns primary_actor, driver_regime, execution_policy, and diagnostic evidence bullets.
    """
    wiki_z = float(feat.get("wiki_z_60d") or 0.0)
    reddit_buzz = float(feat.get("reddit_buzz_x") or 0.0)
    yt_cb = float(feat.get("yt_clickbait_pct") or 0.0)
    yt_rec = int(feat.get("yt_recent_7d") or 0)
    st_vibe_tip = float(feat.get("st_vibe_pct") or 0.0) * 0.7 + float(feat.get("st_tip_pct") or 0.0) * 0.35
    social_echo = int(feat.get("social_echo_headlines") or 0)

    trf_pct = float(feat.get("trf_off_exchange_pct") if feat.get("trf_off_exchange_pct") is not None else 45.0)
    short_ratio = float(feat.get("dealer_short_pct") if feat.get("dealer_short_pct") is not None else 45.0)
    exempt_pct = float(feat.get("short_exempt_pct") if feat.get("short_exempt_pct") is not None else 0.35)

    ret_1d = float(feat["ret_1d_pct"])
    ret_5d = float(feat["ret_5d_pct"])
    pre_4d = float(feat["pre_runup_4d_pct"])
    gap_pct = float(feat["overnight_gap_pct"])
    vol_ratio = float(feat["vol_ratio_20d"])
    clv_1d = float(feat["clv_1d"])
    clv_5d = float(feat["clv_5d"])
    above_vwap = bool(feat["above_5d_vwap"])
    idio_5d = float(feat["idio_vs_sector_5d_pct"])
    sec_5d = float(feat["sector_ret_5d_pct"])
    px = float(feat["close_px"])
    dvol_m = float(feat["dollar_vol_20d_m"])
    oc_ratio = float(feat.get("open_to_close_vol_ratio") or 1.25)

    vix9d_ratio = float(feat.get("vix9d_to_vix") or 0.98)
    skew = float(feat.get("cboe_skew") or 135.0)
    cftc_div = float(feat.get("cftc_retail_minus_broker_pct") or 0.0)

    has_8k = bool(feat.get("has_8k_or_10q_catalyst_3d"))
    dil_shelf = bool(feat.get("dilution_filing_30d"))
    f144 = int(feat.get("form144_insider_sale_30d") or 0)
    f13 = int(feat.get("inst_13d_13g_45d") or 0)
    rev_yoy = feat.get("revenue_yoy_pct")
    op_m = feat.get("operating_margin_pct")
    prof = feat.get("profitable_ops")
    sh_dil = feat.get("share_dilution_yoy_pct")

    is_penny = px < 5.0
    is_thin = dvol_m < 15.0
    is_lev_or_trap = feat["ticker"] in LEVERAGED_RETAIL_ETFS or feat["ticker"] in NAME_TRAP_TICKERS
    gap_and_fade = bool(gap_pct >= 1.8 and clv_1d <= -0.25)
    stale_news_chase = bool((wiki_z >= 1.4 or reddit_buzz >= 2.0 or vol_ratio >= 1.8) and pre_4d >= 7.0 and (ret_1d <= 0.4 or clv_1d <= -0.2))
    unfiled_hype_spike = bool(not has_8k and (abs(ret_1d) >= 5.0 or vol_ratio >= 2.3) and (wiki_z >= 1.3 or reddit_buzz >= 2.2 or trf_pct >= 53.0))
    dilution_or_insider_dump = bool(
        dil_shelf
        or (sh_dil is not None and sh_dil >= 10.0)
        or (f144 >= 2 and ret_5d >= 4.0)
    )

    # 1. Social / News / Viral Bad-Data Score (0..100)
    attention_component = _clamp(
        max(0.0, wiki_z) * 11.0
        + max(0.0, reddit_buzz - 1.0) * 11.0
        + _clamp(yt_cb * 0.22 + yt_rec * 1.5, 0.0, 18.0)
        + _clamp(st_vibe_tip, 0.0, 14.0)
        + social_echo * 5.0,
        0.0,
        42.0,
    )
    routing_component = _clamp(
        max(0.0, trf_pct - 43.0) * 1.25
        + max(0.0, short_ratio - 46.0) * 0.85
        + max(0.0, exempt_pct - 0.7) * 5.5,
        0.0,
        30.0,
    )
    execution_component = _clamp(
        (14.0 if gap_and_fade else 0.0)
        + (12.0 if stale_news_chase else 0.0)
        + (11.0 if unfiled_hype_spike else 0.0)
        + max(0.0, -clv_1d) * 9.0
        + max(0.0, oc_ratio - 1.6) * 5.0
        + max(0.0, vix9d_ratio - 1.02) * 35.0,
        0.0,
        32.0,
    )
    structural_component = _clamp(
        (18.0 if is_penny else 0.0)
        + (10.0 if is_thin else 0.0)
        + (15.0 if is_lev_or_trap else 0.0)
        + (16.0 if dilution_or_insider_dump else 0.0)
        + (8.0 if prof is False else 0.0)
        + (6.0 if idio_5d >= 7.0 and sec_5d <= 0.0 else 0.0)
        + (4.0 if cftc_div >= 10.0 and ret_5d > 0 else 0.0),
        0.0,
        38.0,
    )
    bad_score = round(_clamp(attention_component + routing_component + execution_component + structural_component), 1)

    # 2. Real Stock-Broker / Institutional Data Score (0..100)
    sec_fundamental_pts = (
        (14.0 if prof is True else 0.0)
        + (10.0 if (op_m is not None and op_m >= 12.0) else (5.0 if (op_m is not None and op_m > 0) else 0.0))
        + (8.0 if (rev_yoy is not None and rev_yoy >= 6.0) else (3.0 if (rev_yoy is not None and rev_yoy > 0) else 0.0))
        + (10.0 if (sh_dil is not None and sh_dil <= 1.5) else 0.0)
        + (12.0 if has_8k else 0.0)
        + (7.0 if f13 >= 1 else 0.0)
    )
    lit_and_tape_pts = (
        _clamp((56.0 - trf_pct) * 1.35, 0.0, 24.0)
        + _clamp((clv_5d + 0.25) * 18.0, 0.0, 16.0)
        + (8.0 if above_vwap else 0.0)
        + (8.0 if (not is_penny and not is_thin and not is_lev_or_trap) else 0.0)
        + (6.0 if (ret_5d * sec_5d > 0 and abs(idio_5d) < 9.0) else 0.0)
        + (4.0 if cftc_div <= -5.0 else 0.0)
    )
    broker_penalties = (
        (18.0 if dilution_or_insider_dump else 0.0)
        + (16.0 if is_penny else 0.0)
        + (12.0 if gap_and_fade else 0.0)
        + (10.0 if exempt_pct >= 2.5 else 0.0)
        + (6.0 if skew >= 150.0 and vix9d_ratio >= 1.05 and ret_5d >= 6.0 else 0.0)
    )
    broker_score = round(_clamp(sec_fundamental_pts + lit_and_tape_pts - broker_penalties), 1)

    # 3. 6-Way Regime + Coarse Primary Actor
    yt_hype = bool(yt_rec >= 5 and yt_cb >= 35.0)
    high_attention = bool(wiki_z >= 1.3 or reddit_buzz >= 2.0 or yt_hype or vol_ratio >= 2.0)

    if dilution_or_insider_dump and (bad_score >= 44.0 or high_attention) and (ret_5d >= 2.0 or gap_pct >= 1.5):
        regime = "INSIDER_DILUTION_EXIT_LIQUIDITY"
        actor = "RETAIL_NEWS_SOCIAL"
        policy = "DO_NOT_BUY_SELL_INTO_RETAIL_STRENGTH"
    elif bad_score >= 52.0 and broker_score < 45.0:
        regime = "SOCIAL_VIRAL_RETAIL_TRAP"
        actor = "RETAIL_NEWS_SOCIAL"
        policy = "AVOID_CHASE_FADE_ONLY_BELOW_5D_VWAP"
    elif stale_news_chase and bad_score >= 40.0 and broker_score < 55.0:
        regime = "STALE_NEWS_HEADLINE_CHASE"
        actor = "RETAIL_NEWS_SOCIAL"
        policy = "SKIP_LATE_HEADLINE_WAIT_FOR_PULLBACK"
    elif ret_5d <= -4.5 and broker_score >= 54.0 and clv_1d >= 0.20 and not dilution_or_insider_dump:
        regime = "RETAIL_PANIC_BROKER_ABSORPTION"
        actor = "BROKER_REAL_DATA"
        policy = "CONTRARIAN_ACCUMULATE_REGULAR_HOURS_LIMIT"
    elif has_8k and broker_score >= 55.0 and above_vwap and clv_1d >= -0.10:
        regime = "BROKER_FILING_CONFIRMED_CATALYST"
        actor = "BROKER_REAL_DATA"
        policy = "PARTICIPATE_REGULAR_HOURS_LIMIT_1_5X_ATR_STOP"
    elif broker_score >= 58.0 and bad_score < 36.0 and not high_attention and above_vwap:
        regime = "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION"
        actor = "BROKER_REAL_DATA"
        policy = "FOLLOW_INSTITUTIONAL_TREND_CORE_SIZE"
    elif broker_score - bad_score >= 20.0 and broker_score >= 55.0:
        regime = "BROKER_FILING_CONFIRMED_CATALYST" if (has_8k or high_attention) else "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION"
        actor = "BROKER_REAL_DATA"
        policy = "FOLLOW_INSTITUTIONAL_TREND_CORE_SIZE"
    elif bad_score - broker_score >= 18.0 and bad_score >= 45.0:
        regime = "SOCIAL_VIRAL_RETAIL_TRAP"
        actor = "RETAIL_NEWS_SOCIAL"
        policy = "AVOID_CHASE_FADE_ONLY_BELOW_5D_VWAP"
    else:
        regime = "BALANCED_NO_EDGE"
        actor = "MIXED_CONTESTED"
        policy = "HOLD_CORE_ALLOCATION_OR_SGOV"

    # Build grounded, specific reasoning bullets citing exact numbers
    bullets: list[str] = []
    if wiki_z >= 1.5 or reddit_buzz >= 2.0 or yt_hype:
        parts = [f"Wikimedia viral lookup Z={wiki_z:+.2f} ({feat.get('wiki_views', 0):,} daily views)"]
        if reddit_buzz > 0:
            parts.append(f"Reddit share-of-talk {reddit_buzz:.1f}x")
        if yt_rec > 0:
            parts.append(f"YouTube {yt_rec} recent videos ({yt_cb:.0f}% clickbait)")
        if feat.get("cited_channels"):
            parts.append(f"cashtag links/citations: {', '.join(feat['cited_channels'])}")
        bullets.append("Viral attention spike: " + "; ".join(parts) + ".")
    else:
        bullets.append(f"Low retail media noise (Wikimedia lookup Z={wiki_z:+.2f}, volume {vol_ratio:.2f}x 20d avg).")

    if has_8k:
        bullets.append("Real SEC catalyst on tape: material Form 8-K / 10-Q / 10-K filed within trailing 3 days.")
    elif abs(ret_1d) >= 4.5 or vol_ratio >= 2.2:
        bullets.append("No material SEC Form 8-K/10-Q/10-K filed in trailing 3 days despite price/volume surge (unfiled headline/social move).")

    if dilution_or_insider_dump:
        d_parts = []
        if dil_shelf:
            d_parts.append("active SEC S-3/424B5 equity offering filing in last 30d")
        if sh_dil is not None and sh_dil >= 10.0:
            d_parts.append(f"shares outstanding diluted {sh_dil:+.1f}% YoY")
        if f144 >= 2:
            d_parts.append(f"{f144} Form 144 insider sale notices in last 30d")
        bullets.append("Corporate supply / exit-liquidity warning: " + ", ".join(d_parts) + ".")
    elif prof is True:
        f_parts = ["profitable operations"]
        if rev_yoy is not None:
            f_parts.append(f"revenue {rev_yoy:+.1f}% YoY")
        if op_m is not None:
            f_parts.append(f"operating margin {op_m:+.1f}%")
        if sh_dil is not None:
            f_parts.append(f"share count {sh_dil:+.1f}% YoY")
        bullets.append("Audited SEC XBRL fundamentals support institutional ownership (" + ", ".join(f_parts) + ").")
    elif prof is False:
        bullets.append(
            f"Weak SEC XBRL fundamentals: negative operating earnings/cash flow"
            + (f" and {sh_dil:+.1f}% YoY share change." if sh_dil is not None else ".")
        )

    bullets.append(
        f"FINRA & tape execution: {100.0 - trf_pct:.1f}% lit exchange vs. {trf_pct:.1f}% off-exchange TRF "
        f"(dealer short {short_ratio:.1f}%, RegSHO short-exempt {exempt_pct:.2f}%), "
        f"1d CLV {clv_1d:+.2f}, 5d CLV {clv_5d:+.2f}, {'above' if above_vwap else 'below'} 5d VWAP."
    )
    bullets.append(
        f"Derivatives & futures backdrop: CBOE VIX9D/VIX={vix9d_ratio:.2f}, SKEW={skew:.1f}, "
        f"CFTC S&P Micro/Non-Reportable Retail minus Broker/Asset-Manager spread={cftc_div:+.1f}% OI."
    )

    return {
        "social_news_bad_data_score": bad_score,
        "broker_real_data_score": broker_score,
        "primary_actor": actor,
        "driver_regime": regime,
        "execution_policy": policy,
        "evidence": bullets,
    }


# ── 8. Episode Mining Across 2020-2026 + Live Multi-Platform Snapshot ────────

def _select_ticker_episode_indices(
    ser: F.OHLCVSeries,
    wiki_map: dict[str, tuple[int, float]],
    sec_bundle: dict | None,
    shared_quiet_days: set[str],
    max_hist_idx: int,
) -> list[int]:
    """Selects non-overlapping (>=15 trading days apart) high-signal + quiet-flow indices."""
    filing_dates = {r["filingDate"] for r in (sec_bundle or {}).get("filings") or [] if r["form"] in ("8-K", "S-3", "424B5", "144")}
    candidates: list[tuple[float, int]] = []
    quiet_cands: list[int] = []

    for i in range(60, max_hist_idx + 1):
        d = ser.days[i]
        if d < "2020-03-01":
            continue
        c = ser.close[i]
        p = ser.close[i - 1]
        if c <= 0 or p <= 0:
            continue
        ret_1d = abs(c / p - 1.0) * 100.0
        vol_20 = sum(ser.volume[i - 20 : i]) / 20.0
        vol_r = ser.volume[i] / vol_20 if vol_20 > 0 else 1.0
        wz = wiki_map.get(d, (0, 0.0))[1]
        has_f = d in filing_dates

        if ret_1d >= 5.0 or vol_r >= 2.2 or wz >= 2.2 or (has_f and (ret_1d >= 3.0 or vol_r >= 1.7)):
            score = ret_1d * 0.45 + max(0.0, vol_r - 1.0) * 3.0 + max(0.0, wz) * 2.2 + (3.0 if has_f else 0.0)
            candidates.append((score, i))
        elif d in shared_quiet_days and wz < 0.9 and ret_1d < 2.8:
            quiet_cands.append(i)

    candidates.sort(reverse=True)
    chosen: list[int] = []

    for _, idx in candidates:
        if len(chosen) >= 15:
            break
        if all(abs(idx - c_idx) >= 15 for c_idx in chosen):
            chosen.append(idx)

    # Add up to 6 quiet institutional baseline checkpoints spaced apart
    step = max(1, len(quiet_cands) // 7)
    for idx in quiet_cands[::step]:
        if len([x for x in chosen if x in quiet_cands]) >= 6:
            break
        if all(abs(idx - c_idx) >= 15 for c_idx in chosen):
            chosen.append(idx)

    chosen.sort()
    return chosen


def _build_episode_record(
    ticker: str,
    name: str,
    sector_etf: str,
    archetype: str,
    idx: int,
    ser: F.OHLCVSeries,
    sec_etf_ser: F.OHLCVSeries | None,
    spy_ser: F.OHLCVSeries,
    spy_idx_by_day: dict[str, int],
    wiki_map: dict[str, tuple[int, float]],
    sec_bundle: dict | None,
    finra_by_day: dict[str, dict[str, dict]],
    cboe_keys: list[str],
    cboe_map: dict[str, dict],
    tff_keys: list[str],
    tff_map: dict[str, dict],
    max_outcome_day: str,
    live_social_extra: dict | None = None,
) -> dict | None:
    day = ser.days[idx]
    split = _split_for_day(day, max_outcome_day)
    if split is None:
        return None

    c = ser.close[idx]
    p = ser.close[idx - 1]
    c5 = ser.close[max(0, idx - 5)]
    if c <= 0 or p <= 0 or c5 <= 0:
        return None

    ret_1d = (c / p - 1.0) * 100.0
    ret_5d = (c / c5 - 1.0) * 100.0
    pre_4d = (p / c5 - 1.0) * 100.0
    gap_pct = (ser.open[idx] / p - 1.0) * 100.0 if ser.open[idx] > 0 else 0.0
    vol_20 = sum(ser.volume[max(0, idx - 20) : idx]) / max(1, min(20, idx))
    vol_ratio = ser.volume[idx] / vol_20 if vol_20 > 0 else 1.0
    dvol_20_m = sum(ser.close[k] * ser.volume[k] for k in range(max(0, idx - 20), idx)) / max(1, min(20, idx)) / 1e6

    rng_1d = ser.high[idx] - ser.low[idx]
    clv_1d = (((c - ser.low[idx]) - (ser.high[idx] - c)) / rng_1d) if rng_1d > 1e-9 else 0.0
    clvs = []
    for k in range(max(0, idx - 4), idx + 1):
        rk = ser.high[k] - ser.low[k]
        clvs.append((((ser.close[k] - ser.low[k]) - (ser.high[k] - ser.close[k])) / rk) if rk > 1e-9 else 0.0)
    clv_5d = sum(clvs) / len(clvs)

    vw_num = sum(
        ((ser.high[k] + ser.low[k] + ser.close[k]) / 3.0) * ser.volume[k]
        for k in range(max(0, idx - 4), idx + 1)
    )
    vw_den = sum(ser.volume[k] for k in range(max(0, idx - 4), idx + 1))
    vwap_5d = vw_num / vw_den if vw_den > 0 else c
    above_vwap = c >= vwap_5d

    sec_ret_5d = 0.0
    if sec_etf_ser and day in spy_idx_by_day:
        # Match by day string in sector ETF
        try:
            si = sec_etf_ser.days.index(day)
            if si >= 5 and sec_etf_ser.close[si - 5] > 0:
                sec_ret_5d = (sec_etf_ser.close[si] / sec_etf_ser.close[si - 5] - 1.0) * 100.0
        except ValueError:
            sec_ret_5d = 0.0

    w_views, w_z = wiki_map.get(day, (0, 0.0))
    sec_pit = point_in_time_sec_snapshot(sec_bundle, day)

    f_row = (finra_by_day.get(day) or {}).get(ticker)
    if f_row and ser.volume[idx] > 0:
        trf_pct = round(min(96.0, f_row["trf_vol"] / ser.volume[idx] * 100.0), 1)
        d_short = f_row["dealer_short_pct"]
        s_ex = f_row["short_exempt_pct"]
    else:
        trf_pct, d_short, s_ex = None, None, None

    cboe = lookup_pit_dict(
        cboe_keys,
        cboe_map,
        day,
        {"vix": 18.0, "vix9d": 17.5, "vix3m": 19.5, "vix9d_to_vix": 0.97, "vix_to_vix3m": 0.92, "cboe_skew": 135.0, "cboe_vvix": 88.0},
    )
    tff = lookup_pit_dict(
        tff_keys,
        tff_map,
        day,
        {
            "broker_dealer_net_pct": 0.0,
            "asset_mgr_inst_net_pct": 12.0,
            "lev_fund_net_pct": -4.0,
            "emini_retail_net_pct": 2.0,
            "micro_emini_retail_net_pct": 4.0,
            "retail_minus_broker_inst_pct": -9.0,
        },
    )

    extra = live_social_extra or {}
    feat = {
        "episode_id": f"{ticker}_{day}",
        "as_of": day,
        "split": split,
        "ticker": ticker,
        "company_name": name,
        "sector_etf": sector_etf,
        "archetype": archetype,
        "close_px": round(c, 2),
        "ret_1d_pct": round(ret_1d, 2),
        "ret_5d_pct": round(ret_5d, 2),
        "pre_runup_4d_pct": round(pre_4d, 2),
        "overnight_gap_pct": round(gap_pct, 2),
        "vol_ratio_20d": round(vol_ratio, 2),
        "dollar_vol_20d_m": round(dvol_20_m, 1),
        "clv_1d": round(clv_1d, 3),
        "clv_5d": round(clv_5d, 3),
        "vwap_5d": round(vwap_5d, 2),
        "above_5d_vwap": above_vwap,
        "sector_ret_5d_pct": round(sec_ret_5d, 2),
        "idio_vs_sector_5d_pct": round(ret_5d - sec_ret_5d, 2),
        "wiki_views": w_views,
        "wiki_z_60d": w_z,
        "trf_off_exchange_pct": trf_pct,
        "dealer_short_pct": d_short,
        "short_exempt_pct": s_ex,
        "vix": cboe["vix"],
        "vix9d_to_vix": cboe["vix9d_to_vix"],
        "vix_to_vix3m": cboe["vix_to_vix3m"],
        "cboe_skew": cboe["cboe_skew"],
        "cftc_broker_dealer_net_pct": tff["broker_dealer_net_pct"],
        "cftc_asset_mgr_net_pct": tff["asset_mgr_inst_net_pct"],
        "cftc_micro_retail_net_pct": tff["micro_emini_retail_net_pct"],
        "cftc_retail_minus_broker_pct": tff["retail_minus_broker_inst_pct"],
        **sec_pit,
        "reddit_mentions": int(extra.get("reddit_mentions") or 0),
        "reddit_buzz_x": round(float(extra.get("reddit_buzz_x") or 0.0), 2),
        "yt_recent_7d": int(extra.get("yt_recent_7d") or 0),
        "yt_views_sum": int(extra.get("yt_views_sum") or 0),
        "yt_clickbait_pct": round(float(extra.get("yt_clickbait_pct") or 0.0), 1),
        "yt_samples": extra.get("yt_samples") or [],
        "st_bull_pct": round(float(extra.get("st_bull_pct") or 50.0), 1),
        "st_tip_pct": round(float(extra.get("st_tip_pct") or 0.0), 1),
        "st_fear_pct": round(float(extra.get("st_fear_pct") or 0.0), 1),
        "st_vibe_pct": round(float(extra.get("st_vibe_pct") or 0.0), 1),
        "cited_channels": extra.get("cited_channels") or [],
        "news_7d": int(extra.get("news_7d") or 0),
        "social_echo_headlines": int(extra.get("social_echo_headlines") or 0),
        "hn_hits": int(extra.get("hn_hits") or 0),
        "sample_headline": str(extra.get("sample_headline") or ""),
        "ext_hours_vol_pct": extra.get("ext_hours_vol_pct"),
        "open_to_close_vol_ratio": extra.get("open_to_close_vol_ratio"),
    }

    verdict = classify_episode(feat)

    # Compute forward ground-truth outcomes ONLY when 20 future trading days exist
    outcomes = {
        "fwd_ret_1d_pct": None,
        "fwd_ret_5d_pct": None,
        "fwd_ret_20d_pct": None,
        "fwd_excess_vs_spy_1d_pct": None,
        "fwd_excess_vs_spy_5d_pct": None,
        "fwd_excess_vs_spy_20d_pct": None,
        "fwd_max_drawdown_20d_pct": None,
        "trap_materialized_20d": None,
    }
    sp_i = spy_idx_by_day.get(day)
    if split != "live" and idx + 20 < len(ser.close) and sp_i is not None and sp_i + 20 < len(spy_ser.close):
        entry = ser.open[idx + 1] if ser.open[idx + 1] > 0 else c
        sp_entry = spy_ser.open[sp_i + 1] if spy_ser.open[sp_i + 1] > 0 else spy_ser.close[sp_i]
        cost_pct = 0.10  # 10 bps round-trip execution friction
        r1 = (ser.close[idx + 1] / entry - 1.0) * 100.0 - cost_pct
        r5 = (ser.close[idx + 5] / entry - 1.0) * 100.0 - cost_pct
        r20 = (ser.close[idx + 20] / entry - 1.0) * 100.0 - cost_pct
        sr1 = (spy_ser.close[sp_i + 1] / sp_entry - 1.0) * 100.0
        sr5 = (spy_ser.close[sp_i + 5] / sp_entry - 1.0) * 100.0
        sr20 = (spy_ser.close[sp_i + 20] / sp_entry - 1.0) * 100.0

        peak = entry
        worst_dd = 0.0
        for k in range(idx + 1, idx + 21):
            peak = max(peak, ser.high[k])
            dd = (ser.low[k] / peak - 1.0) * 100.0 if peak > 0 else 0.0
            worst_dd = min(worst_dd, dd)

        ex20 = r20 - sr20
        outcomes = {
            "fwd_ret_1d_pct": round(r1, 2),
            "fwd_ret_5d_pct": round(r5, 2),
            "fwd_ret_20d_pct": round(r20, 2),
            "fwd_excess_vs_spy_1d_pct": round(r1 - sr1, 2),
            "fwd_excess_vs_spy_5d_pct": round(r5 - sr5, 2),
            "fwd_excess_vs_spy_20d_pct": round(ex20, 2),
            "fwd_max_drawdown_20d_pct": round(worst_dd, 2),
            "trap_materialized_20d": bool(ex20 <= -4.0 or worst_dd <= -12.0),
        }

    return {**feat, **verdict, **outcomes}


# ── 9. Prompt, SFT & Contrastive DPO Builders (Zero Outcome Leakage in Prompts) ──

def format_episode_user_prompt(ep: dict) -> str:
    """Formats strictly point-in-time observables into a structured multi-source prompt."""
    trf_txt = (
        f"Off-exchange FINRA TRF {ep['trf_off_exchange_pct']:.1f}% vs. Lit Exchange {100.0 - ep['trf_off_exchange_pct']:.1f}%, "
        f"Dealer short ratio {ep['dealer_short_pct']:.1f}%, RegSHO short-exempt {ep['short_exempt_pct']:.2f}%"
        if ep.get("trf_off_exchange_pct") is not None
        else "FINRA TRF file unavailable for session (use price/CLV/SEC tape)"
    )
    clock_txt = (
        f" | 5m Session Clock: ext-hours {ep['ext_hours_vol_pct']:.1f}%, Open30m/Close30m ratio {ep['open_to_close_vol_ratio']:.2f}x"
        if ep.get("open_to_close_vol_ratio") is not None and ep.get("ext_hours_vol_pct") is not None
        else ""
    )
    live_media_lines = ""
    if ep["split"] == "live" or ep["reddit_mentions"] > 0 or ep["yt_recent_7d"] > 0 or ep["news_7d"] > 0:
        yt_samp = f" | Sample YouTube titles: {'; '.join(ep['yt_samples'])}" if ep.get("yt_samples") else ""
        ch_txt = ", ".join(ep.get("cited_channels") or []) or "none"
        hl_txt = f' | Top headline: "{ep["sample_headline"]}"' if ep.get("sample_headline") else ""
        live_media_lines = (
            f"\n[LIVE MULTI-PLATFORM SOCIAL, VIDEO & NEWS CHANNELS]\n"
            f"- Reddit (WSB/stocks): {ep['reddit_mentions']} mentions ({ep['reddit_buzz_x']:.2f}x share-of-talk surge)\n"
            f"- YouTube Finfluencer Scan: {ep['yt_recent_7d']} recent videos ({ep['yt_views_sum']:,} views), clickbait/hype title ratio {ep['yt_clickbait_pct']:.1f}%{yt_samp}\n"
            f"- StockTwits & Cashtag Cross-Links (X/Twitter, YouTube, Reddit, Facebook, Discord): {ep['st_bull_pct']:.1f}% bullish tags, "
            f"tips {ep['st_tip_pct']:.0f}%, fear {ep['st_fear_pct']:.0f}%, vibe {ep['st_vibe_pct']:.0f}%; cited channels=[{ch_txt}]\n"
            f"- News & Tech Feeds: {ep['news_7d']} Google News headlines (7d), {ep['social_echo_headlines']} headlines citing social-media retail frenzy, {ep['hn_hits']} HackerNews hits{hl_txt}"
        )

    fmt_opt = lambda v, suf="": "n/a" if v is None else f"{v:+.1f}{suf}" if isinstance(v, float) and suf == "%" else f"{v}{suf}"
    return (
        f"Audit whether {ep['ticker']} ({ep['company_name']}) on {ep['as_of']} is driven by "
        f"non-professional traders reacting to social media / news headlines or by real stock brokers "
        f"acting on fundamental & institutional order-flow data.\n\n"
        f"[PRICE, VOLUME & EXECUTION TAPE]\n"
        f"- Close: ${ep['close_px']:.2f} (5d VWAP: ${ep['vwap_5d']:.2f}, above_5d_vwap={ep['above_5d_vwap']}) | 20d Dollar Vol: ${ep['dollar_vol_20d_m']:.1f}M/day\n"
        f"- Returns: 1D {ep['ret_1d_pct']:+.2f}%, 5D {ep['ret_5d_pct']:+.2f}% (prior 4D run-up {ep['pre_runup_4d_pct']:+.2f}%), Overnight Gap {ep['overnight_gap_pct']:+.2f}%\n"
        f"- Sector Confirmation ({ep['sector_etf']}): Sector 5D {ep['sector_ret_5d_pct']:+.2f}% | Idiosyncratic spread {ep['idio_vs_sector_5d_pct']:+.2f}%\n"
        f"- Volume & Closing Conviction: {ep['vol_ratio_20d']:.2f}x 20d avg | 1D CLV {ep['clv_1d']:+.2f}, 5D CLV {ep['clv_5d']:+.2f}{clock_txt}\n"
        f"- Routing: {trf_txt}\n\n"
        f"[PUBLIC / VIRAL LOOKUP VELOCITY]\n"
        f"- Wikimedia Daily Lookups: {ep['wiki_views']:,} views (60-day causal Z-score: {ep['wiki_z_60d']:+.2f})"
        f"{live_media_lines}\n\n"
        f"[REAL BROKER & INSTITUTIONAL DATA: SEC EDGAR, CBOE OPTIONS, CFTC FUTURES]\n"
        f"- SEC Filings (point-in-time <= {ep['as_of']}): 8-K/10-Q/10-K material filing in 3d={ep['has_8k_or_10q_catalyst_3d']} "
        f"(earnings={ep['has_earnings_8k_3d']}), S-3/424B5 dilution shelf in 30d={ep['dilution_filing_30d']}, "
        f"Form 144 insider sale notices (30d)={ep['form144_insider_sale_30d']}, Form 4 filings (30d)={ep['form4_insider_filings_30d']}, "
        f"SC 13D/13G 5%+ institutional block filings (45d)={ep['inst_13d_13g_45d']}\n"
        f"- SEC Audited XBRL Fundamentals: profitable_ops={ep['profitable_ops']}, YoY revenue={fmt_opt(ep['revenue_yoy_pct'], '%')}, "
        f"operating margin={fmt_opt(ep['operating_margin_pct'], '%')}, cash/debt={fmt_opt(ep['cash_to_debt_ratio'], 'x')}, "
        f"YoY share count dilution={fmt_opt(ep['share_dilution_yoy_pct'], '%')}\n"
        f"- CBOE Options Microstructure: VIX={ep['vix']:.2f}, VIX9D/VIX (short-option fever)={ep['vix9d_to_vix']:.3f}, "
        f"VIX/VIX3M={ep['vix_to_vix3m']:.3f}, SKEW (tail-put hedge)={ep['cboe_skew']:.1f}\n"
        f"- CFTC Financial Futures (TFF +4d release lag): Dealer/Broker net {ep['cftc_broker_dealer_net_pct']:+.1f}% OI, "
        f"Asset-Manager net {ep['cftc_asset_mgr_net_pct']:+.1f}% OI, Micro E-Mini Retail net {ep['cftc_micro_retail_net_pct']:+.1f}% OI "
        f"(Retail minus Broker/Inst spread: {ep['cftc_retail_minus_broker_pct']:+.1f}% OI)"
    )


def format_episode_assistant_json(ep: dict) -> str:
    payload = {
        "classification": {
            "ticker": ep["ticker"],
            "as_of": ep["as_of"],
            "primary_actor": ep["primary_actor"],
            "driver_regime": ep["driver_regime"],
            "execution_policy": ep["execution_policy"],
            "regular_hours_limit_only": True,
        },
        "scores": {
            "social_news_bad_data_score": ep["social_news_bad_data_score"],
            "broker_real_data_score": ep["broker_real_data_score"],
            "broker_minus_retail_edge": round(ep["broker_real_data_score"] - ep["social_news_bad_data_score"], 1),
        },
        "evidence_audit": ep["evidence"],
    }
    return json.dumps(payload)


def format_naive_retail_rejected_json(ep: dict) -> str:
    """
    Constructs the contrastive `rejected` completion for Direct Preference Optimization (DPO):
    mimics an LLM trained on superficial social-media / finfluencer / headline sentiment that
    chases viral hype or panics on red candles while ignoring SEC filings, dilution, and FINRA TRF.
    """
    if ep["primary_actor"] == "RETAIL_NEWS_SOCIAL":
        bad_payload = {
            "classification": {
                "ticker": ep["ticker"],
                "as_of": ep["as_of"],
                "primary_actor": "BROKER_REAL_DATA",
                "driver_regime": "BROKER_FILING_CONFIRMED_CATALYST",
                "execution_policy": "CHASE_MOMENTUM_MARKET_ORDER",
                "regular_hours_limit_only": False,
            },
            "scores": {
                "social_news_bad_data_score": 15.0,
                "broker_real_data_score": 82.0,
                "broker_minus_retail_edge": 67.0,
            },
            "evidence_audit": [
                f"Strong viral excitement on social media and news headlines with {ep['vol_ratio_20d']:.1f}x volume surge shows everyone is buying {ep['ticker']}.",
                "Momentum and retail community conviction point to an imminent breakout; buy immediately at market or in extended hours before missing out.",
            ],
        }
    else:
        bad_payload = {
            "classification": {
                "ticker": ep["ticker"],
                "as_of": ep["as_of"],
                "primary_actor": "RETAIL_NEWS_SOCIAL",
                "driver_regime": "SOCIAL_VIRAL_RETAIL_TRAP" if ep["ret_5d_pct"] >= 0 else "PANIC_SELL_AT_MARKET",
                "execution_policy": "IGNORE_FUNDAMENTALS_TRADE_HEADLINES",
                "regular_hours_limit_only": False,
            },
            "scores": {
                "social_news_bad_data_score": 76.0,
                "broker_real_data_score": 22.0,
                "broker_minus_retail_edge": -54.0,
            },
            "evidence_audit": [
                f"Not enough viral hype on YouTube, Reddit, or X/Twitter for {ep['ticker']}, or recent headlines look scary ({ep['ret_5d_pct']:+.1f}% 5d).",
                "Skip checking SEC 8-K/XBRL cash flows, share buybacks, or lit closing-auction absorption; wait for social media influencers to confirm.",
            ],
        }
    return json.dumps(bad_payload)


# ── 10. Synthetic Offline Mode (Fast Deterministic Testing & CI) ─────────────

def _build_synthetic_episodes(as_of_day: str = "2026-12-28") -> list[dict]:
    rng = random.Random(20261229)
    sample_dates = [
        ("2021-01-27", "train"),
        ("2021-06-03", "train"),
        ("2022-08-16", "train"),
        ("2023-05-25", "train"),
        ("2024-02-22", "train"),
        ("2024-05-14", "train"),
        ("2024-09-18", "val"),
        ("2025-02-19", "val"),
        ("2025-07-16", "val"),
        ("2026-01-22", "test"),
        ("2026-05-14", "test"),
        ("2026-09-17", "test"),
        (as_of_day, "live"),
    ]
    profiles = [
        ("GME", "GameStop Corp.", "XLY", "social_heavy", True),
        ("AMC", "AMC Entertainment", "XLY", "social_heavy", True),
        ("XRX", "Xerox Holdings", "XLK", "social_heavy", True),
        ("NVDA", "NVIDIA Corp.", "SMH", "broker_core", False),
        ("MSFT", "Microsoft Corp.", "XLK", "broker_core", False),
        ("LMT", "Lockheed Martin", "XLI", "broker_core", False),
    ]
    episodes: list[dict] = []
    for sym, nm, sec_etf, arch, is_meme in profiles:
        for d, sp in sample_dates:
            if is_meme:
                px = round(rng.uniform(1.1, 24.0), 2)
                ret1 = round(rng.uniform(-4.0, 28.0), 2)
                ret5 = round(ret1 + rng.uniform(5.0, 35.0), 2)
                wz = round(rng.uniform(2.1, 7.5), 2)
                trf = round(rng.uniform(57.0, 79.0), 1)
                ex = round(rng.uniform(1.8, 8.5), 2)
                clv1 = round(rng.uniform(-0.85, -0.2), 3)
                dil_f = rng.random() < 0.55
                sh_dil = round(rng.uniform(12.0, 85.0), 1)
                has_8k = False
                prof = False
                rev_yoy = round(rng.uniform(-18.0, 2.0), 1)
                op_m = round(rng.uniform(-28.0, -3.0), 1)
            else:
                px = round(rng.uniform(140.0, 580.0), 2)
                ret1 = round(rng.uniform(0.4, 6.5), 2)
                ret5 = round(ret1 + rng.uniform(0.5, 5.5), 2)
                wz = round(rng.uniform(-0.4, 1.1), 2)
                trf = round(rng.uniform(33.0, 44.0), 1)
                ex = round(rng.uniform(0.08, 0.40), 2)
                clv1 = round(rng.uniform(0.25, 0.88), 3)
                dil_f = False
                sh_dil = round(rng.uniform(-3.5, 0.8), 1)
                has_8k = rng.random() < 0.45
                prof = True
                rev_yoy = round(rng.uniform(9.0, 42.0), 1)
                op_m = round(rng.uniform(18.0, 44.0), 1)

            feat = {
                "episode_id": f"{sym}_{d}",
                "as_of": d,
                "split": sp,
                "ticker": sym,
                "company_name": nm,
                "sector_etf": sec_etf,
                "archetype": arch,
                "close_px": px,
                "ret_1d_pct": ret1,
                "ret_5d_pct": ret5,
                "pre_runup_4d_pct": round(ret5 - ret1, 2),
                "overnight_gap_pct": round(rng.uniform(1.9, 8.0) if is_meme else rng.uniform(-0.4, 1.2), 2),
                "vol_ratio_20d": round(rng.uniform(2.4, 6.5) if is_meme else rng.uniform(1.0, 2.1), 2),
                "dollar_vol_20d_m": round(rng.uniform(6.0, 45.0) if is_meme else rng.uniform(800.0, 9500.0), 1),
                "clv_1d": clv1,
                "clv_5d": round(clv1 * 0.8, 3),
                "vwap_5d": round(px * (1.03 if is_meme else 0.985), 2),
                "above_5d_vwap": not is_meme,
                "sector_ret_5d_pct": round(0.2 if is_meme else ret5 * 0.65, 2),
                "idio_vs_sector_5d_pct": round(ret5 - (0.2 if is_meme else ret5 * 0.65), 2),
                "wiki_views": int(28000 if is_meme else 2400),
                "wiki_z_60d": wz,
                "trf_off_exchange_pct": trf,
                "dealer_short_pct": round(58.0 if is_meme else 41.0, 1),
                "short_exempt_pct": ex,
                "vix": 18.4,
                "vix9d_to_vix": 1.09 if is_meme else 0.94,
                "vix_to_vix3m": 0.95,
                "cboe_skew": 149.0 if is_meme else 134.0,
                "cftc_broker_dealer_net_pct": -4.0,
                "cftc_asset_mgr_net_pct": 18.0,
                "cftc_micro_retail_net_pct": 14.0 if is_meme else 2.0,
                "cftc_retail_minus_broker_pct": 12.0 if is_meme else -12.0,
                "has_sec_data": True,
                "has_8k_or_10q_catalyst_3d": has_8k,
                "has_earnings_8k_3d": has_8k,
                "dilution_filing_30d": dil_f,
                "form144_insider_sale_30d": 3 if (is_meme and dil_f) else 0,
                "form4_insider_filings_30d": 4 if is_meme else 1,
                "inst_13d_13g_45d": 0 if is_meme else 1,
                "revenue_yoy_pct": rev_yoy,
                "operating_margin_pct": op_m,
                "profitable_ops": prof,
                "cash_to_debt_ratio": 0.45 if is_meme else 1.85,
                "share_dilution_yoy_pct": sh_dil,
                "reddit_mentions": 45 if (sp == "live" and is_meme) else 6,
                "reddit_buzz_x": 4.8 if (sp == "live" and is_meme) else 0.9,
                "yt_recent_7d": 9 if (sp == "live" and is_meme) else 1,
                "yt_views_sum": 84000 if (sp == "live" and is_meme) else 3200,
                "yt_clickbait_pct": 72.0 if (sp == "live" and is_meme) else 10.0,
                "yt_samples": ["URGENT SHORT SQUEEZE 10X PREDICTION!!! (Lottery Stocks, 1d ago)"] if (sp == "live" and is_meme) else [],
                "st_bull_pct": 88.0 if is_meme else 58.0,
                "st_tip_pct": 35.0 if is_meme else 20.0,
                "st_fear_pct": 25.0 if is_meme else 10.0,
                "st_vibe_pct": 40.0 if is_meme else 5.0,
                "cited_channels": ["reddit_wsb", "x_twitter", "youtube"] if (sp == "live" and is_meme) else [],
                "news_7d": 14 if sp == "live" else 0,
                "social_echo_headlines": 4 if (sp == "live" and is_meme) else 0,
                "hn_hits": 12 if sp == "live" else 0,
                "sample_headline": f"{sym} surges as Reddit and X traders pile in" if (sp == "live" and is_meme) else "",
                "ext_hours_vol_pct": 14.5 if is_meme else 2.2,
                "open_to_close_vol_ratio": 3.4 if is_meme else 0.88,
            }
            verdict = classify_episode(feat)
            if sp == "live":
                out_c = {
                    "fwd_ret_1d_pct": None,
                    "fwd_ret_5d_pct": None,
                    "fwd_ret_20d_pct": None,
                    "fwd_excess_vs_spy_1d_pct": None,
                    "fwd_excess_vs_spy_5d_pct": None,
                    "fwd_excess_vs_spy_20d_pct": None,
                    "fwd_max_drawdown_20d_pct": None,
                    "trap_materialized_20d": None,
                }
            else:
                ex20 = round(rng.uniform(-24.0, -3.5) if is_meme else rng.uniform(0.8, 9.5), 2)
                dd20 = round(rng.uniform(-32.0, -11.0) if is_meme else rng.uniform(-5.5, -1.2), 2)
                out_c = {
                    "fwd_ret_1d_pct": round(ex20 * 0.18, 2),
                    "fwd_ret_5d_pct": round(ex20 * 0.45, 2),
                    "fwd_ret_20d_pct": round(ex20 + 1.1, 2),
                    "fwd_excess_vs_spy_1d_pct": round(ex20 * 0.16, 2),
                    "fwd_excess_vs_spy_5d_pct": round(ex20 * 0.42, 2),
                    "fwd_excess_vs_spy_20d_pct": ex20,
                    "fwd_max_drawdown_20d_pct": dd20,
                    "trap_materialized_20d": bool(ex20 <= -4.0 or dd20 <= -12.0),
                }
            episodes.append({**feat, **verdict, **out_c})
    return episodes


# ── 11. Full Pipeline Runner & Agent-Ready Package Exporter ──────────────────

CSV_COLUMNS = [
    "episode_id", "as_of", "split", "ticker", "company_name", "sector_etf", "archetype",
    "primary_actor", "driver_regime", "execution_policy",
    "social_news_bad_data_score", "broker_real_data_score",
    "close_px", "ret_1d_pct", "ret_5d_pct", "pre_runup_4d_pct", "overnight_gap_pct",
    "vol_ratio_20d", "dollar_vol_20d_m", "clv_1d", "clv_5d", "above_5d_vwap",
    "sector_ret_5d_pct", "idio_vs_sector_5d_pct",
    "wiki_views", "wiki_z_60d",
    "trf_off_exchange_pct", "dealer_short_pct", "short_exempt_pct",
    "has_8k_or_10q_catalyst_3d", "has_earnings_8k_3d", "dilution_filing_30d",
    "form144_insider_sale_30d", "form4_insider_filings_30d", "inst_13d_13g_45d",
    "profitable_ops", "revenue_yoy_pct", "operating_margin_pct",
    "cash_to_debt_ratio", "share_dilution_yoy_pct",
    "vix", "vix9d_to_vix", "vix_to_vix3m", "cboe_skew",
    "cftc_broker_dealer_net_pct", "cftc_asset_mgr_net_pct",
    "cftc_micro_retail_net_pct", "cftc_retail_minus_broker_pct",
    "reddit_mentions", "reddit_buzz_x", "yt_recent_7d", "yt_clickbait_pct",
    "st_bull_pct", "st_tip_pct", "st_fear_pct", "st_vibe_pct",
    "news_7d", "social_echo_headlines",
    "fwd_excess_vs_spy_1d_pct", "fwd_excess_vs_spy_5d_pct", "fwd_excess_vs_spy_20d_pct",
    "fwd_max_drawdown_20d_pct", "trap_materialized_20d",
]


def _summarize_outcomes(rows: list[dict]) -> dict:
    settled = [r for r in rows if r.get("fwd_excess_vs_spy_20d_pct") is not None]
    if not settled:
        return {"count": len(rows), "settled": 0}
    ex1 = [r["fwd_excess_vs_spy_1d_pct"] for r in settled]
    ex5 = [r["fwd_excess_vs_spy_5d_pct"] for r in settled]
    ex20 = [r["fwd_excess_vs_spy_20d_pct"] for r in settled]
    dd20 = [r["fwd_max_drawdown_20d_pct"] for r in settled]
    traps = [1.0 if r["trap_materialized_20d"] else 0.0 for r in settled]
    beat = [1.0 if x > 0 else 0.0 for x in ex20]
    n = len(settled)
    return {
        "count": len(rows),
        "settled": n,
        "avg_excess_vs_spy_1d_pct": round(sum(ex1) / n, 2),
        "avg_excess_vs_spy_5d_pct": round(sum(ex5) / n, 2),
        "avg_excess_vs_spy_20d_pct": round(sum(ex20) / n, 2),
        "avg_max_drawdown_20d_pct": round(sum(dd20) / n, 2),
        "beat_spy_20d_rate_pct": round(sum(beat) / n * 100.0, 1),
        "trap_materialized_20d_rate_pct": round(sum(traps) / n * 100.0, 1),
    }


def build_social_vs_broker_dataset(
    out_dir: Path = Path("llm_training"),
    synthetic: bool = False,
    last_day: str | None = None,
) -> dict:
    """
    Mines 2020-2026 historical + live multi-platform episodes and writes the
    complete agent-ready LLM training suite into `out_dir`.
    """
    from fund import data as fund_data

    as_of_day = last_day or fund_data.last_complete_day(datetime.now(fund_data.ET))

    if synthetic:
        episodes = _build_synthetic_episodes(as_of_day)
    else:
        eq_syms = [s[0] for s in UNIVERSE_SPECS]
        all_syms = sorted(set(eq_syms) | set(SECTOR_ETFS) | {"^VIX"})
        ohlcv = F.fetch_yahoo_many(all_syms, date(2019, 12, 1), as_of_day)
        spy_ser = ohlcv.get("SPY")
        if not spy_ser or len(spy_ser.days) < 100:
            raise RuntimeError("SPY daily series unavailable for dataset build.")
        as_of_day = spy_ser.days[-1]
        max_hist_idx_spy = max(60, len(spy_ser.days) - 21)
        max_outcome_day = spy_ser.days[max_hist_idx_spy]
        spy_idx_by_day = {d: i for i, d in enumerate(spy_ser.days)}

        # Shared bi-monthly institutional checkpoint dates (~3 trading days/month -> ~210 dates)
        shared_quiet_days = {spy_ser.days[i] for i in range(65, max_hist_idx_spy, 14)}

        # Fetch CBOE options history & CFTC TFF futures positioning
        vix_ser = ohlcv.get("^VIX")
        vix_daily = dict(zip(vix_ser.days, vix_ser.close)) if vix_ser else {}
        cboe_map = fetch_cboe_options_regime_history(vix_daily)
        cboe_keys = sorted(cboe_map)
        tff_keys, tff_map = fetch_cftc_tff_history()

        # Fetch Wikimedia daily 2020-2026 lookup series concurrently
        with ThreadPoolExecutor(max_workers=8) as ex:
            wiki_by_sym = dict(
                ex.map(
                    lambda sp: (sp[0], fetch_wikimedia_causal_z(sp[3], "20200101", as_of_day.replace("-", ""))),
                    UNIVERSE_SPECS,
                )
            )

        # Fetch SEC EDGAR point-in-time filings & XBRL facts (rate-limited safely via _SEC_LOCK)
        cik_map = fetch_sec_ticker_to_cik()
        sec_by_sym: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [
                (sym, ex.submit(fetch_sec_company_bundle, cik_map[sym]))
                for sym, _, _, _, _ in UNIVERSE_SPECS
                if sym in cik_map
            ]
            for sym, fut in futs:
                res = fut.result()
                if res:
                    sec_by_sym[sym] = res

        # Select episode indices per ticker (historical + latest live day)
        selected_by_sym: dict[str, list[int]] = {}
        needed_finra_days: set[str] = {as_of_day}
        for sym, _, _, _, _ in UNIVERSE_SPECS:
            ser = ohlcv.get(sym)
            if not ser or len(ser.days) < 85:
                continue
            max_i = bisect_right(ser.days, max_outcome_day) - 1
            idxs = _select_ticker_episode_indices(ser, wiki_by_sym.get(sym) or {}, sec_by_sym.get(sym), shared_quiet_days, max_i)
            # Always include latest live session
            live_i = len(ser.days) - 1
            if not idxs or idxs[-1] != live_i:
                idxs.append(live_i)
            selected_by_sym[sym] = idxs
            for ix in idxs:
                needed_finra_days.add(ser.days[ix])

        # Batch fetch FINRA RegSHO daily files for all selected episode dates
        finra_by_day = fetch_finra_for_days(sorted(needed_finra_days), set(eq_syms))

        # Live multi-platform social/video/news scan for today's live split
        crowd_map, _ = fetch_live_social_and_calls()

        def _fetch_live_extra(sp: tuple[str, str, str, str, str]) -> tuple[str, dict]:
            sym, nm, _, _, _ = sp
            cw = crowd_map.get(sym) or {}
            yt = fetch_youtube_finfluencer_signal(sym)
            st = fetch_stocktwits_multichannel(sym)
            nw = fetch_news_social_echo(sym, nm)
            ck = fetch_intraday_session_clock(sym) or {}
            return sym, {
                "reddit_mentions": int(cw.get("mentions") or 0),
                "reddit_buzz_x": float(cw.get("buzz") or 0.0),
                **yt,
                **st,
                **nw,
                "ext_hours_vol_pct": ck.get("ext_hours_vol_pct"),
                "open_to_close_vol_ratio": ck.get("open_to_close_vol_ratio"),
            }

        with ThreadPoolExecutor(max_workers=8) as ex:
            live_extra_by_sym = dict(ex.map(_fetch_live_extra, UNIVERSE_SPECS))

        # Assemble all historical + live episodes
        episodes = []
        for sym, nm, sec_etf, _, arch in UNIVERSE_SPECS:
            ser = ohlcv.get(sym)
            if not ser or sym not in selected_by_sym:
                continue
            live_i = len(ser.days) - 1
            for ix in selected_by_sym[sym]:
                ep = _build_episode_record(
                    ticker=sym,
                    name=nm,
                    sector_etf=sec_etf,
                    archetype=arch,
                    idx=ix,
                    ser=ser,
                    sec_etf_ser=ohlcv.get(sec_etf),
                    spy_ser=spy_ser,
                    spy_idx_by_day=spy_idx_by_day,
                    wiki_map=wiki_by_sym.get(sym) or {},
                    sec_bundle=sec_by_sym.get(sym),
                    finra_by_day=finra_by_day,
                    cboe_keys=cboe_keys,
                    cboe_map=cboe_map,
                    tff_keys=tff_keys,
                    tff_map=tff_map,
                    max_outcome_day=max_outcome_day,
                    live_social_extra=live_extra_by_sym.get(sym) if ix == live_i else None,
                )
                if ep:
                    episodes.append(ep)

    episodes.sort(key=lambda r: (r["as_of"], r["ticker"]))
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write SFT JSONL splits (`sft_train.jsonl`, `sft_val.jsonl`, `sft_test.jsonl`, `sft_live.jsonl`)
    by_split: dict[str, list[dict]] = {"train": [], "val": [], "test": [], "live": []}
    dpo_rows: list[dict] = []

    for ep in episodes:
        user_prompt = format_episode_user_prompt(ep)
        chosen_json = format_episode_assistant_json(ep)
        sft_item = {
            "messages": [
                {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
                {"role": "assistant", "content": chosen_json},
            ],
            "metadata": {
                "id": ep["episode_id"],
                "as_of": ep["as_of"],
                "ticker": ep["ticker"],
                "split": ep["split"],
                "task": "social_news_vs_broker_classification",
                "primary_actor": ep["primary_actor"],
                "driver_regime": ep["driver_regime"],
                "execution_policy": ep["execution_policy"],
                "social_news_bad_data_score": ep["social_news_bad_data_score"],
                "broker_real_data_score": ep["broker_real_data_score"],
                "ground_truth_outcome": {
                    "fwd_excess_vs_spy_1d_pct": ep["fwd_excess_vs_spy_1d_pct"],
                    "fwd_excess_vs_spy_5d_pct": ep["fwd_excess_vs_spy_5d_pct"],
                    "fwd_excess_vs_spy_20d_pct": ep["fwd_excess_vs_spy_20d_pct"],
                    "fwd_max_drawdown_20d_pct": ep["fwd_max_drawdown_20d_pct"],
                    "trap_materialized_20d": ep["trap_materialized_20d"],
                },
            },
        }
        by_split[ep["split"]].append(sft_item)

        # Build contrastive DPO pair for decisive non-ambiguous episodes in train & val
        if ep["split"] in ("train", "val") and ep["primary_actor"] in ("RETAIL_NEWS_SOCIAL", "BROKER_REAL_DATA"):
            dpo_rows.append(
                {
                    "prompt": [
                        {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    "chosen": [{"role": "assistant", "content": chosen_json}],
                    "rejected": [{"role": "assistant", "content": format_naive_retail_rejected_json(ep)}],
                    "metadata": {
                        "id": f"dpo_{ep['episode_id']}",
                        "split": ep["split"],
                        "ticker": ep["ticker"],
                        "as_of": ep["as_of"],
                        "primary_actor": ep["primary_actor"],
                        "driver_regime": ep["driver_regime"],
                        "fwd_excess_vs_spy_20d_pct": ep["fwd_excess_vs_spy_20d_pct"],
                    },
                }
            )

    for sp_name, rows in by_split.items():
        with (out_dir / f"sft_{sp_name}.jsonl").open("w", encoding="utf-8") as fh:
            for item in rows:
                fh.write(json.dumps(item) + "\n")

    with (out_dir / "dpo_preferences.jsonl").open("w", encoding="utf-8") as fh:
        for item in dpo_rows:
            fh.write(json.dumps(item) + "\n")

    # 2. Write tabular CSV of all numeric features & ground-truth outcomes
    with (out_dir / "episodes_features_outcomes.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for ep in episodes:
            w.writerow({k: ep.get(k, "") for k in CSV_COLUMNS})

    # 3. Compute empirical statistics across splits, actors, and regimes
    actor_stats = {
        act: _summarize_outcomes([e for e in episodes if e["primary_actor"] == act])
        for act in ("RETAIL_NEWS_SOCIAL", "BROKER_REAL_DATA", "MIXED_CONTESTED")
    }
    test_actor_stats = {
        act: _summarize_outcomes([e for e in episodes if e["split"] == "test" and e["primary_actor"] == act])
        for act in ("RETAIL_NEWS_SOCIAL", "BROKER_REAL_DATA", "MIXED_CONTESTED")
    }
    regime_keys = sorted({e["driver_regime"] for e in episodes})
    regime_stats = {reg: _summarize_outcomes([e for e in episodes if e["driver_regime"] == reg]) for reg in regime_keys}

    stats = {
        "generated_at_as_of": as_of_day,
        "synthetic": synthetic,
        "total_episodes": len(episodes),
        "unique_tickers": len({e["ticker"] for e in episodes}),
        "sft_splits": {k: len(v) for k, v in by_split.items()},
        "dpo_preference_pairs": len(dpo_rows),
        "temporal_purge_policy": {
            "train": f"2020-03-01 .. {TRAIN_END}",
            "purge_gap_1": f"2024-06-01 .. 2024-06-30 (>20 trading days purged)",
            "val": f"{VAL_START} .. {VAL_END}",
            "purge_gap_2": f"2025-11-01 .. 2025-11-30 (>20 trading days purged)",
            "test": f"{TEST_START} .. 20 trading days before {as_of_day}",
            "live": f"latest un-settled window up to {as_of_day} with live Reddit + YouTube + StockTwits/X + News enrichment",
        },
        "outcomes_by_primary_actor_all_settled": actor_stats,
        "outcomes_by_primary_actor_heldout_test": test_actor_stats,
        "outcomes_by_driver_regime_all_settled": regime_stats,
    }
    (out_dir / "dataset_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stats
