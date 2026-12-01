-- Monthly mean per station and pollutant, with how complete the month is.
-- The Madrid Central study uses months with coverage >= 75%.

with daily as (
    select * from {{ ref('fct_daily_measurement') }}
)

select
    station_code,
    any_value(station_name) as station_name,
    any_value(station_type) as station_type,
    pollutant,
    date_trunc('month', measured_on)::date as month_start,
    round(avg(value), 2) as mean_value,
    count(*) as n_valid_days,
    day(last_day(min(measured_on))) as days_in_month,
    round(count(*) / day(last_day(min(measured_on))), 3) as coverage,
    any_value(unit) as unit
from daily
group by station_code, pollutant, date_trunc('month', measured_on)
