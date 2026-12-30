# Retail "bad data" vs. brokers and professionals

Everyday traders often buy off Reddit threads, StockTwits tips and old headlines. Professionals (brokers, funds, market makers)
trade off fundamentals, flows and their own mandates. This page explains how the bot tells the two apart for each stock, every evening.

* **Code:** [`research/forensics.py`](../research/forensics.py), run inside `python -m research run` (the evening `fund.yml` job).
* **Output:** `retail_vs_pro_forensics` in `site/research.json`, plus `forensics.json` and `forensic_calls.csv` in
  paper-data `research/`, and the `forensics` document in Supabase.
* **Where to look:** Research tab → **6 · Retail Bad-Data vs. Brokers**, and the **Brokers vs. Crowd** columns on the Crowd tab.
* **Status:** advisory only. Nothing here changes Autopilot trades.

## Which stocks are checked

The ~18 stocks with the biggest Reddit surges right now, every stock the crowd watcher made a 3 PM call on, and a fixed core list
(SPY, QQQ, TQQQ, SOXL, SVXY, IBIT, NVDA, LMT, HERZ). About 30 a night.

## The five pillars

| Pillar | Retail "bad data" looks like | Professional looks like | Free source |
|---|---|---|---|
| 1. Social source | Reddit buzz well above usual, tip/vibe-heavy posts, all-bullish echo chamber, "bullish" tags on fear-filled posts, buying after a news run-up already happened | Little chatter | ApeWisdom (share of Reddit talk), StockTwits, Wikipedia + news attention |
| 2. Order routing | High off-exchange (FINRA TRF) share, high dealer short ratio (wholesalers internalizing retail buys), high RegSHO short-exempt % | Most volume on lit exchanges | FINRA RegSHO daily file `CNMSshvolYYYYMMDD.txt` vs. Yahoo consolidated volume |
| 3. Time of day | Volume front-loaded in the first 30 minutes and extended hours, gap up then fade, closing under the day's VWAP | Volume into the closing auction, strong close ("closing-bell bid") | Yahoo 5-minute bars with pre/post market |
| 4. Mandate | Under \$5, under \$15M daily dollar volume, 3x leveraged ETFs, ticker name-confusion traps | Names funds are allowed to own | Price and volume |
| 5. Confirmation | Lone ticker up 5%+ while its sector is flat ("mirage"); S&P futures small traders long vs. large specs | Sector ETF moving the same way; futures specs agree | Sector ETF bars, CFTC Commitments of Traders |

### Scores (0–100)

```
bad_data = 0.30·social + 0.26·routing + 0.24·clock + 0.20·mandate  (+10 lone-ticker mirage, +4 CFTC retail-long & mood up)
pro      = lit-exchange bonus + closing-auction bonus + close-location/VWAP bonus + mandate eligible (14) + sector agrees (8)
           − gap-and-fade (15) − short-exempt ≥ 3% (12) − 3x leveraged ETF (25) − sub-$5 penny (20) − open/close ≥ 2.5x (14)
```

Pro **direction**: *distributing* if it gapped and faded or keeps closing weak under its 5-day VWAP; *accumulating* if it closes
strong above its 5-day VWAP and isn't a penny stock; otherwise *sidelines*.

### Verdicts (checked in this order)

| Verdict | Rule | Bot reading |
|---|---|---|
| Bad-data retail trap | bad_data ≥ 52 and pro < 42 | Don't chase; fade only after it breaks its 5-day VWAP |
| Pros selling to the crowd | bad_data ≥ 42 and pros distributing | Sell into strength |
| Retail panic, pros buying | mood down (or non-bullish with fear ≥ 28%), pro ≥ 52 and accumulating | Watch for a contrarian entry |
| Confirmed risk-off | mood down (or non-bullish with fear ≥ 28%), otherwise | Stay in T-bills |
| Quiet broker accumulation | pro ≥ 58, quiet chatter (buzz < 2x, bad_data < 34), accumulating | Follow the pro trend |
| Real catalyst (pros agree) | pro ≥ 55, loud chatter (buzz ≥ 2x or bad_data ≥ 34), accumulating | Valid move, regular-hours limit orders only |
| Balanced | anything else | Normal rules |

## No hindsight on past calls

Each crowd call is judged only with the verdict computed on the evening it was made. That verdict is written once to
`forensic_calls.csv` and read back on later runs. Older calls with no recorded verdict show "not checked that day" and are left
out of the trap/pro scorecards. The call is made at 3 PM and the verdict uses that day's full session, so the last hour is the one
small overlap; it is labelled `same_evening` in the data.

## What the first live run showed (2026-12-24 to 12-28)

* Off-exchange share: SPY 41%, NVDA 50%, MU 56%, XRX 57–63%, GPRO 69–79%. Penny and meme names route most of their volume to wholesalers.
* RegSHO short-exempt: XRX 9.6%, GPRO 8.7% on 12-24 vs. under 1.2% for large caps.
* Open-30m vs. close-30m volume: SOXL 44.8% vs. 7.5% (morning rush); LMT 13.4% extended hours but 17.3% into the close.
* 12-28: 32 stocks checked, 4 bad-data traps / exit-liquidity names (XRX +136% in 5d, GPRO 79% off-exchange & 5.8% short-exempt, DJT, IQ) and 10 pro-backed names (AMZN as a pro-confirmed catalyst at 5.1x buzz + 62% lit exchange, plus quiet broker accumulations like SPY, QQQ, SMH, AVGO, RTX, DTE).

## Limits, read before trusting it

* FINRA TRF volume includes institutional dark pools, not only retail wholesalers. It's a tilt, not a retail count.
* A high dealer short ratio mostly reflects market makers filling retail buy orders, not bearish bets.
* The thresholds are hand-set from first principles, not fitted. They have **no track record yet**.
* Before any of this may touch real trades it needs the same bar as every other idea here: 60 trading days, 100 settled calls,
  steadiness (t-stat) of 2.5, and a gain in both halves of the record. Changing a threshold restarts the record.

## LLM training dataset (`2020–2026`, 10 data streams)

For training another agent's LLM on `1,079` historical and live episodes joining Reddit, YouTube, X/StockTwits, Wikimedia, and Google News against point-in-time SEC EDGAR filings/XBRL fundamentals, FINRA RegSHO archives, CBOE `VIX9D`/`SKEW`, and CFTC Broker vs. Micro-Retail futures (SFT splits, `707` DPO preference pairs, CSV features/outcomes, JSON Schema, and `GRPO` evaluator), see [`llm_training/README.md`](../llm_training/README.md).
