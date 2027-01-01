# What if something new happens?

A tool that invents price histories for events that have not happened, and lets the four bots trade through them with their real code, from what they own today. It only reads: it never changes a bot, a saved
record or the site.

```
python -m whatif events                   # the four bots through every event, about 30 seconds
python -m whatif events "New pandemic"    # one event
python -m whatif markets                  # Autopilot and changes to it in 2,400 old, mixed, invented and 2027 markets, under a minute
python -m whatif plans                    # safer versions of the 10% plan, about 2 minutes
```

The first run downloads prices (2 minutes) into `.cache/whatif`. Add `--fresh` to start from the bots' newest holdings, `--times 100` for more versions of each event.

**To build on it:** add an event as one entry in `whatif/events.py`, or a version of the 10% plan as one line in `PLANS` in `whatif/plans.py`. Tests: `tests/test_whatif.py`.

| File | Does |
|---|---|
| `events.py` | The events: how far stocks fall and when, how jumpy it gets, who is hit hardest, how long markets shut |
| `world.py` | Turns an event into daily prices for about 600 stocks and funds |
| `bots.py`, `crowd.mjs` | Run the real bots, one evening at a time |
| `plans.py` | Safer versions of the 10% plan, built on top of the live code |
| `markets.py` | A fast copy of Autopilot, thousands of random markets, and 2027's calendar |
| `data.py` | Real prices and the bots' saved holdings |

## What it can and cannot say

* The size of each event is an assumption, borrowed from something real (1940, 9/11, the 2011 debt fight, 2020). It shows how the bots react, **not how likely anything is**.
* The 10% plan on real prices is close to the invented ones: its worst drop in 2020 was 50% (invented pandemic 53%), and 31% in the 2011 debt fight (invented 29%).
* Nobody can guess a crowd's mood, so three are tried. Results for the crowd bot move by 10 points or more from one set of runs to the next.
* A stock halted for 15 trading days is sold on paper at its last price. If it collapsed, the real loss would be bigger.

## The four bots (2026-12-31)

To June 22, 2027. Middle of 40 versions, percent, with the worst fall on the way in brackets.

*Measured before 2026-12-31's changes to Autopilot (T-bills, 2% buffer) and Boomers (25% profit price).*

| Event | S&P 500 | 10% plan | Autopilot | Shmita | Crowd that chases what rose | Crowd that buys the dip | Crowd that is always hopeful | Worst sale of the 10% plan |
|---|---|---|---|---|---|---|---|---|
| Nothing special | +4 (-6) | +6 (-13) | -4 (-14) | +4 (-6) | -7 (-15) | +3 (-15) | +2 (-14) | -38.5 |
| Unexpected election | +2 (-13) | +0 (-20) | -4 (-13) | +2 (-13) | -8 (-25) | -3 (-25) | -8 (-24) | -43.1 |
| President refuses to leave | -22 (-31) | -34 (-45) | -9 (-14) | -22 (-31) | -31 (-43) | -31 (-47) | -26 (-41) | -49.1 |
| Congress stops, US misses a debt payment | -2 (-19) | -11 (-31) | -3 (-13) | -2 (-19) | -7 (-29) | -2 (-33) | -2 (-30) | -48.9 |
| World war, markets stay open | -28 (-39) | -47 (-60) | -8 (-15) | -28 (-39) | -22 (-41) | -38 (-56) | -35 (-52) | -63.0 |
| World war, markets shut 3 months | -28 (-39) | -37 (-53) | -23 (-26) | -28 (-39) | -38 (-53) | -35 (-53) | -40 (-55) | -73.6 |
| Cyber attack, markets shut a week | +1 (-16) | -1 (-25) | -12 (-22) | +1 (-16) | +19 (-25) | +1 (-28) | +7 (-28) | -47.1 |
| Quantum solved: codes broken, then a boom | +21 (-10) | +15 (-18) | +24 (-16) | +21 (-10) | +45 (-17) | +28 (-19) | +39 (-17) | -51.0 |
| Quantum boom, then a bust | -7 (-31) | -16 (-40) | +9 (-39) | -7 (-31) | +10 (-32) | -25 (-44) | -4 (-38) | -47.1 |
| New pandemic | +0 (-36) | -22 (-54) | +7 (-17) | -0 (-36) | +25 (-35) | +2 (-50) | +4 (-49) | -61.3 |
| AI spending collapses | -34 (-35) | -55 (-58) | -12 (-14) | -34 (-35) | -46 (-47) | -51 (-54) | -48 (-50) | -49.0 |
| Chip supply from Taiwan cut off | -14 (-28) | -37 (-50) | -8 (-13) | -14 (-28) | -14 (-36) | -31 (-44) | -24 (-45) | -56.8 |
| One-day flash crash | +3 (-7) | +4 (-12) | -5 (-16) | +3 (-7) | -11 (-22) | -5 (-21) | -1 (-17) | -43.8 |
| Runaway good news | +30 (-4) | +29 (-8) | +59 (-9) | +30 (-4) | +38 (-11) | +33 (-11) | +34 (-11) | -42.4 |

* **The 20% stop loss is not a floor.** It sells at the open after a close, so a stock that falls overnight sells lower.
* The Shmita bot matches the S&P 500 because its plan does not sell before July 2028. Inside sell season it does: docs/SIGNALS.md.
* Found and fixed with this tool: after months of closed markets, Autopilot could try to buy an option worth $0 and stop with an error.

## Keeping the 10% plan stable (2026-12-31)

**Why it falls so far.** It watches the 100 jumpiest stocks, buys the ones that fell most, and in a crash does that over and over: sell at a 20% loss, buy the next falling stock. Many of them are in the same
sector, so they fall together.

**Real prices**, June 2007 to December 2026, S&P 500 members of each date, average of 8 start dates, percent. "Bad year": 1 year in 20 was worse. The crash columns are the worst fall in that crash.

| Version | a year | to 2016 | since 2017 | worst fall | losing years | bad year | 2008 | 2011 | 2020 | 2022 |
|---|---|---|---|---|---|---|---|---|---|---|
| S&P 500 fund | 10.5 | 6.5 | 14.3 | -55.2 | 15.5 | -19.7 | -55.2 | -18.4 | -33.7 | -24.5 |
| As it is | 14.5 | 15.4 | 13.5 | -63.7 | 26.4 | -20.7 | -62.9 | -36.2 | -59.7 | -29.1 |
| Stop buying under the 200-day average | 7.1 | 8.5 | 5.6 | -45.3 | 38.0 | -24.0 | -30.0 | -30.5 | -33.4 | -36.5 |
| Sell all under the 200-day average | 5.7 | 5.6 | 5.6 | -43.6 | 37.1 | -23.9 | -24.6 | -18.2 | -30.4 | -23.2 |
| Tighter stop loss, 10% | 15.9 | 19.3 | 12.5 | -63.1 | 25.0 | -19.0 | -60.3 | -33.8 | -61.5 | -32.0 |
| Wider stop loss, 30% | 14.4 | 15.0 | 13.7 | -63.1 | 23.0 | -19.2 | -62.8 | -30.8 | -56.0 | -30.9 |
| Use half the money | 11.0 | 10.0 | 11.9 | -51.8 | 25.8 | -14.2 | -32.4 | -24.0 | -49.9 | -25.8 |
| Calmer stocks | 10.5 | 7.5 | 13.2 | -55.8 | 20.7 | -21.1 | -55.4 | -23.4 | -39.6 | -23.7 |
| Pause after 4 stop losses in 10 days | 10.6 | 11.4 | 9.8 | -53.8 | 28.1 | -20.1 | -53.1 | -34.6 | -25.8 | -26.9 |
| Stop buying when the market is jumpy | 13.1 | 12.1 | 13.9 | -35.8 | 25.5 | -16.5 | -29.9 | -28.6 | -26.8 | -19.5 |
| Same, stricter limit | 9.8 | 9.3 | 10.2 | -39.5 | 30.4 | -21.3 | -34.7 | -24.7 | -26.7 | -19.6 |
| Same, looser limit | 12.4 | 12.1 | 12.4 | -45.5 | 30.1 | -19.2 | -45.5 | -38.2 | -35.5 | -26.9 |
| Jumpy market, and at most 4 per sector | 12.2 | 11.6 | 12.6 | -34.0 | 26.4 | -16.4 | -26.0 | -29.4 | -26.4 | -18.8 |
| At most 2 buys a day | 13.2 | 13.5 | 12.9 | -53.8 | 28.1 | -20.2 | -53.4 | -36.3 | -43.1 | -31.0 |
| At most 4 stocks per sector | 14.0 | 14.5 | 13.3 | -59.6 | 25.5 | -18.7 | -58.0 | -36.4 | -54.8 | -26.8 |
| Waiting money in T-bills | 14.6 | 15.3 | 13.7 | -63.8 | 26.2 | -20.7 | -63.0 | -36.2 | -59.7 | -29.1 |

**Invented events**, middle of 20 versions:

| Version | AI spending collapses | World war, markets stay open | New pandemic | President refuses to leave | Nothing special | Runaway good news |
|---|---|---|---|---|---|---|
| As it is | -53 (-57) | -46 (-59) | -20 (-53) | -35 (-44) | +7 (-12) | +31 (-7) |
| Stop buying under the 200-day average | -9 (-13) | -12 (-15) | -8 (-18) | -12 (-15) | +1 (-10) | +31 (-7) |
| Sell all under the 200-day average | -1 (-3) | -1 (-1) | +2 (-12) | -1 (-2) | +2 (-11) | +25 (-7) |
| Tighter stop loss, 10% | -60 (-63) | -55 (-64) | -32 (-58) | -41 (-52) | +8 (-14) | +33 (-7) |
| Wider stop loss, 30% | -52 (-56) | -39 (-56) | -9 (-49) | -32 (-43) | +12 (-10) | +30 (-7) |
| Use half the money | -26 (-28) | -22 (-30) | -9 (-26) | -16 (-22) | +4 (-6) | +16 (-4) |
| Calmer stocks | -37 (-40) | -35 (-47) | -23 (-43) | -24 (-36) | +1 (-9) | +16 (-6) |
| Pause after 4 stop losses in 10 days | -26 (-30) | -24 (-32) | -5 (-24) | -22 (-28) | +4 (-10) | +27 (-7) |
| Stop buying when the market is jumpy | -52 (-55) | -17 (-25) | -10 (-24) | -22 (-34) | +7 (-12) | +31 (-7) |
| Same, stricter limit | -47 (-49) | -18 (-21) | -14 (-19) | -14 (-24) | +6 (-12) | +31 (-7) |
| Same, looser limit | -53 (-57) | -22 (-33) | -12 (-31) | -31 (-44) | +7 (-12) | +31 (-7) |
| Jumpy market, and at most 4 per sector | -33 (-37) | -11 (-20) | -8 (-19) | -15 (-27) | +8 (-10) | +26 (-7) |
| At most 2 buys a day | -51 (-56) | -34 (-48) | -11 (-41) | -36 (-43) | +7 (-12) | +30 (-8) |
| At most 4 stocks per sector | -37 (-40) | -23 (-41) | -11 (-40) | -25 (-36) | +7 (-10) | +26 (-7) |
| Waiting money in T-bills | -53 (-57) | -46 (-59) | -20 (-53) | -34 (-44) | +7 (-12) | +31 (-7) |

**What helps**

1. **Don't buy while the market is jumpy:** no new buys while the S&P 500's daily moves over the last 20 days are above a yearly rate of 25%. Sales go on as usual. It paused on 13% of days since 2007. At the end of
   2026 the rate was 20%, so it would still be buying.
2. **At most 4 stocks from one sector.** The first rule misses slow slides, where nothing looks jumpy (the AI collapse). This one softens those.

Together they cut the worst fall by almost half. They cost about 2 points a year, and more when stocks run up fast.

**Is it luck?** 11 limits and lengths for rule 1 (15% to 35%, 10 to 40 days) all cut the worst fall, to 33% to 45%; the return went from 14.6% to between 5.9% and 13.3%. 12 pairs of rule 1 and rule 2 (20%, 25% and 30%; 3 to 6 stocks)
gave worst falls of 32% to 41% and 7.7% to 15.1% a year. So the smaller falls are solid. The exact return is not, and 25% is at the lucky end.

**What does not help**

* **A tighter stop loss.** It sells sooner and buys the next falling stock sooner. The falls stay the same or get worse.
* **Following the 200-day average.** It cuts the falls but also half or more of the return, because the plan earns the most in rebounds. It looks best in the invented events partly because the S&P 500 is already under that average, so
  it is out from the first day.
* **T-bills for waiting money.** The plan is nearly always fully invested, so there is little waiting.

**Reasons to doubt it.** Prices are missing for about a third of the 2007 members, some of which failed. That flatters every version, most of all in 2008. Sectors are today's, and stocks that left the index have none, so rule 2 is
only roughly tested before about 2015. 16 versions were compared, which flatters the best ones.

**Running as "10% v2"** since the evening of 2026-12-31, as a fifth account in the trial (docs/ENGINE.md). The original keeps its rules until June 22, 2027, so the two can be compared. `python -m whatif plans` tests the live
version 2, and a test checks that both trade the same.

## Autopilot in markets it has never seen (2027-01-01)

Autopilot's rules were picked on 2007 to 2026, so that period cannot fairly judge them. `python -m whatif markets` makes other ones:

| Kind | What it is |
|---|---|
| Old | Real stretches of 1985 to 2006, before anything Autopilot was designed on |
| Mixed | Real pieces of 1985 to 2026, 20 to 120 days each, in a new order |
| Invented | Made from nothing: calm, panic, boom and sideways spells, surprise jumps, fat tails |
| 2027 | A year from today with what is on the calendar |

**How changes were judged**, decided before looking: choose on one set of mixed and invented markets, confirm on new ones, the old ones and 2027. About 50 changes were tried, 15 went to the second round.

`--seed 5`, 600 markets of each kind, percent. Growth is the average yearly growth. A bad fall is the one in ten worst.

| Version | Old: growth, bad fall | Mixed | Invented | 2027 |
|---|---|---|---|---|
| S&P 500 | 8.1, -37 | 10.5, -35 | 5.1, -48 | -0.1, -38 |
| Before (turbo always all in) | 18.2, -43 | 18.1, -43 | 7.9, -49 | 6.3, -35 |
| **Now (smaller when it swings)** | 17.5, -39 | 18.2, -41 | 8.1, -48 | 6.5, -34 |
| 150-day trend | 12.3, -42 | 18.4, -41 | 7.6, -49 | 5.8, -34 |
| 250-day trend | 19.0, -36 | 18.0, -41 | 7.8, -45 | 7.2, -34 |
| 35% in options | 16.5, -36 | 17.3, -37 | 7.9, -44 | 6.7, -31 |
| Every bet half size | 11.7, -22 | 11.4, -23 | 6.3, -27 | 5.4, -20 |

* **Autopilot's edge is smaller in markets it was not made for.** In invented ones its typical year (+5.4%) is no better than the S&P 500's (+6.3%): a few very good markets lift its average. Its falls are usually deeper.
* The result did not hang on one lucky setting, and three separate sets of random markets agreed.

### What is on 2027's calendar

Chances and sizes are guesses, sized from similar events. Only the dates and facts are real.

| Event | Fact | Source |
|---|---|---|
| Democrats run the House (260 to 175) and the Senate (56 to 44) under a Republican president | Laws still need 60 Senate votes and a signature | [US News](https://www.usnews.com/news/national-news/articles/2026-midterm-results-which-races-are-still-undecided), [Latin Times](https://www.latintimes.com/schumer-senate-democrats-2027-agenda-602390) |
| Government funding | Runs out March 19 | [Wikipedia](https://en.wikipedia.org/wiki/2026_United_States_federal_budget) |
| Debt limit, $41.1 trillion | Reached about February; the money runs out around November, perhaps close to it in August | [NTU](https://www.ntu.org/publications/detail/debt-limit-likely-to-be-hit-in-february-with-the-x-date-reached-by-december-2027), [Fortune](https://fortune.com/2026/11/09/us-debt-limit-outlook-xdate-deadline-default-congress-summer-recess/) |
| France elects a president | April 11 and 25 | [Euronews](https://euronews.com/2026/12/23/france-reschedules-2027-presidential-election-following-may-day-concerns) |
| The Fed | Raised rates to 4.00-4.25% in December; traders expect about two more | [Yahoo Finance](https://finance.yahoo.com/markets/stocks/articles/analysis-us-stock-bull-market-100056088.html) |
| Tariffs, AI rules, a data center tax, crypto rules | Proposals, not laws | [The News](https://www.thenews.com.pk/latest/1426796-schumer-reveals-democrats-2027-agenda-targeting-trump-tariffs-healthcare-and-stock-trading), [Yahoo News](https://www.yahoo.com/news/politics/articles/congressional-agenda-2027-includes-key-100000265.html) |

Each event alone, if it happens: change in the year's gain, in points.

| Event | S&P 500 | Autopilot |
|---|---|---|
| AI boom goes on | +10.5 | +34.8 |
| Fed stops or cuts | +6.7 | +6.2 |
| Tariffs repealed or struck down | +4.1 | +2.6 |
| Shutdown, French shock or impeachment fight | about -0.5 | -0.1 to -0.6 |
| Debt limit fight | -2.7 | -2.9 |
| AI rules or a data center tax | -1.5 | -3.5 |
| Fed raises rates again and again | -6.4 | -4.4 |
| War, pandemic or cyber attack | -12.4 | -5.9 |
| Debt limit: a payment is missed | -13.6 | -6.5 |
| AI spending collapses | -16.9 | -7.1 |

### Does it matter who runs Congress?

S&P 500 without dividends, calendar years 1951 to 2026:

| Who | Years | Average | Losing years |
|---|---|---|---|
| Republican president, Democratic Congress (now) | 22 | +4.9% | 7 |
| Republican president and Congress | 10 | +12.6% | 2 |
| Republican president, split Congress | 10 | +7.3% | 3 |
| Democratic president, any Congress | 34 | +11.9% | 8 |
| The year after any midterm election (like 2027) | 19 | +17.2% | 2, both by 1% or less |

The two readings point in opposite directions. The weak average comes mostly from 1973-74 and 2008, which had other causes, and a Congress like this one started only a few times. **So politics is not a signal in any bot.** Autopilot reacts to
what prices do.
