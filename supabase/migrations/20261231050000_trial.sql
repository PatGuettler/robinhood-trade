-- The six-month trial: four bots with $100,000 each since 2026-12-22 (engine/trial.py). Three of them started later. Their trades before
-- 2026-12-31 were filled in afterwards with the same rules, and `filled_in` marks them. The Autopilot's trades were all made live.
create view public.trial_trades with (security_invoker = true) as
  select *, account <> 'autopilot' and opened_on < '2026-12-31' as filled_in from public.all_trades
  where account in ('swing', 'crowd', 'autopilot', 'shmita');
revoke all on public.trial_trades from public, anon, authenticated, service_role;
grant select on public.trial_trades to anon, authenticated, service_role;

-- The upload never refreshes a saved trade's amount, so the move to $100,000 (2026-12-31) missed the 27 trades already here. Restated once, as in engine/trades.csv.
update public.engine_trades set quantity = quantity * 10, amount_usd = amount_usd * 10, profit_usd = case when status = 'closed' then profit_usd * 10 else profit_usd end
  where updated_on = '2026-12-30' and opened_on <= '2026-12-30' and amount_usd <= 10000 and account in ('stocks', 'funds', 'main');
