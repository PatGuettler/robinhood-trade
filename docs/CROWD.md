# Crowd buzz

What ordinary people say about stocks on social media, and whether they turn out to be right.

* **Sources, all free and without a key:** ApeWisdom counts stock mentions on Reddit (WallStreetBets and similar groups; it has no
  YoloStocks group). StockTwits gives the latest 30 posts per stock, many tagged bullish or bearish by their authors.
  Tradestie gives the mood on WallStreetBets. Reddit itself blocks automated reading.
* **When:** every 30 minutes, 8:10 AM to 4:40 PM New York time on weekdays (every hour until 2026-12-30), by the `crowd` edge function in Supabase.
* **Saved for good:** counts only, in `crowd` and `crowd_calls`. No posts and no usernames.
* **Two votes (from 2026-12-31):** StockTwits' tags and Reddit's mood. [Tradestie](https://tradestie.com/apps/reddit/api/) scores WallStreetBets comments from -1 to 1 for the 50 most discussed stocks, every 15 minutes, free with a link back.
  It counts from 5 comments and a score of at least 0.05 either way. One vote alone is enough; if they disagree the crowd is split and no call is made. `basis` says who voted.
  This changed the rule, so the score restarted on 2026-12-31; the four earlier calls stay in the table.
* **To read:** `crowd_posts` holds a few StockTwits posts, Bluesky posts and Yahoo Finance headlines per stock, with links. Each check replaces them. Bluesky and headlines do not count toward the mood.
  Reddit blocks programs from reading its posts (its robots.txt and policy say so), so the page links to searches on Reddit instead.
* **Tip, fear, vibe:** fixed word lists in `supabase/functions/crowd/rules.ts`. One post can count as more than one.
* **Surge:** a stock's share of all Reddit stock talk against its share a day earlier.
* **Calls:** at the 3 PM check, stocks with 15+ mentions, a surge of 3x and a clear mood are recorded with the price at that moment.
  Results are measured against the S&P 500 after 0.1% costs. The same bar as the day-trading ideas applies: 60 days, 100 calls,
  steadiness of 2.5, and a gain in both halves. Changing a rule means starting the record again.

The word lists were last changed on 2026-12-28 ("short squeeze" stopped counting as fear), minutes after the first three calls were
recorded and before any result came in.

## Retail "bad data" vs. brokers

Each evening the research job checks the stocks the crowd is surging on against broker and professional footprints (FINRA
off-exchange routing, time-of-day volume, sector and futures confirmation) and labels them, e.g. "bad-data trap" or "broker-backed".
The Crowd tab shows that label next to each stock and the label recorded on the day of each call. Details: [FORENSICS.md](FORENSICS.md).
