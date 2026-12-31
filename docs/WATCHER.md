# The market watcher

A day-trading experiment with pretend money. It exists to collect evidence, and the Autopilot fund doesn't use it.

* **When:** a timer in Supabase wakes the `watch` edge function every 5 minutes from 9:35 AM to 4:15 PM New York time.
* **What it watches:** 100 stocks. GitHub's evening run picks them with `python -m signals watchlist`: 20 big names always, plus the
  most active, volatile ones, using only earlier days' prices.
* **What it does:** four ideas and a coin flip each buy a pretend $2,500 of a stock, at most once a day per stock.
  The stop is a third of the stock's normal daily range below the price, and the target is twice that above. All are sold by the close.
* **Honest fills:** it decides on finished 5-minute bars, buys at the next bar's opening price, pays 0.05% each way, and counts
  the stop first when a bar touches both. `minutes_late` shows when a check was missed and a trade was filled in afterwards.
* **Passing:** 60 trading days, 100 trades, a profit in both halves, better than the coin flip, and steadiness of at least 2.5
  (average day ÷ day-to-day swing × √days). Set before the first trade. **Changing a rule means starting its record again.**

| Table | What's in it |
|---|---|
| `day_trades` | Every pretend trade, with the conditions when it was bought |
| `day_trade_score`, `day_trade_days`, `day_trade_breakdown` | How each idea is doing: overall, by day, and by time, market and fear level |
| `market_ticks` | The market every 5 minutes |
| `day_bars` | 5-minute prices for every watched stock, saved after the close |
| `watchlist` | The stocks for the next session |

**Safety:** the function only runs with a one-time ticket the database makes for each wake-up, so there is no stored password.
Anyone can read the tables; nobody can write to them directly.

**Free plan:** about 1,700 wake-ups a month of the 500,000 allowed, and an estimated 5 to 10 MB a month of the 500 MB allowed.

To stop it, run `select cron.unschedule('watch-the-market');` in Supabase's SQL editor.
