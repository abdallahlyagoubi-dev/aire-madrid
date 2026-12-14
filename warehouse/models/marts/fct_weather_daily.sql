{{ config(tags=['weather']) }}

-- Daily weather for Madrid on the same local days as the air-quality data: the inputs
-- to deweathering.
--
-- Wind is averaged as a vector, because the mean of a 350° and a 10° wind is a north
-- wind, not a south one. wind_u_ms / wind_v_ms are the eastward / northward components
-- of the air's movement (meteorological directions say where wind comes *from*, hence
-- the minus signs).

select
    observed_on as measured_on,
    round(avg(temperature_c), 2) as temperature_mean_c,
    round(min(temperature_c), 2) as temperature_min_c,
    round(max(temperature_c), 2) as temperature_max_c,
    round(avg(humidity_pct), 1) as humidity_mean_pct,
    round(sum(precipitation_mm), 2) as precipitation_mm,
    count(*) filter (where precipitation_mm >= 0.1) as rain_hours,
    round(avg(pressure_hpa), 1) as pressure_mean_hpa,
    round(avg(cloud_cover_pct), 1) as cloud_cover_mean_pct,
    round(avg(wind_speed_ms), 2) as wind_speed_mean_ms,
    round(max(wind_speed_ms), 2) as wind_speed_max_ms,
    round(avg(-wind_speed_ms * sin(radians(wind_direction_deg))), 2) as wind_u_ms,
    round(avg(-wind_speed_ms * cos(radians(wind_direction_deg))), 2) as wind_v_ms,
    round(sum(radiation_wm2) * 3600 / 1e6, 2) as radiation_mj_m2,
    round(avg(boundary_layer_m), 0) as boundary_layer_mean_m,
    round(min(boundary_layer_m), 0) as boundary_layer_min_m,
    round(max(boundary_layer_m), 0) as boundary_layer_max_m,
    count(*) as n_hours
from {{ ref('stg_weather_hourly') }}
group by observed_on
