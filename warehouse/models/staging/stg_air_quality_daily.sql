-- One row per sampling point and day, across every ingested source file.
--
-- The same day can arrive twice: the current-year file is republished monthly and a
-- closed year may later be published as its own file. The city revises values when it
-- republishes, so the most recently ingested copy wins. A day rebuilt from hourly data
-- (see src/aire/gapfill.py) only fills a gap: any official daily value beats it.

with source as (
    select * from {{ source('bronze', 'air_quality_daily') }}
),

deduplicated as (
    select *
    from source
    qualify row_number() over (
        partition by sampling_point, measured_on
        order by (source_id like '%--rebuilt-%') asc, ingested_at desc, source_id desc
    ) = 1
)

select
    station_code,
    magnitude_code,
    technique_code,
    sampling_point,
    cast(measured_on as date) as measured_on,
    value,
    validation_flag = 'V' as is_valid,
    source_id
from deduplicated
