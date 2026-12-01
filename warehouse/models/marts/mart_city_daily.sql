-- City-wide daily average per pollutant, across whichever stations reported that day.
-- n_stations is kept so readers can see when the average rests on few stations.

select
    pollutant,
    measured_on,
    round(avg(value), 2) as mean_value,
    round(min(value), 2) as min_value,
    round(max(value), 2) as max_value,
    count(*) as n_stations,
    any_value(unit) as unit
from {{ ref('fct_daily_measurement') }}
group by pollutant, measured_on
