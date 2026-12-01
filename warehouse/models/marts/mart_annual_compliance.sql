-- Every station x pollutant x year checked against every applicable standard.
--
-- Two kinds of standard:
--   annual_mean  passes if the annual mean is <= threshold
--   daily_mean   passes if the number of days above the threshold is <= max_exceedances
--
-- A result is only given (is_assessable) when the year meets the data-capture threshold.
-- EU 2030 limits and WHO guidelines are benchmarks for past years, not legal breaches.

with annual as (
    select * from {{ ref('mart_annual_station') }}
),

daily as (
    select * from {{ ref('fct_daily_measurement') }}
),

limits as (
    select * from {{ ref('limit_values') }}
),

annual_checks as (
    select
        a.station_code,
        a.station_name,
        a.station_type,
        a.pollutant,
        a.year,
        l.standard,
        l.standard_label,
        l.metric,
        l.threshold,
        l.max_exceedances,
        a.mean_value as observed_value,
        cast(null as integer) as exceedance_days,
        a.coverage,
        a.meets_data_capture as is_assessable,
        case when a.meets_data_capture then a.mean_value <= l.threshold end as passes
    from annual as a
    inner join limits as l
        on a.pollutant = l.pollutant and l.metric = 'annual_mean'
),

exceedances as (
    select
        d.station_code,
        d.pollutant,
        d.year,
        l.standard,
        l.threshold,
        count(*) filter (where d.value > l.threshold) as exceedance_days
    from daily as d
    inner join limits as l
        on d.pollutant = l.pollutant and l.metric = 'daily_mean'
    group by d.station_code, d.pollutant, d.year, l.standard, l.threshold
),

daily_checks as (
    select
        a.station_code,
        a.station_name,
        a.station_type,
        a.pollutant,
        a.year,
        l.standard,
        l.standard_label,
        l.metric,
        l.threshold,
        l.max_exceedances,
        cast(null as double) as observed_value,
        e.exceedance_days,
        a.coverage,
        a.meets_data_capture as is_assessable,
        case when a.meets_data_capture then e.exceedance_days <= l.max_exceedances end as passes
    from annual as a
    inner join limits as l
        on a.pollutant = l.pollutant and l.metric = 'daily_mean'
    inner join exceedances as e
        on a.station_code = e.station_code
        and a.pollutant = e.pollutant
        and a.year = e.year
        and l.standard = e.standard
        and l.threshold = e.threshold
)

select * from annual_checks
union all
select * from daily_checks
