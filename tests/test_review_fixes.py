"""Regression tests for issues found in the project review."""

from __future__ import annotations

import shutil
import zipfile

import duckdb
import numpy as np
import pandas as pd

from aire.analysis.madrid_central import fill_short_gaps
from aire.analysis.trends import same_station_change
from aire.ingest import ingest_directory

from .conftest import SAMPLE_FILE


def test_zip_downloads_are_ingested(tmp_data, tmp_path):
    """The portal serves some files zipped; they must work without unzipping by hand."""
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    with zipfile.ZipFile(inbox / "download.zip", "w") as zf:
        zf.write(SAMPLE_FILE, arcname="nested/201410-9-calidad-aire-diario-csv.csv")
        zf.writestr("__MACOSX/._junk.csv", "not a data file")
    results = ingest_directory(inbox)
    assert [r.source_id for r in results] == ["201410-9-calidad-aire-diario-csv"]
    assert results[0].rows > 0


def test_csv_and_zip_side_by_side(tmp_data, tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copyfile(SAMPLE_FILE, inbox / SAMPLE_FILE.name)
    with zipfile.ZipFile(inbox / "older.zip", "w") as zf:
        zf.write(SAMPLE_FILE, arcname="201410-8-calidad-aire-diario-csv.csv")
    assert len(ingest_directory(inbox)) == 2


def test_short_outages_are_filled_long_ones_are_not():
    idx = pd.date_range("2018-01-01", periods=10, freq="MS")
    s = pd.Series([10, np.nan, 12, 13, np.nan, np.nan, np.nan, 17, 18, np.nan], index=idx)
    filled, n = fill_short_gaps(s, max_gap=2)
    assert n == 1  # only the one-month gap
    assert filled.iloc[1] == 11
    assert filled.iloc[4:7].isna().all()  # a three-month outage stays missing
    assert np.isnan(filled.iloc[-1])  # never extrapolate past the last real value


def test_trend_compares_the_same_stations_in_both_years():
    """A dirty station that only reports in the first year must not make the city look
    cleaner later on."""
    con = duckdb.connect()
    con.execute("""create table mart_annual_station as select * from (values
        (1, 'NO2', 2015, 30.0, true), (1, 'NO2', 2025, 20.0, true),
        (2, 'NO2', 2015, 50.0, true),
        (3, 'NO2', 2015, 20.0, true), (3, 'NO2', 2025, 18.0, true))
        t(station_code, pollutant, year, mean_value, meets_data_capture)""")
    change = same_station_change(con, 2015, 2025)
    assert change == {"n_stations": 2, "first": 25.0, "last": 19.0}
