"""Copernicus's forecast: shown when the city's readings are missing, and kept out of the models."""

from __future__ import annotations

import ast
import datetime as dt
import sys
from pathlib import Path

import pytest

from aire import copernicus as cams

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
today = pytest.importorskip("today")
airmap = pytest.importorskip("airmap")
NOON = dt.datetime(2027, 1, 1, 12, 40, tzinfo=cams.MADRID)


def _saved(no2=20.0, ozone=50.0) -> dict:
    """Four days of hours from 31 December; on 1 January ozone is high from 12:00 to 19:59."""
    hours = [f"{d}T{h:02d}:00" for d in ("2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03")
             for h in range(24)]
    o3 = [90.0 if h.startswith("2027-01-01") and 12 <= int(h[11:13]) < 20 else ozone for h in hours]
    _, squares = cams._squares()
    answer = [{"hourly": {"time": hours, "nitrogen_dioxide": [no2 + i] * 96, "ozone": o3,
                          "pm10": [10.0] * 96, "pm2_5": [6.0] * 96}} for i, _ in enumerate(squares)]
    return cams.pack(answer, NOON)


def test_every_neighbourhood_falls_in_a_square():
    rows, squares = cams._squares()
    assert len(rows) == 128 and len(squares) == 9 and "40.4,-3.7" in squares


def test_an_hour_and_a_day_have_the_shape_the_page_reads():
    hour = cams.hour(_saved(), NOON)
    assert hour["starts_at"] == "2027-01-01T12:00"
    assert set(hour["pollutants"]) == {"NO2", "O3", "PM10", "PM2.5"}
    assert hour["pollutants"]["O3"]["city"]["value"] == 90.0
    day = cams.day(_saved(), NOON.date())
    assert day["O3"]["city"]["value"] == 90.0  # the highest 8-hour mean, as the index asks
    assert day["PM10"]["city"]["value"] == 10.0 and len(day["NO2"]["barrios"]) == 128
    assert today.rate(day)["cause"] == "NO2"


def test_what_it_doesnt_reach_is_missing_rather_than_guessed():
    saved = _saved()
    assert cams.hour(saved, NOON + dt.timedelta(days=5)) is None
    assert cams.day(saved, dt.date(2027, 1, 4)) is None
    for v in saved["squares"].values():
        v["NO2"][36] = None
    assert "NO2" not in cams.hour(saved, NOON)["pollutants"]
    assert "NO2" not in cams.day(saved, NOON.date())


def test_the_page_says_its_an_estimate():
    hour = cams.hour(_saved(), NOON)
    strip = today.now_strip(hour)
    assert "Copernicus estimate for 12:00" in strip and "measured at" not in strip
    blocks, areas = hour["pollutants"], airmap.by_area(hour["pollutants"])
    ratings = airmap.rated(areas)
    for p in (airmap.ALL, "NO2", "PM10"):
        card = airmap.area_card(p, "Goya", blocks, areas, ratings, "at 12:00", opener="", near=None,
                                measured=False)
        assert "None" not in card and "lowest of" not in card
        assert "None" not in str(airmap.map_areas(p, areas, ratings))
        assert "None" not in airmap.city_card(p, blocks, areas, ratings, "at 12:00")
    assert "Now (estimate)" in today.street_stats("Goya", blocks, None, None, "")
    body = today.day_body(None, cams.day(_saved(), NOON.date()), today.rate(blocks), main=True)
    assert "None" not in body["body"] and "Expect" not in body["body"]


@pytest.mark.parametrize("module", ["live", "forecast", "forecast_all", "now", "gapfill", "ozone",
                                    "weather", "warehouse", "ingest"])
def test_the_models_cant_see_it(module):
    """Shown, never used: nothing that makes or scores a forecast may read Copernicus."""
    tree = ast.parse((ROOT / "src" / "aire" / f"{module}.py").read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom) for a in n.names}
    texts = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert not any("copernicus" in x for x in names)
    assert not any("copernicus.json" in t or "air-quality-api" in t for t in texts)
