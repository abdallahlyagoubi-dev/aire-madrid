{{ config(severity = 'warn') }}
-- Daily means far above anything Madrid has recorded. Warn rather than fail: Saharan dust
-- episodes can push PM10 very high, and a real extreme day must not break the pipeline.
-- But a value here deserves a look before it reaches a chart.
select *
from {{ ref('fct_daily_measurement') }}
where (pollutant in ('NO2', 'O3') and value > 300)
   or (pollutant = 'PM2.5' and value > 300)
   or (pollutant = 'PM10' and value > 600)
   or (pollutant = 'SO2' and value > 125)
