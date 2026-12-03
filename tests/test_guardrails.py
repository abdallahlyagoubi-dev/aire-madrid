from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from aire.llm.guardrails import LintError, UnsafeSQL, check_sql, lint_sql, run_checked

ALLOWED = ("fct_daily_measurement", "dim_station")


@pytest.mark.parametrize(
    "sql",
    [
        "select station_name, avg(value) from fct_daily_measurement group by 1",
        "with t as (select * from fct_daily_measurement where year = 2024) select count(*) from t",
        "select s.station_name from dim_station s join fct_daily_measurement f using (station_code)",
        "select * from main.dim_station;",
        "select 1 from dim_station union all select 2 from fct_daily_measurement",
    ],
)
def test_reasonable_queries_pass(sql):
    checked = check_sql(sql, ALLOWED)
    assert checked.safe.endswith("LIMIT 500")


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("drop table fct_daily_measurement", "read queries"),
        ("delete from fct_daily_measurement", "read queries"),
        ("select 1; drop table dim_station", "single statement"),
        ("select * from read_csv('/etc/passwd')", "Table functions"),
        ("select * from 'secrets.parquet'", "not one of the published"),
        ("select * from glob('/home/*')", "Table functions"),
        ("select * from duckdb_settings()", "Table functions"),
        ("attach 'other.db' as o", "read queries"),
        ("pragma database_list", "read queries"),
        ("copy dim_station to 'out.csv'", "read queries"),
        ("install httpfs", "read queries"),
        ("select getenv('HOME')", "GETENV"),
        ("select read_text('/etc/hosts')", "READ_TEXT"),
        ("select * from raw_secrets", "not one of the published"),
        ("select * from other_db.main.dim_station", "main schema"),
        ("select * from dim_station union select * from information_schema.tables", "main schema"),
        ("", "Empty"),
    ],
)
def test_unsafe_queries_are_rejected(sql, reason):
    with pytest.raises(UnsafeSQL, match=reason):
        check_sql(sql, ALLOWED)


def test_row_cap_is_enforced():
    con = duckdb.connect()
    con.execute("create table dim_station as select range as station_code from range(10000)")
    df = run_checked(con, check_sql("select * from dim_station", ALLOWED, max_rows=50))
    assert len(df) == 50


def test_database_lock_holds_even_if_the_guardrail_is_bypassed(tmp_path):
    """Second layer: once locked, DuckDB itself refuses file access and setting changes."""
    from aire.warehouse import open_published

    pub = tmp_path / "pub"
    pub.mkdir()
    from aire import config

    for t in config.PUBLISHED_TABLES:
        pd.DataFrame({"x": [1]}).to_parquet(pub / f"{t}.parquet")
    con = open_published(pub)
    secret = tmp_path / "secret.csv"
    secret.write_text("a\n1\n")
    with pytest.raises(duckdb.Error):
        con.execute(f"select * from read_csv('{secret}')").fetchall()
    with pytest.raises(duckdb.Error):
        con.execute("set enable_external_access = true")


def test_counting_rows_needs_no_pollutant_but_touching_values_does():
    lint_sql(check_sql("select count(*) from mart_annual_station"))
    lint_sql(check_sql("select distinct station_name from mart_monthly_station"))
    lint_sql(check_sql("select avg(mean_value) from mart_city_daily where pollutant = 'NO2'"))
    lint_sql(check_sql("select pollutant, max(value) from fct_daily_measurement group by 1"))
    with pytest.raises(LintError, match="pollutant"):
        lint_sql(check_sql("select month(measured_on), avg(mean_value) from mart_city_daily group by 1"))
    with pytest.raises(LintError, match="pollutant"):
        lint_sql(check_sql("select station_name from mart_annual_station order by mean_value limit 1"))
