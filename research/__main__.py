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


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m research", description=__doc__)
    ap.add_argument("command", choices=["run", "export-llm"], nargs="?", default="run")
    ap.add_argument("--in", dest="in_json", default="site/research.json", help="export-llm: input research JSON")
    ap.add_argument("--out", help="Output path (e.g. site/research.json or site/llm_training_corpus.jsonl)")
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

    if args.command == "export-llm":
        report = json.loads(Path(args.in_json).read_text(encoding="utf-8"))
        target = Path(args.out or "site/llm_training_corpus.jsonl")
        stats = write_llm_corpus_jsonl(report, target)
        print(json.dumps(stats, indent=2))
        return 0

    fund_dir = Path(args.fund_dir) if args.fund_dir else None
    bt_path = Path(args.backtest_json) if args.backtest_json else None

    report = generate_research_report(
        synthetic=args.synthetic,
        fund_dir=fund_dir,
        backtest_json_path=bt_path,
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
        _append_history_csv(ddir / "history.csv", report)
        write_llm_corpus_jsonl(report, ddir / "llm_training_corpus.jsonl")
        with (ddir / "paper_audit_log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(report["phase4_bot_overlay"]["advisory_ticket"]) + "\n")

    lat = report["phase1_macro"]["latest"]
    gate = report["phase1_macro"]["model_gate"]
    ov = report["phase4_bot_overlay"]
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
                "autopilot_idle_cash_usd": ov["idle_cash_usd"],
                "annual_sgov_pickup_usd": ov["projected_annual_sgov_yield_usd"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
