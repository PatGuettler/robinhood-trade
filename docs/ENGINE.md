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

**What the test said** (weekly data, 2005 to 2026, next-open prices, costs included): none of 36 ways to rank stocks or funds beat SPY's 10.7% a year.
The one used made 9.6% with a smaller worst drop. Free data leaves out companies that went bust, so real results would have been worse.
Eight price signals were checked across all stocks; most had no reliable link with later returns.

Files: `engine/state.json`, `days.csv` and `latest.json` on the `paper-data` branch; the last one is document `engine` in Supabase.
