-- The posts and headlines behind the crowd's mood, to read on the site. Only the newest check's posts are kept:
-- each check replaces the last, so a post deleted by its author is soon gone here too.
create table public.crowd_posts (
  ticker text not null, source text not null check (source in ('StockTwits', 'Bluesky', 'News')), posted_at timestamptz not null,
  text text not null check (length(text) <= 300), link text not null check (link like 'https://%'), tag text, kind text,
  primary key (ticker, link));
alter table public.crowd_posts enable row level security;
create policy "anyone can read" on public.crowd_posts for select to anon, authenticated using (true);
revoke all on public.crowd_posts from public, anon, authenticated, service_role;
grant select on public.crowd_posts to anon, authenticated, service_role;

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
  return jsonb_build_object('stocks', jsonb_array_length(payload->'rows'), 'calls', jsonb_array_length(payload->'calls'),
                            'results', jsonb_array_length(payload->'results'), 'posts', (select count(*) from public.crowd_posts));
end $$;
revoke all on function public.crowd_save(jsonb) from public, anon, authenticated;
grant execute on function public.crowd_save(jsonb) to service_role;

-- Every 30 minutes instead of every hour. The daily calls are still made once, at the first check after 3 PM.
select cron.schedule('listen-to-the-crowd', '10,40 12-21 * * 1-5', 'select private.wake_crowd()');

-- Reddit's mood is a second vote next to StockTwits (`basis`: who gave the direction). That changes the rule for calls, so the
-- score starts again on 2026-12-31. The four earlier calls stay in the table.
alter table public.crowd add column basis text, add column reddit_comments int, add column reddit_score numeric, add column reddit_mood text;
alter table public.crowd_calls add column basis text;
create or replace view public.crowd_now with (security_invoker = true) as
  select * from public.crowd where at = (select max(at) from public.crowd);
create or replace view public.crowd_score with (security_invoker = true) as
  with calls as (
    select 'direction' as topic, direction as bucket, * from public.crowd_calls where ret_1d is not null and day >= '2026-12-31'
    union all select 'reason', coalesce(reason, 'unclear'), * from public.crowd_calls where ret_1d is not null and day >= '2026-12-31'
    union all select 'basis', basis, * from public.crowd_calls where ret_1d is not null and day >= '2026-12-31'),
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
