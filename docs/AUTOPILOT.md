# Autopilot fund

A paper-money portfolio that picks, trades, reports and audits itself. It costs
nothing: free prices, free GitHub Actions (public repo), no API keys, no AI calls.

## What it aims for

**Returns close to the S&P 500 with smaller crashes.** It is not expected to beat
the S&P 500 on return; nothing tested here did so reliably.

| Part | Money | Rule |
|---|---|---|
| Core | 40% | Hold SPY |
| Rotation | 40% | Of 11 ETFs (US, foreign, real estate, gold, commodities, bonds), hold the 4 strongest over 1/3/6/12 months. Any that is falling or below its 10-month average is replaced by short-term Treasuries |
| Stock picks | 20% | The 20 S&P 500 stocks with the best 12-month return, skipping the latest month. Sold when they leave the top 40 |

Each part is a separate mini-account, so it is clear which idea helps. A fourth
account puts the same $10,000 in SPY as the yardstick. All rules are in
[`fund/rules.py`](../fund/rules.py).

## Schedule

It runs every weekday evening, but only **decides** on its first run and then after
the first trading day of each month. Trades happen at the next market open. Trading
more often mainly added costs in testing.

## Emails

Each plan opens a GitHub issue that mentions the repo owner, and GitHub emails it.
This needs GitHub → Settings → Notifications → *Participating, @mentions and custom*
set to include **Email**. If a run or an audit fails, the workflow run fails.

## Why these rules

* Most day traders lose money, and only a small group profits consistently
  ([Barber, Lee, Liu, Odean](https://faculty.haas.berkeley.edu/odean/papers/day%20traders/Day%20Trading%20Skill%20110523.pdf)).
* Trend following has worked across markets for over a century
  ([AQR](https://www.aqr.com/insights/research/journal-article/a-century-of-evidence-on-trend-following-investing)).
* Published edges shrink a lot once known, so standard settings are used and expectations kept low
  ([Federal Reserve paper](https://www.federalreserve.gov/econres/feds/files/2018033pap.pdf)).
* Bots that earn from market making depend on speed and scale that a free scheduled job doesn't have.

17 approaches were compared over 2007–2026 before choosing. Candlestick patterns, buying
dips, sector rotation, low-volatility stocks and dual momentum were rejected.

## Backtest

`python -m fund backtest` replays the live code and writes `site/backtest.json`.

| June 2007 – Dec 2026 | Per year | Worst drop |
|---|---|---|
| Autopilot | 9.6% | 34% |
| S&P 500 (SPY) | 10.3% | 55% |

Read it sceptically:

* The mix was chosen after seeing these years, so it is not a true out-of-sample result.
* About 18% of past index members (37% in 2007) have no free price data, mostly companies that
  were bought or failed. That flatters the stock picks.
* The stock picks alone returned 8.6% a year with a 64% drop. They are here as an experiment.
* A rehearsal from October 1 to December 21, 2026 lost 11.4% while SPY lost 4.8%.

## How it is judged

Fixed in `rules.py` before the start. After one year it is **Working** if it is ahead of SPY, or
if it trails by at most 2 points a year and its worst drop is at most 75% of SPY's. Otherwise it
is **Not working**. One year is still weak evidence.

## Auditing it

Everything is in `fund/` on the `paper-data` branch: `journal.csv` (every cash or share
change), `equity.csv` (daily values), `plans/` (each decision with every score behind it),
`state.json` and `audit.json`.

* Each journal row's fingerprint covers the row before it, so edits show.
* Plans are committed and emailed before the market opens; GitHub dates both.
* Every run re-adds the money, re-derives the picks and compares prices with new downloads.
* The website re-adds the journal again with separate code.

New downloads come from the same free source (Yahoo), so this catches tampering and bugs but not
an error in Yahoo's own data. The repo owner could still rewrite the branch; the emails are the
copy that can't be changed.

## Running it yourself

```bash
pip install -r requirements-paper.txt
python -m fund run --data-dir /tmp/fund
python -m fund notify --data-dir /tmp/fund     # prints the email when there is no GITHUB_TOKEN
python -m pytest tests
```
