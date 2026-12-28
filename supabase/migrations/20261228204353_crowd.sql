-- What ordinary people on social media say about stocks, and whether they turn out to be right.
-- Only counts are kept: no posts and no usernames. Anyone may read, nobody may write directly.

create table public.crowd (
  at timestamptz, ticker text, name text, theme text, mentions int, mentions_before int, buzz numeric, trending boolean,
  messages int, bull int, bear int, tip int, fear int, vibe int, mood text, reason text, price numeric, change_pct numeric,
  primary key (at, ticker));

create table public.crowd_calls (
  day date, ticker text, direction text not null check (direction in ('up', 'down')), reason text, theme text,
  called_at timestamptz not null, mentions int, buzz numeric, price numeric not null, spy_price numeric not null,
  ret_1d numeric, beat_spy_1d numeric, ret_5d numeric, beat_spy_5d numeric, primary key (day, ticker));

create view public.crowd_now with (security_invoker = true) as
  select * from public.crowd where at = (select max(at) from public.crowd);

-- Same bar as the day-trading ideas, fixed on 2026-12-28 before the first call. Counted by day, on next-day results.
create view public.crowd_score with (security_invoker = true) as
  with calls as (
    select 'direction' as topic, direction as bucket, * from public.crowd_calls where ret_1d is not null
    union all select 'reason', coalesce(reason, 'unclear'), * from public.crowd_calls where ret_1d is not null),
  d as (
    select topic, bucket, day, count(*) n, count(*) filter (where beat_spy_1d > 0) won, avg(beat_spy_1d) a1, sum(beat_spy_5d) s5, count(beat_spy_5d) n5,
           ntile(2) over (partition by topic, bucket order by day) half
    from calls group by 1, 2, 3),
  s as (
    select topic, bucket, count(*)::int as days, sum(n)::int as calls, sum(won) * 100.0 / sum(n) as right_pct,
      avg(a1) as beat_spy_1d, sum(s5) / nullif(sum(n5), 0) as beat_spy_5d,
      avg(a1) / nullif(stddev_samp(a1), 0) * sqrt(count(*)::numeric) as steadiness,
      avg(a1) filter (where half = 1) as first_half, avg(a1) filter (where half = 2) as second_half
    from d group by 1, 2)
  select *, case when days < 60 or calls < 100 then 'testing'
      when steadiness >= 2.5 and first_half > 0 and second_half > 0 then 'worth a look'
      when beat_spy_1d <= 0 then 'not working' else 'not proven' end as status from s;

do $$
declare t text;
begin
  foreach t in array array['crowd', 'crowd_calls'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy "anyone can read" on public.%I for select to anon, authenticated using (true)', t);
  end loop;
  foreach t in array array['crowd', 'crowd_calls', 'crowd_now', 'crowd_score'] loop
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', t);
    execute format('grant select on public.%I to anon, authenticated, service_role', t);
  end loop;
end $$;

create function private.wake_crowd() returns void language plpgsql security definer set search_path = '' as $$
declare ny timestamp := now() at time zone 'America/New_York'; t uuid;
begin
  if extract(isodow from ny) > 5 or ny::time < '08:00' or ny::time > '16:59' then return; end if;
  insert into private.tickets default values returning id into t;
  perform net.http_post(url := 'https://ffuwqllmvvgpwjdtmmlm.supabase.co/functions/v1/crowd',
    body := jsonb_build_object('ticket', t), timeout_milliseconds := 90000);
end $$;
revoke all on function private.wake_crowd() from public, anon, authenticated, service_role;

create function public.crowd_begin(ticket uuid) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  delete from private.tickets where id = ticket and made_at > now() - interval '3 minutes';
  if not found then return null; end if;
  return jsonb_build_object('open', coalesce((select jsonb_agg(to_jsonb(c)) from public.crowd_calls c
    where c.ret_5d is null and c.day > current_date - 20), '[]'));
end $$;

-- A call never changes once made; each result is filled in once.
create function public.crowd_save(payload jsonb) returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  insert into public.crowd select * from jsonb_populate_recordset(null::public.crowd, payload->'rows') on conflict do nothing;
  insert into public.crowd_calls select * from jsonb_populate_recordset(null::public.crowd_calls, payload->'calls') on conflict do nothing;
  update public.crowd_calls c set
      ret_1d = coalesce(c.ret_1d, r.ret_1d), beat_spy_1d = coalesce(c.beat_spy_1d, r.beat_spy_1d),
      ret_5d = coalesce(c.ret_5d, r.ret_5d), beat_spy_5d = coalesce(c.beat_spy_5d, r.beat_spy_5d)
    from jsonb_populate_recordset(null::public.crowd_calls, payload->'results') r where c.day = r.day and c.ticker = r.ticker;
  return jsonb_build_object('stocks', jsonb_array_length(payload->'rows'), 'calls', jsonb_array_length(payload->'calls'),
                            'results', jsonb_array_length(payload->'results'));
end $$;
revoke all on function public.crowd_begin(uuid), public.crowd_save(jsonb) from public, anon, authenticated;
grant execute on function public.crowd_begin(uuid), public.crowd_save(jsonb) to service_role;

select cron.schedule('listen-to-the-crowd', '10 12-21 * * 1-5', 'select private.wake_crowd()');
