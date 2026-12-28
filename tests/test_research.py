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
