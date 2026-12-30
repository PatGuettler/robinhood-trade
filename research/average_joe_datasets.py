"""
Modular "Average Joe vs. Real Stock Broker" Review Datasets Builder (`llm_training/datasets/`).

Builds six focused, schema-validated, zero-lookahead datasets designed for another
autonomous agent (or quant researcher) to review, audit, and train LLMs on the
microstructure, leverage, behavioral, calendar, and macro fingerprints of
non-professional retail traders versus institutional brokers:

  Dataset 01: `01_finra_pfof_wholesaler_vs_ats_darkpool.{csv,jsonl}`
      Official FINRA OTC Transparency weekly venue filings (`api.finra.org`)
      separating Big-5 Retail PFOF Wholesalers (Citadel, Virtu, Jane Street,
      Susquehanna G1, Two Sigma, HRT) from Institutional ATS Dark Pools (UBS ATS,
      JPM-X, Morgan Stanley Pool, Sigma X2, IntelligentCross, Barclays, Liquidnet),
      strictly aligned by `initialPublishedDate <= decision_date`.

  Dataset 02: `02_single_stock_2x_leveraged_etf_fever.{csv,jsonl}`
      Daily retail leverage-chasing & volatility-decay drag across 9 Single-Stock /
      Sector 2x-3x Daily-Reset ETF pairs (`NVDL/NVDA`, `TSLL/TSLA`, `MSTU/MSTR`,
      `CONL/COIN`, `PLTU/PLTR`, `AMDL/AMD`, `AAPU/AAPL`, `SOXL/SMH`, `TQQQ/QQQ`).

  Dataset 03: `03_behavioral_traps_splits_confusion_bagholders.{csv,jsonl}`
      Historical 2020-2026 episodes of 4 signature "Average Joe" mistakes:
      (a) Cosmetic forward stock-split chases & distressed reverse-split dip-buying,
      (b) Wrong-ticker / lookalike confusion spikes (`SIGL`, `AMCX/AMC`, `GMED/GME`,
          `APLE/AAPL`, `HERZ`),
      (c) Earnings headline gap-ups sold all day by brokers (`CLV <= -0.45`) on weak
          SEC XBRL margins/dilution,
      (d) Averaging down into `-60%..-95%` broken losers & bagholder break-even walls.

  Dataset 04: `04_calendar_clock_payday_monday_rhythms.{csv,jsonl}`
      Household calendar & intraday session-clock footprints: Monday 9:30 AM weekend
      finfluencer backlogs, 1st/15th payday surges, Friday 0DTE/weekly option expiry
      rushes, Feb-Apr IRS tax-refund speculation, Dec tax-loss / Jan junk rebounds,
      and 7-bucket 5-minute intraday volume clocks (including NY 12:00-13:30 lunch).

  Dataset 05: `05_macro_retail_margin_debt_vs_pro_hedging.{csv,jsonl}`
      Monthly 1998-2026 (`330+` months) FINRA Customer Margin Debt & Free Credit Cash
      Balances (`+25d` publication lag) joined with CBOE `VIX9D/VIX` & `SKEW` and
      CFTC Micro E-Mini Retail vs. Full-Size E-Mini Broker/Asset-Manager positioning.

  Dataset 06: `06_agent_review_cases_and_sft.jsonl`
      High-contrast SFT & agent-audit case prompts across Datasets 01-05 with
      explicit `visible_as_of` causality proofs and ground-truth forward outcomes.
"""

from __future__ import annotations

import csv
import io
import json
import math
import random
import xml.etree.ElementTree as ET_XML
import zipfile
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path

import requests

from fund import data as fund_data
from research import feeds as F
from research.social_vs_broker_dataset import (
    AGENT_SYSTEM_PROMPT,
    UNIVERSE_SPECS,
    UA_SEC,
    UA_WEB,
    fetch_cboe_options_regime_history,
    fetch_cftc_tff_history,
    fetch_finra_for_days,
    fetch_sec_company_bundle,
    fetch_sec_ticker_to_cik,
    fetch_wikimedia_causal_z,
    lookup_pit_dict,
    point_in_time_sec_snapshot,
)

PFOF_WHOLESALER_KEYWORDS = (
    "CITADEL SECURITIES",
    "VIRTU AMERICAS",
    "G1 EXECUTION",
    "JANE STREET",
    "TWO SIGMA SECURITIES",
    "HRT FINANCIAL",
)

LEVERAGED_ETF_PAIRS: list[tuple[str, str, float, str]] = [
    ("NVDL", "NVDA", 2.0, "GraniteShares 2x Long NVDA Daily ETF"),
    ("TSLL", "TSLA", 2.0, "Direxion Daily TSLA Bull 2X Shares"),
    ("MSTU", "MSTR", 2.0, "T-Rex 2X Long MSTR Daily Target ETF"),
    ("CONL", "COIN", 2.0, "GraniteShares 2x Long COIN Daily ETF"),
    ("PLTU", "PLTR", 2.0, "Direxion Daily PLTR Bull 2X Shares"),
    ("AMDL", "AMD", 2.0, "GraniteShares 2x Long AMD Daily ETF"),
    ("AAPU", "AAPL", 2.0, "Direxion Daily AAPL Bull 2X Shares"),
    ("SOXL", "SMH", 3.0, "Direxion Daily Semiconductor Bull 3X"),
    ("TQQQ", "QQQ", 3.0, "ProShares UltraPro QQQ 3X"),
]

LOOKALIKE_CONFUSION_PAIRS: list[tuple[str, str, str]] = [
    ("SIGL", "Signal Messenger / Elon 'Use Signal' tweet confusion", "SPY"),
    ("AMCX", "AMC Networks confused with AMC Entertainment meme rallies", "AMC"),
    ("GMED", "Globus Medical ticker-prefix collision during GME surges", "GME"),
    ("APLE", "Apple Hospitality REIT ticker-name confusion with AAPL", "AAPL"),
    ("HERZ", "Herzfeld Caribbean Basin (former CUBA ticker) headline confusion", "SPY"),
]


def _write_csv_and_jsonl(out_dir: Path, stem: str, cols: list[str], rows: list[dict]) -> dict:
    csv_p = out_dir / f"{stem}.csv"
    jsonl_p = out_dir / f"{stem}.jsonl"
    with csv_p.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in cols})
    with jsonl_p.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return {"csv": f"{stem}.csv", "jsonl": f"{stem}.jsonl", "rows": len(rows), "columns": cols}


def _fwd_vs_spy(
    ser: F.OHLCVSeries,
    idx: int,
    spy_ser: F.OHLCVSeries,
    spy_idx_by_day: dict[str, int],
) -> tuple[float | None, float | None, float | None]:
    day = ser.days[idx]
    sp_i = spy_idx_by_day.get(day)
    if sp_i is None or idx + 20 >= len(ser.close) or sp_i + 20 >= len(spy_ser.close):
        return None, None, None
    entry = ser.open[idx + 1] if ser.open[idx + 1] > 0 else ser.close[idx]
    sp_entry = spy_ser.open[sp_i + 1] if spy_ser.open[sp_i + 1] > 0 else spy_ser.close[sp_i]
    if entry <= 0 or sp_entry <= 0:
        return None, None, None
    r5 = (ser.close[idx + 5] / entry - 1.0) * 100.0 - 0.10
    r20 = (ser.close[idx + 20] / entry - 1.0) * 100.0 - 0.10
    sr5 = (spy_ser.close[sp_i + 5] / sp_entry - 1.0) * 100.0
    sr20 = (spy_ser.close[sp_i + 20] / sp_entry - 1.0) * 100.0
    peak = entry
    worst_dd = 0.0
    for k in range(idx + 1, idx + 21):
        peak = max(peak, ser.high[k])
        if peak > 0:
            worst_dd = min(worst_dd, (ser.low[k] / peak - 1.0) * 100.0)
    return round(r5 - sr5, 2), round(r20 - sr20, 2), round(worst_dd, 2)


# ── Dataset 01: FINRA OTC PFOF Retail Wholesaler vs. Institutional ATS Dark Pool ──

def _fetch_finra_otc_venue_symbol(sym: str, since_week: str = "2025-01-01") -> list[dict]:
    payload = {
        "fields": [
            "issueSymbolIdentifier",
            "weekStartDate",
            "initialPublishedDate",
            "summaryTypeCode",
            "marketParticipantName",
            "totalWeeklyShareQuantity",
            "totalWeeklyTradeCount",
        ],
        "compareFilters": [
            {"compareType": "EQUAL", "fieldName": "issueSymbolIdentifier", "fieldValue": sym},
            {"compareType": "GREATER", "fieldName": "weekStartDate", "fieldValue": since_week},
        ],
        "limit": 2500,
    }
    try:
        r = requests.post(
            "https://api.finra.org/data/group/otcMarket/name/weeklySummary",
            json=payload,
            headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json", "Accept": "application/json"},
            timeout=15,
        )
        if r.status_code != 200:
            return []
        rows = r.json()
        return rows if isinstance(rows, list) else []
    except Exception:
        return []


def build_dataset_01_finra_venues(
    ohlcv: dict[str, F.OHLCVSeries],
    spy_ser: F.OHLCVSeries,
    spy_idx_by_day: dict[str, int],
) -> list[dict]:
    syms = [s[0] for s in UNIVERSE_SPECS]
    arch_by_sym = {s[0]: s[4] for s in UNIVERSE_SPECS}
    with ThreadPoolExecutor(max_workers=6) as ex:
        raw_by_sym = dict(ex.map(lambda s: (s, _fetch_finra_otc_venue_symbol(s, "2025-03-01")), syms))

    records: list[dict] = []
    for sym in syms:
        ser = ohlcv.get(sym)
        raw = raw_by_sym.get(sym) or []
        if not ser or not raw:
            continue
        by_week: dict[str, list[dict]] = {}
        for r in raw:
            wk = str(r.get("weekStartDate") or "")[:10]
            if len(wk) == 10:
                by_week.setdefault(wk, []).append(r)

        # Sample every 3rd published week per ticker to keep rows non-overlapping on 20d outcomes
        weeks_sorted = sorted(by_week)
        for wk in weeks_sorted[::3] + ([weeks_sorted[-1]] if weeks_sorted and weeks_sorted[-1] not in weeks_sorted[::3] else []):
            wrows = by_week[wk]
            pub_dates = [str(x.get("initialPublishedDate") or "")[:10] for x in wrows if x.get("initialPublishedDate")]
            # Enforce FINRA regulatory publication lag (~21-28d); fallback to weekStartDate + 28d if missing
            vis_day = max(pub_dates) if pub_dates and len(max(pub_dates)) == 10 else (date.fromisoformat(wk) + timedelta(days=28)).isoformat()
            # Decision date is the first trading day ON OR AFTER `vis_day` (strictly causal!)
            d_idx = bisect_right(ser.days, vis_day) - 1
            if d_idx < 0 or ser.days[d_idx] < vis_day:
                d_idx += 1
            if d_idx >= len(ser.days):
                continue
            decision_day = ser.days[d_idx]

            ats_sh = ats_tr = otc_sh = otc_tr = pfof_sh = pfof_tr = 0.0
            top_pfof = ("none", 0.0)
            top_ats = ("none", 0.0)
            for x in wrows:
                stc = str(x.get("summaryTypeCode") or "")
                mp = str(x.get("marketParticipantName") or "").strip()
                sh = float(x.get("totalWeeklyShareQuantity") or 0.0)
                tr = float(x.get("totalWeeklyTradeCount") or 0.0)
                if stc == "ATS_W_SMBL":
                    ats_sh += sh
                    ats_tr += tr
                elif stc == "OTC_W_SMBL":
                    otc_sh += sh
                    otc_tr += tr
                elif stc == "OTC_W_SMBL_FIRM":
                    mp_up = mp.upper()
                    if any(k in mp_up for k in PFOF_WHOLESALER_KEYWORDS):
                        pfof_sh += sh
                        pfof_tr += tr
                        if sh > top_pfof[1]:
                            top_pfof = (mp, sh)
                elif stc == "ATS_W_SMBL_FIRM":
                    if sh > top_ats[1]:
                        top_ats = (mp, sh)

            tot = ats_sh + otc_sh
            if tot < 10_000:
                continue
            non_ats_pct = otc_sh / tot * 100.0
            ats_pct = ats_sh / tot * 100.0
            pfof_pct = pfof_sh / tot * 100.0
            pfof_to_ats = pfof_sh / max(1.0, ats_sh)
            pfof_avg_sz = pfof_sh / max(1.0, pfof_tr) if pfof_tr > 0 else (otc_sh / max(1.0, otc_tr))
            ats_avg_sz = ats_sh / max(1.0, ats_tr) if ats_tr > 0 else 0.0

            if pfof_to_ats >= 1.8 or pfof_pct >= 45.0:
                verdict = "PFOF_RETAIL_WHOLESALER_DOMINATED"
            elif ats_pct >= 34.0 and pfof_to_ats <= 0.85:
                verdict = "INSTITUTIONAL_ATS_DARKPOOL_LED"
            else:
                verdict = "BALANCED_OFF_EXCHANGE_VENUES"

            ex5, ex20, dd20 = _fwd_vs_spy(ser, d_idx, spy_ser, spy_idx_by_day)
            records.append(
                {
                    "record_id": f"venue_{sym}_{wk}",
                    "ticker": sym,
                    "archetype": arch_by_sym.get(sym, "other"),
                    "week_start_date": wk,
                    "visible_as_of": vis_day,
                    "decision_date": decision_day,
                    "total_off_exchange_shares": int(round(tot)),
                    "non_ats_otc_pct": round(non_ats_pct, 2),
                    "inst_ats_darkpool_pct": round(ats_pct, 2),
                    "big5_pfof_wholesaler_pct": round(pfof_pct, 2),
                    "pfof_to_ats_ratio": round(pfof_to_ats, 3),
                    "pfof_avg_trade_size_shares": round(pfof_avg_sz, 1),
                    "ats_avg_trade_size_shares": round(ats_avg_sz, 1),
                    "top_pfof_wholesaler": top_pfof[0],
                    "top_inst_ats_darkpool": top_ats[0],
                    "venue_actor_verdict": verdict,
                    "fwd_excess_vs_spy_5d_pct": ex5,
                    "fwd_excess_vs_spy_20d_pct": ex20,
                    "fwd_max_drawdown_20d_pct": dd20,
                }
            )
    records.sort(key=lambda r: (r["decision_date"], r["ticker"]))
    return records


DS01_COLS = [
    "record_id", "ticker", "archetype", "week_start_date", "visible_as_of", "decision_date",
    "total_off_exchange_shares", "non_ats_otc_pct", "inst_ats_darkpool_pct",
    "big5_pfof_wholesaler_pct", "pfof_to_ats_ratio",
    "pfof_avg_trade_size_shares", "ats_avg_trade_size_shares",
    "top_pfof_wholesaler", "top_inst_ats_darkpool", "venue_actor_verdict",
    "fwd_excess_vs_spy_5d_pct", "fwd_excess_vs_spy_20d_pct", "fwd_max_drawdown_20d_pct",
]


# ── Dataset 02: Single-Stock & Sector 2x/3x Leveraged Retail ETF Fever ───────

def build_dataset_02_leveraged_etf_fever(
    ohlcv: dict[str, F.OHLCVSeries],
    spy_ser: F.OHLCVSeries,
    spy_idx_by_day: dict[str, int],
) -> list[dict]:
    records: list[dict] = []
    for etf_sym, und_sym, mult, desc in LEVERAGED_ETF_PAIRS:
        e_ser = ohlcv.get(etf_sym)
        u_ser = ohlcv.get(und_sym)
        if not e_ser or not u_ser or len(e_ser.days) < 85:
            continue
        u_idx = {d: i for i, d in enumerate(u_ser.days)}
        ratios_hist: list[float] = []
        last_picked = -30

        for ei, d in enumerate(e_ser.days):
            ui = u_idx.get(d)
            if ui is None or ui < 20 or ei < 20:
                continue
            e_dvol = e_ser.close[ei] * e_ser.volume[ei]
            u_dvol = u_ser.close[ui] * u_ser.volume[ui]
            if u_dvol <= 1e6:
                continue
            ratio_pct = (e_dvol / u_dvol) * 100.0
            if len(ratios_hist) >= 30:
                win = ratios_hist[-60:]
                mu = sum(win) / len(win)
                sd = math.sqrt(sum((x - mu) ** 2 for x in win) / max(1, len(win) - 1)) or 0.5
                z_fev = max(-4.0, min(10.0, (ratio_pct - mu) / sd))
            else:
                z_fev = 0.0
            ratios_hist.append(ratio_pct)

            if len(ratios_hist) < 40 or (ei - last_picked) < 12:
                continue

            u_ret1 = (u_ser.close[ui] / u_ser.close[ui - 1] - 1.0) * 100.0
            u_ret5 = (u_ser.close[ui] / u_ser.close[ui - 5] - 1.0) * 100.0
            e_gap = (e_ser.open[ei] / e_ser.close[ei - 1] - 1.0) * 100.0 if e_ser.close[ei - 1] > 0 else 0.0
            e_rng = e_ser.high[ei] - e_ser.low[ei]
            e_clv = (((e_ser.close[ei] - e_ser.low[ei]) - (e_ser.high[ei] - e_ser.close[ei])) / e_rng) if e_rng > 1e-9 else 0.0

            # Sample notable retail leverage spikes, flushes, and institutional underlying-led days
            is_euphoria = z_fev >= 1.6 and u_ret5 >= 3.0
            is_flush = z_fev >= 1.5 and u_ret5 <= -5.0
            is_inst_quiet = z_fev <= -0.6 and u_ret5 >= 2.5 and e_clv >= 0.2
            if not (is_euphoria or is_flush or is_inst_quiet or ei == len(e_ser.days) - 1):
                continue

            last_picked = ei
            if is_euphoria:
                reg = "RETAIL_2X_EUPHORIA_CHASE"
            elif is_flush:
                reg = "RETAIL_2X_CAPITULATION_FLUSH"
            elif is_inst_quiet:
                reg = "INSTITUTIONAL_UNDERLYING_LED"
            else:
                reg = "NORMAL_LEVERAGE_BASELINE"

            ex5, ex20, dd20 = _fwd_vs_spy(u_ser, ui, spy_ser, spy_idx_by_day)
            vol_drag_20 = None
            if ei + 20 < len(e_ser.close) and ui + 20 < len(u_ser.close):
                e20 = (e_ser.close[ei + 20] / e_ser.close[ei] - 1.0) * 100.0
                u20 = (u_ser.close[ui + 20] / u_ser.close[ui] - 1.0) * 100.0
                vol_drag_20 = round(e20 - mult * u20, 2)

            records.append(
                {
                    "record_id": f"lev_{etf_sym}_{d}",
                    "visible_as_of": d,
                    "decision_date": d,
                    "leveraged_etf": etf_sym,
                    "underlying_ticker": und_sym,
                    "leverage_multiple": mult,
                    "etf_description": desc,
                    "underlying_close": round(u_ser.close[ui], 2),
                    "underlying_ret_1d_pct": round(u_ret1, 2),
                    "underlying_ret_5d_pct": round(u_ret5, 2),
                    "etf_dollar_vol_m": round(e_dvol / 1e6, 2),
                    "underlying_dollar_vol_m": round(u_dvol / 1e6, 2),
                    "etf_to_underlying_dvol_pct": round(ratio_pct, 2),
                    "etf_fever_z_60d": round(z_fev, 2),
                    "etf_overnight_gap_pct": round(e_gap, 2),
                    "etf_clv_1d": round(e_clv, 3),
                    "retail_leverage_regime": reg,
                    "fwd_underlying_excess_vs_spy_5d_pct": ex5,
                    "fwd_underlying_excess_vs_spy_20d_pct": ex20,
                    "fwd_underlying_max_dd_20d_pct": dd20,
                    "fwd_etf_volatility_drag_20d_pct": vol_drag_20,
                }
            )
    records.sort(key=lambda r: (r["decision_date"], r["leveraged_etf"]))
    return records


DS02_COLS = [
    "record_id", "visible_as_of", "decision_date", "leveraged_etf", "underlying_ticker",
    "leverage_multiple", "etf_description", "underlying_close",
    "underlying_ret_1d_pct", "underlying_ret_5d_pct",
    "etf_dollar_vol_m", "underlying_dollar_vol_m", "etf_to_underlying_dvol_pct",
    "etf_fever_z_60d", "etf_overnight_gap_pct", "etf_clv_1d", "retail_leverage_regime",
    "fwd_underlying_excess_vs_spy_5d_pct", "fwd_underlying_excess_vs_spy_20d_pct",
    "fwd_underlying_max_dd_20d_pct", "fwd_etf_volatility_drag_20d_pct",
]


# ── Dataset 03: Behavioral Traps (Splits, Ticker Confusion, Headline Fade, Bagholders) ──

def _fetch_yahoo_splits(sym: str) -> list[dict]:
    try:
        r = requests.get(
            f"https://query2.finance.yahoo.com/v8/finance/chart/{sym}?range=10y&interval=1d&events=splits",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=9,
        )
        if r.status_code != 200:
            return []
        res = ((r.json().get("chart") or {}).get("result") or [{}])[0]
        splits = list(((res.get("events") or {}).get("splits") or {}).values())
        out = []
        for s in splits:
            ts = s.get("date")
            num = float(s.get("numerator") or 0)
            den = float(s.get("denominator") or 1)
            if ts and num > 0 and den > 0:
                d_iso = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
                if d_iso >= "2020-01-01":
                    out.append({"day": d_iso, "ratio_num": num, "ratio_den": den, "split_ratio": str(s.get("splitRatio") or f"{num}:{den}")})
        return out
    except Exception:
        return []


def build_dataset_03_behavioral_traps(
    ohlcv: dict[str, F.OHLCVSeries],
    spy_ser: F.OHLCVSeries,
    spy_idx_by_day: dict[str, int],
    sec_by_sym: dict[str, dict],
) -> list[dict]:
    records: list[dict] = []
    split_syms = [s[0] for s in UNIVERSE_SPECS] + [p[0] for p in LEVERAGED_ETF_PAIRS] + ["HERZ"]
    with ThreadPoolExecutor(max_workers=8) as ex:
        splits_by_sym = dict(ex.map(lambda s: (s, _fetch_yahoo_splits(s)), sorted(set(split_syms))))

    # 3A. Forward Cosmetic Splits vs. Distressed Reverse Splits
    for sym, sp_list in splits_by_sym.items():
        ser = ohlcv.get(sym)
        if not ser or not sp_list:
            continue
        for sp in sp_list:
            idx = bisect_right(ser.days, sp["day"]) - 1
            if idx < 20 or idx >= len(ser.days):
                continue
            d = ser.days[idx]
            is_reverse = sp["ratio_num"] < sp["ratio_den"]
            ret5 = (ser.close[idx] / ser.close[idx - 5] - 1.0) * 100.0
            vol20 = sum(ser.volume[idx - 20 : idx]) / 20.0
            vol_r = ser.volume[idx] / vol20 if vol20 > 0 else 1.0
            hi_252 = max(ser.high[max(0, idx - 252) : idx + 1])
            dd_from_high = (ser.close[idx] / hi_252 - 1.0) * 100.0 if hi_252 > 0 else 0.0
            ex5, ex20, dd20 = _fwd_vs_spy(ser, idx, spy_ser, spy_idx_by_day)
            records.append(
                {
                    "record_id": f"split_{sym}_{d}",
                    "visible_as_of": d,
                    "decision_date": d,
                    "ticker": sym,
                    "behavioral_trap_type": "REVERSE_SPLIT_DISTRESSED_DIP_BUY" if is_reverse else "FORWARD_SPLIT_COSMETIC_CHASE",
                    "detail": f"Split {sp['split_ratio']} effective {sp['day']} ({'distressed compliance/decay reverse split' if is_reverse else 'cosmetic nominal share-price reduction'})",
                    "close_px": round(ser.close[idx], 2),
                    "ret_1d_pct": round((ser.close[idx] / ser.close[idx - 1] - 1.0) * 100.0, 2),
                    "ret_5d_pct": round(ret5, 2),
                    "overnight_gap_pct": round((ser.open[idx] / ser.close[idx - 1] - 1.0) * 100.0, 2),
                    "vol_ratio_20d": round(vol_r, 2),
                    "clv_1d": 0.0,
                    "drawdown_from_252d_high_pct": round(dd_from_high, 1),
                    "has_sec_8k_3d": point_in_time_sec_snapshot(sec_by_sym.get(sym), d)["has_8k_or_10q_catalyst_3d"],
                    "fwd_excess_vs_spy_5d_pct": ex5,
                    "fwd_excess_vs_spy_20d_pct": ex20,
                    "fwd_max_drawdown_20d_pct": dd20,
                }
            )

    # 3B. Wrong-Ticker / Name-Confusion Spikes
    for look_sym, reason_desc, ref_sym in LOOKALIKE_CONFUSION_PAIRS:
        ser = ohlcv.get(look_sym)
        if not ser or len(ser.days) < 60:
            continue
        last_i = -30
        for i in range(30, len(ser.days)):
            d = ser.days[i]
            if d < "2020-03-01" or (i - last_i) < 20:
                continue
            ret1 = (ser.close[i] / ser.close[i - 1] - 1.0) * 100.0
            vol20 = sum(ser.volume[i - 20 : i]) / 20.0
            vol_r = ser.volume[i] / vol20 if vol20 > 0 else 1.0
            if ret1 >= 8.0 and vol_r >= 3.0:
                sec_pit = point_in_time_sec_snapshot(sec_by_sym.get(look_sym), d)
                if not sec_pit["has_8k_or_10q_catalyst_3d"]:
                    last_i = i
                    rng = ser.high[i] - ser.low[i]
                    clv = (((ser.close[i] - ser.low[i]) - (ser.high[i] - ser.close[i])) / rng) if rng > 1e-9 else 0.0
                    hi_252 = max(ser.high[max(0, i - 252) : i + 1])
                    ex5, ex20, dd20 = _fwd_vs_spy(ser, i, spy_ser, spy_idx_by_day)
                    records.append(
                        {
                            "record_id": f"confuse_{look_sym}_{d}",
                            "visible_as_of": d,
                            "decision_date": d,
                            "ticker": look_sym,
                            "behavioral_trap_type": "WRONG_TICKER_NAME_CONFUSION",
                            "detail": f"{reason_desc} (unfiled {vol_r:.1f}x volume spike vs {ref_sym})",
                            "close_px": round(ser.close[i], 2),
                            "ret_1d_pct": round(ret1, 2),
                            "ret_5d_pct": round((ser.close[i] / ser.close[max(0, i - 5)] - 1.0) * 100.0, 2),
                            "overnight_gap_pct": round((ser.open[i] / ser.close[i - 1] - 1.0) * 100.0, 2),
                            "vol_ratio_20d": round(vol_r, 2),
                            "clv_1d": round(clv, 3),
                            "drawdown_from_252d_high_pct": round((ser.close[i] / hi_252 - 1.0) * 100.0, 1) if hi_252 > 0 else 0.0,
                            "has_sec_8k_3d": False,
                            "fwd_excess_vs_spy_5d_pct": ex5,
                            "fwd_excess_vs_spy_20d_pct": ex20,
                            "fwd_max_drawdown_20d_pct": dd20,
                        }
                    )

    # 3C. Earnings Headline Pop Sold by Brokers + Averaging Down into -65%+ Broken Losers
    for sym, _, _, _, arch in UNIVERSE_SPECS:
        ser = ohlcv.get(sym)
        if not ser or len(ser.days) < 260:
            continue
        sec_b = sec_by_sym.get(sym)
        earn_dates = {
            r["filingDate"]
            for r in (sec_b or {}).get("filings") or []
            if r["form"] in ("8-K", "10-Q", "10-K") and ("2.02" in (r.get("items") or "") or r["form"] in ("10-Q", "10-K"))
        }
        last_earn_i = -30
        last_avg_i = -45
        for i in range(255, len(ser.days)):
            d = ser.days[i]
            if d < "2020-03-01":
                continue
            gap = (ser.open[i] / ser.close[i - 1] - 1.0) * 100.0 if ser.close[i - 1] > 0 else 0.0
            rng = ser.high[i] - ser.low[i]
            clv = (((ser.close[i] - ser.low[i]) - (ser.high[i] - ser.close[i])) / rng) if rng > 1e-9 else 0.0
            vol20 = sum(ser.volume[i - 20 : i]) / 20.0
            vol_r = ser.volume[i] / vol20 if vol20 > 0 else 1.0
            hi_252 = max(ser.high[i - 252 : i + 1])
            dd_hi = (ser.close[i] / hi_252 - 1.0) * 100.0 if hi_252 > 0 else 0.0

            # Headline gap-up >= +3.0% on earnings filing day that brokers distribute all day (close < open & CLV <= -0.45)
            if d in earn_dates and gap >= 3.0 and ser.close[i] < ser.open[i] and clv <= -0.45 and (i - last_earn_i) >= 20:
                last_earn_i = i
                ex5, ex20, dd20 = _fwd_vs_spy(ser, i, spy_ser, spy_idx_by_day)
                records.append(
                    {
                        "record_id": f"earnpop_{sym}_{d}",
                        "visible_as_of": d,
                        "decision_date": d,
                        "ticker": sym,
                        "behavioral_trap_type": "EARNINGS_HEADLINE_POP_BROKER_FADE",
                        "detail": f"Opened +{gap:.1f}% on SEC earnings headline then sold all session (CLV={clv:+.2f})",
                        "close_px": round(ser.close[i], 2),
                        "ret_1d_pct": round((ser.close[i] / ser.close[i - 1] - 1.0) * 100.0, 2),
                        "ret_5d_pct": round((ser.close[i] / ser.close[i - 5] - 1.0) * 100.0, 2),
                        "overnight_gap_pct": round(gap, 2),
                        "vol_ratio_20d": round(vol_r, 2),
                        "clv_1d": round(clv, 3),
                        "drawdown_from_252d_high_pct": round(dd_hi, 1),
                        "has_sec_8k_3d": True,
                        "fwd_excess_vs_spy_5d_pct": ex5,
                        "fwd_excess_vs_spy_20d_pct": ex20,
                        "fwd_max_drawdown_20d_pct": dd20,
                    }
                )
            # Retail "it's so cheap!" averaging-down bounce in broken loser (-65%+ off 1-yr high, unfiled volume surge, unprofitable/diluting)
            elif arch == "social_heavy" and dd_hi <= -65.0 and vol_r >= 2.8 and (i - last_avg_i) >= 45:
                sec_pit = point_in_time_sec_snapshot(sec_b, d)
                if not sec_pit["has_8k_or_10q_catalyst_3d"] and sec_pit["profitable_ops"] is not True:
                    last_avg_i = i
                    ex5, ex20, dd20 = _fwd_vs_spy(ser, i, spy_ser, spy_idx_by_day)
                    records.append(
                        {
                            "record_id": f"avgdown_{sym}_{d}",
                            "visible_as_of": d,
                            "decision_date": d,
                            "ticker": sym,
                            "behavioral_trap_type": "AVERAGING_DOWN_BROKEN_LOSER",
                            "detail": f"Down {dd_hi:.1f}% from 52w high with {vol_r:.1f}x unfiled retail dip-buying surge",
                            "close_px": round(ser.close[i], 2),
                            "ret_1d_pct": round((ser.close[i] / ser.close[i - 1] - 1.0) * 100.0, 2),
                            "ret_5d_pct": round((ser.close[i] / ser.close[i - 5] - 1.0) * 100.0, 2),
                            "overnight_gap_pct": round(gap, 2),
                            "vol_ratio_20d": round(vol_r, 2),
                            "clv_1d": round(clv, 3),
                            "drawdown_from_252d_high_pct": round(dd_hi, 1),
                            "has_sec_8k_3d": False,
                            "fwd_excess_vs_spy_5d_pct": ex5,
                            "fwd_excess_vs_spy_20d_pct": ex20,
                            "fwd_max_drawdown_20d_pct": dd20,
                        }
                    )

    records.sort(key=lambda r: (r["decision_date"], r["ticker"]))
    return records


DS03_COLS = [
    "record_id", "visible_as_of", "decision_date", "ticker", "behavioral_trap_type", "detail",
    "close_px", "ret_1d_pct", "ret_5d_pct", "overnight_gap_pct", "vol_ratio_20d", "clv_1d",
    "drawdown_from_252d_high_pct", "has_sec_8k_3d",
    "fwd_excess_vs_spy_5d_pct", "fwd_excess_vs_spy_20d_pct", "fwd_max_drawdown_20d_pct",
]


# ── Dataset 04: Calendar, Payday, Monday Weekend-Backlog & 7-Bucket Intraday Clock ──

def _fetch_7bucket_session_clock(sym: str) -> dict:
    """Splits 5-minute Yahoo bars (with pre/post) into 7 household vs. institutional clock buckets."""
    empty = {
        "pre_market_pct": None,
        "open_30m_pct": None,
        "ny_lunch_12_1330_pct": None,
        "close_30m_moc_pct": None,
        "after_hours_pct": None,
    }
    try:
        r = requests.get(
            f"https://query2.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=5m&includePrePost=true",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=9,
        )
        if r.status_code != 200:
            return empty
        res = ((r.json().get("chart") or {}).get("result") or [{}])[0]
        ts_list = res.get("timestamp") or []
        vols = (((res.get("indicators") or {}).get("quote") or [{}])[0]).get("volume") or []
        if not ts_list or not vols:
            return empty
        buckets = {"pre": 0.0, "open30": 0.0, "lunch": 0.0, "close30": 0.0, "after": 0.0, "tot": 0.0}
        for ts, v in zip(ts_list, vols):
            if not v or v <= 0:
                continue
            dt = datetime.fromtimestamp(int(ts), tz=fund_data.ET)
            tm = dt.time()
            buckets["tot"] += float(v)
            if tm < dtime(9, 30):
                buckets["pre"] += float(v)
            elif tm < dtime(10, 0):
                buckets["open30"] += float(v)
            elif dtime(12, 0) <= tm < dtime(13, 30):
                buckets["lunch"] += float(v)
            elif dtime(15, 30) <= tm < dtime(16, 0):
                buckets["close30"] += float(v)
            elif tm >= dtime(16, 0):
                buckets["after"] += float(v)
        tot = buckets["tot"]
        if tot <= 0:
            return empty
        return {
            "pre_market_pct": round(buckets["pre"] / tot * 100.0, 2),
            "open_30m_pct": round(buckets["open30"] / tot * 100.0, 2),
            "ny_lunch_12_1330_pct": round(buckets["lunch"] / tot * 100.0, 2),
            "close_30m_moc_pct": round(buckets["close30"] / tot * 100.0, 2),
            "after_hours_pct": round(buckets["after"] / tot * 100.0, 2),
        }
    except Exception:
        return empty


def _calendar_window_tags(d_obj: date) -> list[str]:
    tags: list[str] = []
    if d_obj.weekday() == 0:
        tags.append("MONDAY_WEEKEND_BACKLOG")
    if d_obj.weekday() == 4:
        tags.append("FRIDAY_WEEKLY_OPTION_EXPIRY")
    if d_obj.day in (1, 2, 3, 15, 16, 17):
        tags.append("HOUSEHOLD_PAYDAY_WINDOW")
    if (d_obj.month == 2 and d_obj.day >= 15) or d_obj.month == 3 or (d_obj.month == 4 and d_obj.day <= 15):
        tags.append("IRS_TAX_REFUND_SEASON")
    if d_obj.month == 12 and d_obj.day >= 15:
        tags.append("DEC_RETAIL_TAX_LOSS_WINDOW")
    if d_obj.month == 1 and d_obj.day <= 15:
        tags.append("JAN_JUNK_REBOUND_WINDOW")
    return tags


def build_dataset_04_calendar_clock(
    ohlcv: dict[str, F.OHLCVSeries],
    spy_ser: F.OHLCVSeries,
    spy_idx_by_day: dict[str, int],
    wiki_by_sym: dict[str, dict[str, tuple[int, float]]],
) -> list[dict]:
    syms = [s[0] for s in UNIVERSE_SPECS]
    arch_by_sym = {s[0]: s[4] for s in UNIVERSE_SPECS}
    with ThreadPoolExecutor(max_workers=8) as ex:
        clock_by_sym = dict(ex.map(lambda s: (s, _fetch_7bucket_session_clock(s)), syms))

    records: list[dict] = []
    for sym in syms:
        ser = ohlcv.get(sym)
        if not ser or len(ser.days) < 100:
            continue
        wmap = wiki_by_sym.get(sym) or {}
        last_i = -25
        for i in range(60, len(ser.days)):
            d = ser.days[i]
            if d < "2020-03-01":
                continue
            d_obj = date.fromisoformat(d)
            tags = _calendar_window_tags(d_obj)
            gap = (ser.open[i] / ser.close[i - 1] - 1.0) * 100.0 if ser.close[i - 1] > 0 else 0.0
            vol20 = sum(ser.volume[i - 20 : i]) / 20.0
            vol_r = ser.volume[i] / vol20 if vol20 > 0 else 1.0
            rng = ser.high[i] - ser.low[i]
            clv = (((ser.close[i] - ser.low[i]) - (ser.high[i] - ser.close[i])) / rng) if rng > 1e-9 else 0.0
            wz = wmap.get(d, (0, 0.0))[1]
            is_live_last = i == len(ser.days) - 1

            # Monday morning weekend-backlog gap surge OR payday/refund/January retail surge OR live session clock profile
            is_mon_rush = d_obj.weekday() == 0 and gap >= 2.8 and vol_r >= 2.0 and (wz >= 1.2 or arch_by_sym[sym] == "social_heavy")
            is_seasonal_surge = bool(tags) and vol_r >= 2.8 and abs(gap) >= 3.0 and (i - last_i) >= 25
            if not (is_mon_rush or is_seasonal_surge or is_live_last):
                continue
            if not is_live_last and (i - last_i) < 18:
                continue
            last_i = i

            ck = clock_by_sym.get(sym, {}) if is_live_last else {}
            if is_mon_rush and clv <= -0.2:
                pattern = "MONDAY_MORNING_RETAIL_BACKLOG_FADE"
            elif "JAN_JUNK_REBOUND_WINDOW" in tags and arch_by_sym[sym] == "social_heavy" and vol_r >= 2.2:
                pattern = "JANUARY_RETAIL_JUNK_RUSH"
            elif "HOUSEHOLD_PAYDAY_WINDOW" in tags and arch_by_sym[sym] == "social_heavy" and gap >= 2.5:
                pattern = "PAYDAY_WINDOW_RETAIL_GAP_CHASE"
            elif is_live_last:
                oc_ok = (ck.get("open_30m_pct") or 0) > (ck.get("close_30m_moc_pct") or 99) * 2.0
                pattern = "LIVE_MORNING_HEAVY_RETAIL_CLOCK" if oc_ok else "LIVE_CLOSING_AUCTION_BROKER_CLOCK"
            else:
                pattern = tags[0] if tags else "REGULAR_SESSION"

            ex5, ex20, dd20 = _fwd_vs_spy(ser, i, spy_ser, spy_idx_by_day)
            records.append(
                {
                    "record_id": f"clock_{sym}_{d}",
                    "visible_as_of": d,
                    "decision_date": d,
                    "ticker": sym,
                    "archetype": arch_by_sym[sym],
                    "weekday": d_obj.strftime("%A"),
                    "calendar_tags": "|".join(tags) if tags else "NONE",
                    "clock_pattern": pattern,
                    "overnight_gap_pct": round(gap, 2),
                    "ret_1d_pct": round((ser.close[i] / ser.close[i - 1] - 1.0) * 100.0, 2),
                    "vol_ratio_20d": round(vol_r, 2),
                    "clv_1d": round(clv, 3),
                    "wiki_z_60d": wz,
                    "pre_market_pct": ck.get("pre_market_pct"),
                    "open_30m_pct": ck.get("open_30m_pct"),
                    "ny_lunch_12_1330_pct": ck.get("ny_lunch_12_1330_pct"),
                    "close_30m_moc_pct": ck.get("close_30m_moc_pct"),
                    "after_hours_pct": ck.get("after_hours_pct"),
                    "fwd_excess_vs_spy_5d_pct": ex5,
                    "fwd_excess_vs_spy_20d_pct": ex20,
                    "fwd_max_drawdown_20d_pct": dd20,
                }
            )
    records.sort(key=lambda r: (r["decision_date"], r["ticker"]))
    return records


DS04_COLS = [
    "record_id", "visible_as_of", "decision_date", "ticker", "archetype", "weekday",
    "calendar_tags", "clock_pattern", "overnight_gap_pct", "ret_1d_pct", "vol_ratio_20d",
    "clv_1d", "wiki_z_60d", "pre_market_pct", "open_30m_pct", "ny_lunch_12_1330_pct",
    "close_30m_moc_pct", "after_hours_pct",
    "fwd_excess_vs_spy_5d_pct", "fwd_excess_vs_spy_20d_pct", "fwd_max_drawdown_20d_pct",
]


# ── Dataset 05: Macro FINRA Customer Margin Debt vs. Institutional Hedging ───

def fetch_finra_margin_debt_monthly() -> list[dict]:
    """Parses 1997-2026 official FINRA margin-statistics.xlsx using pure Python stdlib."""
    out: list[dict] = []
    try:
        r = requests.get(
            "https://www.finra.org/sites/default/files/2021-03/margin-statistics.xlsx",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15,
        )
        if r.status_code != 200:
            return out
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        ns = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        sst: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET_XML.fromstring(zf.read("xl/sharedStrings.xml"))
            sst = ["".join(si.itertext()) for si in sroot.findall("x:si", ns)]
        sh = ET_XML.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        for row in sh.findall(".//x:row", ns):
            vals: list[str] = []
            for c in row.findall("x:c", ns):
                t = c.attrib.get("t")
                if t == "inlineStr":
                    vals.append("".join(c.itertext()).strip())
                else:
                    v_el = c.find("x:v", ns)
                    v = (v_el.text or "").strip() if v_el is not None else ""
                    if t == "s" and v.isdigit() and int(v) < len(sst):
                        v = sst[int(v)]
                    vals.append(v)
            if len(vals) >= 3 and len(vals[0]) == 7 and vals[0][4] == "-" and vals[0][:4].isdigit():
                ym = vals[0]
                debit = float(vals[1] or 0)
                cash_free = float(vals[2] or 0)
                margin_free = float(vals[3] or 0) if len(vals) >= 4 and vals[3] else 0.0
                if debit > 0:
                    # FINRA publishes month M's margin statistics ~3rd week of month M+1 (+24 days past month-end)
                    y_i, m_i = int(ym[:4]), int(ym[5:7])
                    next_m = date(y_i + (1 if m_i == 12 else 0), 1 if m_i == 12 else m_i + 1, 1)
                    vis_d = (next_m + timedelta(days=23)).isoformat()
                    out.append(
                        {
                            "report_month": ym,
                            "visible_as_of": vis_d,
                            "margin_debt_usd_m": debit,
                            "free_credit_cash_usd_m": cash_free,
                            "free_credit_margin_usd_m": margin_free,
                            "total_free_cash_usd_m": cash_free + margin_free,
                        }
                    )
    except Exception:
        return []
    out.sort(key=lambda r: r["report_month"])
    return out


def build_dataset_05_macro_margin_vs_hedging(
    spy_ser: F.OHLCVSeries,
    cboe_keys: list[str],
    cboe_map: dict[str, dict],
    tff_keys: list[str],
    tff_map: dict[str, dict],
) -> list[dict]:
    m_rows = fetch_finra_margin_debt_monthly()
    if not m_rows or not spy_ser.days:
        return []

    records: list[dict] = []
    ratios: list[float] = []
    for idx, m in enumerate(m_rows):
        tot_cash = max(1.0, m["total_free_cash_usd_m"])
        lev_ratio = m["margin_debt_usd_m"] / tot_cash
        yoy_pct = (
            (m["margin_debt_usd_m"] / m_rows[idx - 12]["margin_debt_usd_m"] - 1.0) * 100.0
            if idx >= 12 and m_rows[idx - 12]["margin_debt_usd_m"] > 0
            else None
        )
        z_lev = 0.0
        if len(ratios) >= 24:
            win = ratios[-36:]
            mu = sum(win) / len(win)
            sd = math.sqrt(sum((x - mu) ** 2 for x in win) / max(1, len(win) - 1)) or 0.1
            z_lev = max(-4.0, min(5.0, (lev_ratio - mu) / sd))
        ratios.append(lev_ratio)

        vis_d = m["visible_as_of"]
        if vis_d < spy_ser.days[0]:
            continue
        sp_i = bisect_right(spy_ser.days, vis_d) - 1
        if sp_i < 0 or spy_ser.days[sp_i] < vis_d:
            sp_i += 1
        if sp_i >= len(spy_ser.days):
            decision_day = spy_ser.days[-1]
            sp_i = len(spy_ser.days) - 1
            if decision_day < vis_d:
                continue
        else:
            decision_day = spy_ser.days[sp_i]

        cboe = lookup_pit_dict(
            cboe_keys,
            cboe_map,
            decision_day,
            {"vix": 18.0, "vix9d_to_vix": 0.98, "vix_to_vix3m": 0.93, "cboe_skew": 135.0},
        )
        tff = lookup_pit_dict(
            tff_keys,
            tff_map,
            decision_day,
            {"broker_dealer_net_pct": 0.0, "asset_mgr_inst_net_pct": 12.0, "micro_emini_retail_net_pct": 3.0, "retail_minus_broker_inst_pct": -9.0},
        )

        fwd_20 = round((spy_ser.close[sp_i + 20] / spy_ser.close[sp_i] - 1.0) * 100.0, 2) if sp_i + 20 < len(spy_ser.close) else None
        fwd_60 = round((spy_ser.close[sp_i + 60] / spy_ser.close[sp_i] - 1.0) * 100.0, 2) if sp_i + 60 < len(spy_ser.close) else None
        dd_60 = None
        if sp_i + 60 < len(spy_ser.close):
            pk = spy_ser.close[sp_i]
            wdd = 0.0
            for k in range(sp_i + 1, sp_i + 61):
                pk = max(pk, spy_ser.high[k])
                wdd = min(wdd, (spy_ser.low[k] / pk - 1.0) * 100.0)
            dd_60 = round(wdd, 2)

        if (yoy_pct is not None and yoy_pct >= 25.0 and z_lev >= 1.2) or (z_lev >= 1.5 and cboe["cboe_skew"] >= 145.0):
            regime = "RETAIL_MARGIN_EUPHORIA_PRO_TAIL_HEDGED"
        elif yoy_pct is not None and yoy_pct <= -15.0:
            regime = "RETAIL_MARGIN_DELEVERAGING_WASHOUT"
        else:
            regime = "NORMAL_MACRO_LEVERAGE"

        records.append(
            {
                "record_id": f"margin_{m['report_month']}",
                "report_month": m["report_month"],
                "visible_as_of": vis_d,
                "decision_date": decision_day,
                "margin_debt_usd_m": round(m["margin_debt_usd_m"], 1),
                "total_free_cash_usd_m": round(m["total_free_cash_usd_m"], 1),
                "margin_to_free_cash_ratio": round(lev_ratio, 3),
                "margin_debt_yoy_pct": round(yoy_pct, 2) if yoy_pct is not None else None,
                "margin_leverage_z_36m": round(z_lev, 2),
                "vix": cboe["vix"],
                "vix9d_to_vix": cboe["vix9d_to_vix"],
                "cboe_skew": cboe["cboe_skew"],
                "cftc_retail_minus_broker_pct": tff["retail_minus_broker_inst_pct"],
                "macro_leverage_regime": regime,
                "fwd_spy_ret_20d_pct": fwd_20,
                "fwd_spy_ret_60d_pct": fwd_60,
                "fwd_spy_max_dd_60d_pct": dd_60,
            }
        )
    return records


DS05_COLS = [
    "record_id", "report_month", "visible_as_of", "decision_date",
    "margin_debt_usd_m", "total_free_cash_usd_m", "margin_to_free_cash_ratio",
    "margin_debt_yoy_pct", "margin_leverage_z_36m",
    "vix", "vix9d_to_vix", "cboe_skew", "cftc_retail_minus_broker_pct",
    "macro_leverage_regime", "fwd_spy_ret_20d_pct", "fwd_spy_ret_60d_pct", "fwd_spy_max_dd_60d_pct",
]


# ── Dataset 06: Agent Review & Multi-Task SFT Case Prompts ───────────────────

def build_dataset_06_review_prompts(
    ds01: list[dict],
    ds02: list[dict],
    ds03: list[dict],
    ds04: list[dict],
    ds05: list[dict],
) -> list[dict]:
    cases: list[dict] = []

    # Sample top high-signal cases from each specialized dataset
    for r in ds01:
        if r["venue_actor_verdict"] == "BALANCED_OFF_EXCHANGE_VENUES":
            continue
        is_ret = r["venue_actor_verdict"] == "PFOF_RETAIL_WHOLESALER_DOMINATED"
        prompt = (
            f"[FINRA VENUE-LEVEL OTC AUDIT] For {r['ticker']} on decision date {r['decision_date']} "
            f"(FINRA week {r['week_start_date']}, published {r['visible_as_of']}):\n"
            f"- Total off-exchange volume: {r['total_off_exchange_shares']:,} shares\n"
            f"- Non-ATS OTC share: {r['non_ats_otc_pct']:.1f}% | Institutional ATS Dark Pools: {r['inst_ats_darkpool_pct']:.1f}%\n"
            f"- Big-5 Retail PFOF Wholesalers (Citadel/Virtu/JaneSt/G1/TwoSigma/HRT): {r['big5_pfof_wholesaler_pct']:.1f}% of off-exchange "
            f"(PFOF-to-ATS ratio = {r['pfof_to_ats_ratio']:.2f}x; avg trade size {r['pfof_avg_trade_size_shares']:.0f} sh vs ATS {r['ats_avg_trade_size_shares']:.0f} sh)\n"
            f"- Top PFOF wholesaler: {r['top_pfof_wholesaler']} | Top ATS dark pool: {r['top_inst_ats_darkpool']}\n"
            f"Classify whether off-exchange routing reflects Average-Joe PFOF retail orders or institutional dark-pool crossing."
        )
        ans = {
            "classification": {
                "ticker": r["ticker"],
                "as_of": r["decision_date"],
                "primary_actor": "RETAIL_NEWS_SOCIAL" if is_ret else "BROKER_REAL_DATA",
                "driver_regime": "SOCIAL_VIRAL_RETAIL_TRAP" if is_ret else "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION",
                "execution_policy": "AVOID_CHASE_FADE_ONLY_BELOW_5D_VWAP" if is_ret else "FOLLOW_INSTITUTIONAL_TREND_CORE_SIZE",
                "regular_hours_limit_only": True,
            },
            "scores": {
                "social_news_bad_data_score": round(min(98.0, 35.0 + r["big5_pfof_wholesaler_pct"]), 1),
                "broker_real_data_score": round(min(98.0, 25.0 + r["inst_ats_darkpool_pct"] * 1.5), 1),
                "broker_minus_retail_edge": round((25.0 + r["inst_ats_darkpool_pct"] * 1.5) - (35.0 + r["big5_pfof_wholesaler_pct"]), 1),
            },
            "evidence_audit": [
                f"FINRA OTC venue filing (published {r['visible_as_of']}) shows Big-5 PFOF wholesalers at {r['big5_pfof_wholesaler_pct']:.1f}% vs Institutional ATS dark pools at {r['inst_ats_darkpool_pct']:.1f}% ({r['pfof_to_ats_ratio']:.2f}x ratio).",
                f"Lead PFOF wholesaler {r['top_pfof_wholesaler']} vs ATS {r['top_inst_ats_darkpool']} confirms {r['venue_actor_verdict']}.",
            ],
        }
        cases.append(
            {
                "messages": [
                    {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": json.dumps(ans)},
                ],
                "metadata": {
                    "id": r["record_id"],
                    "dataset_source": "01_finra_pfof_wholesaler_vs_ats_darkpool",
                    "visible_as_of": r["visible_as_of"],
                    "decision_date": r["decision_date"],
                    "phenomenon": r["venue_actor_verdict"],
                    "ground_truth_outcome": {
                        "fwd_excess_vs_spy_5d_pct": r["fwd_excess_vs_spy_5d_pct"],
                        "fwd_excess_vs_spy_20d_pct": r["fwd_excess_vs_spy_20d_pct"],
                        "fwd_max_drawdown_20d_pct": r["fwd_max_drawdown_20d_pct"],
                    },
                },
            }
        )

    for r in ds02:
        if r["retail_leverage_regime"] == "NORMAL_LEVERAGE_BASELINE":
            continue
        is_ret = r["retail_leverage_regime"] != "INSTITUTIONAL_UNDERLYING_LED"
        prompt = (
            f"[SINGLE-STOCK 2X/3X LEVERAGED ETF AUDIT] Evaluate {r['underlying_ticker']} via its {r['leverage_multiple']:.0f}x retail wrapper "
            f"{r['leveraged_etf']} ({r['etf_description']}) on {r['decision_date']}:\n"
            f"- Underlying {r['underlying_ticker']}: ${r['underlying_close']:.2f} (1D {r['underlying_ret_1d_pct']:+.2f}%, 5D {r['underlying_ret_5d_pct']:+.2f}%), dollar vol ${r['underlying_dollar_vol_m']:.1f}M\n"
            f"- {r['leveraged_etf']} ({r['leverage_multiple']:.0f}x daily-reset ETF): dollar vol ${r['etf_dollar_vol_m']:.1f}M = {r['etf_to_underlying_dvol_pct']:.2f}% of underlying (60d fever Z={r['etf_fever_z_60d']:+.2f}), gap {r['etf_overnight_gap_pct']:+.2f}%, CLV {r['etf_clv_1d']:+.2f}\n"
            f"Determine whether retail leveraged-wrapper chasing or institutional underlying flow dominates."
        )
        ans = {
            "classification": {
                "ticker": r["underlying_ticker"],
                "as_of": r["decision_date"],
                "primary_actor": "RETAIL_NEWS_SOCIAL" if is_ret else "BROKER_REAL_DATA",
                "driver_regime": "SOCIAL_VIRAL_RETAIL_TRAP" if r["retail_leverage_regime"] == "RETAIL_2X_EUPHORIA_CHASE" else ("RETAIL_PANIC_BROKER_ABSORPTION" if r["retail_leverage_regime"] == "RETAIL_2X_CAPITULATION_FLUSH" else "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION"),
                "execution_policy": "AVOID_CHASE_FADE_ONLY_BELOW_5D_VWAP" if r["retail_leverage_regime"] == "RETAIL_2X_EUPHORIA_CHASE" else "FOLLOW_INSTITUTIONAL_TREND_CORE_SIZE",
                "regular_hours_limit_only": True,
            },
            "scores": {
                "social_news_bad_data_score": round(min(96.0, max(12.0, 42.0 + r["etf_fever_z_60d"] * 14.0)), 1),
                "broker_real_data_score": 72.0 if not is_ret else 34.0,
                "broker_minus_retail_edge": round((72.0 if not is_ret else 34.0) - min(96.0, max(12.0, 42.0 + r["etf_fever_z_60d"] * 14.0)), 1),
            },
            "evidence_audit": [
                f"{r['leveraged_etf']} dollar volume reached {r['etf_to_underlying_dvol_pct']:.2f}% of {r['underlying_ticker']} (60d Z={r['etf_fever_z_60d']:+.2f}) -> {r['retail_leverage_regime']}.",
                "Institutional fiduciaries avoid daily-reset 2x/3x wrappers due to compounding volatility drag; trade only the unlevered underlying via regular-hours limits.",
            ],
        }
        cases.append(
            {
                "messages": [
                    {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": json.dumps(ans)},
                ],
                "metadata": {
                    "id": r["record_id"],
                    "dataset_source": "02_single_stock_2x_leveraged_etf_fever",
                    "visible_as_of": r["visible_as_of"],
                    "decision_date": r["decision_date"],
                    "phenomenon": r["retail_leverage_regime"],
                    "ground_truth_outcome": {
                        "fwd_excess_vs_spy_5d_pct": r["fwd_underlying_excess_vs_spy_5d_pct"],
                        "fwd_excess_vs_spy_20d_pct": r["fwd_underlying_excess_vs_spy_20d_pct"],
                        "fwd_etf_volatility_drag_20d_pct": r["fwd_etf_volatility_drag_20d_pct"],
                    },
                },
            }
        )

    for r in ds03:
        prompt = (
            f"[BEHAVIORAL RETAIL TRAP AUDIT] Inspect {r['ticker']} on {r['decision_date']}:\n"
            f"- Context: {r['detail']}\n"
            f"- Price: ${r['close_px']:.2f} ({r['drawdown_from_252d_high_pct']:+.1f}% vs 52w high) | 1D {r['ret_1d_pct']:+.2f}%, 5D {r['ret_5d_pct']:+.2f}%, Gap {r['overnight_gap_pct']:+.2f}%\n"
            f"- Volume: {r['vol_ratio_20d']:.2f}x 20d avg | 1D CLV: {r['clv_1d']:+.2f} | SEC 8-K/10-Q in 3d: {r['has_sec_8k_3d']}\n"
            f"Identify the cognitive/microstructure driver and institutional desk action."
        )
        ans = {
            "classification": {
                "ticker": r["ticker"],
                "as_of": r["decision_date"],
                "primary_actor": "RETAIL_NEWS_SOCIAL",
                "driver_regime": "INSIDER_DILUTION_EXIT_LIQUIDITY" if "EARNINGS" in r["behavioral_trap_type"] or "REVERSE" in r["behavioral_trap_type"] else "SOCIAL_VIRAL_RETAIL_TRAP",
                "execution_policy": "DO_NOT_BUY_SELL_INTO_RETAIL_STRENGTH",
                "regular_hours_limit_only": True,
            },
            "scores": {
                "social_news_bad_data_score": 78.0,
                "broker_real_data_score": 18.0,
                "broker_minus_retail_edge": -60.0,
            },
            "evidence_audit": [
                f"Detected {r['behavioral_trap_type']}: {r['detail']}.",
                "Non-professional flow anchors on nominal split prices, ticker-symbol lookalikes, surface EPS headlines, or deep 52-week drawdowns without institutional fundamental support.",
            ],
        }
        cases.append(
            {
                "messages": [
                    {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": json.dumps(ans)},
                ],
                "metadata": {
                    "id": r["record_id"],
                    "dataset_source": "03_behavioral_traps_splits_confusion_bagholders",
                    "visible_as_of": r["visible_as_of"],
                    "decision_date": r["decision_date"],
                    "phenomenon": r["behavioral_trap_type"],
                    "ground_truth_outcome": {
                        "fwd_excess_vs_spy_5d_pct": r["fwd_excess_vs_spy_5d_pct"],
                        "fwd_excess_vs_spy_20d_pct": r["fwd_excess_vs_spy_20d_pct"],
                        "fwd_max_drawdown_20d_pct": r["fwd_max_drawdown_20d_pct"],
                    },
                },
            }
        )

    for r in ds04[:120]:
        is_ret = "BROKER" not in r["clock_pattern"]
        ck_line = (
            f" | 5m Clock: pre {r['pre_market_pct']}%, open30m {r['open_30m_pct']}%, lunch {r['ny_lunch_12_1330_pct']}%, close30m MOC {r['close_30m_moc_pct']}%, after-hrs {r['after_hours_pct']}%"
            if r.get("open_30m_pct") is not None
            else ""
        )
        prompt = (
            f"[CALENDAR & SESSION-CLOCK AUDIT] Check {r['ticker']} on {r['weekday']} {r['decision_date']} "
            f"(calendar windows: {r['calendar_tags']}):\n"
            f"- Overnight Gap: {r['overnight_gap_pct']:+.2f}% | 1D Return: {r['ret_1d_pct']:+.2f}% | Volume: {r['vol_ratio_20d']:.2f}x 20d | CLV: {r['clv_1d']:+.2f} | Wiki Z: {r['wiki_z_60d']:+.2f}{ck_line}"
        )
        ans = {
            "classification": {
                "ticker": r["ticker"],
                "as_of": r["decision_date"],
                "primary_actor": "RETAIL_NEWS_SOCIAL" if is_ret else "BROKER_REAL_DATA",
                "driver_regime": "STALE_NEWS_HEADLINE_CHASE" if is_ret else "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION",
                "execution_policy": "SKIP_LATE_HEADLINE_WAIT_FOR_PULLBACK" if is_ret else "FOLLOW_INSTITUTIONAL_TREND_CORE_SIZE",
                "regular_hours_limit_only": True,
            },
            "scores": {
                "social_news_bad_data_score": 68.0 if is_ret else 22.0,
                "broker_real_data_score": 28.0 if is_ret else 74.0,
                "broker_minus_retail_edge": -40.0 if is_ret else 52.0,
            },
            "evidence_audit": [
                f"Calendar/clock signature {r['clock_pattern']} on {r['weekday']} ({r['calendar_tags']}).",
                "Retail orders cluster at Monday 9:30 AM, paydays, lunch breaks, and January junk rebounds, whereas institutional algos weight the 15:30-16:00 ET closing auction.",
            ],
        }
        cases.append(
            {
                "messages": [
                    {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": json.dumps(ans)},
                ],
                "metadata": {
                    "id": r["record_id"],
                    "dataset_source": "04_calendar_clock_payday_monday_rhythms",
                    "visible_as_of": r["visible_as_of"],
                    "decision_date": r["decision_date"],
                    "phenomenon": r["clock_pattern"],
                    "ground_truth_outcome": {
                        "fwd_excess_vs_spy_5d_pct": r["fwd_excess_vs_spy_5d_pct"],
                        "fwd_excess_vs_spy_20d_pct": r["fwd_excess_vs_spy_20d_pct"],
                    },
                },
            }
        )

    for r in ds05:
        if r["macro_leverage_regime"] == "NORMAL_MACRO_LEVERAGE":
            continue
        is_euph = r["macro_leverage_regime"] == "RETAIL_MARGIN_EUPHORIA_PRO_TAIL_HEDGED"
        prompt = (
            f"[MACRO RETAIL MARGIN DEBT vs. PRO HEDGING] Evaluate U.S. equity leverage regime on {r['decision_date']} "
            f"(FINRA margin report {r['report_month']}, published {r['visible_as_of']}):\n"
            f"- FINRA Customer Margin Debt: ${r['margin_debt_usd_m']:,.0f}M (YoY {r['margin_debt_yoy_pct'] or 0:+.1f}%, Margin/Free-Cash={r['margin_to_free_cash_ratio']:.2f}x, 36m Z={r['margin_leverage_z_36m']:+.2f})\n"
            f"- CBOE Options: VIX={r['vix']:.2f}, VIX9D/VIX={r['vix9d_to_vix']:.3f}, SKEW={r['cboe_skew']:.1f}\n"
            f"- CFTC S&P Futures Retail minus Broker/Asset-Manager spread: {r['cftc_retail_minus_broker_pct']:+.1f}% OI"
        )
        ans = {
            "classification": {
                "ticker": "SPY",
                "as_of": r["decision_date"],
                "primary_actor": "RETAIL_NEWS_SOCIAL" if is_euph else "BROKER_REAL_DATA",
                "driver_regime": "SOCIAL_VIRAL_RETAIL_TRAP" if is_euph else "RETAIL_PANIC_BROKER_ABSORPTION",
                "execution_policy": "HOLD_CORE_ALLOCATION_OR_SGOV" if is_euph else "CONTRARIAN_ACCUMULATE_REGULAR_HOURS_LIMIT",
                "regular_hours_limit_only": True,
            },
            "scores": {
                "social_news_bad_data_score": 74.0 if is_euph else 30.0,
                "broker_real_data_score": 32.0 if is_euph else 70.0,
                "broker_minus_retail_edge": -42.0 if is_euph else 40.0,
            },
            "evidence_audit": [
                f"FINRA margin debt YoY={r['margin_debt_yoy_pct'] or 0:+.1f}% (36m Z={r['margin_leverage_z_36m']:+.2f}) with CBOE SKEW={r['cboe_skew']:.1f} -> {r['macro_leverage_regime']}.",
                "Extreme customer margin debt paired with elevated institutional OTM put SKEW signals fragile late-cycle retail leverage; forced margin deleveraging marks institutional contrarian entry windows.",
            ],
        }
        cases.append(
            {
                "messages": [
                    {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": json.dumps(ans)},
                ],
                "metadata": {
                    "id": r["record_id"],
                    "dataset_source": "05_macro_retail_margin_debt_vs_pro_hedging",
                    "visible_as_of": r["visible_as_of"],
                    "decision_date": r["decision_date"],
                    "phenomenon": r["macro_leverage_regime"],
                    "ground_truth_outcome": {
                        "fwd_spy_ret_20d_pct": r["fwd_spy_ret_20d_pct"],
                        "fwd_spy_ret_60d_pct": r["fwd_spy_ret_60d_pct"],
                        "fwd_spy_max_dd_60d_pct": r["fwd_spy_max_dd_60d_pct"],
                    },
                },
            }
        )

    return cases


# ── Synthetic Offline Mode for Fast Unit Testing & CI ────────────────────────

def _build_synthetic_all(as_of_day: str) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict]]:
    ds01 = [
        {
            "record_id": "venue_GPRO_2026-11-23", "ticker": "GPRO", "archetype": "social_heavy",
            "week_start_date": "2026-11-23", "visible_as_of": "2026-12-14", "decision_date": "2026-12-14",
            "total_off_exchange_shares": 48_000_000, "non_ats_otc_pct": 87.6, "inst_ats_darkpool_pct": 12.4,
            "big5_pfof_wholesaler_pct": 64.2, "pfof_to_ats_ratio": 5.19,
            "pfof_avg_trade_size_shares": 175.0, "ats_avg_trade_size_shares": 220.0,
            "top_pfof_wholesaler": "CITADEL SECURITIES LLC", "top_inst_ats_darkpool": "UBSA UBS ATS",
            "venue_actor_verdict": "PFOF_RETAIL_WHOLESALER_DOMINATED",
            "fwd_excess_vs_spy_5d_pct": -4.2, "fwd_excess_vs_spy_20d_pct": -11.5, "fwd_max_drawdown_20d_pct": -22.0,
        },
        {
            "record_id": "venue_LMT_2026-11-23", "ticker": "LMT", "archetype": "broker_core",
            "week_start_date": "2026-11-23", "visible_as_of": "2026-12-14", "decision_date": "2026-12-14",
            "total_off_exchange_shares": 3_400_000, "non_ats_otc_pct": 47.3, "inst_ats_darkpool_pct": 52.7,
            "big5_pfof_wholesaler_pct": 22.6, "pfof_to_ats_ratio": 0.43,
            "pfof_avg_trade_size_shares": 95.0, "ats_avg_trade_size_shares": 265.0,
            "top_pfof_wholesaler": "CITADEL SECURITIES LLC", "top_inst_ats_darkpool": "MSPL MS POOL (ATS-4)",
            "venue_actor_verdict": "INSTITUTIONAL_ATS_DARKPOOL_LED",
            "fwd_excess_vs_spy_5d_pct": 1.1, "fwd_excess_vs_spy_20d_pct": 3.4, "fwd_max_drawdown_20d_pct": -3.1,
        },
    ]
    ds02 = [
        {
            "record_id": "lev_MSTU_2026-10-15", "visible_as_of": "2026-10-15", "decision_date": "2026-10-15",
            "leveraged_etf": "MSTU", "underlying_ticker": "MSTR", "leverage_multiple": 2.0,
            "etf_description": "T-Rex 2X Long MSTR Daily Target ETF", "underlying_close": 195.0,
            "underlying_ret_1d_pct": 8.4, "underlying_ret_5d_pct": 22.5,
            "etf_dollar_vol_m": 1450.0, "underlying_dollar_vol_m": 3800.0, "etf_to_underlying_dvol_pct": 38.16,
            "etf_fever_z_60d": 3.1, "etf_overnight_gap_pct": 9.5, "etf_clv_1d": -0.42,
            "retail_leverage_regime": "RETAIL_2X_EUPHORIA_CHASE",
            "fwd_underlying_excess_vs_spy_5d_pct": -6.5, "fwd_underlying_excess_vs_spy_20d_pct": -14.2,
            "fwd_underlying_max_dd_20d_pct": -28.4, "fwd_etf_volatility_drag_20d_pct": -9.8,
        }
    ]
    ds03 = [
        {
            "record_id": "confuse_SIGL_2021-01-08", "visible_as_of": "2021-01-08", "decision_date": "2021-01-08",
            "ticker": "SIGL", "behavioral_trap_type": "WRONG_TICKER_NAME_CONFUSION",
            "detail": "Signal Messenger / Elon 'Use Signal' tweet confusion (unfiled 45.0x volume spike vs SPY)",
            "close_px": 38.5, "ret_1d_pct": 438.0, "ret_5d_pct": 1100.0, "overnight_gap_pct": 180.0,
            "vol_ratio_20d": 45.0, "clv_1d": -0.35, "drawdown_from_252d_high_pct": -15.0, "has_sec_8k_3d": False,
            "fwd_excess_vs_spy_5d_pct": -62.0, "fwd_excess_vs_spy_20d_pct": -81.5, "fwd_max_drawdown_20d_pct": -88.0,
        }
    ]
    ds04 = [
        {
            "record_id": f"clock_GME_{as_of_day}", "visible_as_of": as_of_day, "decision_date": as_of_day,
            "ticker": "GME", "archetype": "social_heavy", "weekday": "Monday",
            "calendar_tags": "MONDAY_WEEKEND_BACKLOG|HOUSEHOLD_PAYDAY_WINDOW",
            "clock_pattern": "MONDAY_MORNING_RETAIL_BACKLOG_FADE",
            "overnight_gap_pct": 5.4, "ret_1d_pct": -1.2, "vol_ratio_20d": 3.1, "clv_1d": -0.68, "wiki_z_60d": 2.9,
            "pre_market_pct": 8.4, "open_30m_pct": 29.5, "ny_lunch_12_1330_pct": 14.2,
            "close_30m_moc_pct": 7.8, "after_hours_pct": 5.1,
            "fwd_excess_vs_spy_5d_pct": -4.8, "fwd_excess_vs_spy_20d_pct": -9.1, "fwd_max_drawdown_20d_pct": -18.5,
        }
    ]
    ds05 = [
        {
            "record_id": "margin_2021-10", "report_month": "2021-10", "visible_as_of": "2021-11-24",
            "decision_date": "2021-11-24", "margin_debt_usd_m": 935866.0, "total_free_cash_usd_m": 415200.0,
            "margin_to_free_cash_ratio": 2.254, "margin_debt_yoy_pct": 42.0, "margin_leverage_z_36m": 2.45,
            "vix": 18.5, "vix9d_to_vix": 1.04, "cboe_skew": 148.5, "cftc_retail_minus_broker_pct": 11.2,
            "macro_leverage_regime": "RETAIL_MARGIN_EUPHORIA_PRO_TAIL_HEDGED",
            "fwd_spy_ret_20d_pct": -1.1, "fwd_spy_ret_60d_pct": -8.9, "fwd_spy_max_dd_60d_pct": -12.8,
        }
    ]
    return ds01, ds02, ds03, ds04, ds05


def _group_outcome_stats(rows: list[dict], group_col: str, ret_col: str, dd_col: str | None = None) -> dict:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(str(r.get(group_col) or "OTHER"), []).append(r)
    out: dict[str, dict] = {}
    for g, arr in sorted(groups.items()):
        settled = [r for r in arr if r.get(ret_col) is not None]
        if not settled:
            out[g] = {"total_rows": len(arr), "settled_rows": 0}
            continue
        vals = [float(r[ret_col]) for r in settled]
        entry = {
            "total_rows": len(arr),
            "settled_rows": len(settled),
            f"avg_{ret_col}": round(sum(vals) / len(vals), 2),
            "positive_rate_pct": round(sum(1 for v in vals if v > 0) / len(vals) * 100.0, 1),
        }
        if dd_col:
            dds = [float(r[dd_col]) for r in settled if r.get(dd_col) is not None]
            if dds:
                entry[f"avg_{dd_col}"] = round(sum(dds) / len(dds), 2)
        out[g] = entry
    return out


def build_all_review_datasets(
    out_dir: Path = Path("llm_training/datasets"),
    synthetic: bool = False,
    last_day: str | None = None,
) -> dict:
    """Builds all 6 modular Average-Joe vs. Broker review datasets and MANIFEST.json."""
    as_of_day = last_day or fund_data.last_complete_day(datetime.now(fund_data.ET))
    out_dir.mkdir(parents=True, exist_ok=True)

    if synthetic:
        ds01, ds02, ds03, ds04, ds05 = _build_synthetic_all(as_of_day)
    else:
        eq_syms = [s[0] for s in UNIVERSE_SPECS]
        etf_extra = [p[0] for p in LEVERAGED_ETF_PAIRS] + [p[1] for p in LEVERAGED_ETF_PAIRS]
        look_extra = [p[0] for p in LOOKALIKE_CONFUSION_PAIRS] + [p[2] for p in LOOKALIKE_CONFUSION_PAIRS]
        all_syms = sorted(set(eq_syms) | set(etf_extra) | set(look_extra) | {"SPY", "QQQ", "SMH", "^VIX"})
        ohlcv = F.fetch_yahoo_many(all_syms, date(1998, 1, 1), as_of_day)
        spy_ser = ohlcv["SPY"]
        as_of_day = spy_ser.days[-1]
        spy_idx_by_day = {d: i for i, d in enumerate(spy_ser.days)}

        vix_ser = ohlcv.get("^VIX")
        vix_daily = dict(zip(vix_ser.days, vix_ser.close)) if vix_ser else {}
        cboe_map = fetch_cboe_options_regime_history(vix_daily)
        cboe_keys = sorted(cboe_map)
        tff_keys, tff_map = fetch_cftc_tff_history()

        with ThreadPoolExecutor(max_workers=8) as ex:
            wiki_by_sym = dict(
                ex.map(
                    lambda sp: (sp[0], fetch_wikimedia_causal_z(sp[3], "20200101", as_of_day.replace("-", ""))),
                    UNIVERSE_SPECS,
                )
            )

        cik_map = fetch_sec_ticker_to_cik()
        sec_targets = sorted((set(eq_syms) | {p[0] for p in LOOKALIKE_CONFUSION_PAIRS}) & set(cik_map))
        sec_by_sym: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [(s, ex.submit(fetch_sec_company_bundle, cik_map[s])) for s in sec_targets]
            for s, fut in futs:
                b = fut.result()
                if b:
                    sec_by_sym[s] = b

        ds01 = build_dataset_01_finra_venues(ohlcv, spy_ser, spy_idx_by_day)
        ds02 = build_dataset_02_leveraged_etf_fever(ohlcv, spy_ser, spy_idx_by_day)
        ds03 = build_dataset_03_behavioral_traps(ohlcv, spy_ser, spy_idx_by_day, sec_by_sym)
        ds04 = build_dataset_04_calendar_clock(ohlcv, spy_ser, spy_idx_by_day, wiki_by_sym)
        ds05 = build_dataset_05_macro_margin_vs_hedging(spy_ser, cboe_keys, cboe_map, tff_keys, tff_map)

    ds06 = build_dataset_06_review_prompts(ds01, ds02, ds03, ds04, ds05)

    m01 = _write_csv_and_jsonl(out_dir, "01_finra_pfof_wholesaler_vs_ats_darkpool", DS01_COLS, ds01)
    m02 = _write_csv_and_jsonl(out_dir, "02_single_stock_2x_leveraged_etf_fever", DS02_COLS, ds02)
    m03 = _write_csv_and_jsonl(out_dir, "03_behavioral_traps_splits_confusion_bagholders", DS03_COLS, ds03)
    m04 = _write_csv_and_jsonl(out_dir, "04_calendar_clock_payday_monday_rhythms", DS04_COLS, ds04)
    m05 = _write_csv_and_jsonl(out_dir, "05_macro_retail_margin_debt_vs_pro_hedging", DS05_COLS, ds05)

    p06 = out_dir / "06_agent_review_cases_and_sft.jsonl"
    with p06.open("w", encoding="utf-8") as fh:
        for item in ds06:
            fh.write(json.dumps(item) + "\n")

    manifest = {
        "suite_name": "TradeBot Average-Joe Retail vs. Real Stock-Broker Multi-Dataset Review Suite",
        "generated_as_of": as_of_day,
        "synthetic": synthetic,
        "causality_invariant": "Every row enforces visible_as_of <= decision_date; forward returns start strictly at t+1.",
        "total_structured_rows": len(ds01) + len(ds02) + len(ds03) + len(ds04) + len(ds05),
        "total_review_sft_prompts": len(ds06),
        "datasets": {
            "01_finra_pfof_wholesaler_vs_ats_darkpool": {
                **m01,
                "source": "FINRA OTC Transparency Weekly Venue API (api.finra.org/data/group/otcMarket/name/weeklySummary)",
                "point_in_time_rule": "decision_date >= initialPublishedDate (~21-28d FINRA regulatory release lag)",
                "outcome_summary": _group_outcome_stats(ds01, "venue_actor_verdict", "fwd_excess_vs_spy_20d_pct", "fwd_max_drawdown_20d_pct"),
            },
            "02_single_stock_2x_leveraged_etf_fever": {
                **m02,
                "source": "Yahoo Daily OHLCV across 9 Leveraged 2x/3x Retail Wrapper vs. Underlying Stock/Index Pairs",
                "point_in_time_rule": "60-day causal rolling z-score of ETF-to-Underlying dollar volume ratio",
                "outcome_summary": _group_outcome_stats(ds02, "retail_leverage_regime", "fwd_underlying_excess_vs_spy_20d_pct", "fwd_etf_volatility_drag_20d_pct"),
            },
            "03_behavioral_traps_splits_confusion_bagholders": {
                **m03,
                "source": "Yahoo Split Events + Ticker-Confusion Lookalikes (SIGL, AMCX, GMED, APLE, HERZ) + SEC EDGAR 8-K/10-Q/XBRL",
                "point_in_time_rule": "SEC filings filtered strictly by filingDate/filed <= decision_date",
                "outcome_summary": _group_outcome_stats(ds03, "behavioral_trap_type", "fwd_excess_vs_spy_20d_pct", "fwd_max_drawdown_20d_pct"),
            },
            "04_calendar_clock_payday_monday_rhythms": {
                **m04,
                "source": "Daily Calendar Windows (Monday backlog, 1st/15th payday, tax-refund, Jan junk) + 5m 7-Bucket Intraday Clock",
                "point_in_time_rule": "Trailing 20d volume & 60d Wikimedia z-score known at decision_date close",
                "outcome_summary": _group_outcome_stats(ds04, "clock_pattern", "fwd_excess_vs_spy_20d_pct", "fwd_max_drawdown_20d_pct"),
            },
            "05_macro_retail_margin_debt_vs_pro_hedging": {
                **m05,
                "source": "FINRA Monthly Customer Margin Statistics (1998-2026 .xlsx) + CBOE VIX9D/SKEW + CFTC TFF Micro vs Full-Size Futures",
                "point_in_time_rule": "FINRA month M lagged +24 days into month M+1; CFTC Tuesday report lagged +4 days",
                "outcome_summary": _group_outcome_stats(ds05, "macro_leverage_regime", "fwd_spy_ret_60d_pct", "fwd_spy_max_dd_60d_pct"),
            },
            "06_agent_review_cases_and_sft": {
                "jsonl": "06_agent_review_cases_and_sft.jsonl",
                "rows": len(ds06),
                "source": "Natural-language + strict-schema SFT & audit prompts derived from Datasets 01-05",
            },
        },
    }
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
