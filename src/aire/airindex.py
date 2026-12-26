"""The European Air Quality Index: one rating per pollutant, and the worst one counts.

Each pollutant has its own thresholds, set by the European Environment Agency from the
health risk of short exposure, so ratings can be compared even though µg/m³ can't. The
place's overall rating is the poorest among its pollutants (EEA, bands in force since 2025:
https://airindex.eea.europa.eu/AQI).

The index is defined on hourly readings, and that is how the map's "Now" uses it. For a
whole day the same thresholds are applied to the averages the WHO's daily guidelines use:
the 24-hour mean for NO2 and particles, the highest 8-hour mean for ozone. The top of
"Fair" is exactly those guidelines (25, 100, 45 and 15), so "Fair" or better means the day
met them.

SO2 has no yearly WHO guideline, and its daily one is 40, again the top of "Fair". It counts
like the others but is optional: only two or three stations still measure it, and it has
been "Good" in every hour since 2024, so a place is rated with or without it.
"""

from __future__ import annotations

import math

LEVELS = ("Good", "Fair", "Moderate", "Poor", "Very poor", "Extremely poor")
POLLUTANTS = ("NO2", "O3", "PM10", "PM2.5", "SO2")
OPTIONAL = ("SO2",)  # a day is rated without it when no station has a reading
# The last µg/m³ of each level, from Good to Very poor.
BANDS = {
    "NO2": (10, 25, 60, 100, 150),
    "O3": (60, 100, 120, 160, 180),
    "PM10": (15, 45, 120, 195, 270),
    "PM2.5": (5, 15, 50, 90, 140),
    "SO2": (20, 40, 125, 190, 275),
}


def level(pollutant: str, value: float) -> int:
    """0 (Good) to 5 (Extremely poor). The bands are whole numbers, so the value is rounded
    first: 25.4 is 25, still Fair."""
    v = math.floor(value + 0.5)
    return sum(v > upper for upper in BANDS[pollutant])


def position(pollutant: str, value: float) -> float:
    """Where a value sits on the index as a continuous number (2.5 = halfway through
    Moderate). It breaks ties: with two pollutants at Moderate, the one further in is named."""
    bands = (0, *BANDS[pollutant])
    n = level(pollutant, value)
    lo = bands[n]
    hi = bands[n + 1] if n + 1 < len(bands) else 2 * bands[-1]
    return n + min(max((value - lo) / (hi - lo), 0.0), 0.999)


def overall(values: dict[str, float | None]) -> dict | None:
    """The rating of a place from its pollutants: {level, cause, levels}. The cause is the
    pollutant that sets the rating. None if nothing was measured."""
    known = {p: float(v) for p, v in values.items()
             if p in BANDS and v is not None and not math.isnan(float(v))}
    if not known:
        return None
    cause = max(known, key=lambda p: position(p, known[p]))
    return {"level": level(cause, known[cause]), "cause": cause,
            "levels": {p: level(p, v) for p, v in known.items()}}
