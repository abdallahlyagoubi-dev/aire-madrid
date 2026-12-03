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
    assert out.count("skipped") == 3
    assert (config.REPORTS_DIR / "FINDINGS.md").exists()
