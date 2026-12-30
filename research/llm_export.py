"""
Builds a leak-free Supervised Fine-Tuning (SFT) & RAG JSONL corpus for training
an LLM on the empirical macro, Shmita cycle, CFTC COT, and Crowd-vs-Pro rules.

Format: OpenAI / HuggingFace / Unsloth chat JSONL:
  {"messages": [{"role": "system", ...}, {"role": "user", ...}, {"role": "assistant", ...}],
   "metadata": {"id": ..., "split": "train"|"val"|"live", "task": ..., "as_of": ...}}

Leakage Prevention:
  - Monthly macro examples use strictly point-in-time (+1M lagged FRED) inputs.
  - Chronological split enforces a >= 6-month purge gap between train (<= 2019-06)
    and validation (2020-01 .. 2026-06) so 6-month forward labels never overlap.
"""

from __future__ import annotations

import json
from pathlib import Path

from research import models as M

SYSTEM_PROMPT = (
    "You are TradeBot Quant Analyst, an empirical multi-market regime and risk engine. "
    "Evaluate strictly point-in-time macro, trend, calendar, and retail-vs-institutional "
    "flow features. Enforce all execution guardrails: (1) never rely on calendar phase alone "
    "without macro/volatility confirmation; (2) park defensive cash in 3-month T-bills (SGOV), "
    "never 0% idle cash; (3) cap taxable defensive trims at 20% (80/20 tilt) to avoid 15% LTCG "
    "tax drag while scaling IRA exposure dynamically (100% down to 20%); (4) never short an "
    "accelerating Wild-Goose crowd rally until daily close breaks below 5-day VWAP or prior-day "
    "low; (5) enforce 1.5x 14-day ATR hard stops and ban after-hours market orders. Respond with "
    "valid JSON containing `decision`, `metrics`, and `reasoning`."
)


def _macro_examples(report: dict) -> list[dict]:
    """Point-in-time monthly macro + Shmita regime examples (1990-2025) with 6M outcomes."""
    hist = report["phase1_macro"]["history_monthly"]
    out: list[dict] = []

    # Compute 6-month forward stress indicator from monthly history where not directly stored,
    # using OOS p_defensive + realized next-6m trend/Sahm/drawdown transition.
    n = len(hist)
    for i, r in enumerate(hist):
        ym = r["ym"]
        # Chronological split with strict 6-month purge gap (2019-07 .. 2019-12 excluded from train/val)
        if "2019-07" <= ym <= "2019-12":
            continue
        if i + 6 < n:
            split = "train" if ym <= "2019-06" else "val"
            fut = hist[i + 1: i + 7]
            fut_sahm_max = max(x["sahm_rule"] for x in fut)
            fut_min_sma = min(x["px_to_sma10_pct"] for x in fut)
            realized_stress = bool(fut_sahm_max >= 0.50 or fut_min_sma <= -5.0)
        else:
            split = "live"
            realized_stress = bool(r["p_defensive"] >= 0.50)

        p_def = float(r["p_defensive"])
        w_ira = round(M.prob_to_equity_weight(p_def, "aggressive") * 100.0, 1)
        w_tax = round(M.prob_to_equity_weight(p_def, "conservative") * 100.0, 1)
        cyc_yr = min(7, int(float(r["shmita_phase"])) + 1)

        drivers: list[str] = []
        if r["cpi_yoy_pct"] >= 3.5:
            drivers.append(f"elevated CPI inflation ({r['cpi_yoy_pct']:+.2f}% YoY, top defensive risk driver)")
        if r["term_spread"] < 0:
            drivers.append(f"inverted 10Y-3M yield curve ({r['term_spread']:+.2f}%)")
        elif r["term_spread"] >= 1.0:
            drivers.append(f"positively sloped 10Y-3M yield curve ({r['term_spread']:+.2f}%)")
        if r["sahm_rule"] >= 0.50:
            drivers.append(f"triggered Sahm Rule recession signal ({r['sahm_rule']:.2f} >= 0.50)")
        if r["credit_z36"] >= 1.0:
            drivers.append(f"widening Baa-10Y credit spread ({r['credit_spread']:.2f}%, z36={r['credit_z36']:+.2f})")
        if r["px_to_sma10_pct"] < 0:
            drivers.append(f"S&P 500 trading below its 10-month SMA ({r['px_to_sma10_pct']:+.2f}%)")
        else:
            drivers.append(f"S&P 500 holding above its 10-month SMA ({r['px_to_sma10_pct']:+.2f}%)")
        if r["is_shmita"]:
            drivers.append(f"Shmita Year 7 window (phase={r['shmita_phase']:.2f}), evaluated conditionally on macro stress")

        stance = (
            "DEFENSIVE_DE_RISK"
            if p_def >= 0.65
            else ("CAUTIOUS_TILT" if p_def >= 0.45 else "RISK_ON_CORE")
        )

        user_msg = (
            f"Evaluate the point-in-time U.S. macro & cycle regime at month-end {ym} "
            f"(FRED macro inputs carry a strict +1-month publication lag):\n"
            f"- S&P 500 vs 10-Month SMA: {r['px_to_sma10_pct']:+.2f}%\n"
            f"- 10Y-3M Treasury Spread: {r['term_spread']:+.2f}%\n"
            f"- Moody's Baa-10Y Credit Spread: {r['credit_spread']:.2f}% (36M z={r['credit_z36']:+.2f})\n"
            f"- Fed Funds 12M Change: {r['fedfunds_chg_12m']:+.2f}%\n"
            f"- CPI YoY Inflation: {r['cpi_yoy_pct']:+.2f}%\n"
            f"- Sahm Rule Indicator: {r['sahm_rule']:.2f}\n"
            f"- 3-Month T-Bill Yield (SGOV rate): {r['tb3ms_pct']:.2f}%\n"
            f"- 7-Year Shmita Phase: {r['shmita_phase']:.2f} / 7.00 (Cycle Year {cyc_yr}, is_shmita={bool(r['is_shmita'])})\n"
            f"Return target allocations for both IRA and Taxable (15% LTCG) accounts."
        )

        assistant_payload = {
            "decision": {
                "regime_stance": stance,
                "ira_equity_pct": w_ira,
                "ira_sgov_tbill_pct": round(100.0 - w_ira, 1),
                "taxable_equity_pct": w_tax,
                "taxable_sgov_tbill_pct": round(100.0 - w_tax, 1),
                "rebalance_deadband_pct": 10.0,
            },
            "metrics": {
                "p_defensive_6m": round(p_def, 4),
                "tbill_3m_yield_pct": r["tb3ms_pct"],
                "forward_6m_stress_observed": realized_stress if split != "live" else None,
            },
            "reasoning": (
                f"6-month defensive probability is {p_def:.1%} ({stance}), driven by "
                + "; ".join(drivers)
                + f". Park defensive cash in SGOV ({r['tb3ms_pct']:.2f}% 3M T-bill yield) rather than 0% cash, "
                f"and cap taxable trims at {round(100.0 - w_tax, 1)}% to prevent 15% LTCG compounding drag."
            ),
        }

        out.append(
            {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": json.dumps(assistant_payload)},
                ],
                "metadata": {
                    "id": f"macro_{ym}",
                    "split": split,
                    "task": "macro_regime_allocation",
                    "as_of": ym,
                },
            }
        )
    return out


def _crowd_pro_examples(report: dict) -> list[dict]:
    """Ticker-level OHLCV + Wikimedia attention + CFTC COT divergence examples."""
    out: list[dict] = []

    for u in report["phase2_crowd_pro"]["universe_fingerprints"]:
        user_msg = (
            f"Classify Crowd-vs-Pro divergence and execution rules for {u['ticker']} ({u['name']}) "
            f"as of {u['as_of']}:\n"
            f"- Impact Bucket: {u['bucket']}\n"
            f"- Close: ${u['close']:.2f} | 5-Day VWAP: ${u['vwap_5d']:.2f} | Exhausted (<5d VWAP or prior low): {u['exhausted']}\n"
            f"- Returns: 1D {u['ret_1d_pct']:+.2f}%, 5D {u['ret_5d_pct']:+.2f}%, 20D {u['ret_20d_pct']:+.2f}% | Overnight Gap: {u['overnight_gap_pct']:+.2f}%\n"
            f"- Attention Velocity Z_attn: {u['z_attn']:+.2f} (Wikipedia '{u['wiki_topic']}' views={u['wiki_views']}, Z_wiki={u['z_wiki']:+.2f}, Z_news={u['z_news']:+.2f})\n"
            f"- Retail Flow Proxy Z_retail: {u['z_retail']:+.2f}\n"
            f"- Institutional Pro Proxy Z_pro: {u['z_pro']:+.2f}\n"
            f"- 14-Day ATR: ${u['atr_14']:.3f}"
        )
        assistant_payload = {
            "decision": {
                "ticker": u["ticker"],
                "regime": u["regime"],
                "action": u["action"],
                "hard_stop_distance_pct": u["stop_distance_pct"],
                "order_execution": "REGULAR_HOURS_LIMIT_ONLY",
                "after_hours_market_order_allowed": False,
            },
            "metrics": {
                "divergence_D": u["divergence_D"],
                "z_attn": u["z_attn"],
                "z_retail": u["z_retail"],
                "z_pro": u["z_pro"],
                "exhaustion_confirmed": u["exhausted"],
            },
            "reasoning": (
                f"Two-sided Retail-Pro Divergence D = {u['divergence_D']:+.2f} "
                f"(Z_attn={u['z_attn']:+.2f}, Z_retail={u['z_retail']:+.2f}, Z_pro={u['z_pro']:+.2f}), "
                f"placing {u['ticker']} in {u['regime']} -> {u['action']}. "
                + (
                    "Exhaustion is NOT confirmed (close remains above 5-day VWAP), so shorting is strictly prohibited."
                    if u["regime"] == "WILD_GOOSE_ACCELERATING"
                    else f"Enforce a 1.5x ATR hard stop ({u['stop_distance_pct']:.2f}%) during regular market hours only."
                )
            ),
        }
        out.append(
            {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": json.dumps(assistant_payload)},
                ],
                "metadata": {
                    "id": f"ticker_{u['ticker']}_{u['as_of']}",
                    "split": "live",
                    "task": "crowd_pro_ticker_divergence",
                    "as_of": u["as_of"],
                },
            }
        )

    for cot in report["phase2_crowd_pro"]["cftc_cot"]:
        div = cot["divergence"]
        if cot["z_retail"] > 2.0 and cot["z_pro"] < -1.5:
            stance = "EXIT_LIQUIDITY_WARNING"
            note = "Small Non-Reportable retail traders are aggressively buying while Large Speculators distribute."
        elif cot["z_retail"] < -2.0 and cot["z_pro"] > 0.5:
            stance = "RETAIL_CAPITULATION_PRO_BID"
            note = "Small traders are capitulating while institutional/commercial accounts absorb supply."
        else:
            stance = "BALANCED_FUTURES_FLOW"
            note = "No extreme divergence between CFTC Non-Reportables and Large Speculators."

        user_msg = (
            f"Analyze CFTC Commitments of Traders positioning for {cot['label']} "
            f"(Friday release {cot['as_of_release']}, +3d lag enforced, OI={cot['open_interest']:,}):\n"
            f"- Small Non-Reportable Retail Net: {cot['retail_net_pct']:+.2f}% of OI (20W flow Z_retail={cot['z_retail']:+.2f})\n"
            f"- Large Speculator / Managed Money Net: {cot['spec_pro_net_pct']:+.2f}% of OI (20W flow Z_pro={cot['z_pro']:+.2f})\n"
            f"- Commercial Hedger Net: {cot['comm_hedger_net_pct']:+.2f}% of OI"
        )
        assistant_payload = {
            "decision": {"market": cot["label"], "cot_regime": stance},
            "metrics": {
                "cot_flow_divergence_z": div,
                "z_retail": cot["z_retail"],
                "z_pro": cot["z_pro"],
            },
            "reasoning": f"Retail minus Large-Spec 20-week flow z-divergence is {div:+.2f} ({stance}). {note}",
        }
        out.append(
            {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": json.dumps(assistant_payload)},
                ],
                "metadata": {
                    "id": f"cot_{cot['id']}_{cot['as_of_release']}",
                    "split": "live",
                    "task": "cftc_cot_positioning",
                    "as_of": cot["as_of_release"],
                },
            }
        )
    return out


def _empirical_rule_examples() -> list[dict]:
    """Curated empirical lessons discovered across TradeBot's backtests and live runs."""
    lessons = [
        (
            "rule_no_stop_loss_trap",
            "A day-trading bot buys stocks moving >=1.5% on >=1.2x volume, sets a +$2 limit sell, and never sells at a loss automatically. After 9 trades it reports a 100% win rate on 4 closed trades (+$136.26). Is this strategy working?",
            {
                "decision": {"verdict": "FAILING_NEGATIVE_SKEW_TRAP", "deploy_capital": False},
                "metrics": {"closed_win_rate_pct": 100.0, "realized_pnl_usd": 136.26, "unrealized_pnl_usd": -2207.42, "net_return_pct": -20.71},
                "reasoning": "No. In TradeBot's live paper account #2 (Oct–Dec 2026), capping winners at small targets while holding losers without a stop produced a 100% closed win rate (+$136.26) alongside -$2,207.42 in open bag-holding losses (-20.71% net return, 25.1% max drawdown). Always judge strategies on mark-to-market total equity and enforce a 1.5x 14-day ATR hard stop.",
            },
        ),
        (
            "rule_shmita_outlier_and_nonlinear_gate",
            "Should a trading bot hardcode a rule to sell 100% of equities every 7th Hebrew Shmita year because the 99-year S&P 500 backtest (1928–2026) beat Buy & Hold ($308.2M vs $127.7M in an IRA)?",
            {
                "decision": {"hardcode_blind_calendar_exit": False, "use_conditional_nonlinear_gate": True},
                "metrics": {
                    "ira_99yr_strict_shmita_usd": 308225505,
                    "ira_99yr_buy_hold_usd": 127715542,
                    "ira_99yr_excl_1931_2008_usd": 105900928,
                    "positive_shmita_years_ratio": "8/14 (57.1%)",
                    "elasticnet_lr_fold_wins": "1/5 (FAILED)",
                    "shallow_gbdt_fold_wins": "4/5 (PASSED, Brier 0.2416 vs 0.2529 Base & 0.2546 Placebo)",
                },
                "reasoning": "Never hardcode an unconditional Year-7 sell switch: 8 of 14 Shmita years finished positive, removing just 1931 and 2008 drops Strict Shmita ($105.9M) below Buy & Hold ($127.7M), and 15% LTCG taxes make 100% exits lose to Buy & Hold ($95.3M vs $108.6M). However, in 5-fold purged walk-forward testing (1990–2025), a depth-2 Shallow_GBDT with smooth Shmita sin/cos beat both Base Macro and a 5.7-yr Placebo in 4/5 folds because it triggers late-cycle defense ONLY when calendar phase coincides with elevated CPI inflation (27.2% importance), 63-day volatility (11.8%), or Sahm Rule stress.",
            },
        ),
        (
            "rule_autopilot_sleeves_and_sgov_sweep",
            "Across TradeBot Autopilot's 2007–2026 replay (23.67% CAGR vs 10.35% SPY), which of the five bets contributed real edge, which lagged, and how should idle cash be handled?",
            {
                "decision": {
                    "keep_core_switches": ["TQQQ when QQQ > 200d SMA", "SVXY when VIX < VIX3M", "IBIT when IBIT > 50d SMA", "Deep-ITM 0.80-delta QQQ calls >=75 DTE rolled at 30 DTE"],
                    "upgrade_idle_cash": "Sweep 0% cash sleeves into SGOV (3-month T-bills)",
                    "filter_weakest_sleeve": "Gate S&P 500 gap breakouts with Crowd-vs-Pro Divergence D <= 2.0",
                },
                "metrics": {
                    "turbo_cagr_pct": 22.5,
                    "short_vol_cagr_pct": 14.1,
                    "bitcoin_cagr_pct": 33.3,
                    "options_cagr_pct": 13.6,
                    "breakouts_cagr_pct": 5.2,
                    "sgov_sweep_cagr_pct": 24.25,
                    "sgov_plus_macro_guard_calmar": 0.750,
                },
                "reasoning": "Slow trend and VIX term-structure switches drove the gains, whereas blind 5%-gap/3x-volume stock breakouts returned only 5.2%/yr with a 47.0% drawdown due to retail exhaustion traps. Sweeping idle sleeve cash into 3-month T-bills (SGOV) lifts 2007–2026 ending equity from $6.29M to $6.89M (+0.58%/yr CAGR, zero added drawdown), and adding the Phase 1 Macro Risk Guard cuts max drawdown from -34.3% to -30.7% (Calmar 0.689 -> 0.750).",
            },
        ),
        (
            "rule_49pct_retail_microstructure",
            "How should an algorithm interpret the claim that '49% of late stock trades are non-professional traders' and separate retail wild-goose chases from institutional accumulation?",
            {
                "decision": {"use_two_sided_divergence_D": True, "ban_after_hours_market_orders": True},
                "metrics": {
                    "us_all_day_retail_share_pct": 21.9,
                    "after_hours_retail_share_pct": 48.3,
                    "total_off_exchange_share_pct": 50.4,
                    "taq_retail_buy_subpenny_window": "(0.60, 0.999) cents",
                    "taq_retail_sell_subpenny_window": "(0.001, 0.40) cents",
                    "dark_pool_excluded_midpoint": "[0.40, 0.60] cents",
                },
                "reasoning": "Retail is ~20–22% of all-day US equity volume; ~48% is the after-hours retail share on retail-heavy venues, while ~50% is total off-exchange volume (wholesaler sub-penny retail fills plus institutional half-penny dark-pool crosses). Separate them via Boehmer sub-penny MROIB, CFTC COT Non-Reportables vs Large Speculators (+3d Friday lag), or OHLCV overnight gap churn (Z_retail) vs closing-auction CLV + sector confirmation (Z_pro), combined with Wikimedia/news attention into D = (0.5*sign(Z_retail)*max(0, Z_attn) + 0.5*Z_retail) - Z_pro.",
            },
        ),
        (
            "rule_geopolitical_wild_goose_layers",
            "When a sudden geopolitical shock breaks (e.g., Caribbean/Cuba military escalation), how do we separate tradeable institutional moves from retail hype traps?",
            {
                "decision": {
                    "layer_1_direct": "Skip chasing 1st-order gaps (LMT, RTX, CCL) if Z_attn > 1.5 and crowd/pros already repriced",
                    "layer_2_macro": "Prioritize Quiet Pro Repositioning (|Z_attn| < 1.2, Z_pro > +1.5, D < -1.5) in 2nd-order supply-chain assets (crude oil USO, nickel/miners PICK, LatAm FX/credit)",
                    "layer_3_wild_goose": "Flag name-match tickers (HERZ, formerly CUBA closed-end fund) when D > +2.0 and Z_pro <= +0.5; never short until daily close < 5-day VWAP",
                },
                "metrics": {"wild_goose_d_threshold": 2.0, "quiet_pro_z_threshold": 1.5, "atr_hard_stop_mult": 1.5},
                "reasoning": "Breaking headlines trigger instant 1st-order repricing and retail keyword/ticker confusion (e.g. Wikipedia 'Cuba' views spiking to 44k/day while institutional flow Z_pro on HERZ stays near 0.06). Alpha comes from following uncrowded 2nd-order institutional accumulation (D < -1.5, Z_pro > 1.5) and avoiding or fading exhausted Wild-Goose spikes only after 5-day VWAP breaks.",
            },
        ),
        (
            "rule_bot_lessons_breakout_jump_size_and_payoff_asymmetry",
            "Across the 1,863 replayed Autopilot trades (2007–2026), which sub-patterns held up out-of-sample in both 2007–2016 and 2017–2026, and why do low-win-rate trend sleeves make money?",
            {
                "decision": {
                    "validated_winner_holds_up": "Breakouts with jump > 12% (510 trades: +1.76% avg return, beat SPY by +0.95%, +1.28% vs other breakouts; positive in both halves)",
                    "validated_losers_to_skip": [
                        "Breakouts with mid-sized 8–12% jump (505 trades: trailed SPY by -0.62%, -1.10% vs other breakouts in both halves)",
                        "Breakouts bought when Nasdaq is 5–10% above its 200-day SMA (436 trades: trailed SPY by -0.60% in both halves)",
                    ],
                    "rejected_overfit_noise": "Weekday effects such as buying QQQ calls on Thursday (+14.23% in-sample, holds_up=false)",
                },
                "metrics": {
                    "turbo_win_rate_pct": 21.0,
                    "turbo_avg_win_vs_loss_pct": "+61.3% vs -6.0% (10.2x payoff ratio, 94d avg hold)",
                    "bitcoin_win_rate_pct": 32.0,
                    "bitcoin_avg_win_vs_loss_pct": "+44.5% vs -4.5% (9.9x payoff ratio, 31d avg hold)",
                    "svxy_post_2017_vs_spy_pct": -0.89,
                },
                "reasoning": "Trend sleeves win through 10:1 positive skew (+61.3% avg win vs -6.0% avg loss on TQQQ despite a 21% win rate), the mirror image of the failed day-trader bot. In 1,489 stock breakouts, only massive >12% catalyst jumps carried persistent post-earnings drift in both decades, while 8–12% jumps mean-reverted. Note also that SVXY beat SPY by +2.07%/trade before 2017 but lagged by -0.89%/trade after its 2018 deleveraging.",
            },
        ),
        (
            "rule_shmita_crash_hazard_window_and_daily_warning_plan",
            "Within the 7-year Shmita cycle (14 cycles since 1928), when does 12-month crash risk (-20% drop) peak, why is selling a year early a mistake, and how does the daily Shmita Watch-Window warning rule beat fixed calendar dates?",
            {
                "decision": {
                    "sell_year_early_july_2027": False,
                    "watch_window": "July 1 before Shmita year until 1 year after Shmita ends (next: July 1, 2028 -> September 28, 2030)",
                    "daily_sell_trigger_during_watch": "S&P 500 >= 10% below 252-day high AND below 200-day moving average (trade next close)",
                    "daily_buyback_trigger": "S&P 500 >= 20% above lowest close since the sale, or watch window ends",
                    "all_cycle_backup_alarm": "Month-end S&P 500 +-2% hysteresis band around 10-month SMA",
                },
                "metrics": {
                    "baseline_12m_crash_odds_pct": 16.8,
                    "cycle_year_5_dec_2026_crash_odds": "2/14 (14.3% — Normal)",
                    "year_early_july_2027_helped": "2/14 (stocks averaged +13.9% vs +3.2% T-bills)",
                    "peak_dec_2028_crash_odds": "7/14 (50.0% — 3x normal)",
                    "daily_watch_plan_vs_hold": "7.7x Buy & Hold (3.5x ex-best cycle, 2.7x since 1959, 1.03x median, helped 8/14, avg 6.5 months out; 72/72 nearby threshold combos positive in Shmita watch vs mostly losing in other 6 cycle years)",
                },
                "reasoning": "Selling a full year early (July 2027) missed +13.9% average gains and hurt in 12/14 cycles. Replacing rigid July-to-September dates (1.8x, 1.1x ex-best) with a daily warning trigger inside the Shmita watch window (-10% off 1-yr high AND <200d SMA; re-enter on +20% rebound) cut average time out of stocks to 6.5 months and lifted relative wealth to 7.7x (3.5x ex-best, 2.7x since 1959), while failing in the other 6 non-Shmita cycle years—though sample size remains N=14 cycles dominated by 1929–32, 1973–74, 2000–02, and 2008.",
            },
        ),
        (
            "rule_intraday_watcher_and_social_buzz_promotion_bar",
            "What statistical proof and normalization rules are required before promoting a 5-minute day-trading rule or Reddit/StockTwits social-buzz signal into live capital?",
            {
                "decision": {
                    "promote_before_gate": False,
                    "minimum_live_days": 60,
                    "minimum_trades_or_calls": 100,
                    "minimum_annualized_steadiness_sharpe": 2.5,
                    "must_beat_coin_flip_and_both_halves": True,
                },
                "metrics": {
                    "intraday_stop_vs_target": "1/3 daily range stop vs 2/3 daily range target (2:1 R:R, next-bar open + 5 bps/side, stop wins ties)",
                    "reddit_surge_formula": "(mentions + 3) / (usual_share_of_total_talk + 3) >= 3.0 with >= 15 mentions",
                    "stocktwits_skew_thresholds": ">= 75% bullish -> UP; <= 45% bullish -> DOWN (corrects structural retail optimism bias)",
                },
                "reasoning": "Raw social mention counts spike across all tickers on busy Mondays and retail posts skew permanently bullish. Normalizing by share-of-talk (+3 Laplace smoothing), stripping 60+ common English uppercase words (ALL, IT, NOW, ONE, DD), calibrating StockTwits bearishness at <=45% bullish, benchmarking intraday fills against a matched-exit coin_flip control, and restarting the 60-day / 100-trade / 2.5-steadiness clock whenever any parameter changes prevents data-mined illusions.",
            },
        ),
        (
            "rule_retail_bad_data_vs_broker_forensics",
            "How do you tell whether a stock's move is driven by non-professional traders acting on bad data (Reddit tips, stale news) versus brokers and professional institutions, using only free point-in-time data?",
            {
                "decision": {
                    "pillars": ["social_source", "order_routing_finra_trf", "session_clock", "mandate_exclusion", "sector_and_futures_confirmation"],
                    "bad_data_trap_rule": "bad_data >= 52 and pro < 42 -> do not chase; fade only after close < 5-day VWAP",
                    "pro_exit_liquidity_rule": "bad_data >= 42 and pros distributing (gap-and-fade or weak closes under 5d VWAP) -> sell into strength",
                    "quiet_accumulation_rule": "pro >= 58, quiet chatter (buzz < 2x, bad_data < 34), strong closes above 5d VWAP -> follow institutional trend",
                    "score_past_calls_with": "verdict frozen on the call's own evening only",
                    "promote_before_gate": False,
                },
                "metrics": {
                    "bad_data_formula": "0.30*social + 0.26*routing + 0.24*clock + 0.20*mandate (+10 lone-ticker mirage, +4 CFTC small-trader long while mood up)",
                    "off_exchange_share_live_2026_12": "SPY 41%, NVDA 50%, MU 56%, XRX 57-63%, GPRO 69-79%",
                    "short_exempt_live_2026_12_24": "XRX 9.6%, GPRO 8.7% vs <1.2% large caps",
                    "open30_vs_close30_volume": "SOXL 44.8% vs 7.5% (retail morning rush); LMT 17.3% into close",
                },
                "reasoning": "Retail orders acting on social tips are routed to wholesalers (high FINRA TRF share, dealer short internalization, short-exempt prints), cluster in the first 30 minutes and extended hours, chase gaps that fade below VWAP, and concentrate in sub-$5, thin or 3x-leveraged names institutions cannot own. Professional flow shows up on lit exchanges, in the closing auction, with strong close-location and sector/futures agreement. TRF also contains institutional dark pools, so routing is a tilt, not a retail count; the thresholds are hand-set and have no track record yet, so the 60-day / 100-call / 2.5 steadiness gate still applies.",
            },
        ),
        (
            "rule_ten_stream_social_news_vs_broker_empirical_outcomes",
            "Across 2020-2026 empirical market episodes joining social/video/news attention (Reddit, YouTube clickbait, StockTwits/X links, Wikimedia lookups, Google News) with real broker/institutional data (point-in-time SEC EDGAR 8-K/S-3/Form-144 & XBRL margins/share dilution, FINRA TRF & short-exempt, CBOE VIX9D/SKEW, CFTC Full-Size Broker vs Micro-Retail futures), which signals separate losing retail trades from winning broker-backed trades?",
            {
                "decision": {
                    "highest_alpha_setup": "RETAIL_PANIC_BROKER_ABSORPTION (+3.79% 20d excess vs SPY, 71.1% win rate, -11.96% max DD): 5d retail selloff <= -4.5% in a profitable, non-diluting company while brokers buy the lit 4 PM close (CLV >= +0.20)",
                    "steady_core_setup": "QUIET_BROKER_INSTITUTIONAL_ACCUMULATION (+1.43% 20d excess vs SPY, -12.40% max DD): low social/Wiki hype, profitable SEC XBRL margins, flat/shrinking share count, high lit-exchange share, above 5d VWAP",
                    "deadliest_traps": [
                        "SOCIAL_VIRAL_RETAIL_TRAP (-1.85% 20d vs SPY, -26.46% avg max DD, 92.5% trap rate; often squeezes +0.59% at 5d before collapsing, so never chase AND never short above 5d VWAP)",
                        "INSIDER_DILUTION_EXIT_LIQUIDITY (-2.84% 5d vs SPY, -25.01% max DD, 83.2% trap rate): viral hype right into SEC S-3/424B5 equity shelves, >=10% YoY share dilution, or Form 144 insider sales",
                        "STALE_NEWS_HEADLINE_CHASE (-4.62% 1d, -9.18% 5d vs SPY): buying headlines after a >=+7% 4-day run-up has already stalled",
                    ],
                },
                "metrics": {
                    "episodes_2020_2026": 1079,
                    "all_settled_20d_vs_spy": "BROKER_REAL_DATA +1.01% (-12.08% max DD) vs RETAIL_NEWS_SOCIAL -1.45% (-25.58% max DD)",
                    "heldout_test_2025_12_to_2026_11_20d_vs_spy": "BROKER_REAL_DATA -1.01% (-13.42% max DD) vs RETAIL_NEWS_SOCIAL -6.21% (-26.23% max DD) -> +5.20% out-of-sample 20d spread",
                },
                "reasoning": "Real stock brokers check point-in-time SEC XBRL cash flows, share-count dilution, S-3/Form-144 corporate supply, lit-exchange vs FINRA TRF internalization, CBOE SKEW/VIX9D, and CFTC Dealer/Asset-Manager positioning. Social/news traders react to viral YouTube/Reddit/X/headline narratives after price already ran or while management dilutes shares, suffering more than double the 20-day drawdown (-25.6% vs -12.1%).",
            },
        ),
    ]

    return [
        {
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": q},
                {"role": "assistant", "content": json.dumps(ans)},
            ],
            "metadata": {"id": rid, "split": "train", "task": "empirical_trading_principle", "as_of": "2026-12-27"},
        }
        for rid, q, ans in lessons
    ]


def _forensics_examples(report: dict) -> list[dict]:
    """Per-ticker retail bad-data vs. broker/professional verdicts (live split, point-in-time)."""
    fx = report.get("retail_vs_pro_forensics") or {}
    out: list[dict] = []
    for t in fx.get("tickers") or []:
        so, tr, ck, mf = t.get("social") or {}, t.get("finra_trf") or {}, t.get("session_clock") or {}, t.get("mandate_flags") or {}
        user_msg = (
            f"Is {t['ticker']} ({t.get('name', '')}) being driven by retail traders on bad data or by brokers/professionals, as of {fx.get('as_of')}?\n"
            f"- Price ${t.get('price') or 0:.2f} | 1D {t.get('ret_1d_pct') or 0:+.2f}% | 5D {t.get('ret_5d_pct') or 0:+.2f}% | sector {t.get('sector_etf')} 5D {t.get('sector_ret_5d_pct') or 0:+.2f}%\n"
            f"- Social: Reddit buzz {so.get('reddit_buzz_x', 0)}x ({so.get('reddit_mentions', 0)} posts), StockTwits mood {so.get('mood')}, tips {so.get('tip_pct', 0)}%, fear {so.get('fear_pct', 0)}%, vibe {so.get('vibe_pct', 0)}%, stale-news chase {so.get('stale_news_chase')}\n"
            f"- FINRA: off-exchange TRF {tr.get('trf_off_exchange_pct')}%, dealer short ratio {tr.get('dealer_short_ratio_pct')}%, short-exempt {tr.get('short_exempt_pct')}%\n"
            f"- Session clock: extended-hours {ck.get('ext_hours_vol_pct')}%, open-30m {ck.get('open_30m_vol_pct')}%, close-30m {ck.get('close_30m_vol_pct')}%, gap-and-fade {ck.get('gap_and_fade')}, closing-bell bid {ck.get('closing_bell_bid')}\n"
            f"- Mandate flags: sub-$5 {mf.get('sub_5_penny')}, thin {mf.get('thin_liquidity')}, 3x ETF {mf.get('leveraged_retail_etf')}"
        )
        payload = {
            "decision": {
                "ticker": t["ticker"],
                "forensic_regime": t["forensic_regime"],
                "bot_action": t["bot_action"],
                "pro_direction": t.get("pro_direction"),
                "order_execution": "REGULAR_HOURS_LIMIT_ONLY",
            },
            "metrics": {
                "retail_bad_data_score": t["retail_bad_data_score"],
                "pro_conviction_score": t["pro_conviction_score"],
            },
            "reasoning": " ".join(t.get("evidence") or []) or "Balanced lit and off-exchange participation; no edge.",
        }
        out.append(
            {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": json.dumps(payload)},
                ],
                "metadata": {
                    "id": f"forensics_{t['ticker']}_{fx.get('as_of')}",
                    "split": "live",
                    "task": "retail_vs_pro_forensics",
                    "as_of": fx.get("as_of"),
                },
            }
        )
    return out


def _load_packaged_sft_examples(pkg_dir: Path = Path("llm_training")) -> list[dict]:
    """Loads pre-built 10-stream social/news vs. broker SFT splits if present in the repo."""
    out: list[dict] = []
    for sp in ("train", "val", "test", "live"):
        fp = pkg_dir / f"sft_{sp}.jsonl"
        if fp.exists():
            for line in fp.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    out.append(json.loads(line))
    return out


def build_llm_corpus(report: dict, include_packaged: bool = True) -> list[dict]:
    base = _empirical_rule_examples() + _macro_examples(report) + _crowd_pro_examples(report) + _forensics_examples(report)
    if include_packaged and not report.get("meta", {}).get("synthetic"):
        base.extend(_load_packaged_sft_examples())
    return base


def write_llm_corpus_jsonl(report: dict, out_path: Path) -> dict:
    examples = build_llm_corpus(report)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for ex in examples:
            fh.write(json.dumps(ex) + "\n")
    counts: dict[str, int] = {}
    for ex in examples:
        sp = ex["metadata"]["split"]
        counts[sp] = counts.get(sp, 0) + 1
    return {"total_examples": len(examples), "splits": counts, "path": str(out_path)}
