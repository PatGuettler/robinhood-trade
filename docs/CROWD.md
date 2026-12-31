# Boomers (the crowd bot)

Called Crowd until 2026-12-31. The code, tables and account name still say `crowd`, so no record is broken.

What ordinary people say about stocks on social media, and whether they turn out to be right.

* **Sources, all free and without a key:** ApeWisdom counts stock mentions on Reddit (WallStreetBets and similar groups; it has no
  YoloStocks group). StockTwits gives the latest 30 posts per stock, many tagged bullish or bearish by their authors.
  Tradestie gives the mood on WallStreetBets. Reddit itself blocks automated reading.
* **When (from 2026-12-31, after the close):** every 5 minutes while the market is open, every 15 minutes from 7 AM to 8 PM on weekdays outside market hours, hourly at night and on weekends (`private.wake_crowd`). It was every 30 minutes before.
  Counts, Reddit's mood, prices and the feeds are new at every check. StockTwits, Bluesky, Mastodon and headlines are asked per stock, so each check reads 13 stocks and keeps the last answer for the rest:
  owned stocks every 10 minutes, new names next, then the oldest (`readFirst`). StockTwits allows about 200 reads an hour.
* **Wider feeds (from 2026-12-31, `feeds.ts`):** TradingView ideas, Seeking Alpha articles, the Motley Fool board and Hacker News comments. Each is a public feed that its robots.txt allows. They count as places, not toward the mood.
  TradingView counts from 2 ideas a day, Seeking Alpha from 3 articles, and the small forums (Motley Fool, Hacker News, Mastodon) together from 3 posts.
* **Hourly counts:** `crowd_hours` has the new posts per hour, stock and place, with their mood, each post counted once. It starts on 2026-12-31 and is kept for good, so more places can be tested later. `crowd_listening` shows which places answered.
* **Looked at and left out:** Facebook, X, Discord and TikTok (no free access), Reddit's own pages, 4chan's own feed and Google News (robots.txt says no), Lemmy (almost no stock posts), Tumblr (blocked), YouTube (needs a key), Elite Trader (refuses Supabase's servers).
* **Saved for good:** counts only, in `crowd`, `crowd_hours` and `crowd_calls`. No posts and no usernames.
* **Two votes (from 2026-12-31):** StockTwits' tags and Reddit's mood. [Tradestie](https://tradestie.com/apps/reddit/api/) scores WallStreetBets comments from -1 to 1 for the 50 most discussed stocks, every 15 minutes, free with a link back.
  It counts from 5 comments and a score of at least 0.05 either way. One vote alone is enough; if they disagree the crowd is split and no call is made. `basis` says who voted.
  This changed the rule, so the score restarted on 2026-12-31; the four earlier calls stay in the table.
* **Places (from 2026-12-31):** Reddit (10+ mentions a day), StockTwits (its trending list), 4chan (3+ mentions, from ApeWisdom), Bluesky (10+ posts a day naming the $TICKER)
  and Yahoo Finance (its list of most looked-up stocks). They show how widely a stock is discussed. Only StockTwits and Reddit vote on the mood.
* **Reddit since 2021:** `reddit_days` holds Tradestie's comment counts and mood for the 50 most discussed stocks a day. It has no data for Nov 2023 to Apr 2024 and Nov 2024 to Aug 2025.
* **To read:** `crowd_posts` holds a few StockTwits posts, Bluesky posts, Mastodon posts and Yahoo Finance headlines per stock, with links. They are replaced when the stock is read again, and posts from the wider feeds leave after a day. Bluesky, Mastodon and headlines do not count toward the mood.
  Reddit blocks programs from reading its posts (its robots.txt and policy say so), so the page links to searches on Reddit instead.
* **Tip, fear, vibe:** fixed word lists in `supabase/functions/crowd/rules.ts`. One post can count as more than one.
* **Surge:** a stock's share of all Reddit stock talk against its share a day earlier.
* **Calls:** at the 3 PM check, stocks with 15+ mentions, a surge of 3x and a clear mood are recorded with the price at that moment.
  Results are measured against the S&P 500 after 0.1% costs. The same bar as the day-trading ideas applies: 60 days, 100 calls,
  steadiness of 2.5, and a gain in both halves. Changing a rule means starting the record again.

The word lists were last changed on 2026-12-28 ("short squeeze" stopped counting as fear), minutes after the first three calls were
recorded and before any result came in.

## The Boomers account

$100,000 of pretend money that only follows the crowd (`follow()` in `supabase/functions/crowd/rules.ts`). It trades at every check while the market is open, at the price seen at that moment, with 0.1% costs each way.

* **Buys** stocks (not funds) over $2 when the crowd says up and at least 2 places are talking about them. Skips stocks where less than $20 million a day usually changes hands, and ones already up more than 50% that day. The most widely discussed come first. Up to 10 stocks, a tenth of the account each.
* **Sells** at a 25% gain, at a 20% loss, or when the crowd says down.
* **Two readings in a row** must say up to buy, or down to sell (`mood_before`). It does not buy a stock back on the day it sold it.
* **Saved:** `crowd_trades` (every trade with its reasons; a finished one never changes) and `crowd_days` (the account's value each day). Both are in `all_trades` and on the Bot, Trades and Crowd pages, and in the evening email.

### What changed on 2026-12-31 (after the close, live from Jan 4, 2027)

* **25% profit price instead of 10%.** Profit prices of 15% to 40% all beat 10% in 2021-2023 and were close in the later periods. Trades bought before keep their 10% price.
* **Two readings in a row.** Of 65 first "down" readings from Dec 28 to 31, only 34 were still down at the next one; for "up", 42 of 63. With checks every 5 minutes instead of 30, one odd reading would cause more false sales.
  The daily Reddit history cannot test this. Waiting a whole second day before selling did worse in three of four periods, so the wait is one reading (about 10 minutes for owned stocks).
* **No tiny or spiking stocks.** On Dec 31 it bought WNW at $3.44 and sold at $4.19 within an hour. WNW had closed at $0.61 the day before. That one sale made more than the account's whole profit so far. The limits changed little in the past test; they keep out trades that could not be copied.

Tried and left out: at most 2 to 4 stocks per theme, stop losses of 10% to 30%, never selling on the mood, and higher minimum prices. None helped in every period.

### Past test

Reddit only (Tradestie's daily WallStreetBets lists), bought at the next day's open, 0.1% cost each way. The live rule of "at least 2 places" could not be tested, because the other places have no history.

Old and new rules, average of up to 10 start dates (the worst fall in brackets):

| Period | New rules | Old rules | S&P 500 |
|---|---|---|---|
| 2021-04-15 to 2023-04-28 | -2% (-58%) | -42% (-71%) | +3% |
| 2025-10-16 to 2025-12-31 | -5% (-14%) | -3% (-14%) | +4% |
| 2025-12 to 2026-12 | +8% (-20%) | +16% (-20%) | +8% |

The old rules' first test, from one start date:

| Period | Crowd rules | S&P 500 | Worst fall | Sales | Won |
|---|---|---|---|---|---|
| 2021-04-15 to 2023-04-28 (not seen when the rules were chosen) | -22.5% | +2.6% | -66% | 687 | 53% |
| 2025-10-16 to 2025-12-31 (not seen) | -12.3% | +3.7% | -19% | 45 | 42% |
| 2025-12 to 2026-12 (the rules were chosen here, best of 15) | +27.3% | +7.5% | -16% | 307 | 58% |

All 15 versions lost money in the first period (-12% to -76%). There is no evidence that following the crowd beats the market. The account runs to see how it does live.

### First days, filled in

The account went live on 2026-12-31. `supabase/functions/crowd/replay.mjs` filled in 2026-12-22 to 2026-12-30 once, for the trial (see docs/ENGINE.md), with the live rules and Yahoo's prices at each minute.
Dec 22 to 28 use the WallStreetBets list of the weekday before, and the saved checks after that. Only Reddit and StockTwits were recorded then, so one place was enough to buy, not two.

## Retail "bad data" vs. brokers

Each evening the research job checks the stocks the crowd is surging on against broker and professional footprints (FINRA
off-exchange routing, time-of-day volume, sector and futures confirmation) and labels them, e.g. "bad-data trap" or "broker-backed".
The Crowd tab shows that label next to each stock and the label recorded on the day of each call. Details: [FORENSICS.md](FORENSICS.md).
