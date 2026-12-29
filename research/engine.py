"""
Orchestrates Phases 1-4 and builds the unified research + Autopilot overlay JSON.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from fund import data as fund_data
from fund import rules as fund_rules
from research import datasets as D
from research import feeds as F
from research import models as M

FEATURE_LABELS: dict[str, str] = {
    "px_to_sma10": "S&P 500 vs. 10-Month SMA",
    "sma10_slope_3m": "10-Month SMA 3M Slope",
    "ret_3m": "S&P 500 3-Month Return",
    "ret_6m": "S&P 500 6-Month Return",
    "ret_12m": "S&P 500 12-Month Return",
    "dd_from_52w_high": "Drawdown from 52-Week High",
    "vol_21d": "21-Day Realized Volatility",
    "vol_63d": "63-Day Realized Volatility",
    "vol_ratio_21_63": "Short/Long Vol Ratio (21d/63d)",
    "term_spread_10y_3m": "10Y - 3M Yield Curve Spread",
    "credit_spread_baa_10y": "Moody's Baa - 10Y Credit Spread",
    "credit_spread_z36": "Credit Spread 36M Z-Score",
    "fedfunds_chg_12m": "Fed Funds 12-Month Change",
    "cpi_yoy": "CPI YoY Inflation",
    "sahm_rule": "Sahm Rule Recession Indicator",
    "shmita_sin": "7-Yr Shmita Cycle (sin)",
    "shmita_cos": "7-Yr Shmita Cycle (cos)",
    "annual_sin": "Annual Fiscal Seasonality (sin)",
    "annual_cos": "Annual Fiscal Seasonality (cos)",
}

GLOBAL_MACRO_ETFS: list[tuple[str, str]] = [
    ("US S&P 500", "SPY"),
    ("Intl Developed", "EFA"),
    ("Emerging Markets", "EEM"),
    ("Gold Bullion", "GLD"),
    ("Bitcoin", "BTC-USD"),
]

TICKER_NAMES: dict[str, str] = {
    "SPY": "SPDR S&P 500 ETF",
    "QQQ": "Invesco Nasdaq-100 ETF",
    "TQQQ": "ProShares UltraPro QQQ (3x)",
    "SVXY": "ProShares Short VIX Short-Term",
    "IBIT": "iShares Bitcoin Trust",
    "SGOV": "iShares 0-3 Month Treasury Bond ETF",
    "EFA": "iShares MSCI EAFE (Intl Dev)",
    "EEM": "iShares MSCI Emerging Markets",
    "GLD": "SPDR Gold Shares",
    "BTC-USD": "Bitcoin Spot (USD)",
    "SOXL": "Direxion Daily Semiconductor Bull 3x",
    "LMT": "Lockheed Martin Corp.",
    "RTX": "RTX Corp. (Raytheon)",
    "CCL": "Carnival Corp.",
    "RCL": "Royal Caribbean Group",
    "AAL": "American Airlines Group",
    "USO": "United States Oil Fund",
    "PICK": "iShares MSCI Global Metals & Mining",
    "ILF": "iShares Latin America 40 ETF",
    "HYG": "iShares iBoxx High Yield Corporate Bond",
    "HERZ": "Herzfeld Fund (formerly CUBA — name-match trap)",
    "NVDA": "NVIDIA Corp.",
    "SMH": "VanEck Semiconductor ETF",
    "AVGO": "Broadcom Inc.",
    "TSM": "Taiwan Semiconductor Mfg.",
    "XLU": "Utilities Select Sector SPDR",
    "XLE": "Energy Select Sector SPDR",
    "UUP": "Invesco DB US Dollar Index Bullish",
    "JETS": "U.S. Global Jets ETF",
    "TLT": "iShares 20+ Year Treasury Bond ETF",
}


def _global_etf_scan(
    macro_rows: list[dict],
    ohlcv_map: dict[str, F.OHLCVSeries],
) -> list[dict]:
    """Evaluate Phase 1 Macro 80/20 & Dynamic IRA Risk Gate across global asset classes."""
    row_by_ym = {r["ym"]: r for r in macro_rows}
    cfg = M.PortfolioConfig()
    out: list[dict] = []

    for label, sym in GLOBAL_MACRO_ETFS:
        ser = ohlcv_map.get(sym)
        if not ser or len(ser.days) < 30:
            continue
        me_px: dict[str, float] = {}
        for d, a in zip(ser.days, ser.adj):
            me_px[d[:7]] = a
        yms = sorted(ym for ym in me_px if ym in row_by_ym)
        if len(yms) < 24:
            continue
        ret_yms = yms[1:]
        m_rets = [me_px[ret_yms[i]] / me_px[yms[i]] - 1.0 for i in range(len(ret_yms))]
        tb_rets = [row_by_ym[ym]["tbill_ret_1m"] for ym in ret_yms]
        w_tilt = [M.prob_to_equity_weight(row_by_ym[ym]["p_defensive"], "conservative") for ym in ret_yms]
        w_agg = [M.prob_to_equity_weight(row_by_ym[ym]["p_defensive"], "aggressive") for ym in ret_yms]

        bh = M.simulate_core_portfolio(m_rets, tb_rets, [1.0] * len(ret_yms), cfg, False)
        tilt = M.simulate_core_portfolio(m_rets, tb_rets, w_tilt, cfg, False)
        agg = M.simulate_core_portfolio(m_rets, tb_rets, w_agg, cfg, False)
        out.append(
            {
                "market": label,
                "ticker": sym,
                "months": len(ret_yms),
                "since": ret_yms[0],
                "bh_cagr_pct": bh["cagr_pct"],
                "bh_max_dd_pct": bh["max_dd_pct"],
                "tilt_cagr_pct": tilt["cagr_pct"],
                "tilt_max_dd_pct": tilt["max_dd_pct"],
                "dynamic_ira_cagr_pct": agg["cagr_pct"],
                "dynamic_ira_max_dd_pct": agg["max_dd_pct"],
                "dynamic_calmar": agg["calmar"],
            }
        )
    return out


def _score_scenarios(
    ohlcv_map: dict[str, F.OHLCVSeries],
    end_day: date,
    synthetic: bool,
) -> tuple[dict[str, dict], list[dict]]:
    """Scores all 4 Event Shock / Autopilot scenarios and builds a deduplicated universe list."""
    spy = ohlcv_map.get("SPY")
    if not spy:
        return {}, []

    # Collect unique wiki topics and news queries to fetch concurrently
    wiki_topics = sorted({topic for sc in D.EVENT_SCENARIOS.values() for _, _, topic in sc["buckets"]})
    wiki_cache: dict[str, dict] = {}
    news_cache: dict[str, dict] = {}

    if synthetic:
        for t in wiki_topics:
            z_w = 2.9 if t in ("Cuba", "Semiconductor_industry") else (0.5 if t in ("Nickel", "Petroleum") else 1.1)
            wiki_cache[t] = {"topic": t.replace("_", " "), "latest_views": 12400, "avg_20d_views": 4800, "z_wiki": z_w, "sparkline": []}
        for sc in D.EVENT_SCENARIOS.values():
            news_cache[sc["id"]] = {"source": "Synthetic News", "z_news": 1.8 if sc["id"] != "autopilot_universe" else 0.7, "latest_count": 42}
    else:
        with ThreadPoolExecutor(max_workers=8) as ex:
            w_res = list(ex.map(lambda t: (t, F.fetch_wikimedia_attention(t, end_day)), wiki_topics))
            wiki_cache = dict(w_res)
            n_res = list(ex.map(lambda sc: (sc["id"], F.fetch_news_velocity(sc["gdelt_query"], end_day)), D.EVENT_SCENARIOS.values()))
            news_cache = dict(n_res)

    fp_cache: dict[str, dict] = {}
    for sym, ser in ohlcv_map.items():
        fp = M.compute_ohlcv_fingerprint(
            ser.days, ser.open, ser.high, ser.low, ser.close, ser.volume, spy.days, spy.close
        )
        if fp:
            fp_cache[sym] = fp

    scenarios_out: dict[str, dict] = {}
    seen_universe: dict[str, dict] = {}

    for sc_id, sc in D.EVENT_SCENARIOS.items():
        nw = news_cache.get(sc_id, {"source": "unavailable", "z_news": 0.0, "latest_count": 0})
        z_news = float(nw["z_news"])
        rows: list[dict] = []

        for ticker, bucket, topic in sc["buckets"]:
            fp = fp_cache.get(ticker)
            if not fp:
                continue
            wk = wiki_cache.get(topic, {"topic": topic, "latest_views": 0, "avg_20d_views": 0, "z_wiki": 0.0})
            z_wiki = float(wk.get("z_wiki", 0.0))
            z_x = None if synthetic else F.fetch_x_cashtag_z(ticker)
            parts = [z_wiki, z_news] + ([z_x] if z_x is not None else [])
            # Weight ticker-specific Wikipedia attention higher than broad headline volume
            z_attn = round(0.65 * z_wiki + 0.35 * z_news, 2) if z_x is None else round(sum(parts) / len(parts), 2)

            d_score, regime, action = M.classify_divergence(
                z_attn, fp["z_retail"], fp["z_pro"], fp["exhausted"]
            )
            item = {
                "ticker": ticker,
                "name": TICKER_NAMES.get(ticker, ticker),
                "bucket": bucket,
                "wiki_topic": wk.get("topic", topic),
                "wiki_views": wk.get("latest_views", 0),
                "z_wiki": z_wiki,
                "z_news": z_news,
                "z_attn": z_attn,
                **fp,
                "divergence_D": d_score,
                "regime": regime,
                "action": action,
            }
            rows.append(item)
            if ticker not in seen_universe:
                seen_universe[ticker] = item

        scenarios_out[sc_id] = {
            "id": sc_id,
            "title": sc["title"],
            "headline": sc["headline"],
            "news_source": nw["source"],
            "z_news": z_news,
            "rows": rows,
        }

    return scenarios_out, sorted(seen_universe.values(), key=lambda x: -abs(x["divergence_D"]))


def _build_autopilot_overlay(
    macro_rows: list[dict],
    latest_macro: dict,
    wf: dict,
    universe_by_ticker: dict[str, dict],
    fund_dir: Path | None,
    backtest_json_path: Path | None,
) -> dict:
    """
    Connects the research engine directly to TradeBot Autopilot:
      - Reads live fund state/summary if present (else clean defaults)
      - Computes SGOV T-bill yield potential on idle cash sleeves
      - Tags each of Autopilot's 5 sleeves with Crowd-vs-Pro Divergence D
      - Simulates upgrading Autopilot's 2007-2026 backtest with SGOV cash sweep & Macro Guard
    """
    fund_state = None
    fund_summary = None
    if fund_dir and (fund_dir / "state.json").exists():
        try:
            fund_state = json.loads((fund_dir / "state.json").read_text())
        except Exception:  # noqa: BLE001
            fund_state = None
    if fund_dir and (fund_dir / "summary.json").exists():
        try:
            fund_summary = json.loads((fund_dir / "summary.json").read_text())
        except Exception:  # noqa: BLE001
            fund_summary = None

    tb_yield_pct = float(latest_macro["tb3ms_pct"])
    p_def = float(latest_macro["p_defensive"])
    sleeve_proxy = {
        "turbo": "TQQQ",
        "volatility": "SVXY",
        "bitcoin": "IBIT",
        "breakouts": "SPY",
        "options": "QQQ",
    }

    live_sleeves: list[dict] = []
    total_idle_cash = 0.0
    total_value = float(fund_summary["value"]) if fund_summary and fund_summary.get("value") else fund_rules.STARTING_CASH

    for sl_key, sl_weight in fund_rules.SLEEVES.items():
        sl_obj = (fund_state or {}).get("sleeves", {}).get(sl_key)
        cash = float(sl_obj["cash"]) if sl_obj else (fund_rules.STARTING_CASH * sl_weight if sl_key != "volatility" else 0.0)
        pos = dict(sl_obj["pos"]) if sl_obj else ({"SVXY": 1.0} if sl_key == "volatility" else {})
        held_tickers = [t for t, q in pos.items() if float(q) > 1e-6]
        is_idle = len(held_tickers) == 0 and cash > 100.0
        if is_idle:
            total_idle_cash += cash

        proxy = held_tickers[0] if (held_tickers and not fund_rules.is_option(held_tickers[0])) else sleeve_proxy[sl_key]
        fp = universe_by_ticker.get(proxy, {})
        d_val = fp.get("divergence_D", 0.0)
        regime = fp.get("regime", "NEUTRAL")

        if is_idle:
            suggestion = f"Idle cash ({cash:,.0f} USD) earning 0% — sweep to SGOV T-bills (~{tb_yield_pct:.2f}%/yr)"
        elif regime == "EXIT_LIQUIDITY_TRAP":
            suggestion = f"Crowd buying while pros sell (D={d_val:+.2f}) — tighten risk / prepare SGOV park"
        elif regime.startswith("WILD_GOOSE"):
            suggestion = f"Crowd-driven spike (D={d_val:+.2f}) — avoid chasing; watch 5d VWAP ({fp.get('vwap_5d', '—')})"
        elif p_def >= 0.65 and sl_key in ("turbo", "options"):
            suggestion = f"Macro 6m defensive risk elevated ({p_def:.0%}) — consider capping 3x/call size"
        else:
            suggestion = f"Aligned ({regime.replace('_', ' ').title()}, D={d_val:+.2f}) — keep Autopilot rule active"

        live_sleeves.append(
            {
                "sleeve": sl_key,
                "name": fund_rules.SLEEVE_NAMES.get(sl_key, sl_key),
                "holding": ", ".join(held_tickers) if held_tickers else "Cash (0%)",
                "cash_usd": round(cash, 2),
                "proxy_ticker": proxy,
                "z_retail": fp.get("z_retail", 0.0),
                "z_pro": fp.get("z_pro", 0.0),
                "z_attn": fp.get("z_attn", 0.0),
                "divergence_D": d_val,
                "regime": regime,
                "suggestion": suggestion,
            }
        )

    annual_tbill_pickup = round(total_idle_cash * (tb_yield_pct / 100.0), 2)

    # Historical 2007-2026 Autopilot Upgrade Simulation against site/backtest.json
    upgrade_sim: dict = {"available": False, "series": [], "summary": []}
    if backtest_json_path and backtest_json_path.exists():
        try:
            bt = json.loads(backtest_json_path.read_text())
            monthly = bt.get("monthly") or []
            row_by_ym = {r["ym"]: r for r in macro_rows}
            if len(monthly) >= 24:
                base_val = float(monthly[0]["total"])
                spy_val = float(monthly[0]["benchmark"])
                sgov_val = base_val
                macro_guard_val = base_val

                pk_base = pk_sgov = pk_guard = pk_spy = base_val
                dd_base = dd_sgov = dd_guard = dd_spy = 0.0
                series: list[dict] = [
                    {
                        "day": monthly[0]["day"],
                        "autopilot": round(base_val, 2),
                        "autopilot_sgov": round(sgov_val, 2),
                        "autopilot_macro_guard": round(macro_guard_val, 2),
                        "spy": round(spy_val, 2),
                    }
                ]

                for i in range(1, len(monthly)):
                    ym = monthly[i]["day"][:7]
                    prev_ym = monthly[i - 1]["day"][:7]
                    r_bot = float(monthly[i]["total"]) / max(1e-9, float(monthly[i - 1]["total"])) - 1.0
                    r_spy = float(monthly[i]["benchmark"]) / max(1e-9, float(monthly[i - 1]["benchmark"])) - 1.0

                    m_prev = row_by_ym.get(prev_ym) or row_by_ym.get(ym)
                    tb_1m = float(m_prev["tbill_ret_1m"]) if m_prev else 0.0015
                    above_sma = int(m_prev["above_sma10"]) if m_prev else 1
                    p_prev = float(m_prev["p_defensive"]) if m_prev else 0.35

                    # When trend is off (below 10M SMA), ~60% of Autopilot sits in 0% cash; in uptrends ~25% sits idle
                    est_idle_share = 0.60 if not above_sma else 0.25
                    r_sgov_upgrade = r_bot + est_idle_share * tb_1m

                    # Macro Guard: scale active risk down toward T-bills when OOS p_defensive >= 0.60
                    risk_scale = 1.0 if p_prev < 0.50 else (0.75 if p_prev < 0.65 else 0.50)
                    r_guard = risk_scale * r_sgov_upgrade + (1.0 - risk_scale) * tb_1m

                    base_val *= 1.0 + r_bot
                    sgov_val *= 1.0 + r_sgov_upgrade
                    macro_guard_val *= 1.0 + r_guard
                    spy_val *= 1.0 + r_spy

                    pk_base, pk_sgov = max(pk_base, base_val), max(pk_sgov, sgov_val)
                    pk_guard, pk_spy = max(pk_guard, macro_guard_val), max(pk_spy, spy_val)
                    dd_base = min(dd_base, base_val / pk_base - 1.0)
                    dd_sgov = min(dd_sgov, sgov_val / pk_sgov - 1.0)
                    dd_guard = min(dd_guard, macro_guard_val / pk_guard - 1.0)
                    dd_spy = min(dd_spy, spy_val / pk_spy - 1.0)

                    series.append(
                        {
                            "day": monthly[i]["day"],
                            "autopilot": round(base_val, 2),
                            "autopilot_sgov": round(sgov_val, 2),
                            "autopilot_macro_guard": round(macro_guard_val, 2),
                            "spy": round(spy_val, 2),
                        }
                    )

                n_yrs = max(1.0, (len(monthly) - 1) / 12.0)
                start_v = float(monthly[0]["total"])
                cagr_fn = lambda end_v: round(((end_v / start_v) ** (1.0 / n_yrs) - 1.0) * 100.0, 2)
                calmar_fn = lambda end_v, dd: round((((end_v / start_v) ** (1.0 / n_yrs) - 1.0) / abs(dd)), 3) if dd < 0 else 0.0

                upgrade_sim = {
                    "available": True,
                    "start": monthly[0]["day"],
                    "end": monthly[-1]["day"],
                    "years": round(n_yrs, 1),
                    "summary": [
                        {
                            "variant": "Current Autopilot (0% Idle Cash)",
                            "ending_value": round(base_val, 2),
                            "cagr_pct": cagr_fn(base_val),
                            "max_dd_pct": round(dd_base * 100.0, 1),
                            "calmar": calmar_fn(base_val, dd_base),
                        },
                        {
                            "variant": "Autopilot + SGOV T-Bill Idle-Cash Sweep",
                            "ending_value": round(sgov_val, 2),
                            "cagr_pct": cagr_fn(sgov_val),
                            "max_dd_pct": round(dd_sgov * 100.0, 1),
                            "calmar": calmar_fn(sgov_val, dd_sgov),
                        },
                        {
                            "variant": "Autopilot + SGOV + Phase 1 Macro Risk Guard",
                            "ending_value": round(macro_guard_val, 2),
                            "cagr_pct": cagr_fn(macro_guard_val),
                            "max_dd_pct": round(dd_guard * 100.0, 1),
                            "calmar": calmar_fn(macro_guard_val, dd_guard),
                        },
                        {
                            "variant": "S&P 500 Yardstick (Buy & Hold SPY)",
                            "ending_value": round(spy_val, 2),
                            "cagr_pct": cagr_fn(spy_val),
                            "max_dd_pct": round(dd_spy * 100.0, 1),
                            "calmar": calmar_fn(spy_val, dd_spy),
                        },
                    ],
                    "series": series,
                }
        except Exception:  # noqa: BLE001
            pass

    # Phase 4 Advisory Paper Ticket
    core_ira_w = M.prob_to_equity_weight(p_def, "aggressive")
    core_tax_w = M.prob_to_equity_weight(p_def, "conservative")
    actionable = [
        u for u in universe_by_ticker.values()
        if u["action"] in ("FADE_MEAN_REVERT", "BUY_PANIC_REVERSAL", "FOLLOW_INSTITUTIONAL_TREND")
    ][:5]
    tact_pct = min(0.20, 0.05 * len(actionable))
    core_pct = 1.0 - tact_pct

    tactical_orders = []
    if actionable:
        per_pos = round((total_value * tact_pct) / len(actionable), 2)
        for r in actionable:
            tactical_orders.append(
                {
                    "ticker": r["ticker"],
                    "side": "AVOID / FADE" if r["action"] == "FADE_MEAN_REVERT" else "LONG",
                    "notional_usd": per_pos,
                    "regime": r["regime"],
                    "divergence_D": r["divergence_D"],
                    "hard_stop_pct": r["stop_distance_pct"],
                    "order_type": "REGULAR_HOURS_LIMIT_ONLY",
                }
            )

    top_drivers = sorted(wf["signed_drivers"].items(), key=lambda kv: abs(kv[1]), reverse=True)[:6]
    advisory_ticket = {
        "as_of": latest_macro["date"],
        "macro_model": f"{wf['algo']} ({wf['feature_set']})",
        "calendar_gate_passed": wf["calendar_gate_passed"],
        "p_macro_defensive_6m": p_def,
        "ira_target_equity_pct": round(core_ira_w * 100.0, 1),
        "taxable_target_equity_pct": round(core_tax_w * 100.0, 1),
        "core_allocation_ira_usd": {
            "Equities_or_Active_Sleeves": round(total_value * core_pct * core_ira_w, 2),
            "SGOV_TBills_Cash_Tank": round(total_value * core_pct * (1.0 - core_ira_w), 2),
        },
        "tactical_divergence_orders": tactical_orders,
        "guardrails": {
            "after_hours_market_orders_allowed": False,
            "rebalance_deadband_pct": 10.0,
            "max_tactical_sleeve_pct": 20.0,
            "wild_goose_short_requires_5d_vwap_break": True,
        },
        "top_signed_drivers": [
            {"feature": k, "label": FEATURE_LABELS.get(k, k), "weight": v}
            for k, v in top_drivers
        ],
    }

    return {
        "fund_connected": fund_state is not None,
        "fund_as_of": (fund_summary or {}).get("as_of") or (fund_state or {}).get("last_day"),
        "fund_value_usd": round(total_value, 2),
        "idle_cash_usd": round(total_idle_cash, 2),
        "tbill_3m_yield_pct": tb_yield_pct,
        "projected_annual_sgov_yield_usd": annual_tbill_pickup,
        "live_sleeves": live_sleeves,
        "backtest_upgrade_sim": upgrade_sim,
        "advisory_ticket": advisory_ticket,
    }


def generate_research_report(
    now: datetime | None = None,
    synthetic: bool = False,
    fund_dir: Path | None = None,
    backtest_json_path: Path | None = Path("site/backtest.json"),
    frozen_calls: dict[tuple[str, str], dict] | None = None,
) -> dict:
    """Runs all 4 phases and returns a JSON-serializable report dictionary.

    ``frozen_calls`` maps (day, ticker) to the forensic verdict recorded the evening a crowd call
    was made (from paper-data ``forensic_calls.csv``) so past calls are never re-judged with later data.
    """
    clock = now or datetime.now(fund_data.ET)
    last_day = fund_data.last_complete_day(clock)
    end_dt = date.fromisoformat(last_day)

    all_scenario_tickers = sorted(
        {
            sym
            for sc in D.EVENT_SCENARIOS.values()
            for sym, _, _ in sc["buckets"]
        }
        | {sym for _, sym in GLOBAL_MACRO_ETFS}
        | {"SPY", "QQQ", "TQQQ", "SVXY", "IBIT", "SGOV"}
    )

    if synthetic:
        syn = F.synthetic_bundle(last_day=last_day)
        sp_days, sp_wealth = syn["sp_days"], syn["sp_wealth"]
        fred_m = syn["fred"]
        ohlcv_map = syn["ohlcv"]
        cot_list = syn["cot"]
        crypto_fp = syn["crypto"]
        rtat_rows = []
    else:
        sp_days, sp_wealth = F.fetch_sp500_daily_wealth(last_day)
        fred_m = F.fetch_fred_monthly()
        # Global ETFs need multi-year history (since 2010) for Phase 1 global regime scan;
        # tactical tickers only need ~180 calendar days for 20d z-scores & 14d ATR.
        long_syms = [sym for _, sym in GLOBAL_MACRO_ETFS]
        short_syms = [s for s in all_scenario_tickers if s not in long_syms]
        ohlcv_map = F.fetch_yahoo_many(long_syms, date(2010, 1, 1), last_day)
        ohlcv_map.update(F.fetch_yahoo_many(short_syms, end_dt - timedelta(days=180), last_day))
        cot_list = F.fetch_cftc_cot_suite()
        crypto_fp = F.fetch_crypto_funding()
        rtat_rows = F.fetch_nasdaq_rtat10()

    macro_rows = M.build_phase1_monthly_rows(sp_days, sp_wealth, fred_m)
    if not macro_rows:
        raise RuntimeError("Insufficient macro/market overlap to build Phase 1 dataset")
    wf = M.run_walk_forward_ablation(macro_rows)
    oos_table = M.run_oos_strategy_table(macro_rows, wf)
    global_etfs = _global_etf_scan(macro_rows, ohlcv_map)

    latest_m = macro_rows[-1]
    shmita_now = D.shmita_features(last_day)

    scenarios_out, universe_list = _score_scenarios(ohlcv_map, end_dt, synthetic=synthetic)
    universe_by_ticker = {u["ticker"]: u for u in universe_list}

    overlay = _build_autopilot_overlay(
        macro_rows=macro_rows,
        latest_macro=latest_m,
        wf=wf,
        universe_by_ticker=universe_by_ticker,
        fund_dir=fund_dir,
        backtest_json_path=backtest_json_path,
    )

    # Feature table with current live readings + model weights
    feature_readings = []
    for f_key in wf["features"]:
        val = float(latest_m[f_key])
        is_pct_feat = f_key in (
            "px_to_sma10", "sma10_slope_3m", "ret_3m", "ret_6m", "ret_12m",
            "dd_from_52w_high", "vol_21d", "vol_63d", "cpi_yoy",
        )
        disp = f"{val * 100.0:+.2f}%" if is_pct_feat else f"{val:+.2f}"
        feature_readings.append(
            {
                "key": f_key,
                "label": FEATURE_LABELS.get(f_key, f_key),
                "raw_value": round(val, 4),
                "display_value": disp,
                "linear_weight": wf["signed_drivers"].get(f_key, 0.0),
                "importance": wf["drivers"].get(f_key, 0.0),
            }
        )
    feature_readings.sort(key=lambda x: -abs(x["linear_weight"]))

    history_monthly = [
        {
            "ym": r["ym"],
            "p_defensive": r["p_defensive"],
            "px_to_sma10_pct": round(r["px_to_sma10"] * 100.0, 2),
            "term_spread": round(r["term_spread_10y_3m"], 2),
            "credit_spread": round(r["credit_spread_baa_10y"], 2),
            "credit_z36": round(r["credit_spread_z36"], 2),
            "fedfunds_chg_12m": round(r["fedfunds_chg_12m"], 2),
            "cpi_yoy_pct": round(r["cpi_yoy"] * 100.0, 2),
            "sahm_rule": round(r["sahm_rule"], 2),
            "tb3ms_pct": r["tb3ms_pct"],
            "shmita_phase": round(r["shmita_phase"], 2),
            "is_shmita": r["is_shmita_year"],
        }
        for r in macro_rows
        if r["ym"] >= "1990-01"
    ]

    # Reference 99-year simulations so browser JS can self-audit against Python
    ref_99_bh = D.simulate_99yr_shmita(1928, 2026, trim_pct=0.0, taxable=False, use_tbills=True)
    ref_99_strict_ira = D.simulate_99yr_shmita(1928, 2026, trim_pct=100.0, taxable=False, use_tbills=True)
    ref_99_tilt_tax = D.simulate_99yr_shmita(1928, 2026, trim_pct=20.0, taxable=True, use_tbills=True)
    ref_99_excl_outliers = D.simulate_99yr_shmita(
        1928, 2026, trim_pct=100.0, taxable=False, use_tbills=True, exclude_1931=True, exclude_2008=True
    )

    from research.forensics import build_forensics_report

    forensics = build_forensics_report(
        end_dt=end_dt,
        existing_ohlcv=ohlcv_map,
        universe_by_ticker=universe_by_ticker,
        cftc_cot=cot_list,
        ticker_names=TICKER_NAMES,
        synthetic=synthetic,
        frozen_calls=frozen_calls,
    )

    sources_active = [
        "Yahoo Finance Daily & 5-Minute Extended-Hours Session-Clock OHLCV",
        "FINRA RegSHO Daily Consolidated Off-Exchange (TRF) Wholesaler Volume",
        "ApeWisdom Reddit Share-of-Talk + StockTwits Sentiment & Supabase Crowd Calls",
        "FRED Public Macro CSVs (GS10, TB3MS, BAA, FEDFUNDS, CPIAUCSL, SAHMREALTIME)",
        f"CFTC Commitments of Traders Socrata API ({len(cot_list)} futures markets, +3d Friday lag)",
        "Wikimedia Pageviews + News RSS Attention Velocity",
        f"Crypto Perpetual Swap Funding ({crypto_fp['source']})",
    ]
    if rtat_rows:
        sources_active.append("Nasdaq Data Link NDAQ/RTAT10 Retail Flow")

    return {
        "meta": {
            "generated_at": clock.isoformat(timespec="seconds"),
            "as_of": last_day,
            "synthetic": synthetic,
            "sources_active": sources_active,
        },
        "retail_vs_pro_forensics": forensics,
        "phase1_macro": {
            "latest": {
                "ym": latest_m["ym"],
                "date": latest_m["date"],
                "p_defensive": latest_m["p_defensive"],
                "ira_equity_weight_pct": round(M.prob_to_equity_weight(latest_m["p_defensive"], "aggressive") * 100.0, 1),
                "taxable_equity_weight_pct": round(M.prob_to_equity_weight(latest_m["p_defensive"], "conservative") * 100.0, 1),
                "tb3ms_pct": latest_m["tb3ms_pct"],
                "gs10_pct": latest_m["gs10_pct"],
                "baa_pct": latest_m["baa_pct"],
                "fedfunds_pct": latest_m["fedfunds_pct"],
                "term_spread_pct": round(latest_m["term_spread_10y_3m"], 2),
                "credit_spread_pct": round(latest_m["credit_spread_baa_10y"], 2),
                "credit_spread_z36": round(latest_m["credit_spread_z36"], 2),
                "fedfunds_chg_12m_pct": round(latest_m["fedfunds_chg_12m"], 2),
                "cpi_yoy_pct": round(latest_m["cpi_yoy"] * 100.0, 2),
                "sahm_rule": round(latest_m["sahm_rule"], 2),
                "px_to_sma10_pct": round(latest_m["px_to_sma10"] * 100.0, 2),
                "above_sma10": bool(latest_m["above_sma10"]),
                "dd_from_52w_high_pct": round(latest_m["dd_from_52w_high"] * 100.0, 2),
                "vol_21d_pct": round(latest_m["vol_21d"] * 100.0, 2),
                "vol_63d_pct": round(latest_m["vol_63d"] * 100.0, 2),
                "vol_ratio_21_63": round(latest_m["vol_ratio_21_63"], 2),
                "shmita": shmita_now,
            },
            "model_gate": {
                "algo": wf["algo"],
                "feature_set": wf["feature_set"],
                "calendar_gate_passed": wf["calendar_gate_passed"],
                "ablation_summary": wf["ablation_summary"],
                "fold_metrics": wf["fold_metrics"],
                "feature_readings": feature_readings,
            },
            "oos_strategies": oos_table,
            "global_etfs": global_etfs,
            "history_monthly": history_monthly,
        },
        "phase2_crowd_pro": {
            "cftc_cot": cot_list,
            "crypto_funding": crypto_fp,
            "nasdaq_rtat10": rtat_rows,
            "retail_participation_history": D.RETAIL_PARTICIPATION_HISTORY,
            "universe_fingerprints": universe_list,
        },
        "phase3_event_shocks": {
            "scenarios": scenarios_out,
        },
        "phase4_bot_overlay": overlay,
        "shmita_explorer": {
            "sp500_annual_tr": {str(k): v for k, v in D.SP500_ANNUAL_TR.items()},
            "tbill_annual": {str(k): v for k, v in D.TBILL_ANNUAL.items()},
            "cycles_99yr": D.SHMITA_CYCLES_99YR,
            "rosh_hashanah_12_cycles": D.ROSH_HASHANAH_12_CYCLES,
            "roadmap_2025_2030": D.CYCLE_ROADMAP_2025_2030,
            "global_cycles": D.GLOBAL_CYCLES,
            "global_9_markets": D.GLOBAL_9_MARKETS,
            "python_verification": {
                "bh_ira_1928_2026": ref_99_bh["final_post_liq"],
                "strict_tbill_ira_1928_2026": ref_99_strict_ira["final_post_liq"],
                "tilt20_taxable_1928_2026": ref_99_tilt_tax["final_post_liq"],
                "strict_excl_1931_2008_ira": ref_99_excl_outliers["final_post_liq"],
            },
        },
    }
