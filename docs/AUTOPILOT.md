# Autopilot fund

A paper-money bot that tries to **beat the S&P 500** by taking much more risk. It picks,
trades, emails and audits itself. It costs nothing: free prices, free GitHub Actions
(public repo), no API keys, no AI calls. It starts with $100,000 of pretend money, because
one options contract can cost $10,000.

**Don't copy it with real money.** Drops of 40% are part of the design.

## The five bets

Each gets a fifth of the money, rebalanced monthly. All rules are in [`fund/rules.py`](../fund/rules.py).

| Bet | Rule |
|---|---|
| Turbo Nasdaq | Hold TQQQ (3x Nasdaq-100) from when QQQ is 2% above its 200-day average until it is 2% below. Less of it when the Nasdaq swings a lot |
| Short volatility | Hold SVXY while the VIX is below the 3-month VIX. This is the bot's short position |
| Bitcoin trend | Hold IBIT while it is above its 50-day average |
| Stock breakouts | Buy S&P 500 stocks that open 5%+ higher, close 4%+ higher and trade 3x normal volume. Hold 20 days |
| Options | Buy deep in-the-money QQQ calls, about 3 months out, in the same uptrend as Turbo. Swap at 30 days left |

**Idle cash goes to the strongest rising markets** (decided on 2027-01-01, first check after the close on 2027-01-04). On average 42% of the account had no bet to be in, and it sat in T-bills.
At the first close of each week the bot ranks eight very different funds by their average gain over 3, 6 and 12 months: US, small US, foreign and emerging stocks (SPY, IWM, EFA, EEM), gold (GLD), 10 and 20-year US bonds
(IEF, TLT), and oil, metals and crops (DBC). The best three get a third each, but only if that gain is positive and the price is above its 200-day average. T-bills hold the rest. A fund is sold when a weekly check finds
it below that average or outside the best three, or when a bet needs the money.

| Real code, 2007-2026 | A year | Worst drop | 2007-16 | Since 2017 | Since 2024 | With 3 times the costs |
|---|---|---|---|---|---|---|
| T-bills only | 25.8% | 35% | 12.5% | 39.1% | 19.7% | 16.5% |
| **The three strongest** | 29.5% | 39% | 16.8% | 42.2% | 22.3% | 19.4% |

* **Never used in choosing it:** 1987 to 2006, with similar mutual funds: 17.6% a year instead of 15.6%, with the same worst drop (fast copy).
* **It did not hang on one setting.** Other numbers of funds, look-back times, check days and leaving out any one fund all gave 28.4% to 30.3% in the quick test, against 25.8%.
* **What it costs.** It falls harder in sudden drops: 34% instead of 26% in spring 2010, 25% instead of 20% in April 2025, 22% instead of 17% from October to December 2026. In long crashes it was slightly better (2008: 31% instead of 33%).
  By year it won 14, tied 1 and lost 4. In the invented disasters (WHATIF.md) it is mostly 1 to 3 points worse.
* **It can still be mostly in T-bills.** On 2026-12-31 none of the eight was rising. That happened on only 89 days in 20 years, and the S&P 500 then averaged -0.8% over the next month, against +1.0% normally. Filling that gap anyway, with the S&P 500,
  sectors, steady funds, the 20 or 40 strongest stocks or buying dips, lowered the return each time.

Other places to wait, tested with the same account (yearly return, worst drop):

| Place | 2007-2026 | Worst drop |
|---|---|---|
| Plain cash | 25.4% | 38% |
| **T-bills (BIL)** | 26.1% | 37% |
| Short government bonds (SHY) | 26.6% | 37% |
| Longer government bonds (IEF) | 27.8% | 41% |
| Company bonds (LQD) | 27.6% | 47% |
| High-dividend stocks (DVY) | 27.9% | 70% |
| Growing-dividend stocks (VIG) | 29.3% | 62% |

Dividend stocks earned more, but they fall together with everything else, just when the bets have moved to safety. Longer bonds helped until 2021 and hurt since 2022. (This table paid no trading costs for parking, so it is a little higher than the replay below.)

**Ways to grow faster, tested on 2027-01-01 and not used.** To pass, an idea had to grow more in 2007-2016, in 2017-2026 and in earlier years it was not built on, fall no more than 45%, and survive triple costs.
These are quick tests, where the account as it is makes 29.4% a year with a worst drop of 39%. "Same risk" means scaled to that worst drop.

| Idea | A year | Worst drop | At the same risk | Why not |
|---|---|---|---|---|
| Borrow 50% more for everything | 40.0% | 55% | no gain | Only a bigger bet |
| Idle cash in 2x funds | 32.4% | 45% | 28.3% | Only a bigger bet |
| No jumping-stocks bet | 33.2% | 43% | 30.1% | Only a bigger bet |
| 3x fund of the strongest market, instead of stocks | 32.4% | 41% | 30.9% | The bet alone fell 83% |
| The 5 or 10 strongest stocks, instead of jumping stocks | 29.8-30.3% | 39% | 30.2-30.3% | A tie |
| Jumping stocks held 60 days, no profit price | 30.7% | 40% | - | 55 and 65 days did not show it: luck |
| Other calm-market rules (18 tried) | 27.0-29.2% | 39-41% | - | None better over the whole period |
| More money in the bets that did best lately | 28.0-32.1% | 40-50% | - | Worse since 2024 |
| No options, borrow 25% | 32.9% | 39% | 32.8% | Came from a larger share of bitcoin; 14.3% instead of 15.8% in 1987-2006 |

Turbo and Options move together (0.95), so they are close to one bet. Keep that in mind when reading the account as five separate bets.

**The 2% buffer** (also from 2026-12-31) stops trades on small wiggles around the average: the 3x bet made 22 trades instead of 61, and options 104 instead of 141. Buffers of 0.5% to 4% all gave 25.8% to 27.4% a year against 24.6% without one, and helped most when costs were tripled. 2% is the middle, not the best.

**Smaller when it swings** (from 2027-01-01). Turbo is all in while the Nasdaq-100 swings at up to a 20% yearly pace (the last 20 days). Above that it gets smaller in step: at 40%, half. The rest waits in T-bills. It changes
size only when it is off by 15 points. Options keep their size, because one contract cannot be split. Chosen on invented markets and confirmed on others that had no part in choosing it ([WHATIF.md](WHATIF.md)): the worst falls
get 1 to 4 points smaller and growth stays about the same. On real history it is 25.8% a year instead of 25.7%, with a worst drop of 35% instead of 36%. Limits of 15% and 25% also work. It is a small help, not a cure.

**Stop losses and profit targets** (from 2026-12-30), counted from the first price paid. It checks each close and sells at the next open:

| Bet | Stop loss | Take profit | Selling at a profit in tests, bet's own yearly return |
|---|---|---|---|
| Turbo Nasdaq | 25% down | None | 22.5% became 0.4% to 14.9% |
| Short volatility | 20% down | None | 14.2% became 9.3% to 13.1% |
| Bitcoin trend | 20% down | None | 33.4% became 15.5% to 26.5% |
| Stock breakouts | 25% down | 25% up | 5.2% became 6.5% |
| Options | 70% down | None | 13.6% became -6.8% to 2.5% |

Trend bets earn most of their money from a few big winners, so a profit target hurts them. The stops for the first three were never reached since 2007, because the signal
switched off first: they are a safety net. A trailing or tighter stop mostly lowered returns. After a stop, a bet waits until its signal has switched off once.

SPY is never traded. A separate yardstick account holds it to show the score.

## Schedule and emails

It decides every weekday after the close and trades at the next open. Each plan with a trade opens a
GitHub issue that mentions the repo owner, and GitHub emails it, about twice a week. This needs
GitHub → Settings → Notifications → *Participating, @mentions and custom* to include **Email**.

Why not hourly or every second? GitHub's schedules can run hours late, and speed is a contest against firms with
far better equipment. Holding QQQ only during the day lost money in testing.

## Backtest

`python -m fund backtest` replays the live code and writes `site/backtest.json`.

| | Bot per year | S&P 500 per year | Bot worst drop | S&P 500 worst drop |
|---|---|---|---|---|
| 2007–2026 | 29.5% | 10.4% | 39% | 55% |
| 2007–2016 | 16.8% | 6.2% | 39% | 55% |
| 2017–2026 | 42.2% | 14.4% | 35% | 34% |

Before idle cash was invested it was 25.8% a year with a worst drop of 35%. Before the T-bills and the buffer it was 24.0% a year with a worst drop of 40%, and 23.6% before the stop losses and profit targets.

**Reasons to doubt it:**

* **Picked in hindsight.** These five were kept from about 30 ideas because they did well in these years.
* **Recent results are only a little better.** From 2024 to 2026 the bot made 77% and the S&P 500 made 61%. In 2026 alone it lost 1% and the S&P 500 made 10%.
* **It started badly in rehearsal.** From October 1 to December 21, 2026 it lost 19.7% while SPY lost 4.8%.
* **Bitcoin helped a lot.** Without it, the return was 20.6% a year instead of 25.7%, before idle cash was invested.
* **Costs matter.** With three times the assumed costs, it falls to 19.4% a year.
* **Option prices are estimates** from a formula and the Nasdaq volatility index, plus 3% per trade. The options
  bet alone once fell 77%.
* Older prices for TQQQ, SVXY and IBIT are rebuilt from related data, and some failed companies are missing.

## What was rejected

| Idea | Result 2007–2026 |
|---|---|
| Shorting the Nasdaq, or buying puts, in downtrends | Lost money in both halves |
| Shorting weak stocks, or stocks that crash on heavy volume | Lost money in both halves |
| Buying weekly options | Lost nearly everything |
| Selling put spreads | About 1% a year |
| Buying yesterday's losers and shorting winners | Worked before costs, lost after them |
| Candlestick patterns | No reliable edge |
| Selling after a 4% to 10% fall in a week | Less growth and no smaller falls, in invented and mixed markets |
| Half the money in every bet because of who runs Congress | Half the falls, but 13.7% a year instead of 23.9% (fast copy). The record is too short to act on |

## How it is judged

Set before the start: after one year it is **Working** if it is ahead of the S&P 500, otherwise **Not working**.

## Auditing it

Everything is in `fund/` on the `paper-data` branch: `journal.csv` (every cash or share change),
`equity.csv` (daily values), `plans/` (each decision and the readings behind it), `state.json` and `audit.json`.

* Each journal row's fingerprint covers the row before it, so edits show.
* Plans are saved and emailed before the market opens; GitHub dates both.
* Every run re-adds the money, re-derives the decisions and compares prices with new downloads.
* The website re-adds the journal again with separate code.

New downloads come from the same free source (Yahoo), so this catches tampering and bugs but not an error in
Yahoo's own data. It cannot confirm that a real option would have traded at the estimated price.

## Running it yourself

```bash
pip install -r requirements-paper.txt
python -m fund run --data-dir /tmp/fund
python -m fund notify --data-dir /tmp/fund     # prints the email when there is no GITHUB_TOKEN
python -m pytest tests
```
