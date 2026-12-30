# Agent Review Brief: 6 Modular "Average Joe vs. Real Stock Broker" Datasets

This directory (`llm_training/datasets/`) contains **6 self-describing, schema-validated, point-in-time datasets (`2,593` structured tabular/JSONL rows + `1,836` SFT/audit prompts = `4,429` verified records)** built specifically so **another AI agent (or quant reviewer) can audit, slice, critique, and train LLMs** on the distinct footprints of non-professional ("Average Joe") retail traders versus institutional stock brokers.

---

## Quick Verification for Reviewing Agents (1-Second Automated Audit)

Before reviewing or training on any file in this directory, run the zero-dependency validator:

```bash
python3 llm_training/datasets/validate_datasets.py --dir llm_training/datasets
```

It checks [`MANIFEST.json`](MANIFEST.json) against every `.csv` and `.jsonl` file and asserts:
1. Exact row and column-header parity across all `.csv` and `.jsonl` pairs.
2. **Zero future lookahead (`visible_as_of <= decision_date`) on `4,429 / 4,429` records** (including FINRA's ~21–28 day OTC venue publication lag, FINRA's +24 day monthly margin-debt release lag, SEC EDGAR `filed <= decision_date`, and CFTC's +4 day Friday release lag).
3. Zero forward-return leakage inside `06_agent_review_cases_and_sft.jsonl` user prompts, and 100% [`../schema.json`](../schema.json) compliance on assistant outputs.

To regenerate all 6 datasets live from official public sources (no API keys required):

```bash
python3 -m research build-review-datasets --out-dir llm_training/datasets
```

---

## Catalog of Datasets & Empirical Findings

### Dataset 01 — FINRA Venue-Level PFOF Retail Wholesalers vs. Institutional ATS Dark Pools
* **Files:** [`01_finra_pfof_wholesaler_vs_ats_darkpool.csv`](01_finra_pfof_wholesaler_vs_ats_darkpool.csv) & [`.jsonl`](01_finra_pfof_wholesaler_vs_ats_darkpool.jsonl) (`1,009` rows)
* **Source:** Official FINRA OTC Transparency Weekly Venue API (`api.finra.org/data/group/otcMarket/name/weeklySummary`), lagged strictly to `initialPublishedDate`.
* **What it solves:** Daily FINRA RegSHO TRF lumps retail wholesalers together with institutional dark pools. This dataset separates **Big-5 Retail PFOF Wholesalers** (`Citadel Securities`, `Virtu Americas`, `Jane Street`, `G1 Execution / Susquehanna`, `Two Sigma`, `HRT`) from **Institutional ATS Dark Pools** (`UBS ATS`, `JPM-X`, `Morgan Stanley Pool`, `Goldman Sigma X2`, `IntelligentCross`, `Barclays ATS`, `Liquidnet`, `IBKR ATS`).
* **Empirical Finding:**
  - Meme/penny retail favorites show **`3x–5.2x` more volume on Big-5 PFOF Wholesalers than all Institutional ATS Dark Pools combined** (e.g., `GPRO` `5.19x` / `64.2%` PFOF vs. `12.4%` ATS; `AMC` `3.30x`; `XRX` `2.94x`), whereas institutional core names route heavily through ATS dark pools (`LMT` `0.43x` PFOF/ATS, `52.7%` ATS; `JPM` `0.51x`; `MSFT` `0.64x`).
  - Across `1,009` weekly observations, **`PFOF_RETAIL_WHOLESALER_DOMINATED` (`N=490`) suffered `-21.68%` average 20-day max drawdown** vs. **`-10.26%` for `INSTITUTIONAL_ATS_DARKPOOL_LED` (`N=369`)** — **more than double (`2.11x`) the tail risk**.

### Dataset 02 — Single-Stock & Sector 2x/3x Leveraged Retail ETF Fever
* **Files:** [`02_single_stock_2x_leveraged_etf_fever.csv`](02_single_stock_2x_leveraged_etf_fever.csv) & [`.jsonl`](02_single_stock_2x_leveraged_etf_fever.jsonl) (`512` rows)
* **Source:** Daily OHLCV across 9 Leveraged Wrapper vs. Institutional Underlying pairs (`NVDL/NVDA`, `TSLL/TSLA`, `MSTU/MSTR`, `CONL/COIN`, `PLTU/PLTR`, `AMDL/AMD`, `AAPU/AAPL`, `SOXL/SMH`, `TQQQ/QQQ`).
* **Empirical Finding:**
  - Retail holders of 2x/3x daily-reset wrappers suffered **`-1.34%` to `-2.94%` in pure 20-day compounding volatility-decay drag** relative to `leverage_multiple × underlying_20d_return`.
  - When retail 2x ETF volume spiked during a `-5%+` underlying selloff (**`RETAIL_2X_CAPITULATION_FLUSH`**, `N=54`), the **unlevered underlying stock rebounded `+3.25%` vs. `SPY` over the next 20 trading days** while the 2x wrapper lost `-2.94%` to volatility drag.

### Dataset 03 — Behavioral & Cognitive Retail Traps (`2020–2026`)
* **Files:** [`03_behavioral_traps_splits_confusion_bagholders.csv`](03_behavioral_traps_splits_confusion_bagholders.csv) & [`.jsonl`](03_behavioral_traps_splits_confusion_bagholders.jsonl) (`233` rows)
* **What it isolates & realized 20-day excess returns vs. `SPY`:**
  1. **`REVERSE_SPLIT_DISTRESSED_DIP_BUY` (`N=7`):** Buying reverse splits (`1:10` compliance/decay splits in `AMC`, `MSTU`, `HERZ`) averaged **`-4.73%` vs. `SPY` over 20d** (`28.6%` win rate, **`-35.36%` max drawdown**).
  2. **`FORWARD_SPLIT_COSMETIC_CHASE` (`N=23`):** Buying on the effective date of a cosmetic forward split (`4:1`, `10:1`, `5:1` — zero change in intrinsic value) averaged **`-3.72%` vs. `SPY` over 20d** (`39.1%` win rate, `-20.28%` max drawdown) as pre-split retail enthusiasm mean-reverted.
  3. **`AVERAGING_DOWN_BROKEN_LOSER` (`N=68`):** Unfiled `>= 2.8x` retail dip-buying volume surges in unprofitable stocks already down `-65%..-95%` from 52-week highs averaged **`-2.98%` vs. `SPY` over 20d** (`36.8%` win rate, **`-33.38%` max drawdown**).
  4. **`WRONG_TICKER_NAME_CONFUSION` (`N=33`):** Unfiled `>= 3x` volume spikes in ticker lookalikes (`SIGL` on *"Use Signal"*, `AMCX` vs. `AMC`, `GMED` vs. `GME`, `APLE` vs. `AAPL`, `HERZ` former `CUBA`) beat `SPY` only **`33.3%`** of the time with **`-35.11%` average 20-day max drawdown**.
  5. **`EARNINGS_HEADLINE_POP_BROKER_FADE` (`N=99`):** `>= +3%` opening gap-ups on SEC earnings filing days that institutions sold all session (`Close < Open` and `CLV <= -0.45`) suffered `-20.80%` 20-day average max drawdowns.

### Dataset 04 — Household Calendar, Payday, Monday Backlog & 7-Bucket Intraday Clock
* **Files:** [`04_calendar_clock_payday_monday_rhythms.csv`](04_calendar_clock_payday_monday_rhythms.csv) & [`.jsonl`](04_calendar_clock_payday_monday_rhythms.jsonl) (`491` rows)
* **Empirical Finding:**
  - **Payday & Tax-Refund Speculation Loses:** High-volume gap chases during **`HOUSEHOLD_PAYDAY_WINDOW` (`1st–3rd` & `15th–17th`)** averaged **`-3.35%` vs. `SPY` over 20d** (`39.6%` win rate; `-2.58%` and `-29.47%` max DD on `PAYDAY_WINDOW_RETAIL_GAP_CHASE`), and **`IRS_TAX_REFUND_SEASON` (`Feb 15 – Apr 15`)** averaged **`-1.75%` vs. `SPY`** (`31.7%` win rate).
  - **December Retail Tax-Loss Dump → January Junk Squeeze:** `DEC_RETAIL_TAX_LOSS_WINDOW` averaged **`-5.09%` vs. `SPY`** (`20%` win rate), while `JANUARY_RETAIL_JUNK_RUSH` rebounded `+16.92%` with extreme `-35.23%` whipsaw drawdowns.
  - **Live 7-Bucket 5-Minute Session Clock:** Records exact `pre_market_pct`, `open_30m_pct`, `ny_lunch_12_1330_pct`, `close_30m_moc_pct`, and `after_hours_pct` across all `51` universe equities (`42` closing-auction broker-clock names vs. `9` morning-heavy retail-clock names).

### Dataset 05 — Macro FINRA Customer Margin Debt vs. Institutional Tail Hedging (`1998–2026`)
* **Files:** [`05_macro_retail_margin_debt_vs_pro_hedging.csv`](05_macro_retail_margin_debt_vs_pro_hedging.csv) & [`.jsonl`](05_macro_retail_margin_debt_vs_pro_hedging.jsonl) (`348` monthly rows)
* **Source:** Official FINRA Margin Statistics (`margin-statistics.xlsx`, lagged `+24` days past month-end) joined with CBOE `VIX9D/VIX` & `SKEW` and CFTC TFF Micro E-Mini Retail vs. Full-Size E-Mini Broker/Asset-Manager futures.
* **Empirical Finding:** `NORMAL_MACRO_LEVERAGE` (`N=252`) averaged **`+2.31%` 60-day `SPY` return** (`70.6%` positive), whereas **`RETAIL_MARGIN_EUPHORIA_PRO_TAIL_HEDGED`** (`YoY margin debt >= +25%` or `36m Z >= +1.5` with `CBOE SKEW >= 145`) slowed to `+1.48%` and **`RETAIL_MARGIN_DELEVERAGING_WASHOUT`** (`YoY margin debt <= -15%`) experienced `-12.73%` average 60-day max drawdowns before marking major cyclical bottoms.

### Dataset 06 — Unified Agent Review & SFT Prompts (`1,836` Cases)
* **File:** [`06_agent_review_cases_and_sft.jsonl`](06_agent_review_cases_and_sft.jsonl) (`1,836` chat examples)
* Ready to inspect or concatenate directly with [`../sft_train.jsonl`](../sft_train.jsonl) (filtering by `metadata.decision_date <= "2024-05-31"` for train, `"2024-07-01" .. "2025-10-31"` for val, and `>= "2025-12-01"` for held-out test!).
