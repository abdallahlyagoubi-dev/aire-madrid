-- Validated readings only, one per station x pollutant x day.
--
-- A station can occasionally report the same pollutant with two techniques (for example
-- an automatic and a reference PM analyser). When that happens we keep a single series,
-- picking the technique code that sorts first, so a station never counts twice in an average.

with valid as (
    select
        r.station_code,
        p.pollutant,
        p.unit,
        r.measured_on,
        r.value,
        r.technique_code
    from {{ ref('stg_air_quality_daily') }} as r
    inner join {{ ref('pollutants') }} as p using (magnitude_code)
    where r.is_valid and r.value is not null
)

select *
from valid
qualify row_number() over (
    partition by station_code, pollutant, measured_on
    order by technique_code
) = 1
