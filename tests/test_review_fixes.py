"""Regression tests for issues found in the project review."""

from __future__ import annotations

import shutil
import zipfile

import duckdb
import numpy as np
import pandas as pd
import pytest

from aire.analysis.madrid_central import fill_short_gaps
from aire.analysis.trends import same_station_change
from aire.ingest import IntegrityError, ingest_directory, ingest_file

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
    # A different file inside the zip (one value changed): the same file under two names
    # would be refused as a duplicate.
    text = SAMPLE_FILE.read_text().splitlines()
    text[1] = text[1].replace(";\"V\"", ";\"N\"", 1)
    with zipfile.ZipFile(inbox / "older.zip", "w") as zf:
        zf.writestr("201410-8-calidad-aire-diario-csv.csv", "\n".join(text) + "\n")
    assert len(ingest_directory(inbox)) == 2


def test_the_same_file_under_two_names_is_refused(tmp_data):
    ingest_file(SAMPLE_FILE, "201410-26-calidad-aire-diario-csv", mutable=False)
    with pytest.raises(IntegrityError, match="same file as 201410-26"):
        ingest_file(SAMPLE_FILE, "201410-25-calidad-aire-diario-csv", mutable=False)


def test_a_file_must_hold_the_years_it_is_published_as(tmp_data):
    with pytest.raises(IntegrityError, match="published as \\[2016\\]"):
        ingest_file(SAMPLE_FILE, "201410-26-calidad-aire-diario-csv", mutable=False,
                    years=[2016])
    ok = ingest_file(SAMPLE_FILE, "201410-2-calidad-aire-diario-csv", years=[2025, 2026, 2027])
    assert ok.status == "ingested"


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


def test_file_addresses_come_from_the_portal_api_with_a_fallback():
    from aire.extract import load_sources, resource_url

    sources = load_sources()
    live = {"201410-2-calidad-aire-diario-csv":
            "https://datos.madrid.es/x/201410-0-calidad-aire-diario_9_20261213_210351.csv"}
    assert resource_url(sources, "201410-2-calidad-aire-diario-csv", live).endswith("210351.csv")
    assert resource_url(sources, "201410-29-calidad-aire-diario-csv", live) == (
        "https://datos.madrid.es/dataset/201410-0-calidad-aire-diario/resource/"
        "201410-29-calidad-aire-diario-csv/download/201410-29-calidad-aire-diario-csv.csv")
    years = [y for r in sources["resources"] for y in r["years"]]
    assert len(years) == len(set(years)) and min(years) == 2014  # one file per year


def test_no_report_is_cached_for_good():
    """Found on the live site: neighbourhoods() was cached with nothing in its key, so after a
    deploy the page kept showing the old estimates until someone rebooted the app."""
    import ast
    from pathlib import Path

    tree = ast.parse((Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py").read_text())
    unkeyed = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and not f.args.args
               and any("cache_data" in ast.unparse(d) and "ttl" not in ast.unparse(d)
                       for d in f.decorator_list)}
    assert unkeyed <= {"barrios"}  # the neighbourhoods' outlines, which never change
