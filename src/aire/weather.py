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
import time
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
# ERA5's newest months are preliminary ("ERA5T") and are replaced by the final data about
# two to three months later, so a year only counts as closed (immutable) this long after
# it ends. Closing it sooner would turn every routine revision into an integrity error.
ERA5_FINAL_DAYS = 100
RETRIES = 5
MAX_WAIT = 300  # seconds; a provider asking for longer gets a clear error instead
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
    for attempt in range(1, RETRIES + 1):
        try:
            resp = requests.get(API_URL, params=request_params(start, end), timeout=timeout,
                                headers={"User-Agent": USER_AGENT})
        except (requests.ConnectionError, requests.Timeout) as exc:
            # A dropped or stalled connection (seen on GitHub's runners) is retried like a
            # 5xx; only the last attempt gives up.
            if attempt == RETRIES:
                raise
            wait = 15 * 2 ** (attempt - 1)
            log.warning("Open-Meteo connection failed for %d (%s); retry %d/%d in %ds",
                        year, type(exc).__name__, attempt, RETRIES - 1, wait)
            time.sleep(wait)
            continue
        # The free API is rate-limited: on 429 (or a server hiccup) wait, as asked, and retry.
        if resp.status_code == 429 and (_retry_after(resp, cap=None) or 0) > MAX_WAIT:
            # The daily quota is spent: waiting minutes won't help, so say so at once.
            hours = _retry_after(resp, cap=None) / 3600
            raise RateLimited(f"Open-Meteo's daily request limit is used up; it resets in about "
                              f"{hours:.0f} hours. Nothing was written.")
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < RETRIES:
            wait = _retry_after(resp) or 15 * 2 ** (attempt - 1)
            log.warning("Open-Meteo answered %d for %d; retry %d/%d in %ds",
                        resp.status_code, year, attempt, RETRIES - 1, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.text
    raise RuntimeError("unreachable")  # pragma: no cover


class RateLimited(RuntimeError):
    """The provider's quota is spent for longer than it's worth waiting."""


def _retry_after(resp: requests.Response, cap: int | None = MAX_WAIT) -> int | None:
    try:
        seconds = int(resp.headers.get("Retry-After", ""))
    except ValueError:
        return None
    return seconds if cap is None else min(seconds, cap)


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
    results, fetched = [], {}
    for year in range(FIRST_YEAR, last_year + 1):
        sid = source_id(year)
        # A year is closed once ERA5's final (not preliminary) data covers all of it.
        closed = date(year, 12, 31) <= today - timedelta(days=ERA5_FINAL_DAYS)
        if closed and sid in manifest and not manifest[sid].get("mutable", True) and not force:
            results.append(WeatherResult(sid, "unchanged", manifest[sid]["hours"]))
            continue
        log.info("Fetching ERA5 weather for %d", year)
        fetched[year] = (fetch_year(year, today=today), closed)
    # All or nothing: only once every year has arrived is anything written, so a run cut
    # short by the provider never leaves a patchwork of years behind.
    for year, (text, closed) in fetched.items():
        results.append(ingest_text(text, year, mutable=not closed))
    return results


def has_bronze() -> bool:
    return any(config.WEATHER_BRONZE_DIR.glob("*.parquet"))


# --- Gaps in the reanalysis ----------------------------------------------------------------
# Open-Meteo's ERA5 has no boundary-layer height for January to June 2024 (checked December
# 2026; still missing). Dropping those days, or leaving them empty, broke the forecast
# backtest: a model that never saw a missing mixing height treated it as zero (stagnant
# air) and over-predicted 2024's first half by 11-15 µg/m³. So the gap is filled from the
# other weather, which tracks mixing closely: on held-out months the daily mean is
# estimated with R² 0.91 (MAE 78 m), the minimum with R² 0.71. Filled days are flagged.
MIXING = ["boundary_layer_mean_m", "boundary_layer_min_m", "boundary_layer_max_m"]
_MIXING_PREDICTORS = [
    "wind_speed_mean_ms", "wind_speed_max_ms", "wind_u_ms", "wind_v_ms", "temperature_mean_c",
    "temperature_range_c", "humidity_mean_pct", "precipitation_mm", "pressure_mean_hpa",
    "radiation_mj_m2", "cloud_cover_mean_pct", "doy_sin", "doy_cos",
]


def fill_mixing_height(daily: pd.DataFrame) -> pd.DataFrame:
    """Daily weather (indexed by date) with missing mixing heights estimated and flagged
    in `mixing_estimated`. Needs `temperature_range_c`."""
    import lightgbm as lgb
    import numpy as np

    out = daily.copy()
    doy = out.index.dayofyear
    x = out.assign(doy_sin=np.sin(2 * np.pi * doy / 365.25), doy_cos=np.cos(2 * np.pi * doy / 365.25))
    missing = out[MIXING].isna().any(axis=1)
    out["mixing_estimated"] = missing
    if not missing.any() or missing.all():
        return out
    known = x[~missing]
    for col in MIXING:
        model = lgb.LGBMRegressor(n_estimators=400, learning_rate=0.03, num_leaves=15,
                                  min_child_samples=20, random_state=42, verbose=-1)
        model.fit(known[_MIXING_PREDICTORS], known[col])
        out.loc[missing, col] = np.clip(model.predict(x.loc[missing, _MIXING_PREDICTORS]), 10, None)
    return out
