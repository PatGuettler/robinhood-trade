-- The day-trading experiment: a timer in the database wakes the `watch` edge function every 5 minutes
-- while the US market is open. Same rules as before: anyone may read, nobody may write directly.

create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

create table public.watchlist (
  ticker text primary key, based_on_close date not null, source text, avg_volume numeric, range_pct numeric,
  change_before_pct numeric, volume_before numeric, reason text);

create table public.day_trades (
  strategy text, ticker text, day date, status text not null check (status in ('open', 'closed')),
  bought_at timestamptz not null, buy_price numeric not null, stop_price numeric, target_price numeric, why_bought text,
  noticed_at timestamptz, minutes_late int, minutes_after_open int, change_pct numeric, volume_pace numeric,
  vs_average_price_pct numeric, range_pct numeric, spy_change_pct numeric, spy_at_buy numeric, vix numeric,
  last_price numeric, sold_at timestamptz, sell_price numeric, why_sold text, minutes_held int, return_pct numeric,
  spy_same_time_pct numeric, beat_spy_by numeric, best_pct numeric, worst_pct numeric,
  primary key (strategy, ticker, day));
create index day_trades_day on public.day_trades (day);

create table public.market_ticks (
  at timestamptz primary key, day date not null, spy numeric, spy_change_pct numeric, vix numeric,
  stocks_up_pct numeric, watched int, answered int);

-- One row per stock per day: bars = [[minutes after the open, open, high, low, close, volume], ...]
create table public.day_bars (day date, ticker text, prev_close numeric, bars jsonb not null, primary key (day, ticker));

-- How each idea is doing, one row per idea per day. Days are what count as evidence: 30 trades on one
-- good day are mostly the same bet.
create view public.day_trade_days with (security_invoker = true) as
  select strategy, day, count(*)::int as trades, avg(return_pct) as avg_pct, avg(beat_spy_by) as avg_beat_spy,
         (count(*) filter (where return_pct > 0))::int as wins
  from public.day_trades where status = 'closed' group by 1, 2;

-- The bar an idea must clear was fixed on 2026-12-28, before the first trade: 60 trading days, 100 trades, a profit after
-- costs that luck rarely explains (steadiness of 2.5 or more), profit in both halves, and more than the coin flip.
create view public.day_trade_score with (security_invoker = true) as
  with d as (
    select x.*, x.avg_pct - f.avg_pct as over_flip, ntile(2) over (partition by x.strategy order by x.day) as half
    from public.day_trade_days x left join public.day_trade_days f on f.day = x.day and f.strategy = 'coin_flip'),
  s as (
    select strategy, count(*)::int as days, sum(trades)::int as trades, sum(wins)::int as wins,
      sum(avg_pct * trades) / sum(trades) as avg_pct, sum(avg_beat_spy * trades) / sum(trades) as avg_beat_spy,
      avg(avg_pct) as day_avg_pct, avg(over_flip) as beat_coin_flip_by,
      avg(avg_pct) / nullif(stddev_samp(avg_pct), 0) * sqrt(count(*)::numeric) as steadiness,
      avg(avg_pct) filter (where half = 1) as first_half_pct, avg(avg_pct) filter (where half = 2) as second_half_pct,
      min(day) as since, max(day) as until
    from d group by strategy)
  select *, 60 as days_needed, 100 as trades_needed, 2.5 as steadiness_needed,
    case when strategy = 'coin_flip' then 'yardstick'
         when days < 60 or trades < 100 then 'testing'
         when steadiness >= 2.5 and first_half_pct > 0 and second_half_pct > 0 and beat_coin_flip_by > 0 then 'worth a look'
         when avg_pct <= 0 or beat_coin_flip_by <= 0 then 'not working'
         else 'not proven' end as status
  from s;

-- When and where each idea does well or badly.
create view public.day_trade_breakdown with (security_invoker = true) as
  with t as (
    select strategy, return_pct, beat_spy_by, day, x.topic, x.bucket
    from public.day_trades, lateral (values
      ('Time bought', case when minutes_after_open < 60 then '1. First hour' when minutes_after_open < 210 then '2. Midday' else '3. Afternoon' end),
      ('S&P 500 that day', case when spy_change_pct < -0.3 then '1. Falling' when spy_change_pct > 0.3 then '3. Rising' else '2. Flat' end),
      ('Fear level (VIX)', case when vix < 15 then '1. Calm, under 15' when vix < 25 then '2. Normal, 15 to 25' else '3. High, over 25' end),
      ('Day of week', extract(isodow from day)::int || '. ' || trim(to_char(day, 'Day'))),
      ('How it ended', why_sold)) x(topic, bucket)
    where status = 'closed')
  select strategy, topic, bucket, count(*)::int as trades, count(distinct day)::int as days, avg(return_pct) as avg_pct,
         avg(beat_spy_by) as avg_beat_spy, avg((return_pct > 0)::int) * 100 as win_pct
  from t where bucket is not null group by 1, 2, 3;

do $$
declare t text;
begin
  foreach t in array array['watchlist', 'day_trades', 'market_ticks', 'day_bars'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy "anyone can read" on public.%I for select to anon, authenticated using (true)', t);
  end loop;
  foreach t in array array['watchlist', 'day_trades', 'market_ticks', 'day_bars', 'day_trade_days', 'day_trade_score', 'day_trade_breakdown'] loop
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', t);
    execute format('grant select on public.%I to anon, authenticated, service_role', t);
  end loop;
end $$;

-- Tickets and the timer live in a schema the public API can't see.
create schema private;
revoke all on schema private from public;
create table private.tickets (id uuid primary key default gen_random_uuid(), made_at timestamptz not null default now());

create function private.wake_watcher() returns void language plpgsql security definer set search_path = '' as $$
declare ny timestamp := now() at time zone 'America/New_York'; t uuid;
begin
  if extract(isodow from ny) > 5 or ny::time < '09:35' or ny::time > '16:16' then return; end if;
  delete from private.tickets where made_at < now() - interval '10 minutes';
  insert into private.tickets default values returning id into t;
  perform net.http_post(url := 'https://ffuwqllmvvgpwjdtmmlm.supabase.co/functions/v1/watch',
    body := jsonb_build_object('ticket', t), timeout_milliseconds := 60000);
end $$;
revoke all on function private.wake_watcher() from public, anon, authenticated, service_role;

create function public.watch_begin(ticket uuid) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  delete from private.tickets where id = ticket and made_at > now() - interval '3 minutes';
  if not found then return null; end if;
  return jsonb_build_object(
    'watchlist', coalesce((select jsonb_agg(jsonb_build_object('ticker', w.ticker, 'avg_volume', w.avg_volume, 'range_pct', w.range_pct)) from public.watchlist w), '[]'),
    'trades', coalesce((select jsonb_agg(to_jsonb(d)) from public.day_trades d
                        where d.status = 'open' or d.day = (now() at time zone 'America/New_York')::date), '[]'),
    'saved_today', exists (select 1 from public.day_bars b where b.day = (now() at time zone 'America/New_York')::date));
end $$;

-- How a trade began never changes, and a closed trade never changes at all.
create function public.watch_save(payload jsonb) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  insert into public.day_trades select * from jsonb_populate_recordset(null::public.day_trades, payload->'trades')
    on conflict (strategy, ticker, day) do update set
      status = excluded.status, last_price = excluded.last_price, sold_at = excluded.sold_at, sell_price = excluded.sell_price,
      why_sold = excluded.why_sold, minutes_held = excluded.minutes_held, return_pct = excluded.return_pct,
      spy_same_time_pct = excluded.spy_same_time_pct, beat_spy_by = excluded.beat_spy_by,
      best_pct = excluded.best_pct, worst_pct = excluded.worst_pct
    where public.day_trades.status = 'open';
  insert into public.market_ticks select * from jsonb_populate_record(null::public.market_ticks, payload->'tick') on conflict do nothing;
  insert into public.day_bars select * from jsonb_populate_recordset(null::public.day_bars, payload->'bars') on conflict do nothing;
  return jsonb_build_object('trades_changed', jsonb_array_length(payload->'trades'), 'bars_saved', jsonb_array_length(payload->'bars'));
end $$;

-- GitHub's daily run picks tomorrow's stocks and sends them with everything else.
create function public.save_watchlist(payload jsonb) returns int language plpgsql security definer set search_path = '' as $$
begin
  if jsonb_array_length(coalesce(payload, '[]')) > 0 then
    delete from public.watchlist where true;
    insert into public.watchlist select * from jsonb_populate_recordset(null::public.watchlist, payload);
  end if;
  return (select count(*) from public.watchlist);
end $$;

revoke all on function public.watch_begin(uuid), public.watch_save(jsonb), public.save_watchlist(jsonb) from public, anon, authenticated;
grant execute on function public.watch_begin(uuid), public.watch_save(jsonb), public.save_watchlist(jsonb) to service_role;

-- Times are UTC and cover both halves of the daylight-saving year; wake_watcher() checks New York time.
select cron.schedule('watch-the-market', '*/5 13-21 * * 1-5', 'select private.wake_watcher()');
select cron.schedule('tidy-timer-log', '15 6 * * 0', $$delete from cron.job_run_details where end_time < now() - interval '14 days'$$);
