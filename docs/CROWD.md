# Crowd buzz

What ordinary people say about stocks on social media, and whether they turn out to be right.

* **Sources, both free and without a key:** ApeWisdom counts stock mentions on Reddit (WallStreetBets and similar groups; it has no
  YoloStocks group). StockTwits gives the latest 30 posts per stock, many tagged bullish or bearish by their authors.
  Reddit itself blocks automated reading without an account.
* **When:** every hour, 8:10 AM to 4:10 PM New York time, by the `crowd` edge function in Supabase.
* **Saved:** counts only, in `crowd` and `crowd_calls`. No posts and no usernames.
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
