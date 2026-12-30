# Empirical Trading Findings & LLM Training Playbook

This document distills every verified quantitative finding, failure mode, feature formula, and point-in-time rule discovered across **TradeBot**'s live paper accounts, the `2007–2026` **Autopilot** 5-sleeve replay, the `1928–2026` (99-year) & 9-global-market **Shmita** study, and the `1959–2026` live **FRED + Yahoo Finance + CFTC COT + Wikimedia** walk-forward regime engine.

A ready-to-train chat fine-tuning dataset ([`site/llm_training_corpus.jsonl`](../site/llm_training_corpus.jsonl)) is generated automatically via:

```bash
python -m research export-llm --in site/research.json --out site/llm_training_corpus.jsonl
```

---

## 1. Thirteen Hard-Won Empirical Findings (What Works vs. What Loses Money)

### Finding 1 — Why "Never Sell at a Loss" Intraday Momentum Lost `-20.71%` Despite a "100% Win Rate"
- **Evidence (`paper-data/summary.json`, Account #2, Oct–Dec 2026):** Closed `4 of 4` trades for a `100%` closed win rate (`+$136.26` realized P&L), yet total equity fell **`-$2,071.17` (`-20.71%`, `25.09%` max drawdown)** because `5` unclosed losing positions accumulated **`-$2,207.42` in unrealized losses**.
- **Rejected Short-Horizon Ideas (`2007–2026` testing):**
  - Weekly options (`lost nearly everything` to theta + spread friction),
  - Shorting Nasdaq / buying puts in downtrends (`lost money in both 2007–2016 and 2017–2026`),
  - Shorting high-volume stock crashes (`lost money in both halves` due to violent bear-market squeezes),
  - Daily winner/loser mean reversion (`positive gross edge erased by slippage`),
  - Holding `QQQ` intraday-only (`lost money` — equity index drift accrues predominantly overnight).
- **LLM Rule:** Never evaluate a strategy by closed-trade win rate; cap downside with a **`1.5x 14-day ATR` hard stop** or pre-defined time/trend exit.

### Finding 2 — Slow Regime & Term-Structure Switches Beat High-Frequency Trading (`2007–2026`: `23.67%` vs. `10.35%` SPY)
- **Evidence (`site/backtest.json`):**
  - **Bitcoin Trend (`IBIT > 50d SMA`):** `33.3%/yr` (`54.7%` max DD) — note regime concentration (`60.6%/yr` since 2017; excluding Bitcoin lowers Autopilot to `18.1%/yr`).
  - **Turbo Nasdaq (`TQQQ` while `QQQ > 200d SMA`):** `22.5%/yr` (`59.2%` max DD) — avoids 3x daily volatility decay during high-variance downtrends below the 200-day SMA.
  - **Short Volatility (`SVXY` while `VIX < VIX3M`):** `14.1%/yr` (`13.4%` in `2007–2016`, `14.4%` in `2017–now`, `43.8%` max DD) — harvests VIX futures contango carry only when near-term fear is below 3-month fear.
  - **Deep-ITM Options (`0.80 delta QQQ calls`, `>=75 DTE`, rolled at `30 DTE` while `QQQ > 200d SMA`):** `13.6%/yr` (`82.2%` max DD) — rolling at 30 DTE avoids steepest theta decay, though `3%` option slippage makes execution cost critical (`3x` assumed slippage drops overall bot CAGR to `12.9%`).
  - **Weakest Sleeve — Unfiltered Stock Breakouts (`+5%` gap, `+4%` close, `3x` dollar volume, 20-day hold):** Only **`5.2%/yr`** with a **`47.0%` max drawdown** because raw volume/gap filters buy retail euphoria tops alongside institutional earnings repricings.

### Finding 3 — Sweeping Idle `0%` Cash into 3-Month T-Bills (`SGOV`) Is Pure Free Alpha (`+$600k` on Autopilot Replay)
- **Live Portfolio Gap:** When Autopilot's trend switches are off (e.g., `4 of 5` sleeves = `$80,000` sitting in `0%` cash in late Dec 2026), idle cash forfeits `~4.12%/yr` (`+$3,296/yr` risk-free).
- **2007–2026 Replay (`site/research.json`):**
  - `Current Autopilot (0% Idle Cash)`: **`$6.29M`** (`23.67%` CAGR, `-34.3%` Max DD, `0.689` Calmar)
  - `Autopilot + SGOV T-Bill Sweep`: **`$6.89M`** (`24.25%` CAGR, `-34.1%` Max DD, `0.712` Calmar)
  - `Autopilot + SGOV + Phase 1 Macro Risk Guard`: **`$5.67M`** (`23.02%` CAGR, **`-30.7%` Max DD**, **`0.750` Calmar**)

### Finding 4 — Why Blind 7-Year Shmita Timing Is an Outlier Trap, Yet Conditional Non-Linear Macro + Calendar Passed `4/5` Walk-Forward Folds
- **99-Year Audit (`1928–2026`, 14 Cycles, `$10k` IRA):**
  - Strict Year-7 exit to 3M T-Bills reached `$308.23M` (`11.00%` CAGR, `-50.1%` Max DD) vs. Buy & Hold `$127.72M` (`10.02%` CAGR, `-64.8%` Max DD).
  - **Outlier & Tax Reality:** `8 of 14` (`57.1%`) Shmita years finished positive; excluding **just `1931` and `2008`** drops Strict Shmita (`$105.90M`) **behind** Buy & Hold (`$127.72M`). Over `1932–2007` (76 years), Buy & Hold won (`11.21%` vs. `10.63%`). In taxable accounts (`15%` LTCG), 100% Year-7 liquidation loses to Buy & Hold (`$95.34M` vs. `$108.56M`). Exact Rosh Hashanah dates also caused the **1987 Black Monday Cliff Trap** (missing `+37.4%`, then buying back `Sep 24, 1987` right before the Oct 19 crash).
  - **Global 9-Market Proof (`1972–2022`):** Synchronized equity drops (`1973, 2001, 2008, 2022`) reflect global central-bank tightening & Juglar `7–10 yr` credit cycles, not religious selling—**Gold rose in `5 of 8` Shmita cycles** (`+72.9%` in `1972–73`, `+24.5%` in `1986–87`, `+5.5%` in `2007–08`).
- **Live 5-Fold Purged Walk-Forward Ablation Discovery (`1990–2025`, 6-Month Purge Gap):**
  - **Linear `ElasticNet_LR` FAILED (`1/5` folds; Brier `0.2726` worse than Base `0.2640` & 5.7-yr Placebo `0.2656`).** Additive calendar weights add noise.
  - **Depth-2 `Shallow_GBDT` PASSED (`4/5` folds; Brier `0.2416` vs. Base `0.2529` & Placebo `0.2546`; ROC-AUC `0.5364` vs. `0.4770`):** Two-way tree interactions only raise 6-month defensive probability when late-cycle calendar phase coincides with **high CPI YoY inflation (`27.2%` importance, linear weight `+0.461`)**, **elevated 63-day realized volatility (`11.8%`)**, or **Sahm Rule / yield-curve stress**.

### Finding 5 — Tax-Aware Allocation Asymmetry (IRA Dynamic Scaling vs. Taxable 80/20 Tilt)
- **35-Year OOS (`1990–2025`):** High-turnover rules (`10-Month SMA`, `138.9%/yr` turnover) drop from `9.55%` CAGR (IRA) to `7.98%` (Taxable 15% LTCG), trailing taxable Buy & Hold (`10.31%`) by `-233 bps/yr`.
- **Sizing Mapping:**
  - **IRA / 401(k):** Linearly scale equity weight from `100%` (`p_defensive <= 0.40`) down to `20%` (`p_defensive >= 0.75`) with a `10%` rebalance deadband. Across global ETFs (`2010–2026`), this cut `SPY` Max DD from `-23.9%` to `-19.5%` (`0.634` Calmar) and lifted `EEM` CAGR from `4.82%` to `5.51%` (Max DD `-36.6% -> -30.7%`).
  - **Taxable Brokerage:** Cap trims to an **80/20 Tilt** (`p < 0.45 -> 100%`, `0.45..0.65 -> 90%`, `>= 0.65 -> 80%`, `~4.4%/yr` turnover) and direct new cash deposits into `SGOV`.

### Finding 6 — De-Conflating "49% Non-Professional Late Trading" Across Asset Classes
- Retail accounts for **`~20%–22%`** of all-day U.S. equity volume, **`~48%`** of after-hours volume on retail-heavy venues (dominated by odd-lots and 3x leveraged ETFs `SOXL`/`TQQQ`), while **`~50.4%`** is total off-exchange volume (retail wholesalers + institutional dark pools).
- **Forensic Separation Proxies:**
  1. **U.S. TAQ Off-Exchange Ticks (Boehmer et al. MROIB):** Retail buys execute at `(0.60, 0.999)` sub-pennies; retail sells at `(0.001, 0.40)` sub-pennies; **exclude `[0.40, 0.60]` exact half-penny institutional dark-pool midpoints**.
  2. **CFTC Commitments of Traders (Futures, Free Socrata API):** Compare `Non-Reportable` (small retail) 20-week flow z-score (`Z_retail`) vs. `Non-Commercial / Managed Money` (`Z_pro`). *Live Dec 24, 2026 example:* S&P 500 E-Mini showed a **`+6.21σ` divergence** (`Z_retail = +2.98` buying vs. `Z_pro = -3.23` selling) and Nasdaq-100 E-Mini **`+4.26σ`** (`Z_retail = +2.21` vs. `Z_pro = -2.05`), while WTI Crude showed **`-4.23σ` retail capitulation** (`Z_retail = -3.43` vs. `Z_pro = +0.80`).
  3. **Universal OHLCV Fingerprint (Any Market):** `Z_retail` = overnight gap chase + volume surge + fading intraday gap churn; `Z_pro` = closing-auction Close Location Value weighted by relative volume + 5-day sector/benchmark confirmation.

### Finding 7 — Two-Sided Attention + Flow Divergence (`D`) & Geopolitical Event Layers
- **Post-Reddit Durable Attention:** Combine 20-day log-pageview z-scores from **Wikimedia Pageviews REST API** (`Z_wiki`) + news velocity (`Z_news`) into `Z_attn`, signed by retail direction so both euphoria tops and panic dumps are captured:
  $$D_{i,t} = \bigl(0.5 \cdot \operatorname{sign}(Z_{\text{retail}})\max(0, Z_{\text{attn}}) + 0.5 \cdot Z_{\text{retail}}\bigr) - Z_{\text{pro}}$$
- **Four Regimes & Actions:**
  1. `EXIT_LIQUIDITY_TRAP` (`Z_retail > +2.0` & `Z_pro < -1.5`) → `DE_RISK_TO_TBILLS`
  2. `WILD_GOOSE` (`|D| > 2.0` & `|Z_pro| <= 0.5`) → Upside hype (e.g., `HERZ`/formerly `CUBA` closed-end fund when Wikipedia `"Cuba"` views hit `44k/day` with `Z_pro = +0.06`) or downside panic (`GLD` `D = -2.02`). **Never short before exhaustion (`Close < 5d VWAP` or `< prior_day_low`)!**
  3. `QUIET_PRO_REPOSITIONING` (`|Z_attn| < 1.2`, `Z_pro > +1.5`, `D < -1.5`) → `FOLLOW_INSTITUTIONAL_TREND` (especially 2nd-order supply-chain commodities/credit during geopolitical shocks).
  4. `CONFIRMED_MACRO_SHOCK` (`Z_attn > 1.5`, `|Z_retail| > 1.5`, `|Z_pro| > 1.5`, aligned sign) → `SKIP_1ST_ORDER_TRADE_2ND_ORDER`.

### Finding 8 — Mandatory Point-in-Time Data Lags (Preventing Lookahead Illusion in LLM/ML Training)
- **FRED Monthly Macro (`CPI`, `Sahm`, `Baa`, `GS10`, `FEDFUNDS`):** Shift by **`+1 month`** (Month $M$ print is only known in Month $M+1$).
- **CFTC COT Reports:** Shift Tuesday snapshot date by **`+3 calendar days`** to Friday 3:30 PM ET public release.
- **Daily / Intraday Signals:** Execute fills at **`next bar open + slippage`** (`5 bps` liquid core ETFs, `10–20 bps` crowded equities, `300 bps` options), ban after-hours market orders, and enforce a **`>= horizon` purge gap** (`6 months` for 6M macro labels; `20 trading days` for 10D tactical divergence labels) between train and validation sets.

### Finding 9 — Trade-Level Split-Sample Audit (`1,863` Autopilot Replay Trades in `site/data/bot_lessons.json`)
- **10:1 Positive Skew Explains Low Trend Win Rates:** `Turbo TQQQ` won only **`21%`** of `61` trades (`94` days avg hold) yet averaged **`+8.37%`/trade** (`+61.3%` avg win vs. `-6.0%` avg loss, beating SPY by `+5.40%`). `Bitcoin IBIT` won **`32%`** of `78` trades (`+44.5%` avg win vs. `-4.5%` avg loss, beating SPY by `+9.45%`). Meanwhile, `SVXY` beat SPY before 2017 (`+2.07%`/trade) but **lagged SPY by `-0.89%`/trade since 2017** after its post-Volmageddon deleveraging.
- **Only 3 Sub-Rules Held Up Out-of-Sample Across Both Decades (`holds_up: true` in `1,489` Breakout Trades):**
  1. **Jump `> 12%` (`510` trades — Validated Winner):** `+1.76%` avg return, beat SPY by `+0.95%` and beat smaller breakouts by **`+1.28%`** (`+2.45%` pre-2017, `+0.53%` post-2017). Massive catalyst repricings exhibit genuine post-earnings drift (whereas the retired day-trader bot mistakenly *excluded* `>12%` moves!).
  2. **Jump `8%–12%` (`505` trades — Validated Loser):** Trailed SPY by **`-0.62%`** and trailed other breakouts by **`-1.10%`** (`-1.39%` pre-2017, `-0.88%` post-2017).
  3. **Bought When Nasdaq Is `5%–10%` Above 200d SMA (`436` trades — Validated Loser):** Trailed SPY by **`-0.60%`** (`-1.25%` pre-2017, `-0.76%` post-2017).
  4. **Overfit Trap Example (`holds_up: false`):** *"Buy QQQ calls on Thursday"* showed `+14.23%` apparent edge on `88` trades—flagged false by split-sample stability checks.

### Finding 10 — Shmita Monthly `-20%` Crash-Hazard Curve & Daily Warning-Sign Watch Plan (`signals/rules.py`, `signals/shmita.py`)
- **Baseline vs. Peak Crash Hazard (`1928–2026`, 14 Cycles):** Across all months since 1928, a `-20%` S&P 500 drop within 12 months occurs **`16.8%`** of the time. In Cycle Year 5 (`Dec 2026`), historical crash incidence is **`2/14` (`14.3%` — Normal)**. Selling a full year early (`July 1, 2027`) helped only **`2/14` times** (stocks averaged **`+13.9%`** vs. `+3.2%` T-bills).
- **Peak Danger Window & Daily Warning-Sign Watch Plan (`July 1, 2028 → Sep 28, 2030`):** 12-month crash incidence peaks around **`Dec 2028` (`7/14` = `50.0%` — `3x` baseline)**. Replacing rigid calendar exit/entry dates (`1.8x` Buy & Hold, `1.1x` ex-best) with a **daily confirmation watch** (from July 1 before Shmita until 1 year after Shmita ends: **SELL** when S&P 500 is **`>= 10%` below its 252-day high AND `< 200-day SMA`**; **BUY BACK** on a **`>= 20%` rebound** off the post-sale low) achieved **`7.7x` Buy & Hold wealth** (`3.5x` without best cycle, `2.7x` since 1959, `1.03x` median, helped in `8/14` cycles, sitting out only **`6.5` months** on average). All `72` nearby parameter combinations beat Buy & Hold during Shmita watch windows (`2.8x–7.5x`) while **losing in the other 6 non-Shmita cycle years**—confirming conditional late-cycle fragility (caveat: still `N=14` cycles concentrated in `1929–32`, `1973–74`, `2000–02`, `2008`).

### Finding 11 — Live Intraday (`coin_flip` Control) & Social Buzz Normalization Bar (`docs/WATCHER.md`, `docs/CROWD.md`)
- **5-Minute Intraday Watcher (`watch/rules.ts`):** Benchmarks 4 intraday rules (`momentum`, `rebound`, `30-min opening-range breakout`, `last_half_hour` index trend) against a deterministic **`coin_flip` baseline** with identical `1/3` daily-range stops, `2/3` daily-range targets (`2:1` R:R), EOD flatten, next-bar open `+5 bps/side`, and conservative stop-first tie-breaking.
- **Social Crowd Buzz (`crowd/rules.ts`):** Normalizes ApeWisdom Reddit mentions by **share of total stock talk** (`(mentions + 3) / (usual_share + 3) >= 3.0x`, `>= 15` mentions, stripping 61 common uppercase English words like `ALL, IT, NOW, ONE, DD`) and corrects StockTwits' structural retail bullish bias by setting **`UP >= 75%` bullish** and **`DOWN <= 45%` bullish** (`tip`, `fear`, `vibe` lexicons).
- **Hard Promotion Gate:** No intraday or social-buzz rule is trusted until it clears **`60` live trading days, `100` trades/calls, positive return in *both* halves, beats `coin_flip` / `SPY` net of costs, and achieves annualized steadiness (Sharpe) `\ge 2.5`**—with any rule edit resetting the record to zero.

### Finding 12 — Separating Retail "Bad-Data" Flow from Brokers & Professionals (`research/forensics.py`, `docs/FORENSICS.md`)
- **Thesis:** Non-professional traders act on Reddit/StockTwits tips and stale headlines; that flow leaves a microstructure fingerprint distinct from institutional flow. Five free, point-in-time pillars: **(1) social source** (Reddit share-of-talk buzz, tip/vibe mix, echo chamber of ≥80% bullish tags, bullish tags on fear-dominated posts, buying *after* a 4-day news run-up), **(2) order routing** (FINRA RegSHO TRF off-exchange share vs. consolidated volume, dealer short ratio = wholesaler internalization, short-exempt %), **(3) session clock** (first-30m vs. last-30m volume, extended-hours %, gap-and-fade, close vs. intraday VWAP), **(4) mandate exclusion** (under \$5, under \$15M daily dollar volume, 3x ETFs, name-confusion tickers), **(5) confirmation** (sector ETF agreement vs. lone-ticker mirage, CFTC S&P small-trader vs. large-spec divergence).
- **Live evidence (2026-12-24 → 12-28):** off-exchange share SPY `41%`, NVDA `50%`, MU `56%`, XRX `57–63%`, GPRO `69–79%`; short-exempt XRX `9.6%` / GPRO `8.7%` vs. under `1.2%` for large caps; SOXL open-30m `44.8%` vs. close-30m `7.5%` (retail morning rush) while LMT did `17.3%` into the close. Of today's 3 crowd calls (`2026-12-28`), `XRX` (`bad=62.4, pro=0`) and `GPRO` (`bad=59.5, pro=0`) were flagged **bad-data retail traps** while `AMZN` (`bad=31.3, pro=100`, `62%` lit exchange) was confirmed as a **pro-confirmed catalyst** (`4` traps/exit-liquidity names and `10` pro-backed names across 32 audited tickers).
- **Point-in-time rule:** a crowd call is scored only with the verdict computed on its own evening (frozen in `forensic_calls.csv`); older calls without one are `UNSCORED` and excluded from scorecards.
- **Caveats for training:** TRF includes institutional dark pools (a tilt, not a retail count); a high dealer short ratio is market-maker inventory, not bearish conviction; thresholds are hand-set and have **no track record yet**. The same 60-day / 100-call / steadiness 2.5 / both-halves promotion gate applies.

### Finding 13 — 10-Stream `2020–2026` Social/News vs. Real Broker Dataset (`1,079` Episodes, [`llm_training/`](../llm_training/README.md))
- **10 Point-in-Time Streams (`research/social_vs_broker_dataset.py`):** Joins **(A) Multi-platform retail/media signals** — Wikimedia daily viral lookups (`2020–2026` causal 60d z-score), ApeWisdom/Supabase Reddit share-of-talk surges, YouTube finfluencer video velocity & clickbait title `%`, StockTwits cashtag streams & cross-posted X/Twitter/YouTube/Reddit/Facebook/Discord citations, and Google News + HackerNews social-echo headlines — against **(B) Real stock-broker data** — point-in-time SEC EDGAR XBRL fundamentals (`filed <= as_of`: YoY revenue, operating margin, profitability, cash/debt, YoY share dilution `%`), SEC corporate & insider filings (`8-K` Items 2.02/1.01, `10-Q`/`10-K`, `S-3`/`424B5` equity dilution shelves, `Form 144` insider sale notices, `SC 13D/13G` institutional blocks), historical `2020–2026` FINRA RegSHO daily TRF/short-exempt files, CBOE `VIX9D/VIX` short-option fever & `SKEW` tail-put hedging, and CFTC Traders in Financial Futures (`gpe5-46if`, `+4d` release lag) Full-Size E-Mini Dealer/Asset-Manager vs. Micro E-Mini Retail positioning.
- **Empirical `2020–2026` Outcomes (`1,028` settled + `51` live episodes across `51` stocks, net of `10 bps` costs):**
  - **All settled (`2020–2026`):** `BROKER_REAL_DATA` (`N=482`) averaged **`+1.01%`** 20-day excess return vs. `SPY` with **`-12.08%`** max drawdown (`46.9%` trap rate), whereas `RETAIL_NEWS_SOCIAL` (`N=345`) averaged **`-1.45%`** vs. `SPY` with **`-25.58%`** max drawdown (**more than 2x worse drawdown**, `87.2%` trap rate).
  - **Held-out out-of-sample `test` split (`2025-12 .. 2026-11`, `N=143`):** `BROKER_REAL_DATA` beat `RETAIL_NEWS_SOCIAL` by **`+5.20%` over 20 trading days** (`-1.01%` vs. `-6.21%` vs. `SPY`, max drawdown `-13.42%` vs. `-26.23%`).
  - **Best vs. Worst Regimes:** **`RETAIL_PANIC_BROKER_ABSORPTION`** (retail 5d selloff `<= -4.5%` in a profitable, non-diluting stock while brokers buy the 4 PM close) delivered **`+3.79%` 20d excess vs. `SPY` (`71.1%` win rate)**, followed by **`QUIET_BROKER_INSTITUTIONAL_ACCUMULATION` (`+1.43%` 20d vs. `SPY`)**. Conversely, **`STALE_NEWS_HEADLINE_CHASE`** lost **`-9.18%` vs. `SPY` over 5 days**, **`INSIDER_DILUTION_EXIT_LIQUIDITY`** lost **`-2.84%` over 5 days (`-25.01%` max DD)**, and **`SOCIAL_VIRAL_RETAIL_TRAP`** squeezed `+0.59%` at 5d before dropping to **`-1.85%` vs. `SPY` at 20d (`-26.46%` max DD, `92.5%` trap rate)**.
- **Agent-Ready 3-Stage Training Suite ([`llm_training/README.md`](../llm_training/README.md)):** Provides `sft_{train,val,test,live}.jsonl` (with 1-month `>20`-trading-day purge gaps), `dpo_preferences.jsonl` (`707` contrastive broker-vs-finfluencer pairs), `episodes_features_outcomes.csv`, `schema.json`, and `evaluate_agent.py` (CLI benchmark + `compute_verifiable_reward` for `TRL` `GRPOTrainer`).

---

## 2. Fine-Tuning or Grounding Your LLM on `site/llm_training_corpus.jsonl`

Each line in [`site/llm_training_corpus.jsonl`](../site/llm_training_corpus.jsonl) follows the standard chat fine-tuning schema (compatible with OpenAI SFT, Unsloth, Axolotl, TRL `SFTTrainer`, Llama-Factory, and Vertex AI / Gemini fine-tuning adapters):

```json
{
  "messages": [
    {"role": "system", "content": "You are TradeBot Quant Analyst..."},
    {"role": "user", "content": "Evaluate the point-in-time U.S. macro & cycle regime at month-end 2008-09..."},
    {"role": "assistant", "content": "{\"decision\": {...}, \"metrics\": {...}, \"reasoning\": \"...\"}"}
  ],
  "metadata": {
    "id": "macro_2008-09",
    "split": "train",
    "task": "macro_regime_allocation",
    "as_of": "2008-09"
  }
}
```

### Recommended Training Protocol
1. **Filter by `metadata.split`:**
   - Train only on `split == "train"` (`1990-01` through `2019-06` + core empirical principles).
   - Notice `2019-07` through `2019-12` is **intentionally purged** (6-month gap) so no 6-month forward outcome from `2019-06` leaks into `2020-01`.
   - Validate out-of-sample on `split == "val"` (`2020-01` through `2026-05`, covering COVID 2020, the 2022 inflation/Shmita bear market, and 2023–2026 high-rate regimes).
   - Use `split == "live"` (`2026-06+`, CFTC COT, 29 divergence fingerprints, and live `retail_vs_pro_forensics` ticker audits) as held-out live inference benchmarks.
2. **Keep arithmetic in Python tools, judgment in the LLM:** Have Python compute exact rolling z-scores, `vwap_5d`, `atr_14`, FINRA TRF / session-clock scores, and `Shallow_GBDT` `p_defensive` (`python -m research run`), and feed the structured prompt to your fine-tuned LLM to synthesize multi-order event impacts, audit rule compliance, and reject bad-data retail traps before capital is committed.
