"""Paths and constants shared by every stage of the pipeline.

Everything that touches disk goes through these paths, so the whole pipeline can be pointed
at a different location (for example a temp dir in tests) with one environment variable.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Working data (raw downloads, bronze Parquet, the DuckDB warehouse). Git-ignored.
DATA_DIR = Path(os.environ.get("AIRE_DATA_DIR", REPO_ROOT / "data")).resolve()
RAW_DIR = DATA_DIR / "raw" / "air_quality_daily"
BRONZE_DIR = DATA_DIR / "bronze" / "air_quality_daily"
WEATHER_RAW_DIR = DATA_DIR / "raw" / "weather"
WEATHER_BRONZE_DIR = DATA_DIR / "bronze" / "weather_hourly"
MANIFEST_PATH = DATA_DIR / "raw" / "manifest.json"
WAREHOUSE_PATH = DATA_DIR / "warehouse.duckdb"

# Small, committed outputs that the dashboard reads (so it runs without rebuilding anything).
PUBLISHED_DIR = Path(os.environ.get("AIRE_PUBLISHED_DIR", REPO_ROOT / "data" / "published"))
REPORTS_DIR = Path(os.environ.get("AIRE_REPORTS_DIR", REPO_ROOT / "reports"))
FIGURES_DIR = REPORTS_DIR / "figures"

DBT_PROJECT_DIR = REPO_ROOT / "warehouse"
SOURCES_FILE = REPO_ROOT / "config" / "sources.yml"

# Madrid Central: the low-emission zone around the city centre.
# In force 30 Nov 2018 (warning letters only); fines from 16 Mar 2019.
MADRID_CENTRAL_START = "2018-12-01"  # first full month under the scheme
MADRID_CENTRAL_FINES_START = "2019-03-16"
COVID_LOCKDOWN_START = "2020-03-01"  # analysis windows stop before the lockdown month
PLAZA_DEL_CARMEN = 35  # the only monitoring station inside the zone

# Published next to the tables but not queryable: the live forecast trains on it (and on
# fct_so2_daily, written by aire.so2).
PUBLISHED_WEATHER = "fct_weather_daily"

# Marts exported from the warehouse for the dashboard.
PUBLISHED_TABLES = (
    "dim_station",
    "dim_pollutant",
    "limit_values",
    "fct_daily_measurement",
    "mart_city_daily",
    "mart_monthly_station",
    "mart_annual_station",
    "mart_annual_compliance",
)
# Written by Python rather than dbt: ozone's 8-hour figure needs the hourly archive
# (aire.ozone), the city's daily rating the neighbourhood estimates (aire.analysis.pollutants).
DERIVED_TABLES = ("fct_ozone_daily", "mart_rating_daily")
# What the dashboard loads and "ask the data" may query. Nothing else is queryable.
QUERY_TABLES = (*PUBLISHED_TABLES, *DERIVED_TABLES)
# Built for each question from the live reading and the forecast (aire.llm.live_table).
LIVE_TABLE = "live_air"
