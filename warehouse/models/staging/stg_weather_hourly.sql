{{ config(tags=['weather']) }}

-- One row per local hour of ERA5 weather. The current year is fetched again on every
-- refresh, so if an hour ever arrives twice the most recently ingested copy wins.
-- (On the night clocks go back, the repeated local hour is kept once.)

with source as (
    select * from {{ source('bronze', 'weather_hourly') }}
),

deduplicated as (
    select *
    from source
    qualify row_number() over (
        partition by observed_at order by ingested_at desc, source_id desc
    ) = 1
)

select
    observed_at,
    cast(observed_at as date) as observed_on,
    temperature_2m as temperature_c,
    relative_humidity_2m as humidity_pct,
    precipitation as precipitation_mm,
    surface_pressure as pressure_hpa,
    cloud_cover as cloud_cover_pct,
    wind_speed_10m as wind_speed_ms,
    wind_direction_10m as wind_direction_deg,
    shortwave_radiation as radiation_wm2,
    boundary_layer_height as boundary_layer_m,
    source_id
from deduplicated
