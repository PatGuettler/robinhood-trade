-- Every account now has $100,000. Day trades are $2,500 each instead of $1,000, so 40 fit at once. Results in percent do not change.
-- The other accounts' trades are restated by the engine (rebase in engine/__main__.py) and arrive with its next upload.
create or replace view public.all_trades with (security_invoker = true) as
  with t as (
    select id, account, strategy, ticker, name, kind, status, opened_on, null::timestamptz as opened_at, buy_price, quantity, amount_usd, why_bought, sells_when,
      closed_on, null::timestamptz as closed_at, sell_price, why_sold, last_price, profit_usd, return_pct, sp500_same_days_pct as sp500_same_time_pct, beat_sp500_by,
      null::numeric as best_pct, null::numeric as worst_pct, false as random
    from public.engine_trades
    union all
    select 'day:' || strategy || ':' || ticker || ':' || day, 'day', strategy, ticker, null, case when ticker in ('SPY', 'QQQ', 'IWM') then 'fund' else 'stock' end, status, day, bought_at,
      buy_price, 2500 / buy_price, 2500, why_bought, 'falls to $' || round(stop_price, 2) || ', reaches $' || round(target_price, 2) || ', or 3:55 PM', case when status = 'closed' then day end, sold_at,
      sell_price, why_sold, last_price, 25 * coalesce(return_pct, (last_price / buy_price - 1) * 100), coalesce(return_pct, (last_price / buy_price - 1) * 100), spy_same_time_pct, beat_spy_by,
      best_pct, worst_pct, strategy = 'coin_flip'
    from public.day_trades
    union all
    select 'autopilot:' || b.bet || ':' || b.ticker || ':' || b.bought_on, 'autopilot', b.bet, b.ticker, null, case when b.ticker like '% %' then 'option' when b.bet = 'breakouts' then 'stock' else 'fund' end,
      b.status, b.bought_on, null, buy.price, buy.qty, b.cost_usd, b.why_bought, null, b.sold_on, null, sale.price, b.why_sold, null, b.profit_usd, b.return_pct, b.sp500_same_days_pct, b.beat_sp500_by,
      b.best_moment_pct, b.worst_moment_pct, false
    from public.bot_trades b
      left join lateral (select j.price, j.qty from public.fund_journal j where j.sleeve = b.bet and j.ticker = b.ticker and j.type = 'BUY' and j.day = b.bought_on order by j.seq limit 1) buy on true
      left join lateral (select j.price from public.fund_journal j where j.sleeve = b.bet and j.ticker = b.ticker and j.type = 'SELL' and j.day = b.sold_on order by j.seq desc limit 1) sale on true
    where b.source = 'live')
  select *, case when status = 'open' then 'open' when return_pct > 0 then 'good' else 'bad' end as result from t;
