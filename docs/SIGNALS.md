# Buy/sell signals and the bot report card

Two rules, checked every weekday after the close by `.github/workflows/fund.yml`:

| Signal | Sell stocks | Buy back |
|---|---|---|
| Trend alarm | S&P 500 ends a month 2%+ below its 10-month average | Ends a month 2%+ above it |
| Shmita plan | During the watch (July 1 before a shmita year, until a year after it ends): S&P 500 10%+ below its one-year high and under its 200-day average | S&P 500 20%+ above its lowest close since the sale, or the watch ends |

The numbers are at the top of `signals/rules.py`. They are signals for you to act on. They do not change what the
Autopilot fund trades.

## Emails

Each alert opens a GitHub issue labelled `signal`, and GitHub emails it to the repo owner: a first "emails are on"
message, every BUY or SELL, and reminders 90 and 14 days before a calendar date. This needs GitHub → Settings →
Notifications → *Participating, @mentions and custom* to include **Email**. The repo is public, so the alerts are too.

## Where the data is

The original files are in `signals/` on the `paper-data` branch, so every change is dated by GitHub:

| File | One row per |
|---|---|
| `months.csv` | month since 1928: stocks and T-bills (growth of $1), both signals, shmita year. Rebuilt daily |
| `daily.csv` | weekday since launch: what each signal said that day. Only added to |
| `alerts.csv` | alert. Only added to |
| `signal_record.csv` | sell signal, and what stocks and T-bills did until the buy-back |
| `bot_trades.csv` | live bot trade |
| `latest.json` | everything on the signals page |

`site/data/` holds `bot_trades_replay.csv` (every trade of the 2007-now backtest, same columns as `bot_trades.csv`),
`bot_lessons.json`, and a saved copy the site shows when live data is missing.

Conditions in the trade logs (`sp500_trend`, `fear_level`, `vix`, `jump_pct`...) are as of the evening **before** the
trade. `beat_sp500_by` compares each trade with the S&P 500 over the same days.

## Refining the bot

1. Look for a pattern marked *passed* on the report card: same direction before and after 2017, and too big to be ordinary luck.
2. Change the rule in `fund/rules.py`, then run `python -m fund backtest` and `python -m signals replay`.
3. Check it on live trades before trusting it. The backtest years were already used to pick the rules.

## Limits

* The shmita rule rests on 14 cases, and it helped in 8. The control test repeats the plan in all 7 cycle years.
* Yahoo's index with dividends starts in 1988. Earlier dividends are spread evenly within each year.
* Results are before taxes.

```bash
python -m signals run --data-dir /tmp/signals --research site/research.json
python -m signals notify --data-dir /tmp/signals    # prints the emails when there is no GITHUB_TOKEN
```

## The daily email

`python -m signals daily` (`signals/digest.py`) sends one email per trading day, however often the job runs: the big picture, practice buys and
exits from the engine, the shmita countdown and sell level, trends, and sign dates ahead. It is a GitHub issue labelled `daily`, which GitHub
emails. A change in the trend alarm or the shmita plan still gets its own email.

## Always watching, but sell season matters

The two sell signs are checked every evening of every year, from the closing price. The Shmita page also shows where the watcher's last price would put them, as a preview.
Both on in sell season (July 1 of the year a shmita starts, until a year after it ends) means sell. Both on at any other time sends a warning.
Selling in sell season made 7.7x the money of staying in since 1929 (2.6x since 1959). The same signs in every year made 0.4x, and 17 stricter versions
all did worse than the sell-season plan.

### Audit, 2026-12-29

The plan was rebuilt with separate code and an outside Hebrew calendar. Prices match 11 well-known closes, and all 14 shmitas match to within two points.

* **Settings:** 60 versions (fall 5-15%, average 100-250 days, rebound 15-25%) all beat never selling: 3.1x to 12.7x, middle 5.5x. Only 1930, 1973, 2000 and
  2007 were clearly ahead in every version.
* **Other years:** the same plan made 1.13x or less in each of the other six years of the cycle. Fourteen random years did as well as the shmitas 0.02% of the time,
  but the rules were chosen after seeing this history, so the real odds of luck are higher.
* **A date can't be trusted.** Earlier versions of the page said April 2029, then October 2028. Guessing each past sale from the others missed by about 4 months
  for the big ones, up to 8. In 1930 and 1937 the signs were already on when sell season opened.
* **Early or late?** Corrected 2026-12-31, see below.
* **Selling on a fixed day** in any month from January 2028 to March 2030 made 1.0x to 3.3x. Waiting for the signs made 7.5x.
* The signs never catch the top. They came on 9 to 16% below it, and 36% below in 1930.

### Outside review, 2026-12-31

A separate review rebuilt these numbers from its own price archive. Its counts match ours, and it found one real mistake.

* **The mistake.** The page and the email said every past big sell-off gave its signs between July and the next April, and that later signs led to a big one in 0 of 6 shmitas. "Big" meant the
  *plan* ended 20% ahead over the whole cycle, not that *stocks* fell. The cutoff was also picked from the same wins, so no later win was possible. In 1987 the plan sold on October 16, day 472, and stocks fell
  20.5% the next trading day. It counted as "not big" because the cycle ended only 6% ahead.
* **Now** `first_sales` keeps both: `gain` (the plan against staying in) and `fell` (the lowest close of the next 252 trading days against the sale; empty until all have passed). The split is the first year of the season
  against later, not a fitted date. Stocks fell another 15% after 6 of 8 sales in the first year and 2 of 5 later ones.
* **The odds** on the page are how often it happened on past days, with the counts. One crash covers many days, so they are not a forecast.
* **Does the calendar add anything to the price signs?** Predicting a further 15% fall within a year, tested on 1990 to 2024 with only earlier data: the error fell from 0.158 to 0.144 with sell season added, better than all six shifted
  calendars (0.151 to 0.166). But it helped only in 1997-2003 and 2004-2010, hurt in the other three periods, and the 95% range (-0.041 to +0.008) includes zero. A promising pattern, not a proven one.
* **Where the money came from:** 7.71x over 14 cycles, 1.09x without 1930, 1972, 2000 and 2007.

Fixed in the rules at the same time (none of it changes a past trade):

* **Only a close decides.** The page used the live price and the visitor's clock, so a dip at noon could read "Sell". Live prices are now a labelled preview, and a reading older than 5 days says not to act on it.
* **The end of sell season.** The forced buy-back is now known on the evening before the first trading day after the season (Friday, September 27, 2030), not a day late. Nothing is sold if the sale could only happen on or after that day.
* **Market holidays.** `rules.next_session` knows them. Before, a month whose last weekday was a holiday (May 2027) was only closed a trading day late for the trend alarm.

### "Periods When to Make Money", tested 2026-12-31

An old card with "panic" (A), "sell" (B) and "buy" (C) years. Yearly S&P 500 closes, 1928 to 2025, without dividends:

| | Next year, average | Next years up |
|---|---|---|
| After a sell year (B) | +1.7% | 4 of 10 |
| After a buy year (C) | +13.6% | 10 of 11 |
| All years | +8.1% | 66 of 98 |

None of the five panic years (1945, 1965, 1981, 1999, 2019) had a 20% fall within the year; 25 of 93 other years did. Owning stocks from the end of each buy year to the end of the next sell year made 12.9% a year since 1940,
against 5.0% in the rest. With every date moved one year later it is 6.1% against 8.3%, so the edge does not survive a small change. The age of the card is not confirmed. No bot uses it.

### Invented events, 2026-12-31

14 made-up futures from December 31, 2026 to June 22, 2027, 40 versions each, traded by the real bot code from the bots' real saved holdings. Every size is an assumption borrowed from a real event
(1940, 9/11, the 2011 debt fight, 2020 and others), so this shows how the bots react, not how likely anything is. Middle result, percent, with the worst drop on the way in brackets:

| Event | S&P 500 | 10% plan | Autopilot | Shmita |
|---|---|---|---|---|
| Nothing special | +4 (-6) | +6 (-13) | -3 (-13) | +4 (-6) |
| Unexpected election | +2 (-13) | 0 (-19) | -4 (-13) | +2 (-13) |
| President refuses to leave | -22 (-31) | -36 (-48) | -7 (-12) | -22 (-31) |
| Congress stops, a debt payment is missed | -2 (-20) | -6 (-29) | -6 (-14) | -2 (-20) |
| World war, markets open | -28 (-40) | -49 (-61) | -7 (-16) | -28 (-40) |
| World war, markets shut 3 months | -28 (-39) | -39 (-52) | -22 (-26) | -28 (-39) |
| Cyber attack, markets shut a week | +1 (-17) | +3 (-24) | -14 (-21) | +1 (-17) |
| Quantum solved: codes broken, then a boom | +21 (-10) | +12 (-22) | +22 (-15) | +21 (-10) |
| Quantum boom, then a bust | -8 (-31) | -22 (-42) | +10 (-39) | -8 (-31) |
| New pandemic | 0 (-36) | -19 (-53) | +11 (-19) | 0 (-36) |
| AI spending collapses | -34 (-35) | -55 (-57) | -12 (-14) | -34 (-35) |
| Chip supply from Taiwan cut off | -14 (-28) | -37 (-50) | -9 (-13) | -14 (-28) |
| One-day flash crash | +3 (-7) | +3 (-15) | -7 (-14) | +3 (-7) |
| Runaway good news | +30 (-4) | +31 (-8) | +62 (-10) | +30 (-4) |

* **Crowd bot:** nobody can guess the crowd's mood, so three were tried (chases what rose, buys the dip, always hopeful). World war with markets open: -22 to -35. AI collapse: -46 to -55. Good news: +35 to +40.
* **Is the simulator believable?** The 10% plan on real prices (today's index members, so a little flattering): 2020 worst drop -50% (invented pandemic -53%), 2011 debt fight -31% (invented -29%), 2008 -53%, 2022 -39%.
* **The 20% stop is not a floor.** It acts at the open after a close, so a stock that falls overnight sells lower. The worst single sale was -76%, after a three-month shutdown.
* **The same events inside the shmita's sell season** (60 versions each, a calm market afterwards): the plan sold in nearly every one. Against holding, in the middle case: AI collapse +41%, world war +28%, a president who
  stays +20%, but cyber attack -11%, quantum boom -12%, pandemic -7%. It helps in long falls and costs money when stocks bounce back fast.
* **Before July 2028 the plan does not sell**, whatever the event. That is the rule the history supports (docs above), and it means the Shmita bot takes the full fall in every case in the table.
* The election-cycle signs assume a normal four-year schedule. They only appear in the email and on the page; no bot trades on them.
* A stock halted for 15 trading days is sold on paper at its last price. If it was halted because it collapsed, the real loss would be bigger.

Fixed because of these tests: one wrong S&P 500 price can no longer look like a crash (its two versions must agree), and if the shmita check fails one evening the engine waits for the next run instead of
trading on yesterday's answer.

### All of history, 1871 on, and the run-up, 2026-12-29

Monthly prices and dividends (Robert Shiller's series) and commercial paper rates less one point as cash, with the signs read once a month. On 1930 and later this
monthly version makes 5.9x, against 7.5x with daily prices, so it is a fair stand-in.

* **Before 1930 there was no edge.** Eight shmitas from 1874 to 1923: 1.07x, and 0.75x to 1.48x over 60 settings (middle 0.97x). Stocks fell 20%+ in 2 of 8, against
  10 of 48 other years. These years played no part in choosing the rules, so they are the best test there is, and the plan only broke even.
* **1874 to today together:** 6.3x, still the best of the 7 years; the next best made 2.2x.
* **The run-up is real but not unique.** From December, 18 months before sell season, to July: up in 18 of 22, middle +22%, against +8% in other years. Random years
  match the average 2.6% of the time. It shows up both before (+16% average) and after 1930 (+22%). Two other years of the cycle look about as good.
* **How strong the run-up was says nothing about the fall after it.** How expensive stocks were says a little (rank correlation -0.47, 22 cycles).
* **Worst falls between December and July:** -45% (1929), -34% (2020), -21% (1957), otherwise 6 to 19%. The plan does not sell for these.

## Market-hours emails

`.github/workflows/buys.yml` runs `python -m signals watch`, which stays on through the trading day and checks at 10:05, 11:15, 12:30, 13:45, 14:50 and 15:57 New York time. It emails day-trade ideas the
watcher bought with pretend money and that were not emailed before: price now, the most to pay, the exit, the profit target, and a 3:55 PM deadline. Later
emails say how those ended. Ideas whose record says "not working" are dropped. Nothing new, no email. GitHub starts scheduled runs hours late and skips some, so many are scheduled; the oldest one running sends and the others wait to take over.

## Supabase

`python -m signals push` copies every record to the Supabase project `robinhood-trade` after each run. The
signals and report card pages read it first and fall back to the `paper-data` branch. That branch stays the original,
because GitHub's dates are the outside proof the audit relies on. The fund's own page still reads it directly.

* **Tables:** `signal_days`, `signal_alerts`, `signal_months`, `signal_record`, `bot_trades` (`source` is `live` or
  `replay`), `fund_days`, `fund_journal`, `engine_trades`, and `documents` (JSON files). Set up by `supabase/migrations/`.
* **Every trade in one place:** the view `all_trades`, shown on `site/trades.html`.
* **Reading** is open to everyone, like the site. The key in `site/assets/supabase.json` is the publishable one, which is meant to be public.
* **Writing** is only possible through the `ingest` edge function, which accepts only a token GitHub signs for the
  `fund.yml` workflow on `main`. No secret key or database password is stored in the repo or in GitHub.
* Saved journal rows, daily rows and alerts are never changed, even by that function.
* If the repository is ever recreated, update `REPOSITORY_ID` in `supabase/functions/ingest/verify.ts`.

## Shmita page

`site/shmita.html`, from `signals/shmita.py` and `signals/rules.py`. Worked out again every weekday evening.

* **The plan** is the `calendar` signal and sends emails. The next shmita year is September 21, 2028 to September 10, 2029, so the
  next watch runs from July 1, 2028 to September 28, 2030. It sells and buys at the close the day after a sign. It replaced fixed dates
  (sell July 1, buy back when the year ends) on 2026-12-28.
* **Result, 14 cycles 1930-2021, money against never selling:** 7.7x, 3.5x without the best cycle, 2.7x since 1959, and about 1.03x in
  the typical cycle. The fixed dates gave 1.8x, 1.1x and 1.6x. Being out lasted 6.5 months on average.
* **Is it luck?** The levels are common definitions, picked after seeing history. 72 combinations of sell and buy-back signs were
  tried and all beat never selling in shmita cycles (2.8x to 7.5x). In the other six years of the cycle the same plan mostly lost. Still,
  14 cycles is a small sample, and most of the gain came from 1929-32, 1973-74, 2000-02 and 2008.
* **When is a crash likely?** For each of the 84 months in the cycle: how often the S&P 500 fell 20% or more below that month's price
  within 12 months. Riskiest months are the run around the peak with at least twice the normal rate. Neighboring months share crashes.
