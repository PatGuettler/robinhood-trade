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

The two sell signs are checked every evening of every year, and the Shmita page works them out again from the watcher's last price each time it is opened.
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
* **The window means more than the month.** Signs that first came on by the end of April (July 2028 to April 2029 this time) led to a big win in 5 of 7 shmitas, later
  signs in 0 of 6. In foreign and other US indexes later signs also never led to a big win. The sell rule still acts on later signs; the page calls them weaker.
* **Selling on a fixed day** in any month from January 2028 to March 2030 made 1.0x to 3.3x. Waiting for the signs made 7.5x.
* The signs never catch the top. They came on 9 to 16% below it, and 36% below in 1930.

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
