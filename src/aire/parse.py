"""Parse Madrid's daily air-quality files into a tidy long table.

The source format ("Calidad del aire. Datos diarios") is one row per
station x pollutant x month, with 31 value columns (D01..D31) and 31 validation-flag
columns (V01..V31). Days that don't exist (30 February) are present and padded with
``0`` + ``N``. A value only counts if its flag is ``V`` (validated).

This module turns that into one row per station x pollutant x day and refuses to
continue if the file doesn't look like what we expect: silently mis-parsing a public
dataset is worse than failing loudly.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ID_COLUMNS = ["PROVINCIA", "MUNICIPIO", "ESTACION", "MAGNITUD", "PUNTO_MUESTREO", "ANO", "MES"]
DAYS = range(1, 32)
VALUE_COLUMNS = [f"D{d:02d}" for d in DAYS]
FLAG_COLUMNS = [f"V{d:02d}" for d in DAYS]
EXPECTED_COLUMNS = ID_COLUMNS + [c for d in DAYS for c in (f"D{d:02d}", f"V{d:02d}")]

MADRID_PROVINCE = "28"
MADRID_MUNICIPALITY = "079"
VALID_FLAGS = {"V", "N"}

BRONZE_COLUMNS = [
    "station_code",
    "magnitude_code",
    "technique_code",
    "sampling_point",
    "measured_on",
    "value",
    "validation_flag",
]


class SchemaError(ValueError):
    """The file does not match the documented layout."""


@dataclass(frozen=True)
class ParseReport:
    """What happened to the rows of one file. Logged and stored in the manifest."""

    wide_rows: int
    long_rows: int
    valid_values: int
    invalid_values: int
    impossible_dates_dropped: int
    years: list[int]

    def to_dict(self) -> dict:
        return asdict(self)


def read_raw_daily(path: str | Path) -> pd.DataFrame:
    """Read a raw file as strings and check its header.

    Recent files are UTF-8 with a BOM; older ones may be Latin-1. Everything is read as
    text so that leading zeros ("079") and odd values survive until we validate them.
    """
    last_error: Exception | None = None
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(
                path, sep=";", dtype=str, encoding=encoding, keep_default_na=False
            )
            break
        except UnicodeDecodeError as exc:  # pragma: no cover - depends on the file
            last_error = exc
    else:  # pragma: no cover
        raise SchemaError(f"Could not decode {path}") from last_error

    df.columns = [c.strip().strip('"').upper() for c in df.columns]
    if list(df.columns) != EXPECTED_COLUMNS:
        missing = sorted(set(EXPECTED_COLUMNS) - set(df.columns))
        extra = sorted(set(df.columns) - set(EXPECTED_COLUMNS))
        raise SchemaError(
            f"{Path(path).name}: unexpected header (missing={missing[:5]}, extra={extra[:5]}). "
            "Is this the *daily* dataset (D01..D31) rather than the hourly one (H01..H24)?"
        )
    return df.apply(lambda col: col.str.strip())


def _check_identifiers(wide: pd.DataFrame) -> None:
    if not (wide["PROVINCIA"] == MADRID_PROVINCE).all():
        raise SchemaError("Rows outside province 28 (Madrid)")
    if not (wide["MUNICIPIO"].str.zfill(3) == MADRID_MUNICIPALITY).all():
        raise SchemaError("Rows outside municipality 079 (Madrid city)")
    months = pd.to_numeric(wide["MES"], errors="coerce")
    if months.isna().any() or not months.between(1, 12).all():
        raise SchemaError("MES must be 1..12")
    years = pd.to_numeric(wide["ANO"], errors="coerce")
    if years.isna().any() or not years.between(2001, 2100).all():
        raise SchemaError("ANO outside 2001..2100")
    for col in ("ESTACION", "MAGNITUD"):
        if pd.to_numeric(wide[col], errors="coerce").isna().any():
            raise SchemaError(f"{col} must be numeric")


def to_long(wide: pd.DataFrame) -> tuple[pd.DataFrame, ParseReport]:
    """Unpivot D01..D31 / V01..V31 into one row per day.

    Rules:
    * impossible calendar dates (30 Feb, 31 Apr...) are dropped, and must be flagged N;
    * invalid (N) values are kept with their flag, so the bronze layer is a faithful copy
      of the source; filtering happens in the warehouse, where it is visible and tested;
    * a value flagged V must be a non-negative number.
    """
    _check_identifiers(wide)
    n_rows = len(wide)

    values = wide[VALUE_COLUMNS].to_numpy()  # (n_rows, 31) strings
    flags = wide[FLAG_COLUMNS].to_numpy()

    bad_flags = set(np.unique(flags)) - VALID_FLAGS
    if bad_flags:
        raise SchemaError(f"Unknown validation flags: {sorted(bad_flags)}")

    long = pd.DataFrame(
        {
            "station_code": np.repeat(wide["ESTACION"].astype(int).to_numpy(), 31),
            "magnitude_code": np.repeat(wide["MAGNITUD"].astype(int).to_numpy(), 31),
            "sampling_point": np.repeat(wide["PUNTO_MUESTREO"].to_numpy(), 31),
            "year": np.repeat(wide["ANO"].astype(int).to_numpy(), 31),
            "month": np.repeat(wide["MES"].astype(int).to_numpy(), 31),
            "day": np.tile(np.arange(1, 32), n_rows),
            "raw_value": values.ravel(),
            "validation_flag": flags.ravel(),
        }
    )

    long["measured_on"] = pd.to_datetime(
        long[["year", "month", "day"]], errors="coerce"
    ).dt.date
    impossible = long["measured_on"].isna()
    if (long.loc[impossible, "validation_flag"] == "V").any():
        raise SchemaError("A non-existent calendar date is flagged as valid")
    long = long.loc[~impossible].copy()

    long["value"] = pd.to_numeric(long["raw_value"].replace("", np.nan), errors="coerce")
    is_valid = long["validation_flag"] == "V"
    if long.loc[is_valid, "value"].isna().any():
        raise SchemaError("A value flagged V is empty or not numeric")
    if (long.loc[is_valid, "value"] < 0).any():
        raise SchemaError("A value flagged V is negative")
    # Invalid days carry placeholders like 0; never let them look like a measurement.
    long.loc[~is_valid, "value"] = np.nan

    # PUNTO_MUESTREO = <8-digit station id>_<magnitude>_<technique>, e.g. 28079011_12_8.
    parts = long["sampling_point"].str.split("_", expand=True)
    if parts.shape[1] != 3:
        raise SchemaError("PUNTO_MUESTREO must look like 28079011_12_8")
    long["technique_code"] = parts[2]

    report = ParseReport(
        wide_rows=n_rows,
        long_rows=len(long),
        valid_values=int(is_valid.loc[long.index].sum()),
        invalid_values=int((~is_valid.loc[long.index]).sum()),
        impossible_dates_dropped=int(impossible.sum()),
        years=sorted(int(y) for y in long["year"].unique()),
    )
    return long[BRONZE_COLUMNS].reset_index(drop=True), report


def parse_daily_file(path: str | Path) -> tuple[pd.DataFrame, ParseReport]:
    """Read + validate + unpivot one raw file."""
    return to_long(read_raw_daily(path))
