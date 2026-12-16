"""The Today page's weather tiles render from a real night's forecast, and degrade cleanly."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
wxtiles = pytest.importorskip("wxtiles")


def _day(hourly: bool = True) -> dict:
    hours = [{"h": h, "t": 2 + 8 * (h > 10), "w": 6, "d": 45, "p": 0.4 * (h == 23), "c": 40,
              "rh": 80, "m": 20 + 300 * (10 < h < 17), "e": -30 + 4 * h} for h in range(24)]
    day = {"date": "2026-12-16",
           "weather": {"temperature_min_c": 0.4, "temperature_max_c": 10.2, "wind_mean_kmh": 3,
                       "wind_max_kmh": 6, "wind_from": "north-east", "precipitation_mm": 0.8,
                       "rain_hours": 2, "cloud_cover_pct": 40, "humidity_pct": 84,
                       "mixing_mean_m": 87, "mixing_min_m": 10, "mixing_max_m": 360,
                       "wind_rank": 0.05, "mixing_rank": 0.04},
           "sun": {"rise": "08:32", "set": "17:49"}}
    if hourly:
        day["hourly"] = hours
    return day


def test_tiles_draw_every_picture():
    out = wxtiles.weather_tiles(_day(), 55.3, "December", now_h=13.5, full=True)
    assert out.count('class="tile"') == 6
    assert out.count("<svg") == 6
    assert "Below the tops of the Cuatro Torres" in out and "very low for December" in out
    assert "9<small>h</small> 17<small>min</small>" in out  # 08:32 to 17:49
    assert "The sun sets at 17:49." in out


def test_tiles_without_hourly_data_still_render():
    out = wxtiles.weather_tiles(_day(hourly=False), 26.0, "December", now_h=None, full=False)
    assert out.count('class="tile"') == 4


def test_temperature_colours_run_cold_to_warm():
    assert wxtiles.temp_color(-10) == wxtiles.temp_color(-5)
    cold, warm = wxtiles.temp_color(0), wxtiles.temp_color(30)
    assert int(cold[1:3], 16) < int(warm[1:3], 16)  # more red when warm
    assert int(cold[5:7], 16) > int(warm[5:7], 16)  # more blue when cold


def test_live_forecast_report_has_what_the_page_draws():
    path = Path(__file__).resolve().parents[1] / "reports" / "live_forecast.json"
    live = json.loads(path.read_text())
    for d in live["days"]:
        assert {"date", "city", "stations", "weather"} <= set(d)
