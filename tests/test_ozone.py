"""Ozone's 8-hour maximum, by the EU's rule."""

from __future__ import annotations

import numpy as np
import pandas as pd

from aire import ozone


def _rows(days: list[list[float | None]], station: int = 8, code: int = 14) -> pd.DataFrame:
    out = []
    for d, values in enumerate(days, start=1):
        row = {"ESTACION": station, "MAGNITUD": code, "ANO": 2026, "MES": 7, "DIA": d}
        for h, v in enumerate(values, start=1):
            row[f"H{h:02d}"], row[f"V{h:02d}"] = ("0", "N") if v is None else (str(v), "V")
        out.append(row)
    return pd.DataFrame(out).astype(str)


def test_the_day_is_its_highest_8_hour_mean():
    flat, peak = [60.0] * 24, [60.0] * 11 + [140.0] * 8 + [60.0] * 5
    d = ozone.daily_max8h(_rows([flat, peak]))
    assert d.value.tolist() == [60.0, 140.0]


def test_a_window_reaches_back_into_the_day_before():
    evening, morning = [50.0] * 18 + [130.0] * 6, [130.0] * 2 + [50.0] * 22
    d = ozone.daily_max8h(_rows([evening, morning]))
    assert d.value.iloc[1] == 130.0  # 19:00 to 02:00, which ends on the second day


def test_a_day_needs_18_valid_windows():
    d = ozone.daily_max8h(_rows([[80.0] * 24, [80.0] * 9 + [None] * 15]))
    assert d.measured_on.dt.day.tolist() == [1]


def test_other_pollutants_and_empty_files():
    assert ozone.daily_max8h(_rows([[80.0] * 24], code=8)).empty


def test_the_published_table_matches_the_citys_report():
    # The city's 2025 report: all 13 ozone stations passed 120 µg/m³ on more than 25 days.
    d = ozone.load()
    y = d[d.measured_on.dt.year == 2025]
    over = y.assign(over=y.value > ozone.TARGET).groupby("station_code").over.sum()
    full = y.groupby("station_code").size() >= 300
    assert full.sum() == 13 and (over[full] > 25).all()
    assert np.isfinite(d.value).all()
