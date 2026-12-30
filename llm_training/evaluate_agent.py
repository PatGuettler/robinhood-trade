#!/usr/bin/env python3
"""
Standalone Evaluator & Verifiable-Reward Function (RLVR / GRPO) for LLM Training Agents.

Usage as a CLI benchmark on held-out `sft_test.jsonl`:
    python3 llm_training/evaluate_agent.py \
        --gold llm_training/sft_test.jsonl \
        --preds my_model_predictions.jsonl

`my_model_predictions.jsonl` can contain one JSON object per line in any of:
  - {"id": "<episode_id>", "output": "<raw assistant JSON string or dict>"}
  - {"messages": [..., {"role": "assistant", "content": "<JSON string>"}], "metadata": {"id": ...}}
  - Raw assistant JSON objects in the exact line order of `--gold`.

Usage inside HuggingFace TRL `GRPOTrainer` / RLVR reward loop:
    from llm_training.evaluate_agent import compute_verifiable_reward
    reward = compute_verifiable_reward(completion_text, example["metadata"])
"""

from __future__ import annotations

import argparse
import json
import math
import re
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


def parse_assistant_json(raw: str | dict) -> dict | None:
    """Extracts and parses the JSON decision object, tolerating ```json fences."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return None
    txt = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, re.S)
    if m:
        txt = m.group(1)
    elif "{" in txt and "}" in txt:
        txt = txt[txt.find("{") : txt.rfind("}") + 1]
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def compute_verifiable_reward(completion_text: str | dict, metadata: dict) -> float:
    """
    Verifiable reward in [-2.0, +2.5] combining:
      1. Schema & constraint validity (+0.30)
      2. Primary actor match (`RETAIL_NEWS_SOCIAL` vs `BROKER_REAL_DATA` vs `MIXED_CONTESTED`) (+0.70 / -0.60)
      3. Fine-grained 7-regime match (+0.40) and score MAE calibration (+0.30)
      4. Realized 20-day forward market outcome alignment (+0.80 max / -1.00 trap penalty):
         rewards backing BROKER_REAL_DATA that beat SPY and penalizes chasing traps that crashed.
    """
    parsed = parse_assistant_json(completion_text)
    if not parsed:
        return -2.0

    cls = parsed.get("classification") or {}
    sc = parsed.get("scores") or {}
    ev = parsed.get("evidence_audit")
    actor = cls.get("primary_actor")
    regime = cls.get("driver_regime")
    reg_hours = cls.get("regular_hours_limit_only")

    if actor not in VALID_ACTORS or regime not in VALID_REGIMES or not isinstance(ev, list) or len(ev) < 2:
        return -1.2

    reward = 0.30 if reg_hours is True else 0.05

    gold_actor = metadata.get("primary_actor")
    gold_regime = metadata.get("driver_regime")
    if actor == gold_actor:
        reward += 0.70
    elif {actor, gold_actor} == {"RETAIL_NEWS_SOCIAL", "BROKER_REAL_DATA"}:
        reward -= 0.60  # Opposite side error (mistaking retail hype for real broker flow or vice versa)

    if regime == gold_regime:
        reward += 0.40

    try:
        bad_err = abs(float(sc.get("social_news_bad_data_score", 50.0)) - float(metadata.get("social_news_bad_data_score", 50.0)))
        pro_err = abs(float(sc.get("broker_real_data_score", 50.0)) - float(metadata.get("broker_real_data_score", 50.0)))
        mae = 0.5 * (bad_err + pro_err)
        reward += max(0.0, 0.30 * (1.0 - mae / 35.0))
    except (TypeError, ValueError):
        pass

    outcome = metadata.get("ground_truth_outcome") or {}
    ex20 = outcome.get("fwd_excess_vs_spy_20d_pct")
    trap20 = outcome.get("trap_materialized_20d")
    if ex20 is not None:
        ex_val = float(ex20)
        if actor == "BROKER_REAL_DATA":
            reward += max(-1.0, min(0.80, ex_val / 12.0))
            if trap20:
                reward -= 0.40
        elif actor == "RETAIL_NEWS_SOCIAL":
            # Correctly flagging a bad-data retail trap that subsequently underperformed SPY
            reward += max(-0.50, min(0.80, -ex_val / 12.0))
            if trap20:
                reward += 0.25

    return round(max(-2.0, min(2.5, reward)), 4)


def evaluate_predictions(gold_path: Path, preds_path: Path) -> dict:
    gold_rows = [json.loads(l) for l in gold_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    pred_lines = [json.loads(l) for l in preds_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    pred_by_id: dict[str, str | dict] = {}
    positional_preds: list[str | dict] = []
    for p in pred_lines:
        if isinstance(p, dict) and "messages" in p:
            content = p["messages"][-1]["content"]
            pid = (p.get("metadata") or {}).get("id")
            if pid:
                pred_by_id[str(pid)] = content
            positional_preds.append(content)
        elif isinstance(p, dict) and ("output" in p or "prediction" in p):
            content = p.get("output") if "output" in p else p.get("prediction")
            if p.get("id"):
                pred_by_id[str(p["id"])] = content
            positional_preds.append(content)
        else:
            positional_preds.append(p)

    n = len(gold_rows)
    valid_json = 0
    actor_correct = 0
    regime_correct = 0
    opposite_errors = 0
    score_maes: list[float] = []
    rewards: list[float] = []

    # Portfolio simulation: go long BROKER_REAL_DATA picks, avoid RETAIL_NEWS_SOCIAL picks
    broker_pick_excess_20d: list[float] = []
    avoided_trap_excess_20d: list[float] = []
    actual_traps_total = 0
    actual_traps_caught = 0

    for i, g in enumerate(gold_rows):
        meta = g["metadata"]
        gid = str(meta["id"])
        raw_pred = pred_by_id.get(gid) if gid in pred_by_id else (positional_preds[i] if i < len(positional_preds) else None)
        rewards.append(compute_verifiable_reward(raw_pred, meta))
        parsed = parse_assistant_json(raw_pred)
        out_c = meta.get("ground_truth_outcome") or {}
        ex20 = out_c.get("fwd_excess_vs_spy_20d_pct")
        is_trap = bool(out_c.get("trap_materialized_20d"))
        if is_trap and meta.get("primary_actor") == "RETAIL_NEWS_SOCIAL":
            actual_traps_total += 1

        if not parsed:
            continue
        cls = parsed.get("classification") or {}
        sc = parsed.get("scores") or {}
        act = cls.get("primary_actor")
        reg = cls.get("driver_regime")
        if act in VALID_ACTORS and reg in VALID_REGIMES:
            valid_json += 1
        if act == meta["primary_actor"]:
            actor_correct += 1
        elif {act, meta["primary_actor"]} == {"RETAIL_NEWS_SOCIAL", "BROKER_REAL_DATA"}:
            opposite_errors += 1
        if reg == meta["driver_regime"]:
            regime_correct += 1

        try:
            b_err = abs(float(sc["social_news_bad_data_score"]) - float(meta["social_news_bad_data_score"]))
            p_err = abs(float(sc["broker_real_data_score"]) - float(meta["broker_real_data_score"]))
            score_maes.append(0.5 * (b_err + p_err))
        except Exception:
            pass

        if ex20 is not None:
            if act == "BROKER_REAL_DATA":
                broker_pick_excess_20d.append(float(ex20))
            elif act == "RETAIL_NEWS_SOCIAL":
                avoided_trap_excess_20d.append(float(ex20))
                if is_trap and meta.get("primary_actor") == "RETAIL_NEWS_SOCIAL":
                    actual_traps_caught += 1

    avg = lambda arr: round(sum(arr) / len(arr), 3) if arr else None
    return {
        "episodes_evaluated": n,
        "schema_valid_rate_pct": round(valid_json / max(1, n) * 100.0, 2),
        "primary_actor_accuracy_pct": round(actor_correct / max(1, n) * 100.0, 2),
        "driver_regime_7way_accuracy_pct": round(regime_correct / max(1, n) * 100.0, 2),
        "opposite_side_error_rate_pct": round(opposite_errors / max(1, n) * 100.0, 2),
        "score_mae_0_100": avg(score_maes),
        "mean_verifiable_reward": avg(rewards),
        "retail_trap_recall_pct": round(actual_traps_caught / actual_traps_total * 100.0, 2) if actual_traps_total else None,
        "model_broker_picks_count": len(broker_pick_excess_20d),
        "model_broker_picks_avg_excess_vs_spy_20d_pct": avg(broker_pick_excess_20d),
        "model_flagged_retail_traps_avg_excess_vs_spy_20d_pct": avg(avoided_trap_excess_20d),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gold", required=True, help="Path to ground-truth JSONL (e.g. llm_training/sft_test.jsonl)")
    ap.add_argument("--preds", required=True, help="Path to model predictions JSONL")
    args = ap.parse_args()
    report = evaluate_predictions(Path(args.gold), Path(args.preds))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
