"""Run dbt, open the warehouse, and publish the marts the dashboard reads."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

import duckdb

from aire import config

log = logging.getLogger(__name__)


def run_dbt(command: str = "build") -> None:
    """Run a dbt command against the DuckDB warehouse (seeds, models and tests).

    Weather models need the weather files (`aire weather`). Without them they're left
    out, so the air-quality warehouse still builds.
    """
    from aire.weather import has_bronze

    env = {**os.environ, "AIRE_DATA_DIR": str(config.DATA_DIR),
           "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    args = ["dbt", command, "--profiles-dir", "."]
    if command in ("build", "run", "test") and not has_bronze():
        log.warning("No weather data yet (run `aire weather`): skipping the weather models")
        args += ["--exclude", "tag:weather"]
    subprocess.run(
        args,
        cwd=config.DBT_PROJECT_DIR,
        env=env,
        check=True,
    )


def connect(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    if not config.WAREHOUSE_PATH.exists():
        raise FileNotFoundError(
            f"No warehouse at {config.WAREHOUSE_PATH}. Run `aire ingest` then `aire build`."
        )
    return duckdb.connect(str(config.WAREHOUSE_PATH), read_only=read_only)


def publish(out_dir: Path | None = None) -> list[Path]:
    """Export the marts to Parquet so the dashboard runs without dbt or raw data."""
    out_dir = Path(out_dir or config.PUBLISHED_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    with connect() as con:
        for table in config.PUBLISHED_TABLES:
            path = out_dir / f"{table}.parquet"
            con.execute(
                f"COPY (SELECT * FROM {table}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)"
            )
            written.append(path)
            log.info("Published %s", path.name)
        has_weather = con.execute(
            "select count(*) from information_schema.tables where table_name = ?",
            [config.PUBLISHED_WEATHER]).fetchone()[0]
        if has_weather:
            path = out_dir / f"{config.PUBLISHED_WEATHER}.parquet"
            con.execute(f"COPY (SELECT * FROM {config.PUBLISHED_WEATHER}) TO '{path}' "
                        "(FORMAT parquet, COMPRESSION zstd)")
            written.append(path)
            log.info("Published %s", path.name)
    return written


# How the tables that aren't marts are loaded. Ozone's value gets a name that says what it is,
# so it can't be mistaken for the 24-hour means in the other tables.
DERIVED_SQL = {
    "fct_ozone_daily": """
        SELECT o.station_code, s.station_name, s.station_type, o.measured_on::date AS measured_on,
               year(o.measured_on)::int AS year, month(o.measured_on)::int AS month,
               o.value AS max_8h_mean
        FROM read_parquet('{path}') o JOIN dim_station s USING (station_code)""",
    "mart_rating_daily": "SELECT * FROM read_parquet('{path}')",
    "mart_neighbourhood_year": "SELECT * FROM read_parquet('{path}')",
}


def open_published(published_dir: Path | None = None, *, lock: bool = True):
    """An in-memory DuckDB holding the published marts.

    Used by the dashboard and the LLM layer. After loading, external file access is
    switched off and the configuration is locked, so a query can only ever see these
    tables: it cannot read files, attach databases or change settings back.
    """
    published_dir = Path(published_dir or config.PUBLISHED_DIR)
    con = duckdb.connect(":memory:")
    for table in config.PUBLISHED_TABLES:
        path = published_dir / f"{table}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing. Run `aire publish`.")
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet('{path}')")
    for table, sql in DERIVED_SQL.items():
        path = published_dir / f"{table}.parquet"
        if path.exists():  # they need more than a warehouse to build
            con.execute(f"CREATE TABLE {table} AS {sql.format(path=path)}")
    if lock:
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
    return con
