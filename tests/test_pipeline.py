"""End to end on a real two-month sample: ingest -> dbt build (with all data tests)
-> publish -> query the published marts the way the dashboard does."""

from __future__ import annotations

import shutil

import pytest

from aire import config
from aire.ingest import ingest_directory
from aire.warehouse import open_published, publish, run_dbt

from .conftest import SAMPLE_FILE

pytestmark = pytest.mark.skipif(shutil.which("dbt") is None, reason="dbt not installed")


def test_full_pipeline(tmp_data, tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copyfile(SAMPLE_FILE, inbox / SAMPLE_FILE.name)

    ingest_directory(inbox)
    run_dbt("build")  # raises if any model or data test fails
    publish()

    con = open_published(config.PUBLISHED_DIR)
    stations = con.execute(
        "select distinct station_name from fct_daily_measurement order by 1").df()
    assert stations.station_name.tolist() == ["Escuelas Aguirre", "Plaza Elíptica",
                                              "Plaza del Carmen"]
    jan = con.execute(
        "select n_valid_days, days_in_month from mart_monthly_station "
        "where station_code = 35 and pollutant = 'NO2' and month_start = '2025-01-01'").fetchone()
    assert jan[1] == 31 and jan[0] <= 31
    # Two months of data is never enough to judge a year against a limit.
    assessable = con.execute(
        "select count(*) from mart_annual_compliance where is_assessable").fetchone()[0]
    assert assessable == 0


def test_analyze_skips_what_the_data_cannot_support(tmp_data, tmp_path, capsys):
    """Two months of data can't support any analysis. Each must be skipped with a reason,
    not crash the step, and the findings report must still be written."""
    from aire import config
    from aire.cli import main

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copyfile(SAMPLE_FILE, inbox / SAMPLE_FILE.name)
    ingest_directory(inbox)
    run_dbt("build")
    main(["analyze"])
    out = capsys.readouterr().out
    for name in ("trends", "neighbourhoods", "deweather", "madrid_central", "forecast"):
        assert f"{name}: skipped" in out
    findings = (config.REPORTS_DIR / "FINDINGS.md").read_text()
    assert "Not run yet: it needs the hourly weather" in findings


def test_weather_models_build_and_average_wind_as_a_vector(tmp_data, tmp_path):
    import duckdb
    import pandas as pd

    from aire.weather import HOURLY, ingest_text

    hours = pd.date_range("2025-01-01", periods=72, freq="h")
    header = "latitude,longitude\n40.4,-3.7\n\ntime," + ",".join(f"{v} (x)" for v in HOURLY)
    # Wind alternates between 350° and 10° (both northerly): a vector mean must say "from
    # the north" (air moving south, v < 0), where a plain mean of the angles would say south.
    rows = [f"{h:%Y-%m-%dT%H:%M},5,70,{0.4 if i % 6 == 0 else 0},940,50,3.0,"
            f"{350 if i % 2 else 10},100,{300 + i}" for i, h in enumerate(hours)]
    ingest_text("\n".join([header, *rows]), 2025, mutable=True)
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copyfile(SAMPLE_FILE, inbox / SAMPLE_FILE.name)
    ingest_directory(inbox)
    run_dbt("build")  # weather models and their data tests included this time

    con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    w = con.execute("select * from fct_weather_daily order by measured_on").df()
    assert len(w) == 3 and (w.n_hours == 24).all()
    assert (w.wind_v_ms < -2.9).all() and (w.wind_u_ms.abs() < 0.01).all()
    assert (w.rain_hours == 4).all()


def test_a_year_in_progress_is_never_judged(tmp_data, tmp_path):
    """Eleven months clear the 85% capture rule, but a year without its December isn't
    complete: the missing winter month would make the annual average look cleaner."""
    import calendar

    import duckdb

    lines = SAMPLE_FILE.read_text().splitlines()
    header, jan = lines[0], [line for line in lines[1:] if ';"01";' in line]
    rows = []
    for month in range(1, 12):  # January to November
        days = calendar.monthrange(2025, month)[1]
        for line in jan:
            f = line.split(";")
            f[6] = f'"{month:02d}"'
            for d in range(days + 1, 32):  # impossible dates are zero and flagged N
                f[7 + 2 * (d - 1)], f[8 + 2 * (d - 1)] = '"0"', '"N"'
            rows.append(";".join(f))
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / SAMPLE_FILE.name).write_text("\n".join([header, *rows]) + "\n")
    ingest_directory(inbox)
    run_dbt("build")

    con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    coverage, over, judged = con.execute(
        "select coverage, year_is_over, meets_data_capture from mart_annual_station "
        "where station_code = 35 and pollutant = 'NO2'").fetchone()
    assert coverage > 0.85 and not over and not judged
