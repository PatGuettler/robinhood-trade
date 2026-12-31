-- Version 2 of the 10% plan joins the six-month trial (engine/trial.py). It was added on the evening of 2026-12-31, so its first live trades are on 2027-01-04.
create or replace view public.trial_trades with (security_invoker = true) as
  select *, account <> 'autopilot' and opened_on < case account when 'swing2' then date '2027-01-04' else date '2026-12-31' end as filled_in from public.all_trades
  where account in ('swing', 'swing2', 'crowd', 'autopilot', 'shmita');
