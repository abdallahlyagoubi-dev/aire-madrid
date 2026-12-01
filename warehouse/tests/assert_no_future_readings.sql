-- A reading dated after today means a parsing bug (day/month swapped, wrong year column).
select *
from {{ ref('fct_daily_measurement') }}
where measured_on > current_date
