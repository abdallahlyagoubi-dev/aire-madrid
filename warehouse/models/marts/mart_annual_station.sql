-- Annual statistics per station and pollutant.
--
-- meets_data_capture says whether the year is complete enough to compare with a legal
-- limit (see the data_capture_threshold var). A year still in progress never is, however
-- many of its days are in: eleven months of data clear 85%, but a missing December (a
-- winter month) pulls the annual average down.

with daily as (
    select * from {{ ref('fct_daily_measurement') }}
),

data_ends as (
    select max(measured_on) as last_day from daily
),

annual as (
    select
        station_code,
        any_value(station_name) as station_name,
        any_value(station_type) as station_type,
        pollutant,
        year,
        round(avg(value), 2) as mean_value,
        round(quantile_cont(value, 0.5), 2) as median_value,
        round(max(value), 2) as max_daily_value,
        count(*) as n_valid_days,
        {{ days_in_year('year') }} as days_in_year,
        any_value(unit) as unit
    from daily
    group by station_code, pollutant, year
)

select
    station_code,
    station_name,
    station_type,
    pollutant,
    year,
    mean_value,
    median_value,
    max_daily_value,
    n_valid_days,
    days_in_year,
    round(n_valid_days / days_in_year, 3) as coverage,
    make_date(year, 12, 31) <= (select last_day from data_ends) as year_is_over,
    n_valid_days / days_in_year >= {{ var('data_capture_threshold') }}
        and make_date(year, 12, 31) <= (select last_day from data_ends) as meets_data_capture,
    unit
from annual
