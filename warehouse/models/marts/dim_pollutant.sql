select
    magnitude_code,
    pollutant,
    name_en,
    name_es,
    unit
from {{ ref('pollutants') }}
