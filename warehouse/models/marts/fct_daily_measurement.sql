-- The main fact table: one validated daily mean per station x pollutant x day.
--
-- Station name and type are copied in on purpose. Analysts (and the LLM layer) can answer
-- most questions from this one table without a join, which removes a common source of
-- mistakes.

select
    d.station_code,
    s.station_name,
    s.station_type,
    d.pollutant,
    d.measured_on,
    d.value,
    d.unit,
    extract(year from d.measured_on)::integer as year,
    extract(month from d.measured_on)::integer as month,
    extract(isodow from d.measured_on)::integer as iso_day_of_week,
    extract(isodow from d.measured_on) >= 6 as is_weekend
from {{ ref('int_daily_valid') }} as d
inner join {{ ref('stg_stations') }} as s using (station_code)
