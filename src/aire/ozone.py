"""Ozone's daily figure: the highest 8-hour average of each day, at every station.

Limits for ozone are set on 8-hour averages, because it peaks on sunny afternoons and a
24-hour mean hides that. The city's daily files only have 24-hour means, so this module
works the figure out from the hourly archive, by the EU's rule (Directive 2024/2881):

* an 8-hour average is made at every hour from the 8 hours before it (at least 6 valid),
  and belongs to the day it ends on;
* a day counts with at least 18 of its 24 averages, and its value is the highest.

Closed years never change, so they are read back from the published table and only the
file that is republished every month ("2025 onwards") is downloaded again.
"""

from __future__ import annotations

import io
import logging
import re
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd

from aire import config
from aire.gapfill import FLAGS, HOURS

log = logging.getLogger(__name__)

O3_CODE = 14
MIN_HOURS = 6  # of 8, for one average
MIN_WINDOWS = 18  # of 24, for one day
TARGET = 120.0  # EU target: the 8-hour maximum shouldn't pass it on more than 25 days a year
TABLE = "fct_ozone_daily"


def _hours_long(raw: pd.DataFrame, code: int) -> pd.DataFrame:
    """One pollutant's hourly rows as (station_code, day, 24 values), invalid hours empty."""
    raw = raw.rename(columns=lambda c: c.strip())
    d = raw[pd.to_numeric(raw.MAGNITUD) == code]
    v = np.array(d[HOURS].apply(
        lambda s: pd.to_numeric(s.astype(str).str.replace(",", "."), errors="coerce")), dtype=float)
    v[d[FLAGS].to_numpy() != "V"] = np.nan
    out = pd.DataFrame(v, columns=range(1, 25))
    out.insert(0, "day", pd.to_datetime(dict(year=d.ANO.astype(int).to_numpy(),
                                             month=d.MES.astype(int).to_numpy(),
                                             day=d.DIA.astype(int).to_numpy())))
    out.insert(0, "station_code", d.ESTACION.astype(int).to_numpy())
    return out.drop_duplicates(["station_code", "day"], keep="last")


def daily_max8h(raw: pd.DataFrame) -> pd.DataFrame:
    """Hourly rows in the city's layout -> station_code, measured_on, value (µg/m³)."""
    hours = _hours_long(raw, O3_CODE)
    frames = []
    for station, g in hours.groupby("station_code"):
        g = g.set_index("day").sort_index()
        days = pd.date_range(g.index.min(), g.index.max(), freq="D")
        series = pd.Series(g.reindex(days)[list(range(1, 25))].to_numpy().ravel())
        avg = series.rolling(8, min_periods=MIN_HOURS).mean().to_numpy().reshape(len(days), 24)
        n = (~np.isnan(avg)).sum(axis=1)
        best = np.where(n > 0, np.nanmax(np.where(np.isnan(avg), -np.inf, avg), axis=1), np.nan)
        ok = n >= MIN_WINDOWS
        frames.append(pd.DataFrame({"station_code": station, "measured_on": days[ok],
                                    "value": np.round(best[ok], 1)}))
    if not frames:
        return pd.DataFrame({"station_code": pd.Series(dtype=int),
                             "measured_on": pd.Series(dtype="datetime64[ns]"),
                             "value": pd.Series(dtype=float)})
    return pd.concat(frames, ignore_index=True)


def _read(content: bytes, year: int | None) -> pd.DataFrame:
    """A year's zip (monthly files, or one file for the year) or the current CSV."""
    if year is None:
        return pd.read_csv(io.BytesIO(content), sep=";", dtype=str)
    frames = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        for name in zf.namelist():
            if re.search(rf"{year % 100:02d}\.csv$", name):
                frames.append(pd.read_csv(io.BytesIO(zf.read(name)), sep=";", dtype=str))
    if not frames:
        raise ValueError(f"no hourly CSV for {year} in the archive")
    return pd.concat(frames, ignore_index=True)


def table_path(published: Path | None = None) -> Path:
    return Path(published or config.PUBLISHED_DIR) / f"{TABLE}.parquet"


def load(published: Path | None = None) -> pd.DataFrame:
    d = pd.read_parquet(table_path(published))
    return d.assign(measured_on=pd.to_datetime(d.measured_on))


FRESH_HOURS = 12  # a file this recent is read again rather than downloaded again (aire.so2)


def archive(have: set[int]) -> Iterator[tuple[int | None, pd.DataFrame | None]]:
    """The hourly archive, a file at a time: (year, its rows), or (year, None) for a closed
    year the caller already has. The year is None for the file republished every month."""
    from aire.extract import download, load_sources, package_urls

    src = load_sources()["hourly"]
    urls = package_urls(src["api_url"], src["package"])
    for res in src["resources"]:
        year = res.get("year")
        if year in have:
            yield year, None
            continue
        url = urls.get(res["id"]) or src["url_template"].format(
            package=src["package"], resource=res["id"], ext="csv" if year is None else "zip")
        dest = config.DATA_DIR / "raw" / "air_quality_hourly" / f"{res['id']}.bin"
        if not dest.exists() or time.time() - dest.stat().st_mtime > FRESH_HOURS * 3600:
            log.info("Downloading hourly data: %s", year or "2025 onwards")
            download(url, dest, timeout=300)
        yield year, _read(dest.read_bytes(), year)


def update(*, force: bool = False) -> pd.DataFrame:
    """Download what's missing and write the published table."""
    path = table_path()
    old = load() if path.exists() and not force else None
    have = set(old.measured_on.dt.year) if old is not None else set()
    frames = [old[old.measured_on.dt.year == year] if raw is None else daily_max8h(raw)
              for year, raw in archive(have)]
    out = (pd.concat(frames, ignore_index=True)
           .drop_duplicates(["station_code", "measured_on"], keep="last")
           .sort_values(["station_code", "measured_on"]).reset_index(drop=True))
    out["measured_on"] = pd.to_datetime(out.measured_on).dt.date
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(path, index=False)
    log.info("%s: %d station-days, %s to %s", path.name, len(out), out.measured_on.min(),
             out.measured_on.max())
    return out
