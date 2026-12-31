-- What the crowd said at the reading before this one. The Boomers account acts only when two readings in a row agree.
alter table public.crowd add column mood_before text;
create or replace view public.crowd_now with (security_invoker = true) as select * from public.crowd where at = (select max(at) from public.crowd);
