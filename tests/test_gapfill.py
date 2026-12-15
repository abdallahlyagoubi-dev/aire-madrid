"""Rebuilding a missing month of daily values from hourly data."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from aire import config, gapfill
from aire.ingest import IntegrityError


def _hourly(month: int, days: int = 3, *, valid_hours: int = 24, base: float = 40.0) -> pd.DataFrame:
    rows = []
    for station in (4, 8):
        for magnitude, scale in ((8, 1.0), (6, 0.01)):  # NO2 (µg/m³) and CO (mg/m³)
            for day in range(1, days + 1):
                row = {"PROVINCIA": 28, "MUNICIPIO": 79, "ESTACION": station, "MAGNITUD": magnitude,
                       "PUNTO_MUESTREO": f"28079{station:03d}_{magnitude}_48", "ANO": 2024,
                       "MES": month, "DIA": day}
                for h in range(1, 25):
                    row[f"H{h:02d}"] = round((base + station + day + h % 5) * scale, 2)
                    row[f"V{h:02d}"] = "V" if h <= valid_hours else "N"
                rows.append(row)
    return pd.DataFrame(rows)


def _official(hourly: pd.DataFrame) -> pd.DataFrame:
    """What the city's daily file would hold for these hours."""
    d = gapfill.daily_from_hourly(hourly, {8: 0, 6: 1})
    d["source_id"] = "201410-4-calidad-aire-diario-csv"
    return d


def test_the_daily_rule_valid_hours_and_rounding():
    h = _hourly(11, days=1)
    h.loc[0, [f"V{i:02d}" for i in range(1, 8)]] = "N"  # 17 valid hours: not a valid day
    d = gapfill.daily_from_hourly(h, {8: 0, 6: 1}).set_index(["station_code", "magnitude_code"])
    assert d.loc[(4, 8), "validation_flag"] == "N"
    assert d.loc[(8, 8), "validation_flag"] == "V"
    no2 = np.mean([40 + 8 + 1 + h % 5 for h in range(1, 25)])
    assert d.loc[(8, 8), "value"] == float(int(no2 + 0.5))  # whole µg/m³, rounded half up
    assert d.loc[(8, 6), "value"] == round(no2 * 0.01, 1)  # CO keeps one decimal
    assert gapfill._round_half_up(np.float64(17.5), 0) == 18.0  # numpy floats work too


def test_rounding_is_learned_from_the_official_file():
    off = pd.DataFrame({"magnitude_code": [8, 8, 6, 6], "value": [31.0, 17.0, 0.3, 0.5],
                        "validation_flag": "V"})
    assert gapfill.decimals_from(off) == {6: 1, 8: 0}


def _zip(members: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, df in members.items():
            zf.writestr(name, df.to_csv(sep=";", index=False))
    return buf.getvalue()


SPEC = {"resource": "201200-0-calidad-aire-horario-zip", "month": "2024-12",
        "member": "Anio24/dic_mo24.csv", "check_month": "2024-11",
        "check_member": "Anio24/nov_mo24.csv"}


def test_a_month_is_rebuilt_only_after_it_reproduces_the_check_month(tmp_data):
    config.BRONZE_DIR.mkdir(parents=True)
    _official(_hourly(11)).to_parquet(config.BRONZE_DIR / "201410-4-calidad-aire-diario-csv.parquet")
    archive = _zip({SPEC["check_member"]: _hourly(11), SPEC["member"]: _hourly(12, days=31)})
    result = gapfill.fill(SPEC, archive)
    assert result.exact == 1.0 and result.ok()
    out = pd.read_parquet(config.BRONZE_DIR / "201200-0-calidad-aire-horario-zip--rebuilt-2024-12.parquet")
    assert pd.to_datetime(out.measured_on).dt.month.unique().tolist() == [12]
    assert len(out) == 2 * 2 * 31


def test_a_rebuild_that_does_not_match_writes_nothing(tmp_data):
    config.BRONZE_DIR.mkdir(parents=True)
    _official(_hourly(11)).to_parquet(config.BRONZE_DIR / "201410-4-calidad-aire-diario-csv.parquet")
    archive = _zip({SPEC["check_member"]: _hourly(11, base=55.0), SPEC["member"]: _hourly(12)})
    with pytest.raises(IntegrityError, match="nothing was written"):
        gapfill.fill(SPEC, archive)
    assert not list(config.BRONZE_DIR.glob("*rebuilt*"))
