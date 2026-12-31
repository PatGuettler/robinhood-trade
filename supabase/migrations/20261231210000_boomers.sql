-- The crowd bot is now called Boomers on the site; its account name in the database stays 'crowd' so no record is broken.
-- More places, and checks every 5 minutes while the market is open. Every post is counted once, by hour, stock and place.

alter table public.crowd add column ideas int, add column articles int, add column forums int, add column reddit_groups jsonb, add column read_at timestamptz;
create or replace view public.crowd_now with (security_invoker = true) as select * from public.crowd where at = (select max(at) from public.crowd);

alter table public.crowd_posts drop constraint crowd_posts_source_check;
alter table public.crowd_posts add constraint crowd_posts_source_check
  check (source in ('StockTwits', 'Bluesky', 'Mastodon', 'News', 'TradingView', 'Seeking Alpha', 'Motley Fool', 'Hacker News', 'Elite Trader'));

-- Which posts were already counted, for two days. No text and no names.
create table private.heard (key uuid primary key, at timestamptz not null default now());
create index on private.heard (at);

-- Counts for good: how many new posts each hour named a stock, and their mood.
create table public.crowd_hours (hour timestamptz, ticker text, source text, posts int not null, bull int not null, bear int not null, tip int not null, fear int not null, vibe int not null, primary key (hour, ticker, source));
create table public.crowd_sources (source text primary key, last_ok timestamptz not null);
alter table public.crowd_hours enable row level security;
alter table public.crowd_sources enable row level security;
create policy "anyone can read" on public.crowd_hours for select to anon, authenticated using (true);
create policy "anyone can read" on public.crowd_sources for select to anon, authenticated using (true);
create view public.crowd_listening with (security_invoker = true) as
  select s.source, s.last_ok, h.posts, h.stocks from public.crowd_sources s
    left join (select source, sum(posts)::int posts, count(distinct ticker)::int stocks from public.crowd_hours where hour > now() - interval '24 hours' group by 1) h using (source);
revoke all on public.crowd_hours, public.crowd_sources, public.crowd_listening from public, anon, authenticated, service_role;
grant select on public.crowd_hours, public.crowd_sources, public.crowd_listening to anon, authenticated, service_role;

create or replace function public.crowd_begin(ticket uuid) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  delete from private.tickets where id = ticket and made_at > now() - interval '3 minutes';
  if not found then return null; end if;
  return jsonb_build_object(
    'open', coalesce((select jsonb_agg(to_jsonb(c)) from public.crowd_calls c where c.ret_5d is null and c.day > current_date - 20), '[]'),
    'held', coalesce((select jsonb_agg(to_jsonb(t)) from public.crowd_trades t where t.status = 'open'), '[]'),
    'last', coalesce((select jsonb_agg(to_jsonb(n)) from public.crowd_now n where n.at > now() - interval '3 hours'), '[]'),
    'talk', coalesce((select jsonb_object_agg(ticker, by_source) from (select ticker, jsonb_object_agg(source, n) by_source from
        (select ticker, source, sum(posts)::int n from public.crowd_hours where hour > now() - interval '24 hours' group by 1, 2) a group by 1) b), '{}'),
    'cash', 100000 + coalesce((select sum(case when t.status = 'closed' then t.profit_usd else -t.amount_usd end) from public.crowd_trades t), 0),
    'sold_today', coalesce((select jsonb_agg(t.ticker) from public.crowd_trades t
      where (t.sold_at at time zone 'America/New_York')::date = (now() at time zone 'America/New_York')::date), '[]'));
end $$;

create or replace function public.crowd_save(payload jsonb) returns jsonb language plpgsql security definer set search_path = '' as $$
declare asked text[] := array['StockTwits', 'Bluesky', 'Mastodon', 'News']; new_posts int;
begin
  insert into public.crowd select * from jsonb_populate_recordset(null::public.crowd, payload->'rows') on conflict do nothing;
  insert into public.crowd_calls select * from jsonb_populate_recordset(null::public.crowd_calls, payload->'calls') on conflict do nothing;
  update public.crowd_calls c set
      ret_1d = coalesce(c.ret_1d, r.ret_1d), beat_spy_1d = coalesce(c.beat_spy_1d, r.beat_spy_1d),
      ret_5d = coalesce(c.ret_5d, r.ret_5d), beat_spy_5d = coalesce(c.beat_spy_5d, r.beat_spy_5d)
    from jsonb_populate_recordset(null::public.crowd_calls, payload->'results') r where c.day = r.day and c.ticker = r.ticker;

  -- Posts asked for one stock at a time are replaced when that stock is asked again; the rest leave after a day.
  delete from public.crowd_posts p where (p.source = any (asked) and (p.ticker in (select jsonb_array_elements_text(coalesce(payload->'fresh', '[]')))
      or p.ticker not in (select r->>'ticker' from jsonb_array_elements(payload->'rows') r))) or (p.source <> all (asked) and p.posted_at < now() - interval '1 day');
  insert into public.crowd_posts select * from jsonb_populate_recordset(null::public.crowd_posts, coalesce(payload->'posts', '[]')) on conflict do nothing;

  with said as (
    select distinct on (md5(x->>'source' || ':' || (x->>'id') || ':' || (x->>'ticker'))) md5(x->>'source' || ':' || (x->>'id') || ':' || (x->>'ticker'))::uuid as key,
      date_trunc('hour', (x->>'at')::timestamptz) as hour, x->>'ticker' as ticker, x->>'source' as source, x->>'tag' as tag, x->>'kind' as kind
    from jsonb_array_elements(coalesce(payload->'heard', '[]')) x),
  added as (insert into private.heard (key) select key from said on conflict do nothing returning key)
  insert into public.crowd_hours as h
    select hour, ticker, source, count(*), count(*) filter (where tag = 'Bullish'), count(*) filter (where tag = 'Bearish'),
      count(*) filter (where kind = 'tip'), count(*) filter (where kind = 'fear'), count(*) filter (where kind = 'vibe')
    from said join added using (key) group by 1, 2, 3
    on conflict (hour, ticker, source) do update set posts = h.posts + excluded.posts, bull = h.bull + excluded.bull, bear = h.bear + excluded.bear,
      tip = h.tip + excluded.tip, fear = h.fear + excluded.fear, vibe = h.vibe + excluded.vibe;
  delete from private.heard where at < now() - interval '2 days';
  insert into public.crowd_sources select s, now() from jsonb_array_elements_text(coalesce(payload->'sources', '[]')) s on conflict (source) do update set last_ok = excluded.last_ok;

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
  select count(*) into new_posts from private.heard where at = now();
  return jsonb_build_object('stocks', jsonb_array_length(payload->'rows'), 'calls', jsonb_array_length(payload->'calls'),
                            'results', jsonb_array_length(payload->'results'), 'new_posts', new_posts,
                            'trades', jsonb_array_length(coalesce(payload->'trades', '[]')));
end $$;

-- Every 5 minutes while the market is open, every 15 minutes from 7 AM to 8 PM on other weekday hours, and hourly at night and on weekends.
create or replace function private.wake_crowd() returns void language plpgsql security definer set search_path = '' as $$
declare ny timestamp := now() at time zone 'America/New_York'; t uuid; m int := extract(minute from ny); hm text := to_char(ny, 'HH24:MI');
begin
  if not (case when extract(isodow from ny) > 5 or hm < '07:00' or hm >= '20:00' then m between 10 and 14
               when hm >= '09:30' and hm < '16:05' then true else m % 15 between 10 and 14 end) then return; end if;
  insert into private.tickets default values returning id into t;
  perform net.http_post(url := 'https://ffuwqllmvvgpwjdtmmlm.supabase.co/functions/v1/crowd',
    body := jsonb_build_object('ticket', t), timeout_milliseconds := 90000);
end $$;
select cron.schedule('listen-to-the-crowd', '*/5 * * * *', 'select private.wake_crowd()');
