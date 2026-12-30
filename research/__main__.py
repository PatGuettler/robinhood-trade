"""
CLI for the Regime, Shmita & Crowd-vs-Pro Research Engine:

  python -m research run --out site/research.json --data-dir .paper-data/research --fund-dir .paper-data/fund
  python -m research run --synthetic --out /tmp/research.json
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

from research.engine import generate_research_report

HISTORY_COLS = [
    "as_of",
    "generated_at",
    "p_defensive",
    "ira_equity_weight_pct",
    "taxable_equity_weight_pct",
    "tb3ms_pct",
    "term_spread_pct",
    "credit_spread_pct",
    "sahm_rule",
    "px_to_sma10_pct",
    "shmita_phase",
    "calendar_gate_passed",
    "idle_cash_usd",
]


def _append_history_csv(csv_path: Path, report: dict) -> None:
    lat = report["phase1_macro"]["latest"]
    gate = report["phase1_macro"]["model_gate"]
    ov = report["phase4_bot_overlay"]
    row = {
        "as_of": report["meta"]["as_of"],
        "generated_at": report["meta"]["generated_at"],
        "p_defensive": lat["p_defensive"],
        "ira_equity_weight_pct": lat["ira_equity_weight_pct"],
        "taxable_equity_weight_pct": lat["taxable_equity_weight_pct"],
        "tb3ms_pct": lat["tb3ms_pct"],
        "term_spread_pct": lat["term_spread_pct"],
        "credit_spread_pct": lat["credit_spread_pct"],
        "sahm_rule": lat["sahm_rule"],
        "px_to_sma10_pct": lat["px_to_sma10_pct"],
        "shmita_phase": lat["shmita"]["shmita_phase"],
        "calendar_gate_passed": gate["calendar_gate_passed"],
        "idle_cash_usd": ov["idle_cash_usd"],
    }
    existing_days: set[str] = set()
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                existing_days.add(r.get("as_of", ""))
    if row["as_of"] in existing_days:
        return
    write_header = not csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HISTORY_COLS)
        if write_header:
            w.writeheader()
        w.writerow(row)


FORENSIC_CALL_COLS = [
    "day", "ticker", "crowd_direction", "crowd_reason", "buzz_x", "mentions",
    "call_price", "retail_bad_data_score", "pro_conviction_score", "forensic_regime",
    "bot_action", "trf_off_exchange_pct", "short_exempt_pct",
]


def _load_frozen_calls(csv_path: Path) -> dict[tuple[str, str], dict]:
    """Verdicts recorded on the evening of each crowd call (point-in-time, never rewritten)."""
    if not csv_path.exists():
        return {}
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        return {(r.get("day", ""), r.get("ticker", "")): r for r in csv.DictReader(fh)}


def _append_forensic_calls_csv(csv_path: Path, forensics: dict) -> None:
    # Only freeze verdicts that were computed on the call's own evening.
    calls = [c for c in forensics.get("audited_crowd_calls") or [] if c.get("verdict_timing") == "same_evening"]
    if not calls:
        return
    seen: set[tuple[str, str]] = set()
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                seen.add((r.get("day", ""), r.get("ticker", "")))
    new_rows = [
        {k: c.get(k, "") for k in FORENSIC_CALL_COLS}
        for c in calls
        if (str(c.get("day", "")), str(c.get("ticker", ""))) not in seen
    ]
    if not new_rows:
        return
    write_header = not csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FORENSIC_CALL_COLS)
        if write_header:
            w.writeheader()
        w.writerows(new_rows)


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m research", description=__doc__)
    ap.add_argument(
        "command",
        choices=["run", "export-llm", "build-llm-data", "build-review-datasets"],
        nargs="?",
        default="run",
    )
    ap.add_argument("--in", dest="in_json", default="site/research.json", help="export-llm: input research JSON")
    ap.add_argument("--out", help="Output path (e.g. site/research.json or site/llm_training_corpus.jsonl)")
    ap.add_argument("--out-dir", default="", help="Output package directory (defaults to llm_training or llm_training/datasets)")
    ap.add_argument(
        "--data-dir",
        default=os.environ.get("RESEARCH_DATA_DIR", ""),
        help="Optional paper-data directory to store latest.json, history.csv & audit_log.jsonl",
    )
    ap.add_argument(
        "--fund-dir",
        default=os.environ.get("FUND_DATA_DIR", ".paper-data/fund"),
        help="Path to live Autopilot fund state directory",
    )
    ap.add_argument("--backtest-json", default="site/backtest.json")
    ap.add_argument("--synthetic", action="store_true", help="Use offline synthetic feeds for testing")
    args = ap.parse_args()

    from research.llm_export import write_llm_corpus_jsonl

    if args.command == "build-llm-data":
        from research.social_vs_broker_dataset import build_social_vs_broker_dataset

        stats = build_social_vs_broker_dataset(out_dir=Path(args.out_dir or "llm_training"), synthetic=args.synthetic)
        print(json.dumps(stats, indent=2))
        return 0

    if args.command == "build-review-datasets":
        from research.average_joe_datasets import build_all_review_datasets

        manifest = build_all_review_datasets(out_dir=Path(args.out_dir or "llm_training/datasets"), synthetic=args.synthetic)
        print(json.dumps(manifest, indent=2))
        return 0

    if args.command == "export-llm":
        report = json.loads(Path(args.in_json).read_text(encoding="utf-8"))
        target = Path(args.out or "site/llm_training_corpus.jsonl")
        stats = write_llm_corpus_jsonl(report, target)
        print(json.dumps(stats, indent=2))
        return 0

    fund_dir = Path(args.fund_dir) if args.fund_dir else None
    bt_path = Path(args.backtest_json) if args.backtest_json else None

    frozen = _load_frozen_calls(Path(args.data_dir) / "forensic_calls.csv") if args.data_dir else {}
    report = generate_research_report(
        synthetic=args.synthetic,
        fund_dir=fund_dir,
        backtest_json_path=bt_path,
        frozen_calls=frozen,
    )

    payload = json.dumps(report, indent=1)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload, encoding="utf-8")

    if args.data_dir:
        ddir = Path(args.data_dir)
        ddir.mkdir(parents=True, exist_ok=True)
        (ddir / "latest.json").write_text(payload, encoding="utf-8")
        (ddir / "forensics.json").write_text(
            json.dumps(report["retail_vs_pro_forensics"], indent=1), encoding="utf-8"
        )
        _append_history_csv(ddir / "history.csv", report)
        _append_forensic_calls_csv(ddir / "forensic_calls.csv", report["retail_vs_pro_forensics"])
        write_llm_corpus_jsonl(report, ddir / "llm_training_corpus.jsonl")
        with (ddir / "paper_audit_log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(report["phase4_bot_overlay"]["advisory_ticket"]) + "\n")

    lat = report["phase1_macro"]["latest"]
    gate = report["phase1_macro"]["model_gate"]
    ov = report["phase4_bot_overlay"]
    fr_sum = report["retail_vs_pro_forensics"]["summary"]
    print(
        json.dumps(
            {
                "as_of": report["meta"]["as_of"],
                "synthetic": report["meta"]["synthetic"],
                "macro_model": f"{gate['algo']} | {gate['feature_set']}",
                "calendar_gate_passed": gate["calendar_gate_passed"],
                "p_defensive_6m": lat["p_defensive"],
                "shmita_cycle_year": lat["shmita"]["cycle_year"],
                "shmita_phase": lat["shmita"]["shmita_phase"],
                "tb3ms_pct": lat["tb3ms_pct"],
                "cftc_markets_loaded": len(report["phase2_crowd_pro"]["cftc_cot"]),
                "tickers_fingerprinted": len(report["phase2_crowd_pro"]["universe_fingerprints"]),
                "forensics_audited": fr_sum["tickers_audited"],
                "bad_data_traps_flagged": fr_sum["bad_data_traps_flagged"],
                "pro_backed_accumulations": fr_sum["pro_backed_accumulations"],
                "autopilot_idle_cash_usd": ov["idle_cash_usd"],
                "annual_sgov_pickup_usd": ov["projected_annual_sgov_yield_usd"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
