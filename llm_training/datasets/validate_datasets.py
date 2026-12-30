#!/usr/bin/env python3
"""
Automated Integrity, Schema & Zero-Lookahead Causality Validator for Reviewing Agents.

Run:
    python3 llm_training/datasets/validate_datasets.py --dir llm_training/datasets

Verifies across all 6 datasets in `MANIFEST.json`:
  1. Every declared `.csv` and `.jsonl` exists and matches `MANIFEST.json` row & column counts.
  2. Strict point-in-time causality: `visible_as_of <= decision_date` on 100% of rows.
  3. Zero outcome leakage in `06_agent_review_cases_and_sft.jsonl` user prompts.
  4. 100% valid TradeBot forensic JSON schema compliance on assistant completions.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

VALID_ACTORS = {"RETAIL_NEWS_SOCIAL", "BROKER_REAL_DATA", "MIXED_CONTESTED"}
VALID_REGIMES = {
    "SOCIAL_VIRAL_RETAIL_TRAP",
    "INSIDER_DILUTION_EXIT_LIQUIDITY",
    "STALE_NEWS_HEADLINE_CHASE",
    "RETAIL_PANIC_BROKER_ABSORPTION",
    "BROKER_FILING_CONFIRMED_CATALYST",
    "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION",
    "BALANCED_NO_EDGE",
}


def validate_suite(ds_dir: Path) -> dict:
    manifest_p = ds_dir / "MANIFEST.json"
    if not manifest_p.exists():
        raise FileNotFoundError(f"Missing MANIFEST.json in {ds_dir}")
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    datasets = manifest.get("datasets") or {}

    errors: list[str] = []
    checked_rows = 0
    causality_checked = 0

    for name, spec in datasets.items():
        expected_rows = int(spec["rows"])
        jsonl_file = ds_dir / spec["jsonl"]
        if not jsonl_file.exists():
            errors.append(f"{name}: missing {spec['jsonl']}")
            continue
        j_rows = [json.loads(l) for l in jsonl_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        if len(j_rows) != expected_rows:
            errors.append(f"{name}: jsonl row mismatch ({len(j_rows)} != {expected_rows})")
        checked_rows += len(j_rows)

        if "csv" in spec:
            csv_file = ds_dir / spec["csv"]
            if not csv_file.exists():
                errors.append(f"{name}: missing {spec['csv']}")
            else:
                with csv_file.open("r", encoding="utf-8") as fh:
                    reader = csv.DictReader(fh)
                    c_rows = list(reader)
                    if list(reader.fieldnames or []) != spec["columns"]:
                        errors.append(f"{name}: CSV column header mismatch")
                    if len(c_rows) != expected_rows:
                        errors.append(f"{name}: CSV row mismatch ({len(c_rows)} != {expected_rows})")

        for idx, r in enumerate(j_rows):
            if name == "06_agent_review_cases_and_sft":
                meta = r.get("metadata") or {}
                vis = str(meta.get("visible_as_of") or "")
                dec = str(meta.get("decision_date") or "")
                prompt_txt = r["messages"][1]["content"]
                if "fwd_excess_vs_spy" in prompt_txt or "ground_truth_outcome" in prompt_txt:
                    errors.append(f"{name}[{idx}]: forward outcome leaked into prompt")
                ans = json.loads(r["messages"][2]["content"])
                cls = ans.get("classification") or {}
                if cls.get("primary_actor") not in VALID_ACTORS or cls.get("driver_regime") not in VALID_REGIMES:
                    errors.append(f"{name}[{idx}]: invalid schema enum in assistant output")
            else:
                vis = str(r.get("visible_as_of") or "")
                dec = str(r.get("decision_date") or "")

            if not vis or not dec:
                errors.append(f"{name}[{idx}]: missing visible_as_of or decision_date")
            elif vis > dec:
                errors.append(f"{name}[{idx}]: LOOKAHEAD VIOLATION visible_as_of={vis} > decision_date={dec}")
            else:
                causality_checked += 1

    return {
        "overall": "pass" if not errors else "fail",
        "datasets_checked": len(datasets),
        "total_rows_verified": checked_rows,
        "causality_assertions_passed": causality_checked,
        "error_count": len(errors),
        "errors": errors[:20],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default="llm_training/datasets", help="Directory containing MANIFEST.json and datasets")
    args = ap.parse_args()
    res = validate_suite(Path(args.dir))
    print(json.dumps(res, indent=2))
    return 0 if res["overall"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
