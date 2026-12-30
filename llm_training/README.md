# Agent-Ready LLM Training Suite: Social/News Retail Flow vs. Real Stock-Broker Data

This directory (`llm_training/`) is a self-contained, zero-lookahead training, preference-tuning, verifiable-reward RL (`GRPO`/`RLVR`), and evaluation suite designed so **another autonomous ML/coding agent can immediately fine-tune and benchmark an LLM** to distinguish:

1. **`RETAIL_NEWS_SOCIAL`** — Trades driven by non-professional traders reacting to **Reddit (`WSB`/share-of-talk surges), X/Twitter finfluencers, YouTube clickbait videos, Facebook/TikTok viral household lookups, and stale mainstream news headlines** (often routed off-exchange through FINRA TRF wholesalers or straight into corporate `S-3`/`424B5` share dilution and `Form 144` insider selling).
2. **`BROKER_REAL_DATA`** — Trades driven by **real stock brokers, institutional desks, and regulated asset managers** acting on **audited SEC EDGAR XBRL fundamentals** (revenue growth, operating margins, positive operating cash flow, share buybacks vs. dilution), **material SEC Form `8-K`/`10-Q`/`10-K` & `SC 13D/13G` filings**, **lit-exchange & closing-auction (`CLV`/`5d VWAP`) execution**, **CBOE `SKEW`/`VIX9D` options pricing**, and **CFTC Full-Size E-Mini Dealer/Asset-Manager vs. Micro E-Mini Retail futures positioning**.
3. **`MIXED_CONTESTED`** — Balanced or contested tape where social/retail and institutional signals conflict (`BALANCED_NO_EDGE` → hold core rules or `SGOV` T-bills rather than forcing a low-edge trade).


> **NEW — 6 Specialized "Average Joe vs. Broker" Review Datasets (`4,429` verified records):**
> See [`datasets/AGENT_REVIEW_GUIDE.md`](datasets/AGENT_REVIEW_GUIDE.md) and [`datasets/MANIFEST.json`](datasets/MANIFEST.json) (validated via `python3 llm_training/datasets/validate_datasets.py`) for modular CSV + JSONL datasets isolating **(1) FINRA Venue-Level PFOF Wholesalers (Citadel/Virtu) vs. Institutional ATS Dark Pools**, **(2) Single-Stock 2x/3x Leveraged ETF Fever & Volatility Drag**, **(3) Behavioral Split, Wrong-Ticker Confusion & Averaging-Down Traps**, **(4) Payday, Monday-Backlog & 7-Bucket Intraday Session Clocks**, **(5) 1998–2026 FINRA Customer Margin Debt vs. CBOE SKEW**, and **(6) `1,836` Multi-Task Review/SFT Prompts**.

---

## 1. Files in `llm_training/` (Ready for Immediate Agent Ingestion)

| File | Format | Records | Purpose |
|---|---|---:|---|
| [`sft_train.jsonl`](sft_train.jsonl) | Chat `messages` + `metadata` | `657` | **Stage 1 Supervised Fine-Tuning (SFT)** (`2020-03-01 .. 2024-05-31`) |
| [`sft_val.jsonl`](sft_val.jsonl) | Chat `messages` + `metadata` | `228` | **Validation / Early Stopping** (`2024-07-01 .. 2025-10-31`, after `2024-06` purge gap) |
| [`sft_test.jsonl`](sft_test.jsonl) | Chat `messages` + `metadata` | `143` | **Held-Out Out-of-Sample Test Benchmark** (`2025-12-01 .. 2026-11`, after `2025-11` purge gap) |
| [`sft_live.jsonl`](sft_live.jsonl) | Chat `messages` + `metadata` | `51` | **Live Inference Benchmark** (`2026-12-28`, enriched with live Reddit + YouTube + StockTwits/X + Google News/HN + 5m session clock) |
| [`dpo_preferences.jsonl`](dpo_preferences.jsonl) | `{prompt, chosen, rejected, metadata}` | `707` | **Stage 2 Direct Preference Optimization (DPO)** — contrasts institutional broker SEC/FINRA analysis (`chosen`) against naive finfluencer/headline-chasing rationales (`rejected`) |
| [`episodes_features_outcomes.csv`](episodes_features_outcomes.csv) | Tabular CSV (`63` columns) | `1,079` | Full numeric feature matrix + realized `+1d/+5d/+20d` excess returns vs. `SPY` and `20d` max drawdown (for GBDT probes, feature attribution, or reward shaping) |
| [`schema.json`](schema.json) | JSON Schema (Draft 2020-12) | 1 | Strict output schema for `response_format` / `response_schema` / vLLM & Outlines guided JSON decoding |
| [`evaluate_agent.py`](evaluate_agent.py) | Python CLI + importable reward fn | — | **Out-of-Sample Evaluator & Stage 3 `GRPO` Verifiable Reward (`compute_verifiable_reward`)** |
| [`dataset_stats.json`](dataset_stats.json) | JSON summary | 1 | Exact split counts, purge boundaries, and realized `2020–2026` forward return & drawdown statistics |

To rebuild or refresh the entire dataset from live free public APIs (no API keys required):

```bash
python3 -m research build-llm-data --out-dir llm_training
```

---

## 2. Strict Zero-Lookahead & Temporal Purge Guarantees

Every training agent **MUST** preserve these temporal safeguards:
1. **Point-in-Time SEC EDGAR Enforcement:** XBRL fundamental series (`Revenue`, `OperatingIncomeLoss`, `NetIncomeLoss`, `OperatingCashFlow`, `Cash`, `LongTermDebt`, `SharesOutstanding`) are filtered strictly by **`filed <= as_of`** (the exact date the `10-Q`/`10-K` was accepted by SEC EDGAR, *never* the fiscal period end date). Corporate filings (`8-K`, `S-3`, `424B5`, `Form 144`, `Form 4`, `SC 13D/13G`) are filtered by `filingDate <= as_of`.
2. **CFTC Friday Release Lag (`+4` calendar days):** Weekly Tuesday CFTC Traders in Financial Futures (`gpe5-46if`) positioning for Full-Size E-Mini (`13874A`) and Micro E-Mini (`13874U`) S&P 500 contracts is shifted `+4` calendar days so Tuesday data is never visible before Friday's 3:30 PM ET public release.
3. **Causal Rolling Lookups:** Wikimedia viral household lookup z-scores (`wiki_z_60d`) use strictly trailing `[t-60 .. t-1]` mean and sample standard deviation (`ddof=1`).
4. **20-Trading-Day Forward-Outcome Purge Gaps:** Because forward ground-truth labels (`metadata.ground_truth_outcome`) span `t+1 .. t+20` trading days (with `10 bps` round-trip execution cost deducted), **June 2024 (`2024-06-01 .. 2024-06-30`)** is completely purged between `train` and `val`, and **November 2025 (`2025-11-01 .. 2025-11-30`)** is completely purged between `val` and `test`.
5. **No Outcome Leakage in Prompts:** `messages` (`system`, `user`, `assistant`) contain **only** observables known at `as_of`. Realized `+1d/+5d/+20d` returns live exclusively in `metadata.ground_truth_outcome` for RLVR/GRPO reward calculation and out-of-sample evaluation.

---

## 3. Empirical Ground-Truth Findings Across `1,079` Real Episodes (`2020–2026`)

### Coarse Actor Comparison (After `10 bps` Round-Trip Friction)

| Split & Primary Actor | Settled $N$ | +1D vs. SPY | +5D vs. SPY | +20D vs. SPY | Beat SPY (20D) | Avg 20D Max Drawdown | 20D Trap Rate ($\le -4\%$ vs. SPY or $\le -12\%$ DD) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **All Settled (`2020–2026`) · `BROKER_REAL_DATA`** | `482` | `-0.21%` | `-0.09%` | **`+1.01%`** | **`52.3%`** | **`-12.08%`** | **`46.9%`** |
| **All Settled (`2020–2026`) · `RETAIL_NEWS_SOCIAL`** | `345` | `-0.76%` | `-1.39%` | **`-1.45%`** | `40.0%` | **`-25.58%`** | **`87.2%`** |
| **Held-Out Test (`2025-12..2026-11`) · `BROKER_REAL_DATA`** | `76` | `-0.35%` | `-0.64%` | **`-1.01%`** | **`46.1%`** | **`-13.42%`** | **`59.2%`** |
| **Held-Out Test (`2025-12..2026-11`) · `RETAIL_NEWS_SOCIAL`** | `44` | `-0.44%` | `-2.66%` | **`-6.21%`** | `31.8%` | **`-26.23%`** | **`88.6%`** |

### Fine-Grained 7-Regime Breakdown (`2020–2026` All Settled)

| Driver Regime | $N$ | +1D vs. SPY | +5D vs. SPY | +20D vs. SPY | Beat SPY (20D) | Avg 20D Max DD | Key Signature |
|---|---:|---:|---:|---:|---:|---:|---|
| **`RETAIL_PANIC_BROKER_ABSORPTION`** | `38` | **`+0.84%`** | **`+1.66%`** | **`+3.79%`** | **`71.1%`** | `-11.96%` | 5d retail selloff (`<= -4.5%`) in profitable, non-diluting firm while brokers bid the 4 PM close (`CLV >= +0.20`) |
| **`QUIET_BROKER_INSTITUTIONAL_ACCUMULATION`** | `147` | `+0.02%` | `-0.38%` | **`+1.43%`** | **`52.4%`** | `-12.40%` | Low social/Wiki noise, strong SEC XBRL margins & buybacks, high lit-exchange share, closing above `5d VWAP` |
| **`BROKER_FILING_CONFIRMED_CATALYST`** | `297` | `-0.45%` | `-0.16%` | **`+0.45%`** | `49.8%` | `-11.95%` | Fresh SEC `8-K`/`10-Q`/`10-K` filing backed by profitable fundamentals & lit execution |
| **`BALANCED_NO_EDGE`** | `201` | `-0.14%` | `+0.02%` | `-0.34%` | `42.8%` | `-20.10%` | Mixed retail and broker signals — stay in core rules / `SGOV` |
| **`INSIDER_DILUTION_EXIT_LIQUIDITY`** | `179` | `-0.84%` | **`-2.84%`** | **`-1.32%`** | `42.5%` | **`-25.01%`** | Viral social/news surge into active SEC `S-3`/`424B5` equity shelf, `>= +10%` YoY share dilution, or `Form 144` insider sales |
| **`SOCIAL_VIRAL_RETAIL_TRAP`** | `159` | `-0.50%` | `+0.59%` | **`-1.85%`** | `36.5%` | **`-26.46%`** | High Wiki/Reddit/YouTube hype + high FINRA TRF/short-exempt (`92.5%` trap rate; squeezes ~5d before `-26%` collapse — never chase, never short before `5d VWAP` break!) |
| **`STALE_NEWS_HEADLINE_CHASE`** | `7` | **`-4.62%`** | **`-9.18%`** | `+4.22%` | `57.1%` | `-20.58%` | Chasing headlines after a `+7%+` 4d run-up has already stalled causes immediate `-9.2%` 5-day mean-reversion pain |

---

## 4. Recommended 3-Stage Training Recipe for Another Agent

### Stage 1: Supervised Fine-Tuning (SFT)
Train on `sft_train.jsonl` (`messages` field only) and validate on `sft_val.jsonl`. Never include `sft_test.jsonl` or `sft_live.jsonl` in training:

```bash
# Strip metadata if targeting OpenAI / Vertex AI / strict messages-only trainers:
jq -c '{messages}' llm_training/sft_train.jsonl > /tmp/openai_sft_train.jsonl
jq -c '{messages}' llm_training/sft_val.jsonl   > /tmp/openai_sft_val.jsonl
```

### Stage 2: Contrastive Direct Preference Optimization (DPO)
Fine-tune the SFT checkpoint on `dpo_preferences.jsonl` (`beta = 0.1`, learning rate `5e-7 .. 1e-6`). Each row pairs the same point-in-time prompt with:
- `chosen`: Institutional broker reasoning citing SEC filings, XBRL operating margins/share dilution, FINRA TRF vs. lit share, and regular-hours limit rules.
- `rejected`: Plausible social-media / headline-chasing reasoning that overweights viral buzz or ignores dilution and off-exchange internalization.

```python
from datasets import load_dataset
from trl import DPOConfig, DPOTrainer

ds = load_dataset("json", data_files={"train": "llm_training/dpo_preferences.jsonl"})["train"]
train_ds = ds.filter(lambda r: r["metadata"]["split"] == "train")
val_ds   = ds.filter(lambda r: r["metadata"]["split"] == "val")
```

### Stage 3: Verifiable-Reward RL (`GRPO` / `RLVR`) & Held-Out Benchmarking
Use [`evaluate_agent.py`](evaluate_agent.py) both as a **verifiable reward function** during `GRPOTrainer` rollouts (on `sft_train.jsonl`, where `metadata.ground_truth_outcome` rewards backing `BROKER_REAL_DATA` winners and avoiding `RETAIL_NEWS_SOCIAL` traps) and as the final **out-of-sample benchmark** on `sft_test.jsonl`:

```python
from llm_training.evaluate_agent import compute_verifiable_reward

def grpo_reward_fn(completions, metadata, **kwargs):
    # completions: list of generated strings; metadata: list of metadata dicts
    return [compute_verifiable_reward(c, m) for c, m in zip(completions, metadata)]
```

Evaluate your trained model's predictions on the untouched `sft_test.jsonl` split:

```bash
python3 llm_training/evaluate_agent.py \
    --gold llm_training/sft_test.jsonl \
    --preds my_model_test_predictions.jsonl
```

Target benchmark gates on `sft_test.jsonl` before deploying an LLM advisory agent:
- `schema_valid_rate_pct >= 99.0%` (use [`schema.json`](schema.json) for constrained decoding)
- `opposite_side_error_rate_pct <= 10.0%` (rarely confuses `RETAIL_NEWS_SOCIAL` with `BROKER_REAL_DATA`)
- `retail_trap_recall_pct >= 80.0%`
- Positive spread between `model_broker_picks_avg_excess_vs_spy_20d_pct` and `model_flagged_retail_traps_avg_excess_vs_spy_20d_pct`.
