"""Fill a month missing from the daily files with daily values rebuilt from hourly data.

The city's daily file for 2024 stops on 30 November, and its "2025 onwards" file starts in
January, so December 2024 is missing from the daily series. The hourly files have it.

The rebuild copies the city's own rule, and is only trusted after it reproduces the
official daily values for a month where both exist:

* a day is valid with 18 or more validated hours (75%, the EU rule for daily means);
* its value is the mean of the validated hours, rounded as the daily files round that
  pollutant (whole µg/m³ for most; one decimal for carbon monoxide and the aromatics).

On November 2024, 95% of the rebuilt values are identical to the official ones and all
are within one rounding unit (the city averages unrounded hourly readings; it publishes
them rounded). If a check month falls below the thresholds, nothing is written.
"""

from __future__ import annotations

import io
import logging
import warnings
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd

from aire import config
from aire.ingest import IntegrityError, load_manifest, save_manifest

log = logging.getLogger(__name__)

MIN_VALID_HOURS = 18
HOURS = [f"H{i:02d}" for i in range(1, 25)]
FLAGS = [f"V{i:02d}" for i in range(1, 25)]
# Thresholds the check month must meet before the rebuilt month is used.
MIN_EXACT = 0.90
MIN_WITHIN_ONE_UNIT = 0.999
MIN_FLAGS_AGREE = 0.98


@dataclass(frozen=True)
class Agreement:
    pairs: int
    exact: float
    within_one_unit: float
    flags_agree: float

    def ok(self) -> bool:
        return (self.exact >= MIN_EXACT and self.within_one_unit >= MIN_WITHIN_ONE_UNIT
                and self.flags_agree >= MIN_FLAGS_AGREE)


def read_hourly(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), sep=";", dtype={"PUNTO_MUESTREO": str})
    missing = {"ESTACION", "MAGNITUD", "PUNTO_MUESTREO", "ANO", "MES", "DIA", *HOURS, *FLAGS} \
        - set(df.columns)
    if missing:
        raise ValueError(f"not an hourly air-quality file: missing {sorted(missing)}")
    return df


def _round_half_up(x: float, decimals: int) -> float:
    x = float(x)  # numpy 2 reprs a float64 as "np.float64(...)", which Decimal can't read
    if np.isnan(x):
        return x
    return float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def daily_from_hourly(hourly: pd.DataFrame, decimals: dict[int, int]) -> pd.DataFrame:
    """Daily rows in the bronze layout, from one hourly file."""
    ok = hourly[FLAGS].to_numpy() == "V"
    values = np.where(ok, hourly[HOURS].to_numpy(dtype=float), np.nan)
    n_valid = ok.sum(axis=1)
    with warnings.catch_warnings():  # a day with no valid hour is expected, not an error
        warnings.simplefilter("ignore", RuntimeWarning)
        mean = np.nanmean(values, axis=1) if values.size else np.array([])
    mean = np.where(n_valid > 0, mean, np.nan)
    magnitude = hourly.MAGNITUD.astype(int).to_numpy()
    rounded = [_round_half_up(m, decimals.get(int(code), 0)) for m, code in zip(mean, magnitude,
                                                                                strict=True)]
    return pd.DataFrame({
        "station_code": hourly.ESTACION.astype(int).to_numpy(),
        "magnitude_code": magnitude,
        "technique_code": hourly.PUNTO_MUESTREO.str.split("_").str[-1].to_numpy(),
        "sampling_point": hourly.PUNTO_MUESTREO.to_numpy(),
        "measured_on": pd.to_datetime(dict(year=hourly.ANO, month=hourly.MES, day=hourly.DIA))
                         .dt.date.to_numpy(),
        "value": rounded,
        "validation_flag": np.where(n_valid >= MIN_VALID_HOURS, "V", "N"),
    })


def decimals_from(official: pd.DataFrame) -> dict[int, int]:
    """How the daily files round each pollutant: one decimal if any value has one."""
    v = official[official.validation_flag == "V"]
    frac = (v.value * 10).round() % 10 != 0
    return {int(code): int(f.any()) for code, f in frac.groupby(v.magnitude_code)}


def agreement(rebuilt: pd.DataFrame, official: pd.DataFrame, decimals: dict[int, int]) -> Agreement:
    keys = ["station_code", "magnitude_code", "measured_on"]
    official = official.assign(measured_on=pd.to_datetime(official.measured_on).dt.date)
    m = official.merge(rebuilt, on=keys, suffixes=("", "_rebuilt"))
    both_valid = m[(m.validation_flag == "V") & (m.validation_flag_rebuilt == "V")]
    unit = both_valid.magnitude_code.map(lambda c: 10.0 ** -decimals.get(int(c), 0))
    diff = (both_valid.value - both_valid.value_rebuilt).abs()
    return Agreement(
        pairs=len(m),
        exact=float((diff < 1e-9).mean()) if len(diff) else 0.0,
        within_one_unit=float((diff <= unit + 1e-9).mean()) if len(diff) else 0.0,
        flags_agree=float((m.validation_flag == m.validation_flag_rebuilt).mean()) if len(m) else 0.0,
    )


def _member(zip_bytes: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        return zf.read(name)


def official_month(month: str) -> pd.DataFrame:
    """The official daily rows for one month, from the bronze files already ingested."""
    start = pd.Timestamp(month)
    frames = []
    for path in sorted(config.BRONZE_DIR.glob("*.parquet")):
        if "--rebuilt-" in path.stem:  # rebuilt months are never the reference
            continue
        df = pd.read_parquet(path)
        when = pd.to_datetime(df.measured_on)
        frames.append(df[(when >= start) & (when < start + pd.offsets.MonthBegin(1))])
    return pd.concat(frames) if frames else pd.DataFrame()


def fill(spec: dict, zip_bytes: bytes, *, url: str | None = None) -> Agreement:
    """Rebuild spec['month'] from the hourly archive, after checking spec['check_month']."""
    source_id = f"{spec['resource']}--rebuilt-{spec['month']}"
    official = official_month(spec["check_month"])
    if official.empty:
        raise IntegrityError(f"{source_id}: no official daily data for {spec['check_month']} "
                             "to check the rebuild against; ingest the daily files first")
    decimals = decimals_from(official)
    check = daily_from_hourly(read_hourly(_member(zip_bytes, spec["check_member"])), decimals)
    result = agreement(check, official, decimals)
    log.info("%s: check on %s: %.1f%% identical, %.1f%% within one unit, flags agree %.1f%%",
             source_id, spec["check_month"], 100 * result.exact, 100 * result.within_one_unit,
             100 * result.flags_agree)
    if not result.ok():
        raise IntegrityError(f"{source_id}: the rebuild doesn't reproduce {spec['check_month']} "
                             f"closely enough ({result}); nothing was written")
    month = daily_from_hourly(read_hourly(_member(zip_bytes, spec["member"])), decimals)
    month = month[pd.to_datetime(month.measured_on).dt.strftime("%Y-%m") == spec["month"]]
    ingested_at = datetime.now(UTC).replace(microsecond=0)
    month["source_id"] = source_id
    month["source_sha256"] = ""
    month["ingested_at"] = pd.Timestamp(ingested_at)
    config.BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    path = config.BRONZE_DIR / f"{source_id}.parquet"
    tmp = path.with_suffix(".tmp")
    month.to_parquet(tmp, index=False)
    tmp.replace(path)
    manifest = load_manifest()
    manifest[source_id] = {"rebuilt_from_hourly": True, "url": url, "member": spec["member"],
                           "check_month": spec["check_month"], "rows": len(month),
                           "check": result.__dict__, "ingested_at": ingested_at.isoformat()}
    save_manifest(manifest)
    log.info("%s: %d daily rows rebuilt from hourly data", source_id, len(month))
    return result
