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
