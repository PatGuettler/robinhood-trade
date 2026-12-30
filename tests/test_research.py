"""Unit tests for the 4-phase Regime, Shmita Cycle & Crowd-vs-Pro Research Engine."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from fund.data import ET
from research import __main__ as cli
from research import datasets as D
from research import engine as E
from research import feeds as F
from research import models as M


def test_shmita_rosh_hashanah_boundaries():
    # Sep 6, 2021 is last day of 5781 (Year 6); Sep 7, 2021 is 1 Tishrei 5782 (Year 7 Shmita)
    pre = D.shmita_features("2021-09-06")
    shm = D.shmita_features("2021-09-07")
    assert pre["hebrew_year"] == 5781 and pre["cycle_year"] == 6 and pre["is_shmita_year"] == 0
    assert shm["hebrew_year"] == 5782 and shm["cycle_year"] == 7 and shm["is_shmita_year"] == 1
    assert shm["shmita_phase"] == pytest.approx(6.0, abs=0.01)

    now = D.shmita_features("2026-12-28")
    assert now["hebrew_year"] == 5787 and now["cycle_year"] == 5 and now["is_shmita_year"] == 0
    assert now["next_shmita_hebrew_year"] == 5789
    assert now["next_shmita_start"] == "2028-09-21"


def test_99yr_shmita_backtest_matches_benchmarks_and_outlier_sensitivity():
    bh_ira = D.simulate_99yr_shmita(1928, 2026, trim_pct=0.0, taxable=False, use_tbills=True)
    strict_ira = D.simulate_99yr_shmita(1928, 2026, trim_pct=100.0, taxable=False, use_tbills=True)
    excl_both = D.simulate_99yr_shmita(
        1928, 2026, trim_pct=100.0, taxable=False, use_tbills=True, exclude_1931=True, exclude_2008=True
    )
    bh_tax = D.simulate_99yr_shmita(1928, 2026, trim_pct=0.0, taxable=True, use_tbills=True)
    strict_tax = D.simulate_99yr_shmita(1928, 2026, trim_pct=100.0, taxable=True, use_tbills=True)

    assert bh_ira["cagr_pct"] == pytest.approx(10.02, abs=0.05)
    assert strict_ira["cagr_pct"] == pytest.approx(11.00, abs=0.05)
    assert strict_ira["final_post_liq"] > bh_ira["final_post_liq"]
    # Removing 1931 and 2008 flips Strict Shmita behind Buy & Hold
    assert excl_both["final_post_liq"] < bh_ira["final_post_liq"]
    # Full 100% liquidation every 7th year loses to Buy & Hold after 15% LTCG tax drag
    assert strict_tax["final_post_liq"] < bh_tax["final_post_liq"]


def test_rolling_zscore_has_zero_lookahead():
    series = [float((i * 7) % 13) + 0.2 * i for i in range(45)]
    full = M.rolling_zscore(series, window=20, min_periods=8)
    for k in (10, 22, 35, 44):
        partial = M.rolling_zscore(series[: k + 1], window=20, min_periods=8)
        assert partial[-1] == pytest.approx(full[k], abs=1e-12)


def test_subpenny_mroib_excludes_darkpool_midpoints():
    trades = [
        # $100.005 is an exact half-penny dark-pool midpoint (0.50 cents) -> excluded
        {"timestamp": "2026-12-01T10:00:00", "price": 100.005, "size": 50_000},
        # $100.008 is >0.60 sub-penny -> retail buy
        {"timestamp": "2026-12-01T10:01:00", "price": 100.008, "size": 3_000},
        # $100.002 is <0.40 sub-penny -> retail sell
        {"timestamp": "2026-12-01T10:02:00", "price": 100.002, "size": 1_000},
    ]
    res = M.compute_subpenny_mroib(trades)
    assert len(res) == 1
    assert res[0]["mroib"] == pytest.approx((3000 - 1000) / 4000, abs=1e-4)


def test_divergence_classifier_four_regimes():
    # Exit-liquidity trap: retail buying heavily while pros sell
    d1, r1, a1 = M.classify_divergence(z_attn=2.5, z_retail=2.4, z_pro=-1.8, exhaustion_confirmed=False)
    assert r1 == "EXIT_LIQUIDITY_TRAP" and a1 == "DE_RISK_TO_TBILLS"

    # Wild goose accelerating vs exhausted (guardrail: never short before exhaustion)
    _, r2a, a2a = M.classify_divergence(z_attn=3.2, z_retail=2.6, z_pro=0.1, exhaustion_confirmed=False)
    _, r2b, a2b = M.classify_divergence(z_attn=3.2, z_retail=2.6, z_pro=0.1, exhaustion_confirmed=True)
    assert r2a == "WILD_GOOSE_ACCELERATING" and a2a == "WAIT_FOR_EXHAUSTION_DO_NOT_SHORT"
    assert r2b == "WILD_GOOSE_EXHAUSTED" and a2b == "FADE_MEAN_REVERT"

    # Downside panic wild goose
    _, r3, a3 = M.classify_divergence(z_attn=3.0, z_retail=-2.4, z_pro=-0.1, exhaustion_confirmed=True)
    assert r3 == "WILD_GOOSE_PANIC_EXHAUSTED" and a3 == "BUY_PANIC_REVERSAL"

    # Quiet pro repositioning
    _, r4, a4 = M.classify_divergence(z_attn=0.4, z_retail=0.2, z_pro=2.1, exhaustion_confirmed=False)
    assert r4 == "QUIET_PRO_REPOSITIONING" and a4 == "FOLLOW_INSTITUTIONAL_TREND"

    # Confirmed macro shock (crowd and pros aligned)
    _, r5, a5 = M.classify_divergence(z_attn=2.4, z_retail=2.1, z_pro=1.9, exhaustion_confirmed=False)
    assert r5 == "CONFIRMED_MACRO_SHOCK" and a5 == "SKIP_1ST_ORDER_TRADE_2ND_ORDER"


def test_walk_forward_purge_gap_and_synthetic_report(tmp_path, monkeypatch):
    syn = F.synthetic_bundle(last_day="2026-12-24")
    rows = M.build_phase1_monthly_rows(syn["sp_days"], syn["sp_wealth"], syn["fred"])
    assert len(rows) > 500
    # Last 6 months cannot have forward 6m labels (strictly no future leakage)
    assert all(r["target_defensive"] is None for r in rows[-6:])
    wf = M.run_walk_forward_ablation(rows)
    assert len(wf["ablation_summary"]) == 6
    assert wf["feature_set"] in ("Model_A_Base", "Model_B_Calendar")

    out_json = tmp_path / "site_research.json"
    data_dir = tmp_path / "paper_research"
    monkeypatch.setattr(
        "sys.argv",
        [
            "research",
            "run",
            "--synthetic",
            "--out",
            str(out_json),
            "--data-dir",
            str(data_dir),
            "--fund-dir",
            str(tmp_path / "nonexistent_fund"),
        ],
    )
    assert cli.main() == 0
    report = json.loads(out_json.read_text())
    assert report["meta"]["synthetic"] is True
    assert (data_dir / "latest.json").exists()
    assert (data_dir / "history.csv").exists()
    assert (data_dir / "llm_training_corpus.jsonl").exists()
    assert (data_dir / "paper_audit_log.jsonl").exists()
    fx = json.loads((data_dir / "forensics.json").read_text())
    assert fx["summary"]["tickers_audited"] >= 3
    assert {"BAD_DATA_RETAIL_TRAP", "QUIET_BROKER_ACCUMULATION"} & {t["forensic_regime"] for t in fx["tickers"]}
    assert (data_dir / "forensic_calls.csv").exists()
    assert report["retail_vs_pro_forensics"]["as_of"] == fx["as_of"]
    assert len(report["phase4_bot_overlay"]["live_sleeves"]) == 5
    assert "cuba_shock" in report["phase3_event_shocks"]["scenarios"]

    # Verify standalone export-llm CLI and strict 6-month purge gap (2019-07..2019-12 excluded)
    llm_out = tmp_path / "corpus.jsonl"
    monkeypatch.setattr(
        "sys.argv",
        ["research", "export-llm", "--in", str(out_json), "--out", str(llm_out)],
    )
    assert cli.main() == 0
    lines = [json.loads(line) for line in llm_out.read_text().splitlines() if line.strip()]
    assert len(lines) > 400
    for ex in lines:
        assert [m["role"] for m in ex["messages"]] == ["system", "user", "assistant"]
        parsed_ans = json.loads(ex["messages"][2]["content"])
        assert "decision" in parsed_ans and "metrics" in parsed_ans and "reasoning" in parsed_ans
        if ex["metadata"]["task"] == "macro_regime_allocation":
            assert not ("2019-07" <= ex["metadata"]["as_of"] <= "2019-12")


# ── Retail "bad data" vs. broker / professional forensics ────────────────────

def _series(closes, volume, spread=0.02, close_strength=0.0):
    """Daily bars; close_strength in [-1, 1] places the close within the day's range."""
    from research.feeds import OHLCVSeries

    days = [f"2026-11-{d:02d}" for d in range(1, len(closes) + 1)]
    hi = [c * (1 + spread) for c in closes]
    lo = [c * (1 - spread) for c in closes]
    cl = [l + (h - l) * (0.5 + close_strength / 2) for h, l in zip(hi, lo)]
    return OHLCVSeries(days=days, open=list(closes), high=hi, low=lo, close=cl, adj=cl, volume=[float(volume)] * len(closes))


def test_forensics_flags_penny_hype_as_bad_data_trap():
    from research import forensics as FX

    ser = _series([0.70 + 0.01 * i for i in range(25)], volume=5_000_000, spread=0.06, close_strength=-0.4)
    row = FX.score_ticker_forensics(
        ticker="GPRO", name="GoPro", theme="Meme stocks", daily_ser=ser, sector_ser=_series([100] * 25, 1e7),
        sector_etf="IWM",
        social={"mentions": 18, "buzz": 5.8, "messages": 30, "bull": 14, "bear": 3, "tip": 4, "fear": 9, "vibe": 8, "mood": "up"},
        finra_rows=[{"day": ser.days[-1], "short_vol": 2.4e6, "exempt_vol": 0.35e6, "trf_vol": 4.0e6,
                     "short_ratio": 0.60, "exempt_ratio": 0.087}],
        clock_5m={"ext_hours_vol_pct": 14.2, "open_30m_vol_pct": 31.0, "close_30m_vol_pct": 8.5,
                  "open_to_close_vol_ratio": 3.65, "vwap_diff_pct": -2.4, "gap_and_fade": True, "closing_bell_bid": False},
        wiki_z=0.0, news_z=0.0, sp500_cot_div=0.0,
    )
    assert row["forensic_regime"] == "BAD_DATA_RETAIL_TRAP"
    assert row["retail_bad_data_score"] >= 56 > 44 > row["pro_conviction_score"]
    assert row["mandate_flags"]["sub_5_penny"] and row["mandate_flags"]["thin_liquidity"]
    assert row["finra_trf"]["trf_off_exchange_pct"] == pytest.approx(80.0, abs=0.1)
    assert any("off-exchange" in e for e in row["evidence"])


def test_forensics_recognises_quiet_broker_accumulation():
    from research import forensics as FX

    ser = _series([600 + 2 * i for i in range(25)], volume=1_500_000, spread=0.01, close_strength=0.8)
    row = FX.score_ticker_forensics(
        ticker="LMT", name="Lockheed Martin", theme="Other", daily_ser=ser,
        sector_ser=_series([100 + 0.3 * i for i in range(25)], 1e7), sector_etf="ITA",
        social={"mentions": 4, "buzz": 0.7, "messages": 10, "bull": 5, "bear": 4, "tip": 2, "fear": 1, "vibe": 0, "mood": "split"},
        finra_rows=[{"day": ser.days[-1], "short_vol": 0.21e6, "exempt_vol": 0.002e6, "trf_vol": 0.52e6,
                     "short_ratio": 0.40, "exempt_ratio": 0.003}],
        clock_5m={"ext_hours_vol_pct": 2.1, "open_30m_vol_pct": 13.5, "close_30m_vol_pct": 17.5,
                  "open_to_close_vol_ratio": 0.77, "vwap_diff_pct": 0.45, "gap_and_fade": False, "closing_bell_bid": True},
        wiki_z=0.0, news_z=0.0, sp500_cot_div=0.0,
    )
    assert row["forensic_regime"] == "QUIET_BROKER_ACCUMULATION"
    assert row["pro_direction"] == "accumulating"
    assert row["pro_conviction_score"] >= 58 and row["retail_bad_data_score"] < 36


def test_forensic_call_verdicts_are_point_in_time(tmp_path):
    """Past crowd calls keep the verdict frozen on their own evening; only same-evening verdicts get frozen."""
    from datetime import date

    from research import forensics as FX

    syn = F.synthetic_bundle(last_day="2026-12-24")
    today = date(2026, 12, 24)
    frozen = {("2026-12-24", "NVDA"): {"forensic_regime": "BAD_DATA_RETAIL_TRAP", "retail_bad_data_score": "61.0",
                                        "pro_conviction_score": "20.0", "bot_action": "AVOID_OR_FADE_CONFIRMED",
                                        "trf_off_exchange_pct": "", "short_exempt_pct": ""}}
    rep = FX.build_forensics_report(end_dt=today, existing_ohlcv=syn["ohlcv"], universe_by_ticker={}, cftc_cot=[],
                                    ticker_names={}, synthetic=True, frozen_calls=frozen)
    calls = {c["ticker"]: c for c in rep["audited_crowd_calls"]}
    assert calls["NVDA"]["verdict_timing"] == "frozen_on_call_day"
    assert calls["NVDA"]["forensic_regime"] == "BAD_DATA_RETAIL_TRAP"
    assert calls["NVDA"]["trf_off_exchange_pct"] is None
    assert calls["GPRO"]["verdict_timing"] == "same_evening"
    # NVDA's frozen trap verdict (+1.4% vs SPY) feeds the trap scorecard, not today's re-score
    assert rep["summary"]["settled_trap_calls"] >= 1

    csv_path = tmp_path / "forensic_calls.csv"
    cli._append_forensic_calls_csv(csv_path, rep)
    written = cli._load_frozen_calls(csv_path)
    assert ("2026-12-24", "GPRO") in written and ("2026-12-24", "NVDA") not in written


def test_forensics_separates_leveraged_retail_etf_from_loud_pro_catalyst():
    from research import forensics as FX

    # 3x daily-reset ETFs get 4 PM AP swap rebalance flow, NOT institutional buy-and-hold accumulation
    tqqq_ser = _series([50 + 0.5 * i for i in range(25)], volume=40_000_000, spread=0.015, close_strength=0.7)
    tqqq = FX.score_ticker_forensics(
        ticker="TQQQ", name="ProShares UltraPro QQQ", theme="AI and chips", daily_ser=tqqq_ser,
        sector_ser=_series([500 + 3 * i for i in range(25)], 3e7), sector_etf="QQQ",
        social={"mentions": 5, "buzz": 0.9, "messages": 10, "bull": 6, "bear": 3, "tip": 1, "fear": 1, "vibe": 2, "mood": "split"},
        finra_rows=[{"day": tqqq_ser.days[-1], "short_vol": 8e6, "exempt_vol": 0.08e6, "trf_vol": 16.8e6,
                     "short_ratio": 0.48, "exempt_ratio": 0.004}],
        clock_5m={"ext_hours_vol_pct": 4.0, "open_30m_vol_pct": 22.0, "close_30m_vol_pct": 16.0,
                  "open_to_close_vol_ratio": 1.38, "vwap_diff_pct": 0.3, "gap_and_fade": False, "closing_bell_bid": True},
        wiki_z=0.0, news_z=0.0, sp500_cot_div=0.0,
    )
    assert tqqq["mandate_flags"]["leveraged_retail_etf"] is True
    assert tqqq["pro_direction"] != "accumulating"
    assert tqqq["forensic_regime"] != "QUIET_BROKER_ACCUMULATION"

    # Loud social surge + strong lit-exchange & closing-auction institutional buying -> PRO_CONFIRMED_CATALYST
    amzn_ser = _series([250 + 1.2 * i for i in range(25)], volume=35_000_000, spread=0.01, close_strength=0.8)
    amzn = FX.score_ticker_forensics(
        ticker="AMZN", name="Amazon", theme="Big tech", daily_ser=amzn_ser,
        sector_ser=_series([500 + 2 * i for i in range(25)], 3e7), sector_etf="QQQ",
        social={"mentions": 31, "buzz": 5.1, "messages": 30, "bull": 24, "bear": 4, "tip": 14, "fear": 2, "vibe": 3, "mood": "up"},
        finra_rows=[{"day": amzn_ser.days[-1], "short_vol": 5.5e6, "exempt_vol": 0.04e6, "trf_vol": 13.2e6,
                     "short_ratio": 0.42, "exempt_ratio": 0.003}],
        clock_5m={"ext_hours_vol_pct": 1.8, "open_30m_vol_pct": 16.0, "close_30m_vol_pct": 15.0,
                  "open_to_close_vol_ratio": 1.07, "vwap_diff_pct": 0.5, "gap_and_fade": False, "closing_bell_bid": True},
        wiki_z=0.5, news_z=0.8, sp500_cot_div=0.0,
    )
    assert amzn["forensic_regime"] == "PRO_CONFIRMED_CATALYST"
    assert amzn["pro_conviction_score"] >= 55


# ── 10-Stream Social/News vs. Broker Dataset & Agent Evaluator Tests ─────────

def test_sec_point_in_time_snapshot_has_zero_future_leakage():
    from research import social_vs_broker_dataset as SBD

    bundle = {
        "cik": "0001326380",
        "filings": [
            {"filingDate": "2024-05-10", "form": "144", "items": ""},
            {"filingDate": "2024-05-17", "form": "424B5", "items": ""},
            {"filingDate": "2024-06-07", "form": "8-K", "items": "2.02"},
        ],
        "revs": [
            {"filed": "2023-06-08", "start": "2023-02-01", "end": "2023-04-30", "val": 120_000_000.0},
            {"filed": "2024-06-07", "start": "2024-02-01", "end": "2024-04-30", "val": 90_000_000.0},
        ],
        "op_inc": [
            {"filed": "2023-06-08", "start": "2023-02-01", "end": "2023-04-30", "val": -20_000_000.0},
            {"filed": "2024-06-07", "start": "2024-02-01", "end": "2024-04-30", "val": -30_000_000.0},
        ],
        "net_inc": [{"filed": "2023-06-08", "start": "2023-02-01", "end": "2023-04-30", "val": -15_000_000.0}],
        "ocf": [],
        "cash": [{"filed": "2023-06-08", "start": "", "end": "2023-04-30", "val": 50_000_000.0}],
        "debt": [{"filed": "2023-06-08", "start": "", "end": "2023-04-30", "val": 100_000_000.0}],
        "shares": [
            {"filed": "2023-06-08", "start": "", "end": "2023-05-30", "val": 300_000_000.0},
            {"filed": "2024-06-11", "start": "", "end": "2024-06-10", "val": 420_000_000.0},
        ],
    }
    # On 2024-05-14, the 2024-05-17 424B5 dilution shelf and 2024-06-07 8-K/XBRL MUST NOT be visible
    pit_may14 = SBD.point_in_time_sec_snapshot(bundle, "2024-05-14")
    assert pit_may14["dilution_filing_30d"] is False
    assert pit_may14["has_8k_or_10q_catalyst_3d"] is False
    assert pit_may14["form144_insider_sale_30d"] == 1
    assert pit_may14["share_dilution_yoy_pct"] is None

    # On 2024-05-18, the 424B5 shelf IS visible; on 2024-06-12, the +40% share dilution IS visible
    assert SBD.point_in_time_sec_snapshot(bundle, "2024-05-18")["dilution_filing_30d"] is True
    pit_jun12 = SBD.point_in_time_sec_snapshot(bundle, "2024-06-12")
    assert pit_jun12["share_dilution_yoy_pct"] == pytest.approx(40.0, abs=0.1)
    assert pit_jun12["revenue_yoy_pct"] == pytest.approx(-25.0, abs=0.1)


def test_social_vs_broker_purge_gaps_synthetic_build_and_evaluator(tmp_path, monkeypatch):
    from llm_training import evaluate_agent as EV
    from research import social_vs_broker_dataset as SBD

    # 1-month purge gaps must drop June 2024 and November 2025 to prevent 20d outcome leakage
    assert SBD._split_for_day("2024-05-31", "2026-11-25") == "train"
    assert SBD._split_for_day("2024-06-15", "2026-11-25") is None
    assert SBD._split_for_day("2024-07-01", "2026-11-25") == "val"
    assert SBD._split_for_day("2025-11-14", "2026-11-25") is None
    assert SBD._split_for_day("2025-12-02", "2026-11-25") == "test"
    assert SBD._split_for_day("2026-12-28", "2026-11-25") == "live"

    out_dir = tmp_path / "llm_pkg"
    monkeypatch.setattr(
        "sys.argv",
        ["research", "build-llm-data", "--synthetic", "--out-dir", str(out_dir)],
    )
    assert cli.main() == 0
    for fname in (
        "sft_train.jsonl",
        "sft_val.jsonl",
        "sft_test.jsonl",
        "sft_live.jsonl",
        "dpo_preferences.jsonl",
        "episodes_features_outcomes.csv",
        "dataset_stats.json",
    ):
        assert (out_dir / fname).exists()

    test_rows = [json.loads(l) for l in (out_dir / "sft_test.jsonl").read_text().splitlines() if l.strip()]
    assert len(test_rows) >= 12
    # Prompts must never leak forward 20d returns
    for row in test_rows:
        prompt_txt = row["messages"][1]["content"]
        assert "fwd_excess_vs_spy" not in prompt_txt
        assert "trap_materialized" not in prompt_txt

    # Evaluator & GRPO verifiable reward check
    ev_gold = EV.evaluate_predictions(out_dir / "sft_test.jsonl", out_dir / "sft_test.jsonl")
    assert ev_gold["schema_valid_rate_pct"] == 100.0
    assert ev_gold["primary_actor_accuracy_pct"] == 100.0
    assert ev_gold["opposite_side_error_rate_pct"] == 0.0

    # Mistaking a retail trap for real broker accumulation or returning invalid JSON must be penalized
    trap_row = next(r for r in test_rows if r["metadata"]["primary_actor"] == "RETAIL_NEWS_SOCIAL")
    good_r = EV.compute_verifiable_reward(trap_row["messages"][2]["content"], trap_row["metadata"])
    bad_json = SBD.format_naive_retail_rejected_json({
        "ticker": trap_row["metadata"]["ticker"],
        "as_of": trap_row["metadata"]["as_of"],
        "primary_actor": "RETAIL_NEWS_SOCIAL",
        "vol_ratio_20d": 3.0,
        "ret_5d_pct": 15.0,
    })
    bad_r = EV.compute_verifiable_reward(bad_json, trap_row["metadata"])
    assert good_r > 1.5 and bad_r < 0.0
    assert EV.compute_verifiable_reward("not json", trap_row["metadata"]) == -2.0


def test_modular_average_joe_review_datasets_and_causality_validator(tmp_path, monkeypatch):
    from pathlib import Path
    from llm_training.datasets import validate_datasets as VD

    # 1. Committed live datasets in repo must pass 100% schema & zero-lookahead validation
    live_dir = Path("llm_training/datasets")
    if (live_dir / "MANIFEST.json").exists():
        live_res = VD.validate_suite(live_dir)
        assert live_res["overall"] == "pass"
        assert live_res["error_count"] == 0
        assert live_res["total_rows_verified"] >= 4000

    # 2. Synthetic CLI build + negative test proving lookahead violations are caught
    syn_dir = tmp_path / "rev_pkg"
    monkeypatch.setattr(
        "sys.argv",
        ["research", "build-review-datasets", "--synthetic", "--out-dir", str(syn_dir)],
    )
    assert cli.main() == 0
    syn_res = VD.validate_suite(syn_dir)
    assert syn_res["overall"] == "pass"
    assert syn_res["datasets_checked"] == 6

    # Inject a future visible_as_of > decision_date and confirm validator flags lookahead
    p01 = syn_dir / "01_finra_pfof_wholesaler_vs_ats_darkpool.jsonl"
    rows01 = [json.loads(l) for l in p01.read_text().splitlines() if l.strip()]
    rows01[0]["visible_as_of"] = "2099-01-01"
    p01.write_text("\n".join(json.dumps(r) for r in rows01) + "\n")
    bad_res = VD.validate_suite(syn_dir)
    assert bad_res["overall"] == "fail"
    assert any("LOOKAHEAD VIOLATION" in e for e in bad_res["errors"])
