-- The bot's records. Anyone may read them (the site is public). Nobody may change them directly:
-- the only way in is ingest(), and only the `ingest` edge function may call it.

create table public.signal_days (
  day date primary key, recorded_at timestamptz not null, sp500 numeric, tbill_yield_pct numeric,
  trend_says text, trend_gap_pct numeric, trend_sells_below numeric, trend_buys_above numeric,
  calendar_says text, hebrew_year int, days_to_next_calendar_date int, bot_value numeric, bot_yardstick numeric);

create table public.signal_alerts (
  id text primary key, created_at timestamptz not null, based_on_close date, signal text, kind text, side text,
  event_date date, sp500 numeric, headline text);

create table public.signal_months (
  month text primary key, day date, sp500 numeric, stocks_growth_of_1 numeric, tbills_growth_of_1 numeric,
  trend_gap_pct numeric, trend_says text, calendar_says text, hebrew_year int, year_of_7 int, shmita_year text);

create table public.signal_record (
  signal text, sold_on date, bought_back_on date, days_out int, stocks_did_pct numeric, tbills_did_pct numeric,
  points_gained_by_selling numeric, selling_helped text, "when" text, primary key (signal, sold_on));

create table public.bot_trades (
  source text check (source in ('live', 'replay')), status text, bet text, ticker text, bought_on date, sold_on date,
  days_held int, return_pct numeric, sp500_same_days_pct numeric, beat_sp500_by numeric, profit_usd numeric,
  cost_usd numeric, worst_moment_pct numeric, best_moment_pct numeric, why_bought text, why_sold text,
  weekday_bought text, sp500_trend text, fear_level text, vix numeric, nasdaq_vs_200day_pct numeric,
  shmita_year text, jump_pct numeric, volume_times_normal numeric, primary key (source, bet, ticker, bought_on));

create table public.fund_days (
  day date primary key, total numeric, turbo numeric, volatility numeric, bitcoin numeric, breakouts numeric,
  options numeric, benchmark numeric);

create table public.fund_journal (
  seq int primary key, day date, sleeve text, type text, ticker text, qty numeric, price numeric, cash_delta numeric,
  cash_after numeric, plan_id text, recorded_at timestamptz, hash text not null);

create table public.documents (name text primary key, data jsonb not null, updated_at timestamptz not null default now());

do $$
declare t text;
begin
  foreach t in array array['signal_days', 'signal_alerts', 'signal_months', 'signal_record', 'bot_trades',
                           'fund_days', 'fund_journal', 'documents'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', t);
    execute format('grant select on public.%I to anon, authenticated, service_role', t);
    execute format('create policy "anyone can read" on public.%I for select to anon, authenticated using (true)', t);
  end loop;
end $$;

-- One run of the bot, saved completely or not at all.
create function public.ingest(payload jsonb) returns jsonb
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
  insert into public.documents (name, data)
    select key, value from jsonb_each(coalesce(payload->'documents', '{}'))
    on conflict (name) do update set data = excluded.data, updated_at = now();

  return jsonb_build_object('fund_journal', (select count(*) from public.fund_journal),
    'signal_days', (select count(*) from public.signal_days), 'signal_months', (select count(*) from public.signal_months),
    'bot_trades', (select count(*) from public.bot_trades), 'documents', (select count(*) from public.documents));
end $$;

revoke all on function public.ingest(jsonb) from public, anon, authenticated;
grant execute on function public.ingest(jsonb) to service_role;
