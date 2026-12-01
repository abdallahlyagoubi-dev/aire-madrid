select
    station_code,
    station_name,
    address,
    station_type_code,
    station_type,
    longitude,
    latitude,
    altitude_m,
    opened_on
from {{ ref('stations') }}
