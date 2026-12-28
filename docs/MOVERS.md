# Other market signs

`signals/movers.py`, every weekday evening (`python -m signals movers`), shown on `site/signs.html`. Document `movers` in Supabase.

* **28 sell signs** are tested on daily S&P 500 history with dividends, against T-bills, from 1929 or from when their data starts: nine
  calendar patterns, and money signs such as interest rates, jobs, inflation, oil, company debt and price trends.
* **The rules** are the textbook ones, fixed before looking at results on 2026-12-28. Two versions were then swapped for the ones this site already uses
  (the trend alarm in place of a plain 10-month average). A figure counts only after it would have been published, and trades happen a day later.
  Today's revised economic figures are used, which flatters those signs a little.
* **"Held up"** means it beat never selling overall, in both halves of its history and since 1990, and that fewer than 5% of random start
  dates for the same on/off pattern did as well. Five passed: the shmita plan, September, midterm election summers, the trend alarm
  while unemployment rises, and Rosh Hashanah to Yom Kippur (which overlaps with September).
* **Checks:** September is the only month that beat staying in since 1929, 1960, 1990 and 2005. Of the four election-cycle summers, only the midterm
  one did from 1929, 1960 and 1990; since 2005 it did not. Rosh Hashanah was also ahead a week either side.
* **Picking signs by past record did not work.** From 1960, using each year only signs that had under a 1% luck score so far gave 0.74x the money of
  staying in. With a 5% bar it was far worse. This was a one-off study.
* **Calendar mix** = shmita plan + September + midterm summers. 10.6x since 1930 and 3.6x since 1960, but 0.94x since 2007. It is one of the
  engine's sources, with pretend money, and must pass the same bar as the rest (docs/ENGINE.md).
* **Buy signs:** the average next 12 months after each, counted at most once a year. "Luck" is how often random days did as well.
