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
| Turbo Nasdaq | Hold TQQQ (3x Nasdaq-100) while QQQ is above its 200-day average, else cash |
| Short volatility | Hold SVXY while the VIX is below the 3-month VIX, else cash. This is the bot's short position |
| Bitcoin trend | Hold IBIT while it is above its 50-day average, else cash |
| Stock breakouts | Buy S&P 500 stocks that open 5%+ higher, close 4%+ higher and trade 3x normal volume. Hold 20 days |
| Options | Buy deep in-the-money QQQ calls, about 3 months out, in the same uptrend as Turbo. Swap at 30 days left |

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
| 2007–2026 | 23.6% | 10.3% | 40% | 55% |
| 2007–2016 | 11.5% | 6.2% | 34% | 55% |
| 2017–2026 | 35.5% | 14.3% | 40% | 34% |

**Reasons to doubt it:**

* **Picked in hindsight.** These five were kept from about 30 ideas because they did well in these years.
* **Recent results are a tie.** Since 2024 the bot made 61% and the S&P 500 made 59%.
* **It started badly in rehearsal.** From October 1 to December 21, 2026 it lost 19.7% while SPY lost 4.8%.
* **Bitcoin helped a lot.** Without it, the return is 18.1% a year, and 44% since 2024 (behind SPY).
* **Costs matter.** With three times the assumed costs, it falls to 12.9% a year.
* **Option prices are estimates** from a formula and the Nasdaq volatility index, plus 3% per trade. The options
  bet alone once fell 82%.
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
