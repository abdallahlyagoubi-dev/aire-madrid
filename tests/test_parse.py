from __future__ import annotations

import pandas as pd
import pytest

from aire.parse import EXPECTED_COLUMNS, SchemaError, parse_daily_file, read_raw_daily, to_long

from .conftest import SAMPLE_FILE


def make_wide(year="2025", month="02", values=None, flags=None, **overrides) -> pd.DataFrame:
    """One wide row in the source layout, every day valid with value 10 by default."""
    values = values or {}
    flags = flags or {}
    row = {"PROVINCIA": "28", "MUNICIPIO": "079", "ESTACION": "35", "MAGNITUD": "8",
           "PUNTO_MUESTREO": "28079035_8_8", "ANO": year, "MES": month}
    for d in range(1, 32):
        row[f"D{d:02d}"] = values.get(d, "10")
        row[f"V{d:02d}"] = flags.get(d, "V")
    row.update(overrides)
    return pd.DataFrame([row], columns=EXPECTED_COLUMNS)


def test_real_sample_parses():
    long, report = parse_daily_file(SAMPLE_FILE)
    assert report.wide_rows == 16
    assert report.years == [2025]
    # 16 rows x (31 Jan + 28 Feb days), half Jan / half Feb
    assert report.long_rows == 8 * 31 + 8 * 28
    assert report.impossible_dates_dropped == 8 * 3
    assert long["measured_on"].min().isoformat() == "2025-01-01"
    assert set(long["validation_flag"]) <= {"V", "N"}


def test_impossible_dates_are_dropped():
    wide = make_wide(month="02", values={29: "0", 30: "0", 31: "0"},
                     flags={29: "N", 30: "N", 31: "N"})
    long, report = to_long(wide)
    assert len(long) == 28
    assert report.impossible_dates_dropped == 3


def test_impossible_date_flagged_valid_is_an_error():
    wide = make_wide(month="02")  # 30 Feb flagged V
    with pytest.raises(SchemaError, match="non-existent calendar date"):
        to_long(wide)


def test_invalid_values_never_look_like_measurements():
    wide = make_wide(month="01", values={5: "0"}, flags={5: "N"})
    long, _ = to_long(wide)
    day5 = long[long.measured_on == pd.Timestamp("2025-01-05").date()]
    assert day5["value"].isna().all()
    assert (day5["validation_flag"] == "N").all()


def test_valid_flag_with_empty_value_is_an_error():
    wide = make_wide(month="01", values={3: ""})
    with pytest.raises(SchemaError, match="flagged V is empty"):
        to_long(wide)


def test_negative_valid_value_is_an_error():
    wide = make_wide(month="01", values={3: "-4"})
    with pytest.raises(SchemaError, match="negative"):
        to_long(wide)


def test_unknown_flag_is_an_error():
    wide = make_wide(month="01", flags={3: "X"})
    with pytest.raises(SchemaError, match="Unknown validation flags"):
        to_long(wide)


def test_rows_outside_madrid_city_are_rejected():
    wide = make_wide(month="01", MUNICIPIO="005")
    with pytest.raises(SchemaError, match="municipality"):
        to_long(wide)


def test_technique_code_is_parsed_from_sampling_point():
    long, _ = to_long(make_wide(month="01", PUNTO_MUESTREO="28079035_8_A"))
    assert set(long["technique_code"]) == {"A"}


def test_hourly_file_is_rejected_with_a_helpful_message(tmp_path):
    hourly = tmp_path / "hourly.csv"
    cols = ["PROVINCIA", "MUNICIPIO", "ESTACION", "MAGNITUD", "PUNTO_MUESTREO", "ANO", "MES",
            "DIA"] + [c for h in range(1, 25) for c in (f"H{h:02d}", f"V{h:02d}")]
    hourly.write_text(";".join(cols) + "\n")
    with pytest.raises(SchemaError, match="daily"):
        read_raw_daily(hourly)
