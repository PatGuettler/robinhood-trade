# Regime, Cycle & Crowd-vs-Pro Data Lab

The **Regime & Crowd Data** tab ([`site/research.html`](../site/research.html)) and [`research/`](../research/) Python package analyze four layers of market data alongside the live [Autopilot fund](AUTOPILOT.md) without changing the audited `RULES_ID` until a rule is promoted:

1. **Slow Macro & Synchronized Calendar Regime (`Phase 1`):**
   - Pulls free public **FRED** macro CSVs (`GS10`, `TB3MS`, `BAA`, `FEDFUNDS`, `CPIAUCSL`, `SAHMREALTIME`) with a strict **+1-month publication lag**, spliced with daily S&P 500 total-return wealth (`^GSPC` + `^SP500TR`).
   - Encodes the continuous Rosh Hashanah-anchored 7-year **Shmita** phase $\phi \in [0, 7)$ and annual fiscal seasonality as smooth `sin`/`cos` features.
   - Runs a **5-fold purged expanding-window walk-forward ablation gate** (`1990–2025`, 6-month purge gap) comparing **Model A (Base Macro)**, **Model B (+Shmita & Annual Calendar)**, and **Model C (+5.7-Year Non-Harmonic Placebo)** across `ElasticNet_LR` and `Shallow_GBDT`. Calendar features only stay active when Model B beats both A and C in $\ge 3$ of 5 folds.
2. **Multi-Market Crowd vs. Institutional Pro Fingerprinting (`Phase 2`):**
   - **CFTC Commitments of Traders (Socrata API):** Separates Small Non-Reportable traders (retail) from Large Speculators and Commercial Hedgers across S&P 500, Nasdaq-100, Crude Oil, Gold, 10Y Treasury, and CME Bitcoin futures (+3-day Friday release lag).
   - **24/7 Crypto Perpetual Funding:** Public BTC perpetual funding rates (`z_retail` leverage chase vs. institutional cash-and-carry).
   - **Universal OHLCV Microstructure Fingerprint:** Overnight gap chase + abnormal volume churn (`z_retail`) vs. closing-auction Close Location Value + benchmark trend confirmation (`z_pro`), 5-day VWAP exhaustion, and `1.5x 14-day ATR` stop distances (plus Boehmer et al. sub-penny `MROIB` tick support).
3. **Post-Reddit Attention & Event Shock Divergence (`Phase 3`):**
   - Combines **Wikimedia Pageviews** + news velocity (`z_attn`) with `z_retail` and `z_pro` into the Two-Sided Divergence Index:
     $$D_{i,t} = (0.5 \cdot \text{sign}(Z_{\text{retail}})\max(0, Z_{\text{attn}}) + 0.5 \cdot Z_{\text{retail}}) - Z_{\text{pro}}$$
   - Classifies assets into `EXIT_LIQUIDITY_TRAP`, `WILD_GOOSE_ACCELERATING` / `EXHAUSTED`, `QUIET_PRO_REPOSITIONING`, `CONFIRMED_MACRO_SHOCK`, or `NEUTRAL`.
4. **Autopilot Bot Overlay & 99-Year / Global Shmita Explorer (`Phase 4`):**
   - Shows live `SGOV` 3-month T-bill yield pickup on Autopilot's idle cash sleeves, Crowd-vs-Pro regime tags on each of the 5 Autopilot bets, a `2007–2026` upgrade replay against `site/backtest.json`, and an interactive `1928–2026` (99-year, 14-cycle) + 9-global-market Shmita simulator verified independently in browser JavaScript and Python.

## Running locally

```bash
# Live public feeds -> updates site/research.json
python -m research run --out site/research.json --fund-dir .paper-data/fund

# Offline deterministic mode (used in CI tests)
python -m research run --synthetic --out /tmp/research.json

# Export leak-free LLM fine-tuning JSONL corpus (train / 6m purge / val / live splits)
python -m research export-llm --in site/research.json --out site/llm_training_corpus.jsonl
```

Retail "bad data" vs. broker/professional flow forensics (Research tab section 6): [docs/FORENSICS.md](FORENSICS.md).

See [docs/LLM_TRAINING_PLAYBOOK.md](LLM_TRAINING_PLAYBOOK.md) for the complete empirical trading findings, feature formulas, point-in-time lag rules, and LLM fine-tuning protocol.
