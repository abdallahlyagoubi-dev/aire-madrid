with stations as (
    select * from {{ ref('stg_stations') }}
),

coverage as (
    select
        station_code,
        min(measured_on) as first_reading_on,
        max(measured_on) as last_reading_on,
        list(distinct pollutant order by pollutant) as pollutants_measured
    from {{ ref('int_daily_valid') }}
    group by station_code
),

-- Distance to Plaza del Carmen, the only station inside the Madrid Central zone.
-- Used to exclude possible spillover stations from the control group.
carmen as (
    select longitude as lon0, latitude as lat0
    from stations
    where station_code = 35
)

select
    s.station_code,
    s.station_name,
    s.station_type,
    s.station_type_code,
    s.address,
    s.longitude,
    s.latitude,
    s.altitude_m,
    s.opened_on,
    s.station_code = 35 as is_inside_madrid_central,
    round(
        2 * 6371 * asin(sqrt(
            pow(sin(radians(s.latitude - c.lat0) / 2), 2)
            + cos(radians(c.lat0)) * cos(radians(s.latitude))
            * pow(sin(radians(s.longitude - c.lon0) / 2), 2)
        )),
        2
    ) as km_to_plaza_del_carmen,
    cov.first_reading_on,
    cov.last_reading_on,
    cov.pollutants_measured
from stations as s
cross join carmen as c
left join coverage as cov using (station_code)
