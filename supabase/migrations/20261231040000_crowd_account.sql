-- A pretend $100,000 account that trades only on what the crowd says, plus more places to listen and Reddit's mood since 2021.

create table public.crowd_trades (
  id text primary key, ticker text not null, name text, theme text, status text not null check (status in ('open', 'closed')),
  bought_at timestamptz not null, buy_price numeric not null, shares numeric not null, amount_usd numeric not null, why_bought text not null,
  target_price numeric not null, stop_price numeric not null, sold_at timestamptz, sell_price numeric, why_sold text,
  last_price numeric not null, last_at timestamptz not null, profit_usd numeric not null, return_pct numeric not null,
  spy_at_buy numeric not null, spy_same_time_pct numeric, beat_spy_by numeric, places text[], mood_now text);
create unique index one_open_trade_per_stock on public.crowd_trades (ticker) where status = 'open';
create table public.crowd_days (day date primary key, total numeric not null, stocks numeric not null, cash numeric not null, spy numeric not null);

-- WallStreetBets by day: how many comments each stock got, and their mood from -1 (gloomy) to 1 (hopeful). Source: https://tradestie.com
create table public.reddit_days (day date, ticker text, comments int not null, score numeric, primary key (ticker, day));

do $$
declare t text;
begin
  foreach t in array array['crowd_trades', 'crowd_days', 'reddit_days'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy "anyone can read" on public.%I for select to anon, authenticated using (true)', t);
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', t);
    execute format('grant select on public.%I to anon, authenticated, service_role', t);
  end loop;
end $$;

-- `places`: where people are talking about the stock. chan: mentions on 4chan. sky: Bluesky posts in a day. yahoo: on Yahoo Finance's trending list.
alter table public.crowd add column places text[], add column chan int, add column sky int, add column yahoo boolean;
create or replace view public.crowd_now with (security_invoker = true) as
  select * from public.crowd where at = (select max(at) from public.crowd);
alter table public.crowd_posts drop constraint crowd_posts_source_check,
  add constraint crowd_posts_source_check check (source in ('StockTwits', 'Bluesky', 'Mastodon', 'News'));

create or replace function public.crowd_begin(ticket uuid) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  delete from private.tickets where id = ticket and made_at > now() - interval '3 minutes';
  if not found then return null; end if;
  return jsonb_build_object(
    'open', coalesce((select jsonb_agg(to_jsonb(c)) from public.crowd_calls c where c.ret_5d is null and c.day > current_date - 20), '[]'),
    'held', coalesce((select jsonb_agg(to_jsonb(t)) from public.crowd_trades t where t.status = 'open'), '[]'),
    'cash', 100000 + coalesce((select sum(case when t.status = 'closed' then t.profit_usd else -t.amount_usd end) from public.crowd_trades t), 0),
    'sold_today', coalesce((select jsonb_agg(t.ticker) from public.crowd_trades t
      where (t.sold_at at time zone 'America/New_York')::date = (now() at time zone 'America/New_York')::date), '[]'));
end $$;

-- A finished trade never changes again.
create or replace function public.crowd_save(payload jsonb) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  insert into public.crowd select * from jsonb_populate_recordset(null::public.crowd, payload->'rows') on conflict do nothing;
  insert into public.crowd_calls select * from jsonb_populate_recordset(null::public.crowd_calls, payload->'calls') on conflict do nothing;
  update public.crowd_calls c set
      ret_1d = coalesce(c.ret_1d, r.ret_1d), beat_spy_1d = coalesce(c.beat_spy_1d, r.beat_spy_1d),
      ret_5d = coalesce(c.ret_5d, r.ret_5d), beat_spy_5d = coalesce(c.beat_spy_5d, r.beat_spy_5d)
    from jsonb_populate_recordset(null::public.crowd_calls, payload->'results') r where c.day = r.day and c.ticker = r.ticker;
  if jsonb_array_length(coalesce(payload->'posts', '[]')) > 0 then
    delete from public.crowd_posts where true;
    insert into public.crowd_posts select * from jsonb_populate_recordset(null::public.crowd_posts, payload->'posts') on conflict do nothing;
  end if;
  insert into public.crowd_trades select * from jsonb_populate_recordset(null::public.crowd_trades, coalesce(payload->'trades', '[]'))
    order by status on conflict (id) do update set
      status = excluded.status, buy_price = excluded.buy_price, shares = excluded.shares, target_price = excluded.target_price, stop_price = excluded.stop_price,
      sold_at = excluded.sold_at, sell_price = excluded.sell_price, why_sold = excluded.why_sold, last_price = excluded.last_price, last_at = excluded.last_at,
      profit_usd = excluded.profit_usd, return_pct = excluded.return_pct, spy_same_time_pct = excluded.spy_same_time_pct, beat_spy_by = excluded.beat_spy_by,
      mood_now = excluded.mood_now
    where crowd_trades.status = 'open';
  insert into public.crowd_days select * from jsonb_populate_recordset(null::public.crowd_days, coalesce(payload->'account', '[]'))
    on conflict (day) do update set total = excluded.total, stocks = excluded.stocks, cash = excluded.cash, spy = excluded.spy;
  insert into public.reddit_days select * from jsonb_populate_recordset(null::public.reddit_days, coalesce(payload->'reddit', '[]'))
    on conflict (ticker, day) do update set comments = excluded.comments, score = excluded.score;
  return jsonb_build_object('stocks', jsonb_array_length(payload->'rows'), 'calls', jsonb_array_length(payload->'calls'),
                            'results', jsonb_array_length(payload->'results'), 'posts', (select count(*) from public.crowd_posts),
                            'trades', jsonb_array_length(coalesce(payload->'trades', '[]')));
end $$;

-- The crowd account joins the list of all trades.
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
    where b.source = 'live'
    union all
    select 'crowd:' || c.id, 'crowd', 'crowd', c.ticker, c.name, 'stock', c.status, (c.bought_at at time zone 'America/New_York')::date, c.bought_at, c.buy_price, c.shares, c.amount_usd, c.why_bought,
      'reaches $' || round(c.target_price, 2) || ', falls to $' || round(c.stop_price, 2) || ', or the crowd turns against it', (c.sold_at at time zone 'America/New_York')::date, c.sold_at, c.sell_price, c.why_sold,
      c.last_price, c.profit_usd, c.return_pct, c.spy_same_time_pct, c.beat_spy_by, null, null, false
    from public.crowd_trades c)
  select *, case when status = 'open' then 'open' when return_pct > 0 then 'good' else 'bad' end as result from t;

-- Fills reddit_days with the past, 15 days a minute, and stops by itself when done. Tradestie has no data for Nov 2023 to Apr 2024 and Oct 2024 to Aug 2025.
create table private.reddit_todo (day date primary key, request bigint);
insert into private.reddit_todo (day) select d::date from generate_series('2021-04-15'::date, '2026-12-30', '1 day') d
  where extract(isodow from d) < 6 and not d between '2023-11-01' and '2024-04-14' and not d between '2024-11-01' and '2025-08-14';
create function private.fill_reddit() returns void language plpgsql security definer set search_path = '' as $$
begin
  insert into public.reddit_days
    select t.day, x->>'ticker', coalesce((x->>'no_of_comments')::int, 0), (x->>'sentiment_score')::numeric
    from private.reddit_todo t join net._http_response r on r.id = t.request and r.status_code = 200, jsonb_array_elements(case when r.content like '[%' then r.content::jsonb else '[]' end) x
    where x->>'ticker' ~ '^[A-Z]{1,5}$' on conflict do nothing;
  delete from private.reddit_todo t using net._http_response r where r.id = t.request and r.status_code = 200;
  update private.reddit_todo t set request = null from net._http_response r where r.id = t.request;
  if not exists (select 1 from private.reddit_todo) then perform cron.unschedule('fill-reddit'); return; end if;
  update private.reddit_todo set request = net.http_get('https://tradestie.com/api/v1/apps/reddit?date=' || day, headers := '{"User-Agent":"TradeBot-Paper/1.0"}', timeout_milliseconds := 20000)
    where day in (select day from private.reddit_todo where request is null order by day desc limit 15);
end $$;
revoke all on function private.fill_reddit() from public, anon, authenticated, service_role;
select cron.schedule('fill-reddit', '* * * * *', 'select private.fill_reddit()');
