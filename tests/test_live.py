"""The live forecast: feed parsing, the weather SQL, the log, and a full run on fixtures.

Fixtures are cut from real responses of 16 December 2026: ten days of the city's real-time
feed (NO2, NO, O3) and an ECMWF forecast from Open-Meteo.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests

from aire import forecast, live

FIXTURES = Path(__file__).parent / "fixtures"
FEED = (FIXTURES / "realtime_feed_sample.csv").read_text(encoding="utf-8-sig")
WEATHER = (FIXTURES / "open_meteo_forecast_sample.csv").read_text()
NOW = dt.datetime(2026, 12, 16, 0, 40, tzinfo=live.MADRID)


def _feed_line(station: int, day: int, values: list[float | None]) -> str:
    cells = []
    for v in values:
        cells += ["0", "N"] if v is None else [str(v), "V"]
    return f"28;079;{station};8;28079{station:03d}_8_8;2026;12;{day};" + ";".join(cells)


def test_feed_daily_follows_the_18_valid_hours_rule():
    header = FEED.splitlines()[0]
    text = "\n".join([
        header,
        _feed_line(4, 14, [40.0] * 18 + [None] * 6),   # 18 valid hours: a valid day of 40
        _feed_line(4, 15, [40.0] * 17 + [None] * 7),   # 17: not a day
        _feed_line(8, 14, [10.0] * 12 + [20.0] * 12),  # mean 15
    ])
    d = live.feed_daily(text)
    assert set(zip(d.station_code, d.measured_on.dt.day, d.value, strict=True)) == \
        {(4, 14, 40.0), (8, 14, 15.0)}
    assert (d.pollutant == "NO2").all()


def test_real_feed_sample_parses():
    d = live.feed_daily(FEED)
    assert set(d.pollutant) == {"NO2", "NO", "O3"}
    assert d[d.pollutant == "NO2"].station_code.nunique() >= 20
    assert live.last_complete_day(d, NOW.date()) == pd.Timestamp("2026-12-15")


def test_forecast_weather_goes_through_the_warehouse_sql():
    w = live.weather_forecast_daily(WEATHER)
    assert {"wind_u_ms", "boundary_layer_min_m", "temperature_range_c"} <= set(w.columns)
    assert pd.Timestamp("2026-12-17") in w.index
    hourly = pd.read_csv(FIXTURES / "open_meteo_forecast_sample.csv", skiprows=3)
    day = hourly[hourly.time.str.startswith("2026-12-16")]
    assert w.loc["2026-12-16", "temperature_max_c"] == pytest.approx(day.iloc[:, 1].max())
    assert w.loc["2026-12-16", "n_hours"] == 24


def test_log_dedupes_reissues_and_fills_what_was_measured():
    def rows(issued: str, value: float) -> pd.DataFrame:
        return pd.DataFrame({"issued_on": pd.Timestamp(issued),
                             "based_on": pd.Timestamp("2026-12-15"),
                             "target_date": pd.Timestamp("2026-12-16"), "horizon": [1],
                             "station_code": [4], "forecast": [value], "persistence": [42.0],
                             "observed": [np.nan]})
    daily = pd.DataFrame({"station_code": [4], "measured_on": [pd.Timestamp("2026-12-16")],
                          "pollutant": ["NO2"], "value": [50.0]})
    log_df = live.update_log(pd.DataFrame(columns=live.LOG_COLUMNS), rows("2026-12-16", 46), daily)
    log_df = live.update_log(log_df, rows("2026-12-16", 47), daily)  # a re-run that night
    assert len(log_df) == 1 and log_df.forecast.iloc[0] == 47 and log_df.observed.iloc[0] == 50
    record = live.track_record(log_df)["1"]
    assert record == {"days": 1, "since": "2026-12-16", "mae": 3.0, "persistence_mae": 8.0}


def test_full_run_on_fixtures(tmp_path, monkeypatch):
    """Published data from the repo, plus a synthetic weather history: the job runs end to
    end and writes a forecast for today and tomorrow and a log."""
    monkeypatch.setitem(forecast.LGBM_PARAMS, "n_estimators", 40)
    published = tmp_path / "published"
    published.mkdir()
    for f in (live.config.PUBLISHED_DIR).glob("*.parquet"):
        (published / f.name).write_bytes(f.read_bytes())
    days = pd.date_range("2014-01-01", "2026-12-08", freq="D")
    rng = np.random.default_rng(0)
    n = len(days)
    pd.DataFrame({
        "measured_on": days.date, "temperature_mean_c": rng.normal(15, 7, n),
        "temperature_min_c": rng.normal(9, 6, n), "temperature_max_c": rng.normal(21, 7, n),
        "humidity_mean_pct": rng.uniform(30, 90, n), "precipitation_mm": rng.exponential(1, n),
        "rain_hours": rng.integers(0, 10, n), "pressure_mean_hpa": rng.normal(940, 6, n),
        "cloud_cover_mean_pct": rng.uniform(0, 100, n), "wind_speed_mean_ms": rng.gamma(2, 1.2, n),
        "wind_speed_max_ms": rng.gamma(3, 1.5, n), "wind_u_ms": rng.normal(0, 1.5, n),
        "wind_v_ms": rng.normal(0, 1.5, n), "radiation_mj_m2": rng.uniform(3, 30, n),
        "boundary_layer_mean_m": rng.uniform(80, 1500, n),
        "boundary_layer_min_m": rng.uniform(10, 150, n),
        "boundary_layer_max_m": rng.uniform(300, 3000, n), "n_hours": 24,
    }).to_parquet(published / "fct_weather_daily.parquet")

    out = tmp_path / "reports"
    out.mkdir()
    result = live.issue(FEED, WEATHER, now=NOW, published=published, out_dir=out)
    assert result["based_on"] == "2026-12-15"
    assert [d["date"] for d in result["days"]] == ["2026-12-16", "2026-12-17"]
    for d in result["days"]:
        assert len(d["stations"]) >= 20 and d["city"]["value"] > 0
        assert d["weather"]["wind_from"] in live._COMPASS
        assert {g["group"] for g in d["drivers"]} == set(live.DRIVER_GROUPS)
        assert [h["h"] for h in d["hourly"]] == list(range(24))
        assert d["sun"]["rise"] < "09:00" < "17:00" < d["sun"]["set"]
        assert len(d["barrios"]) == 128
        assert all(b["low"] <= b["estimate"] <= b["high"] for b in d["barrios"])
    saved = json.loads((out / "live_forecast.json").read_text())
    assert saved["days"][0]["date"] == "2026-12-16"
    log_df = pd.read_csv(out / "forecast_log.csv")
    assert set(log_df.horizon) == {1, 2} and log_df.observed.isna().all()

    # a daytime refresh redoes the forecast but leaves the track record's log as it was
    logged = (out / "forecast_log.csv").read_text()
    noon = live.issue(FEED, WEATHER, now=NOW.replace(hour=13, minute=10), published=published,
                      out_dir=out, refresh=True)
    assert noon["run"] == "refresh" and "T13:10" in noon["issued_at"]
    assert [d["date"] for d in noon["days"]] == ["2026-12-16", "2026-12-17"]
    assert (out / "forecast_log.csv").read_text() == logged
    assert json.loads((out / "live_forecast.json").read_text())["run"] == "refresh"

    # the city's feed goes down: the next day's forecast starts from the readings kept here
    kept = (out / live.READINGS).read_text()
    assert set(pd.read_csv(out / live.READINGS).pollutant) == {"NO2", "NO", "O3", live.OZONE_8H}

    def down():
        raise requests.ConnectionError("503 Service Unavailable")

    monkeypatch.setattr(live, "fetch_feed", down)
    late = live.issue(None, WEATHER, now=NOW + dt.timedelta(days=1), published=published, out_dir=out)
    assert late["based_on"] == "2026-12-15" and not late["feed_answered"] and noon["feed_answered"]
    assert [(d["date"], d["horizon"]) for d in late["days"]] == [("2026-12-17", 2), ("2026-12-18", 3)]
    assert all(d["city"]["value"] > 0 and "O3" in d["pollutants"] for d in late["days"])
    assert (out / live.READINGS).read_text() == kept  # nothing new to keep
    with pytest.raises(ValueError, match="too old to forecast from"):
        live.issue(None, WEATHER, now=NOW + dt.timedelta(days=20), published=published, out_dir=out)


def test_readings_kept_from_earlier_runs_fill_what_the_feed_lacks(tmp_path):
    path, today = tmp_path / live.READINGS, NOW.date()
    with pytest.raises(ValueError):  # an empty answer, as on 28 December 2026, and nothing kept yet
        live.recent_readings("", path, today)
    fresh, answered = live.recent_readings(FEED, path, today)
    assert answered and fresh.measured_on.max() == pd.Timestamp("2026-12-15")  # not today: it isn't over
    older = pd.DataFrame({"station_code": [4, 4], "pollutant": "NO2", "value": [33.0, 99.0],
                          "measured_on": ["2026-11-20", "2026-12-15"]})
    older.to_csv(path, index=False)
    both, _ = live.recent_readings(FEED, path, today)
    of_4 = both[(both.station_code == 4) & (both.pollutant == "NO2")].set_index("measured_on").value
    assert of_4["2026-11-20"] == 33.0 and of_4["2026-12-15"] != 99.0  # the feed's own day wins
    kept, answered = live.recent_readings("", path, today)
    assert not answered and len(kept) == 2


def test_a_long_outage_uses_the_week_old_figures():
    table = {"1": "a", "2": "b", str(forecast.LATE): "c"}
    assert [live.tested_at(table, h) for h in (1, 2, 3, 12)] == ["a", "b", "c", "c"]
    assert live.tested_at(None, 1) is None and live.tested_at({"1": "a"}, 4) is None


def test_wind_direction_names_where_the_wind_comes_from():
    assert live._wind_from(u=0.0, v=-3.0) == "north"   # air moving south: a north wind
    assert live._wind_from(u=3.0, v=3.0) == "south-west"


def test_sun_times_for_madrid():
    """Madrid in mid-December: sunrise about 08:30, sunset about 17:50 (local time); at
    midsummer, about 06:45 and 21:48."""
    dec = live.sun_times(pd.Timestamp("2026-12-16"))
    jun = live.sun_times(pd.Timestamp("2026-06-21"))
    assert "08:25" <= dec["rise"] <= "08:40" and "17:45" <= dec["set"] <= "17:56"
    assert "06:40" <= jun["rise"] <= "06:50" and "21:42" <= jun["set"] <= "21:52"
