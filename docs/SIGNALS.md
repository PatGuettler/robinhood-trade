# Buy/sell signals and the bot report card

Two rules, checked every weekday after the close by `.github/workflows/fund.yml`:

| Signal | Sell stocks | Buy back |
|---|---|---|
| Trend alarm | S&P 500 ends a month 2%+ below its 10-month average | Ends a month 2%+ above it |
| Shmita calendar | July 1 before a shmita year starts (next: July 1, 2028) | When it ends (next: September 10, 2029) |

The numbers are at the top of `signals/rules.py`. They are signals for you to act on. They do not change what the
Autopilot fund trades.

## Emails

Each alert opens a GitHub issue labelled `signal`, and GitHub emails it to the repo owner: a first "emails are on"
message, every BUY or SELL, and reminders 90 and 14 days before a calendar date. This needs GitHub → Settings →
Notifications → *Participating, @mentions and custom* to include **Email**. The repo is public, so the alerts are too.

## Where the data is

No database is needed. Live files are in `signals/` on the `paper-data` branch, so every change is dated by GitHub:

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

* The shmita rule rests on 14 cases, and it helped in 7. The control test repeats the same dates in all 7 cycle years.
* Yahoo's index with dividends starts in 1988. Earlier dividends are spread evenly within each year.
* Results are before taxes.

```bash
python -m signals run --data-dir /tmp/signals --research site/research.json
python -m signals notify --data-dir /tmp/signals    # prints the emails when there is no GITHUB_TOKEN
```
