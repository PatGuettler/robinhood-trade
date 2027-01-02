# The engine

Every weekday evening (`python -m engine run`, in `fund.yml`) one program reads everything and decides what to hold. Pretend money.

1. **In or out?** The shmita plan decides alone: all in the market, or all in T-bills (BIL). It is the only timing rule here that beat never
   selling (docs/SIGNALS.md). The trend alarm is shown, but earned slightly less than never selling, so it has no vote.
2. **Who has a say?** The S&P 500 fund (SPY) is the default. Nine sources are measured against it every day: the best-ranked stocks, the
   best-ranked world funds, the calendar mix (docs/MOVERS.md), the Autopilot bot, the crowd's calls, and four day-trading ideas. A source gets 20% of the money (80% for all
   together) only while its live record passes the bar: enough days (250, or 60 for the ones that finish within a day), a lead in both halves,
   and steadiness of 2.5 (average daily lead / day-to-day swing x sqrt(days)). Fixed on 2026-12-28. Changing a rule restarts the record.
3. **The scan** covers every ordinary share listed in the US, foreign companies included (about 5,750), and 60 funds for other countries,
   industries, bonds, metals, energy, currencies and crypto. Shares listed only abroad are covered through the country funds. To be ranked it
   must cost $5+, trade $10 million+ a day and have a year of prices. Stocks whose usual daily move is
   under 0.25% are skipped: a buyout offer is holding their price. Rank = past year's gain without the last month, plus half a rank for calm.
   The two practice portfolios (20 stocks, 5 funds) change every 20 trading days, at the next open, and pay 0.1% per trade.
   In between, every pick is checked each evening and sold at the next open if it closed 20% or more under its highest close since it was bought.
   Since 2026-12-30 it also sells the day after a close at or above its **profit target**: 1.5 normal 3-month swings above the buy price (daily swing x sqrt(60) x 1.5).
   The money waits in cash until the next review.

**What the test said** (weekly data, 2005 to 2026, next-open prices, costs included): none of 36 ways to rank stocks or funds beat SPY's 10.7% a year.
The one used made 9.6% with a smaller worst drop. The 20% exit was added on 2026-12-28, before the first trade. In the same test, with daily prices, it made
9.9% a year for stocks and 8.2% for funds, against 9.4% and 7.5% with monthly reviews only, and smaller worst drops (42% and 24%, against 47% and 31%).
10%, 15% and 25% exits and the 200-day average were also tried: 10% was clearly worse, the rest were close. So the exit limits losses; it is not an edge. Free data leaves out companies that went bust, so real results would have been worse.
**Profit targets** (2007 to 2026, past S&P 500 members and the world funds, a separate and simpler replay): with none, stocks made 7.7% a year and funds 5.4%; with this one, 8.2% and 5.6%.
Targets of +10% to +50% and of 1 to 3 swings gave 7.0% to 8.4% and 4.0% to 5.6%. That is within luck, so the target locks in gains without a clear cost; it is not an edge. About 3 in 10 stock picks and 4 in 10 funds reached it.
Eight price signals were checked across all stocks; most had no reliable link with later returns.

Files: `engine/state.json`, `days.csv` and `latest.json` on the `paper-data` branch; the last one is document `engine` in Supabase.

## The lead plan: 10% gains (from 2026-12-30, buy rule changed 2026-12-31)

`engine/swing.py`, $100,000 of pretend money. The idea came from the owner's uncle: buy, sell at +10%, wait, repeat.

1. **Watch 100 stocks:** the S&P 500 members that moved most from day to day over the last 60 days, plus ARM. New list every 21 trading days.
2. **Buy point:** at or under the stock's average closing price of the last 20 days. The stocks furthest under their average come first, one order per free spot, 20 spots at most.
3. **Sell** at 10% above the price paid. **Stop loss:** after a close 20% under the price paid, sell at the next open. Also sells all when the shmita plan says sell.

Orders are set in the evening and checked against the next day's real open, high and low. A stock is never sold on the day it was bought, because daily prices don't show which came first.

**Since the orders for 2027-01-04, half of it is a researched list** (see "Tech, biotech and peptides" below). Earlier trades and days are unchanged.

**Tests, before that change:** the bot's own code on past S&P 500 members, June 2007 to December 2026, 0.1% cost each way.

| | Per year | Worst fall | Sales that won |
|---|---|---|---|
| These rules (5 start dates) | 12.8% to 18.8% | 61% to 66% | 73% |
| Without the stop loss | 4.2% | 61% | 100% |
| S&P 500 fund | 10.3% | 55% | |

**Which buy point?** Average of 3 start dates, everything else the same. The first buys were never made with the old rule.

| Buy when the price is | Per year | Worst fall | Years that lost |
|---|---|---|---|
| At or under the 20-day average (used) | 13.8% | 61% | 27% |
| 10% under the 20-day high (before) | 12.8% | 66% | 27% |
| At or under the 50-day average | 12.2% | 71% | 27% |
| At the bottom of the 20-day range (2 standard deviations under) | 9.3% | 55% | 31% |
| At or under the 200-day average | 8.5% | 71% | 28% |
| Oversold (RSI under 30) | 8.4% | 53% | 34% |
| 10% down and turning up again | 8.0% | 34% | 30% |
| At or under the 20-day average, only stocks in a long uptrend | 7.7% | 48% | 31% |

* Averages of 10, 15, 30 and 40 days gave 14.8%, 13.8%, 12.8% and 11.7% on 4 other start dates, and 20 days gave 15.6%. So shorter averages are a little better, and the exact number does not matter much.
* The step up from the old rule (about 1 point a year) is smaller than the difference between start dates, so it could be luck. 15 rules were compared, which flatters the best one.
* One-year periods: 22% to 30% lost money, 2% doubled, 49% to 63% beat the S&P 500.
* An average win was 11%, an average loss 23%. With twice the trading cost it made 11.5% a year.
* **Reasons to doubt it:** prices are missing for about a quarter of the 2007 members and a few of today's, and some of those failed. That flatters a plan that buys falling stocks. The lead over the S&P 500 is small enough to vanish.
* Four wins a year from one stock is rare: of the stock-years with a win, 65% had one and 7% had four or more. Watching 100 stocks is what keeps the money busy.

## Buying "big movers" (tested 2026-12-28, not used)

Seventeen setups on about 5,000 US stocks since 2005, held up to six months with a 25% trailing exit, bought the next morning. Yardstick: 9% of all entries gained
50% or more at some point; the S&P 500 fund made 10.7% a year.

| Setup | Gained 50%+ | Middle trade | A year |
|---|---|---|---|
| Doubled in 6 months | 32% | -8.5% | 2.3% |
| Down 60%, then up 30% off the low | 40% | -14.0% | -15.9% |
| Jumped 10%+ on 3x volume to a new high | 21% | -6.6% | 8.6% |
| Same, only while the market is above its 200-day average | 21% | -6.5% | 11.6% |
| Up 50-100% in 6 months, near the high | 16% | -0.5% | 11.4% |

Big movers are easy to spot early, but the usual one loses money. The last two rows edge out the fund before taxes, with larger falls, and neither beat it since
2016. Stocks that went bust are partly missing from the data, so real results would be worse.

## The Bot page

`site/bot.html` puts every part of the bot in one place: what it owns, the orders waiting for the next open, and every past buy and sale with its result.
The evening scan saves the main money's trades (`main`), each pick's dollar value and the last 200 trades of each list (`history`). Every account starts with
$100,000 of pretend money (from 2026-12-31; the earlier record, from $10,000 accounts, was multiplied by 10, so results in percent did not change). Day trades use $2,500 each, so 40 fit at once; the busiest moment so far had 30. They come live from Supabase, without the coin-flip yardstick.

## Side test: the 3x fund that aims to double in a year (from 2026-12-29)

This was the "main money" until 2026-12-30. The code still calls it `main`.

The owner asked for a pretend-money bot that tries to double in a year. `engine/boost.py` does that with its $100,000:

1. On the first evening of each month, pick the market with the best past 3 months: S&P 500 (UPRO), Nasdaq (TQQQ) or computer chips (SOXL). Each fund moves 3 times as much a day.
2. Hold T-bills instead on any day after that market closes under its 200-day average, or while the shmita plan says sell.
3. At $20,000, stay in T-bills until the year is over. Then start a new year from whatever it has.

Chance of doubling within a year, starting in each of 367 months since 1995. 3x funds are rebuilt from their indexes with fees and borrowing costs (daily moves match the real
funds 99.7%+ since 2010) and orders fill a day late:

| Plan | Doubled | Since 2000 | Middle year | Lost money | Lost half or more |
|---|---|---|---|---|---|
| **This plan** | 36% | 29% | +17% | 39% | 3% |
| Same, without the shmita rule | 36% | 29% | +23% | 42% | 9% |
| 3x chips, always | 44% | 41% | +58% | 40% | 23% |
| 3x Nasdaq, always (since 1972) | 31% | 25% | +37% | 28% | 14% |
| Nasdaq fund | 1% | 0% | +17% | 19% | 1% |

* Other look-backs (1 to 12 months) and averages (100 to 250 days) gave 24% to 36%, so 3 months is at the lucky end. Always holding chips doubled more often but lost 82 to 95% in each of 2000, 2001, 2002 and 2008.
* With only the S&P 500 and Nasdaq, since 1972: 21%.
* From days like late December 2026 (S&P 500 strongest, but down over 3 months): 23%.
* The worst fall from top to bottom was 91%. The start months overlap, so this is about 31 separate years, not 367.
* Before 2026-12-29 the main money held the S&P 500 fund. That is still what it is compared with.

## The options account: a second try to double (from 2026-12-30)

`engine/spread.py`, with its own $100,000. It buys an S&P 500 fund (SPY) call option near today's price that lasts about a year, and sells one further up. The higher
price is the lowest one that doubles the money with whole contracts. It sells when the money has doubled, when 70% of it is gone (a stop loss, from 2026-12-30), when the options end, or when the shmita plan says
sell. Then a new try starts with a fresh $100,000, and the result of each try is kept.

The bot's own code, replayed on real SPY prices, 198 starts from 1993 to 2025 (every second month): **doubled 50%, lost money 31%, lost half or more 25%, lost 90%
or more 21%**, average result +35%. Before 2007 it doubled 44% of the time, since then 54%.

* **Prices are estimates.** Free feeds have no option quotes, so both options are priced from the 1-year volatility index (`^VIX1Y`, real from 2007, estimated from the VIX before that),
  with dearer low strikes. A simpler version of the test gave 48% to 66% for other skews, and 42% with every assumption set against it at once.
* It works because the S&P 500 rises in most years and options price in less than that. A long flat or falling stretch breaks it: 2000 and 2001 had no wins in the simpler test.
* **The stop loss** was tested on 128 start dates since 1993. Doubled: 45% of the time with it, 48% without. Lost 90% or more: 2% with it, 23% without. Average ending money: $13,000 with it, $13,400 without.
  Tighter stops (30% to 60%) doubled only 33% to 40% of the time. Selling for a profit before the money doubles also lowered the average. A crash overnight can go far past the stop.
* Shorter options were worse: 43% within six months and 33% within three.
* The start months overlap, so this is about 33 separate years, not 198.

### Tested and left out

After costs of 0.04% for a round trip, 1999 or later to December 2026:

* **Day trading funds.** Buying the open and selling the close lost money in QQQ and SPY. In TQQQ since 2010 it averaged +0.02% a day and still lost 66% in total. Buying gaps, first-hour strength or
  first-hour weakness had no edge large enough to tell from luck.
* **Buying dips in an uptrend and holding a few days**, with 3x funds since 1995: 4% to 17% a year depending on small changes to the rule, with falls of 62% to 84%. Too fragile, and it doubled in only 8% of years.

The four day-trade ideas keep running at $2,500 a trade ($1,000 until 2026-12-30) to build a record.

## The six-month trial

Five bots, $100,000 each, from 2026-12-22 (the Autopilot's first trading day) to 2027-06-22. `engine/trial.py` has the dates.

| Bot | Code | Daily values | Before 2026-12-31 |
|---|---|---|---|
| 10% plan | `engine/swing.py` | `swing.days` in the engine document | Filled in: the engine starts it on the evening of 2026-12-21 and runs each day in turn |
| 10% v2 | `engine/swing.py` with `sectors` | `swing2.days` in the engine document | Filled in the same way, up to 2026-12-31 |
| Boomers (called Crowd until 2026-12-31) | `supabase/functions/crowd` | `crowd_days` | Filled in by `replay.mjs` (docs/CROWD.md) |
| Autopilot | `fund/` | `fund_days` | Traded live |
| Shmita plan | `engine/trial.py` | `plan.days` in the engine document | Filled in: the plan said stocks on every one of those days |

Filled-in days use the same rules and only what was known at each moment. But the rules themselves were written around 2026-12-30, so those six days are weaker evidence than live ones.
The filled-in 10% plan uses the S&P 500 list as of the first run. The view `trial_trades` has every trade of the five, with `filled_in`. The other tests (3x fund, options, stock and fund picks, day trades) keep running and keep their records, but are not in the trial's totals.

**Autopilot and Boomers changed** after the close on 2026-12-31, at the owner's request. Their earlier trades and days stay as they were. Autopilot changed once more on 2027-01-01, before the next trading day: a smaller 3x bet when the Nasdaq swings a lot, and idle cash in the strongest rising markets. What and why: [AUTOPILOT.md](AUTOPILOT.md) and [CROWD.md](CROWD.md).

**10% v2** (added in the evening of 2026-12-31; its first live trades are on 2027-01-04) is the same plan with two more rules for buying. Sales are unchanged.

1. No buying while the S&P 500's daily moves over the last 20 days are above a yearly rate of 25% (`JUMPY`).
2. At most 4 stocks from one sector (`PER_SECTOR`). Sectors are Wikipedia's; the last list is kept when it cannot be read.

Why these two, and how sure that is: docs/WHATIF.md. The original keeps its rules, so the two can be compared.

## Tech, biotech and peptides (from the orders for 2027-01-04)

The owner asked on 2027-01-02 for half of both 10% plans to be tech, biotech and peptide stocks, some trusted and some high risk. `engine/targets.py` has the 50 stocks and a reason for each.

* **Places:** 4 tech, 3 biotech and 3 peptide stocks of the 20, each group with at most 1 high-risk stock. The other 10 places go to the S&P 500 stocks that move most outside technology and health care.
* **Same buy and sell rules.** When several targets are at their buy price, the group with most room goes first, trusted before high risk, in the list's order. After a stop loss a target rests 20 trading days.
* **Nothing is sold to make room.** Tech stocks already owned count as tech. The 10% plan had 20 stocks, 9 of them tech, so targets wait for a sale there. 10% v2 had 6 free places, all for biotech and peptides.
* **10% v2** keeps its pause in jumpy markets for all buys, and its 4 per sector for the other half.

**How they were picked.** About 150 stocks were checked on price, trading volume, swings, trend, and how often they gained 10% from their 20-day average in the past year. Then came analysts' picks for 2027, company results, FDA dates and news up to 2027-01-01.
The peptide group leans on the holdings of the REX Peptide ETF (PEPT), plus companies that make or sell peptide drugs.

**Left out:** Insmed, Rhythm and Zscaler (being bought, so their prices barely move), Nvidia (late financial filing and export worries; the 10% plan already owned it and keeps its own exits), Praxis (one FDA rejection in December and another decision on January 29),
Structure Therapeutics (thin trading, and its drug is not a peptide), Hims & Hers (down 69% from its high), and very small peptide companies.

**What is not known.** A list picked today cannot be tested fairly on the past. What could be tested is the shape: half the places for 50 random tech and health stocks, three draws, 2012 to 2026, on today's S&P 500 members (so all numbers are too high).

| | Per year | Worst fall |
|---|---|---|
| 10% plan as it was | 29% | 54% |
| 10% plan, half random tech and health | 19% to 21% | 40% to 42% |
| 10% v2 as it was | 25% | 32% |
| 10% v2, half random tech and health | 19% to 20% | 23% to 25% |

So the shape alone earned less and fell less. The research has to make up the difference, and nobody knows yet if it does. A drug stock can also fall far past its stop loss overnight on trial or FDA news.

The list does not update itself. Change it in `engine/targets.py`; `SINCE` keeps older days as they were.

## Every trade

`engine/ledger.py` keeps one row per trade in `engine/trades.csv`: what was bought, why, when it sells, and how it ended, after costs. Finished rows never change. They are copied to the Supabase table
`engine_trades`. The view `all_trades` joins them with the day trades and the Autopilot's trades, and `site/trades.html` shows and downloads all of it.
Monthly resizing of a pick that stays on the list is not a separate trade.
