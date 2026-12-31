# Other market signs

`signals/movers.py`, every weekday evening (`python -m signals movers`), shown on `site/shmita.html#signs`. Document `movers` in Supabase.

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

## Second round, 2026-12-28

* **Risky windows.** The shmita plan is a general recipe: inside a window, sell 10% below the high and under the 200-day average, buy back after a 20%
  rebound. Twelve other windows were tried. Only the first 21 months of a president's term also passed (3.5x). It is not a separate discovery: outside
  shmita watches it made 0.82x. With both windows open the plan helped in 11 of 15 sales (4.5x). They overlap next from January 2029.
  Used every day of every year, the same recipe made 0.4x.
* **The two that passed are updated nightly** (`term_signs`, `double`). The calendar mix and the bot did not change.
* **Other countries.** The plan was run unchanged on 11 other indexes (2.5% a year added for dividends where the index leaves them out, US T-bills as cash). The shmita
  year was the best of the 7 possible years in 10 of them, and second in South Korea. These markets often crash together, so this is far fewer than 11
  independent tests, but none of them was used to choose the rules.
* **Thirteen more signs failed:** Dow theory, VIX above VIX3M, VIX over 30, small caps, chips, copper against gold, world breadth, banks, the dollar, bank lending
  standards, CAPE over 30, business loans and the turn of the month.
* About 50 signs and windows have now been tried, so expect two or three to look good by luck.
