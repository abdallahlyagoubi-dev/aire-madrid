from __future__ import annotations

from pathlib import Path

import pytest

from aire import config

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_FILE = FIXTURES / "201410-2-calidad-aire-diario-csv.csv"


@pytest.fixture
def tmp_data(tmp_path, monkeypatch):
    """Point every pipeline path at a temporary folder."""
    data = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "RAW_DIR", data / "raw" / "air_quality_daily")
    monkeypatch.setattr(config, "BRONZE_DIR", data / "bronze" / "air_quality_daily")
    monkeypatch.setattr(config, "WEATHER_RAW_DIR", data / "raw" / "weather")
    monkeypatch.setattr(config, "WEATHER_BRONZE_DIR", data / "bronze" / "weather_hourly")
    monkeypatch.setattr(config, "MANIFEST_PATH", data / "raw" / "manifest.json")
    monkeypatch.setattr(config, "WAREHOUSE_PATH", data / "warehouse.duckdb")
    monkeypatch.setattr(config, "PUBLISHED_DIR", tmp_path / "published")
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(config, "FIGURES_DIR", tmp_path / "reports" / "figures")
    return data
