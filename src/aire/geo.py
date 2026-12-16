"""Small geometry helpers shared by the analysis and the dashboard (numpy only)."""

from __future__ import annotations

import numpy as np

ORIGIN = (-3.7038, 40.4168)  # Puerta del Sol, the city's kilometre zero
KM_PER_DEG_LAT = 111.32


def to_km(lon, lat) -> np.ndarray:
    """Longitude/latitude to kilometres east and north of Puerta del Sol.

    An equirectangular projection centred on Madrid: over a city 30 km across its
    distortion is far below a metre, which is all a city map needs.
    """
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    x = (lon - ORIGIN[0]) * KM_PER_DEG_LAT * np.cos(np.radians(ORIGIN[1]))
    y = (lat - ORIGIN[1]) * KM_PER_DEG_LAT
    return np.column_stack([np.atleast_1d(x), np.atleast_1d(y)])


def to_lonlat(xy: np.ndarray) -> np.ndarray:
    xy = np.atleast_2d(xy)
    lon = xy[:, 0] / (KM_PER_DEG_LAT * np.cos(np.radians(ORIGIN[1]))) + ORIGIN[0]
    lat = xy[:, 1] / KM_PER_DEG_LAT + ORIGIN[1]
    return np.column_stack([lon, lat])


def contains(rings: list, lon: float, lat: float) -> bool:
    """Is the point inside this outline? Even-odd rule over every ring, so holes and
    islands both work. Rings are lists of [lon, lat]."""
    inside = False
    for ring in rings:
        r = np.asarray(ring, dtype=float)
        x, y = r[:, 0], r[:, 1]
        x2, y2 = np.roll(x, -1), np.roll(y, -1)
        spans = (y > lat) != (y2 > lat)
        with np.errstate(divide="ignore", invalid="ignore"):
            cross_x = x + (lat - y) * (x2 - x) / (y2 - y)
        inside ^= bool(np.count_nonzero(spans & (lon < cross_x)) % 2)
    return inside


def area_of(lon: float, lat: float, areas: list[dict]) -> str | None:
    """The name of the outline (from a list of {name, rings}) holding the point, if any."""
    return next((a["name"] for a in areas if contains(a["rings"], lon, lat)), None)
