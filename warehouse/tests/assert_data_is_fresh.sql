{{ config(severity = 'warn') }}
-- The city publishes the current year monthly, so the latest reading should be at most
-- ~2 months old. Warns on a stale refresh (a broken download URL, a missed schedule).
select max(measured_on) as latest_reading
from {{ ref('fct_daily_measurement') }}
having max(measured_on) < current_date - interval 75 day
