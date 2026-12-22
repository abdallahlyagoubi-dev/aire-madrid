"""How much traffic there is around any point of the city.

The city counts vehicles every 15 minutes at about 4,600 points. One ordinary month gives
the daily average at each, and `intensity` turns them into a smooth measure of the traffic
within a few hundred metres of a spot: what separates one neighbourhood's NO2 from the
next. Where the busy roads are barely changes from year to year, so one month serves every
year of the map.
"""

from __future__ import annotations

import io
import logging
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from aire import config
from aire.geo import to_km

log = logging.getLogger(__name__)

ASSET = config.REPO_ROOT / "app" / "assets" / "madrid_traffic.parquet"
# How far the traffic counts, in km. Chosen by hiding each station in turn and picking the
# distance from the other stations only: 0.25 km won for 17 of 24 stations.
REACH_KM = 0.25
MIN_READINGS = 1500  # of about 2,900 quarter-hours in a month


@lru_cache(maxsize=4)
def _sensors(path: Path) -> tuple[np.ndarray, np.ndarray]:
    d = pd.read_parquet(path)
    return to_km(d.longitude, d.latitude), d.vehicles_per_day.to_numpy(dtype=float)


def intensity(xy: np.ndarray, reach_km: float = REACH_KM, path: Path = ASSET) -> np.ndarray:
    """Traffic around points given in km (aire.geo.to_km): the square root of the counted
    vehicles per day and km², thousands, weighted by a bell curve `reach_km` wide. The root
    is there because a road with twice the traffic doesn't add twice the NO2."""
    sensors, flow = _sensors(path)
    xy = np.atleast_2d(np.asarray(xy, dtype=float))
    out = np.empty(len(xy))
    for i in range(0, len(xy), 2000):  # in blocks: points × sensors fits in memory
        d2 = ((xy[i:i + 2000, None, :] - sensors[None, :, :]) ** 2).sum(axis=2)
        out[i:i + 2000] = (np.exp(-d2 / (2 * reach_km**2)) * flow).sum(axis=1)
    return np.sqrt(out / (2 * np.pi * reach_km**2) / 1000)


def average_by_sensor(counts_csv, locations: pd.DataFrame) -> pd.DataFrame:
    """Vehicles per day at each sensor, from a month of 15-minute counts."""
    import duckdb

    counts = duckdb.connect().execute(
        """
        select id::int as id, avg(try_cast(intensidad as double)) * 24 as vehicles_per_day
        from read_csv(?, delim = ';', header = true, all_varchar = true)
        where error = 'N' and try_cast(intensidad as double) >= 0
        group by 1 having count(*) >= ?
        """, [str(counts_csv), MIN_READINGS]).df()
    loc = locations.rename(columns={"longitud": "longitude", "latitud": "latitude"})
    out = counts.merge(loc[["id", "longitude", "latitude"]], on="id").dropna()
    return out[["longitude", "latitude", "vehicles_per_day"]].round(
        {"longitude": 5, "latitude": 5, "vehicles_per_day": 0}).reset_index(drop=True)


def build(path: Path = ASSET) -> pd.DataFrame:
    """Download the month named in config/sources.yml and write the app's traffic file."""
    from aire.extract import download, load_sources

    src = load_sources()["traffic"]
    folder = config.DATA_DIR / "raw" / "traffic"
    counts = download(src["counts_url"], folder / "counts.zip", timeout=600)
    where = download(src["locations_url"], folder / "locations.csv", timeout=120)
    with zipfile.ZipFile(counts) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".csv"))
        csv = Path(zf.extract(name, folder))
    try:
        out = average_by_sensor(csv, pd.read_csv(io.BytesIO(where.read_bytes()), sep=";",
                                                 encoding="latin-1"))
    finally:
        csv.unlink(missing_ok=True)  # 800 MB unpacked
    out.to_parquet(path, index=False)
    log.info("%s: %d sensors", path.name, len(out))
    return out
