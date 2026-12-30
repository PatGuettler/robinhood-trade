-- Every trade of every part of the bot in one place: what was bought, why, and how it ended.

create table public.engine_trades (
  id text primary key, account text not null, strategy text, ticker text not null, name text, kind text check (kind in ('stock', 'fund', 'option')),
  status text not null check (status in ('open', 'closed')), opened_on date not null, buy_price numeric, quantity numeric, amount_usd numeric, why_bought text,
  sells_when text, closed_on date, sell_price numeric, why_sold text, last_price numeric, profit_usd numeric, return_pct numeric,
  sp500_same_days_pct numeric, beat_sp500_by numeric, days_held int, updated_on date);
alter table public.engine_trades enable row level security;
revoke all on public.engine_trades from public, anon, authenticated, service_role;
grant select on public.engine_trades to anon, authenticated, service_role;
create policy "anyone can read" on public.engine_trades for select to anon, authenticated using (true);

-- `random` marks the day trades bought by coin flip: they are only the yardstick. Results include trading costs.
create view public.all_trades with (security_invoker = true) as
  with t as (
    select id, account, strategy, ticker, name, kind, status, opened_on, null::timestamptz as opened_at, buy_price, quantity, amount_usd, why_bought, sells_when,
      closed_on, null::timestamptz as closed_at, sell_price, why_sold, last_price, profit_usd, return_pct, sp500_same_days_pct as sp500_same_time_pct, beat_sp500_by,
      null::numeric as best_pct, null::numeric as worst_pct, false as random
    from public.engine_trades
    union all
    select 'day:' || strategy || ':' || ticker || ':' || day, 'day', strategy, ticker, null, case when ticker in ('SPY', 'QQQ', 'IWM') then 'fund' else 'stock' end, status, day, bought_at,
      buy_price, 1000 / buy_price, 1000, why_bought, 'falls to $' || round(stop_price, 2) || ', reaches $' || round(target_price, 2) || ', or 3:55 PM', case when status = 'closed' then day end, sold_at,
      sell_price, why_sold, last_price, 10 * coalesce(return_pct, (last_price / buy_price - 1) * 100), coalesce(return_pct, (last_price / buy_price - 1) * 100), spy_same_time_pct, beat_spy_by,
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
revoke all on public.all_trades from public, anon, authenticated, service_role;
grant select on public.all_trades to anon, authenticated, service_role;

-- As before, plus engine_trades.
create or replace function public.ingest(payload jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare bad int;
begin
  -- Past records: new rows are added, old ones are never changed.
  select j.seq into bad from jsonb_populate_recordset(null::public.fund_journal, payload->'fund_journal') j
    join public.fund_journal o using (seq) where o.hash <> j.hash order by 1 limit 1;
  if bad is not null then
    raise exception 'journal row % differs from the one already saved', bad;
  end if;
  insert into public.fund_journal select * from jsonb_populate_recordset(null::public.fund_journal, payload->'fund_journal')
    on conflict do nothing;
  insert into public.fund_days select * from jsonb_populate_recordset(null::public.fund_days, payload->'fund_days')
    on conflict do nothing;
  insert into public.signal_days select * from jsonb_populate_recordset(null::public.signal_days, payload->'signal_days')
    on conflict do nothing;
  insert into public.signal_alerts select * from jsonb_populate_recordset(null::public.signal_alerts, payload->'signal_alerts')
    on conflict do nothing;

  -- Worked out again on every run, so replaced as a whole. An empty or missing list changes nothing.
  if jsonb_array_length(coalesce(payload->'signal_months', '[]')) > 0 then
    delete from public.signal_months where true;
    insert into public.signal_months select * from jsonb_populate_recordset(null::public.signal_months, payload->'signal_months');
  end if;
  if jsonb_array_length(coalesce(payload->'signal_record', '[]')) > 0 then
    delete from public.signal_record where true;
    insert into public.signal_record select * from jsonb_populate_recordset(null::public.signal_record, payload->'signal_record');
  end if;
  if jsonb_array_length(coalesce(payload->'bot_trades', '[]')) > 0 then
    delete from public.bot_trades where source in (select distinct x->>'source' from jsonb_array_elements(payload->'bot_trades') x);
    insert into public.bot_trades select * from jsonb_populate_recordset(null::public.bot_trades, payload->'bot_trades');
  end if;
  -- Trades: an open one is brought up to date, a finished one never changes, and none is ever deleted.
  insert into public.engine_trades select * from jsonb_populate_recordset(null::public.engine_trades, payload->'engine_trades')
    on conflict (id) do update set status = excluded.status, sells_when = excluded.sells_when, closed_on = excluded.closed_on, sell_price = excluded.sell_price,
      why_sold = excluded.why_sold, last_price = excluded.last_price, profit_usd = excluded.profit_usd, return_pct = excluded.return_pct,
      sp500_same_days_pct = excluded.sp500_same_days_pct, beat_sp500_by = excluded.beat_sp500_by, days_held = excluded.days_held, updated_on = excluded.updated_on
    where public.engine_trades.status = 'open';
  insert into public.documents (name, data)
    select key, value from jsonb_each(coalesce(payload->'documents', '{}'))
    on conflict (name) do update set data = excluded.data, updated_at = now();

  return jsonb_build_object('fund_journal', (select count(*) from public.fund_journal),
    'signal_days', (select count(*) from public.signal_days), 'signal_months', (select count(*) from public.signal_months),
    'bot_trades', (select count(*) from public.bot_trades), 'engine_trades', (select count(*) from public.engine_trades), 'documents', (select count(*) from public.documents));
end $$;
