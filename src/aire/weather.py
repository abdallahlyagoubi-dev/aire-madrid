"""Hourly weather for Madrid: land it in raw/ and bronze/, like the air-quality files.

Source: ERA5, the European Centre for Medium-Range Weather Forecasts' reanalysis, served
by Open-Meteo's archive API (free for non-commercial use, no key; data from Copernicus,
CC BY 4.0). ERA5 is a 25 km grid, not a weather station. That's coarse, but it has two
things no Madrid station offers for 2015 onwards: a complete hourly record, and the
boundary-layer height, the "lid" on the air that traps NO2 on still winter days.
Madrid's own weather data only starts in 2019, too late for the Madrid Central study.

One raw file per year. Closed years are immutable once landed, like the air-quality
files; the current year is fetched again on each run, because ERA5 runs about five days
behind real time.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import requests

from aire import config
from aire.geo import ORIGIN
from aire.ingest import IntegrityError, load_manifest, save_manifest, sha256

log = logging.getLogger(__name__)

API_URL = "https://archive-api.open-meteo.com/v1/archive"
FIRST_YEAR = 2014
ERA5_DELAY_DAYS = 6
HOURLY = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "surface_pressure",
    "cloud_cover",
    "wind_speed_10m",
    "wind_direction_10m",
    "shortwave_radiation",
    "boundary_layer_height",
]
USER_AGENT = "aire-madrid/0.1 (+https://github.com/abdallahlyagoubi-dev/aire-madrid)"


@dataclass(frozen=True)
class WeatherResult:
    source_id: str
    status: str  # "ingested" | "unchanged"
    hours: int


def source_id(year: int) -> str:
    return f"weather-era5-{year}"


def request_params(start: date, end: date) -> dict:
    return {
        "latitude": ORIGIN[1],
        "longitude": ORIGIN[0],
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(HOURLY),
        "models": "era5",
        "timezone": "Europe/Madrid",  # days must match the air-quality files' local days
        "wind_speed_unit": "ms",
        "format": "csv",
    }


def parse_csv(text: str) -> pd.DataFrame:
    """Open-Meteo CSV: a location header block, a blank line, then the hourly table.

    Column names carry units ("temperature_2m (°C)"); they're stripped so a renamed unit
    can't silently rename a column. Every requested variable must be present.
    """
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("time,"))
    except StopIteration:
        raise ValueError("no hourly table in the Open-Meteo response") from None
    df = pd.read_csv(io.StringIO("\n".join(lines[start:])))
    df.columns = [c.split(" (")[0].strip() for c in df.columns]
    missing = [v for v in HOURLY if v not in df.columns]
    if missing:
        raise ValueError(f"Open-Meteo response is missing {missing}")
    df = df.rename(columns={"time": "observed_at"})
    df["observed_at"] = pd.to_datetime(df["observed_at"])
    return df[["observed_at", *HOURLY]]


def fetch_year(year: int, *, today: date | None = None, timeout: int = 120) -> str:
    today = today or date.today()
    start = date(year, 1, 1)
    end = min(date(year, 12, 31), today - timedelta(days=ERA5_DELAY_DAYS))
    if end < start:
        raise ValueError(f"no ERA5 data for {year} yet")
    resp = requests.get(API_URL, params=request_params(start, end), timeout=timeout,
                        headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    return resp.text


def ingest_text(text: str, year: int, *, mutable: bool, url: str = API_URL) -> WeatherResult:
    """Store one year's raw CSV and its bronze Parquet; skip if unchanged."""
    sid = source_id(year)
    config.WEATHER_RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = config.WEATHER_RAW_DIR / f"{sid}.csv"
    tmp_raw = raw_path.with_suffix(".part")
    tmp_raw.write_text(text)
    checksum = sha256(tmp_raw)
    manifest = load_manifest()
    previous = manifest.get(sid)
    bronze_path = config.WEATHER_BRONZE_DIR / f"{sid}.parquet"
    if previous and previous["sha256"] == checksum and bronze_path.exists():
        tmp_raw.unlink()
        return WeatherResult(sid, "unchanged", previous["hours"])
    if previous and previous["sha256"] != checksum and not previous.get("mutable", True):
        tmp_raw.unlink()
        raise IntegrityError(f"{sid} is a closed year but the provider's data changed.")
    df = parse_csv(text)
    tmp_raw.replace(raw_path)
    ingested_at = datetime.now(UTC).replace(microsecond=0)
    df["source_id"] = sid
    df["ingested_at"] = pd.Timestamp(ingested_at)
    config.WEATHER_BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = bronze_path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(bronze_path)
    manifest[sid] = {"sha256": checksum, "bytes": raw_path.stat().st_size, "mutable": mutable,
                     "url": url, "ingested_at": ingested_at.isoformat(), "hours": len(df),
                     "first": str(df.observed_at.min()), "last": str(df.observed_at.max())}
    save_manifest(manifest)
    log.info("%s: %d hours, %s to %s", sid, len(df), df.observed_at.min(), df.observed_at.max())
    return WeatherResult(sid, "ingested", len(df))


def download_and_ingest(*, today: date | None = None, force: bool = False) -> list[WeatherResult]:
    today = today or date.today()
    last_year = (today - timedelta(days=ERA5_DELAY_DAYS)).year
    manifest = load_manifest()
    results = []
    for year in range(FIRST_YEAR, last_year + 1):
        sid = source_id(year)
        # A year is closed once ERA5 covers all of it.
        closed = date(year, 12, 31) <= today - timedelta(days=ERA5_DELAY_DAYS)
        if closed and sid in manifest and not manifest[sid].get("mutable", True) and not force:
            results.append(WeatherResult(sid, "unchanged", manifest[sid]["hours"]))
            continue
        log.info("Fetching ERA5 weather for %d", year)
        results.append(ingest_text(fetch_year(year, today=today), year, mutable=not closed))
    return results


def has_bronze() -> bool:
    return any(config.WEATHER_BRONZE_DIR.glob("*.parquet"))
