"""Deweathering on synthetic data where the truth is known, plus the weather extract."""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd
import pytest

from aire import config
from aire.analysis import deweather as dw
from aire.ingest import IntegrityError, load_manifest


def _synthetic_city(seed=0, windier_second_year=1.5, trend_per_year=0.0):
    """Two years of weather and NO2. NO2 depends on wind and mixing height only (plus a
    weekday cycle and noise), so with trend_per_year=0 the second year is *not* cleaner:
    it is just windier. A correct deweathering must see through that."""
    rng = np.random.default_rng(seed)
    days = pd.date_range("2023-01-01", "2024-12-31", freq="D")
    n = len(days)
    year2 = (days.year == 2024).astype(float)
    wind = rng.gamma(2.0, 1.2, n) * (1 + (windier_second_year - 1) * year2)
    pbl = 250 + 180 * wind + rng.normal(0, 80, n).clip(-200, 200)
    temp = 15 + 10 * np.sin(2 * np.pi * (days.dayofyear - 110) / 365) + rng.normal(0, 2, n)
    weather = pd.DataFrame({
        "measured_on": days.date,
        "temperature_mean_c": temp, "temperature_min_c": temp - 5, "temperature_max_c": temp + 6,
        "humidity_mean_pct": rng.uniform(30, 90, n), "precipitation_mm": rng.exponential(0.5, n),
        "rain_hours": rng.integers(0, 6, n), "pressure_mean_hpa": rng.normal(940, 5, n),
        "cloud_cover_mean_pct": rng.uniform(0, 100, n), "wind_speed_mean_ms": wind,
        "wind_speed_max_ms": wind * 1.8, "wind_u_ms": rng.normal(0, 1, n),
        "wind_v_ms": rng.normal(0, 1, n), "radiation_mj_m2": rng.uniform(5, 30, n),
        "boundary_layer_mean_m": pbl, "boundary_layer_min_m": pbl * 0.3,
        "boundary_layer_max_m": pbl * 2.2, "n_hours": 24,
    })
    weekday = np.where(days.dayofweek >= 5, -6.0, 0.0)
    no2 = (45 * np.exp(-wind / 2.5) * (700 / (pbl + 300)) + 12 + weekday
           + trend_per_year * year2 + rng.normal(0, 1.5, n))
    return weather, pd.Series(no2, index=days)


def _warehouse(weather, no2):
    con = duckdb.connect()
    con.register("w", weather)
    con.execute("create table fct_weather_daily as select * from w")
    city = pd.DataFrame({"pollutant": "NO2", "measured_on": no2.index.date, "mean_value": no2.values})
    st = pd.DataFrame({"station_code": 35, "pollutant": "NO2", "measured_on": no2.index.date,
                       "value": no2.values + 3})
    con.register("c", city)
    con.register("s", st)
    con.execute("create table mart_city_daily as select * from c")
    con.execute("create table fct_daily_measurement as select * from s")
    con.execute("create table dim_station as select 35 as station_code, 'Plaza del Carmen' as station_name")
    return con


def test_weather_features_add_lags_calendar_and_trend():
    weather, _ = _synthetic_city()
    f = dw.weather_features(weather)
    assert list(f.columns) == dw.FEATURES
    assert f.index[0] == pd.Timestamp("2023-01-02")  # day one has no "previous day"
    assert f.loc["2023-01-03", "wind_speed_prev_ms"] == pytest.approx(
        weather.wind_speed_mean_ms.iloc[1])
    assert f.loc["2024-12-25", "is_holiday"] == 1 and f.loc["2024-12-24", "is_holiday"] == 0
    assert f.loc["2024-05-15", "is_holiday"] == 1  # San Isidro, Madrid's own holiday


def test_a_windier_year_is_not_mistaken_for_cleaner_air(tmp_path):
    weather, no2 = _synthetic_city()
    res = dw.run(_warehouse(weather, no2), out_dir=tmp_path)
    c = res["city"]["comparison"]
    assert (c["from_year"], c["to_year"]) == (2023, 2024)
    assert c["observed_change_pct"] < -10  # the wind alone made 2024 look much cleaner
    assert abs(c["normalised_change_pct"]) < abs(c["observed_change_pct"]) / 3
    assert c["weather_contribution_pts"] < -7
    m = res["city"]["metrics"]
    assert m["r2"] > 0.6 and m["weather_share"] > 0.3
    top = [d["driver"] for d in res["city"]["drivers"][:2]]
    assert "Wind speed" in top
    wind = res["city"]["wind_curve"]
    assert wind[0]["effect"] > 0 > wind[-1]["effect"]  # calm days dirtier, windy days cleaner
    assert (tmp_path / "deweather.json").exists()
    assert (tmp_path / "deweathered_station_monthly.csv").exists()


def test_a_real_improvement_survives_deweathering(tmp_path):
    weather, no2 = _synthetic_city(windier_second_year=1.0, trend_per_year=-6.0, seed=1)
    c = dw.run(_warehouse(weather, no2), out_dir=tmp_path)["city"]["comparison"]
    assert c["normalised_change_pct"] < -10


def test_comparison_only_uses_months_both_years_have_in_full():
    idx = pd.date_range("2024-01-01", "2025-12-01", freq="MS")
    t = pd.DataFrame({"observed": 20.0, "normalised": 20.0, "n_days": 30}, index=idx)
    t.loc["2025-01-01", "n_days"] = 5  # an outage
    t.loc["2025-07-01":, "n_days"] = 0  # not published yet
    c = dw.compare_years(t[t.n_days > 0])
    assert c["months"] == [2, 3, 4, 5, 6]


def test_no_weather_table_is_a_clear_skip_reason():
    with pytest.raises(ValueError, match="aire weather"):
        dw.load_weather(duckdb.connect())


# --- The weather extract --------------------------------------------------------------------
OPEN_METEO_CSV = """latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation
40.4,-3.7,657.0,3600,Europe/Madrid,GMT+1

time,temperature_2m (°C),relative_humidity_2m (%),precipitation (mm),surface_pressure (hPa),\
cloud_cover (%),wind_speed_10m (m/s),wind_direction_10m (°),shortwave_radiation (W/m²),\
boundary_layer_height (m)
2025-01-01T00:00,3.1,88,0.0,941.2,10,1.2,240,0,120
2025-01-01T01:00,2.8,90,0.0,941.0,5,0.9,250,0,95
"""


def test_open_meteo_csv_is_parsed_without_units(tmp_data):
    from aire.weather import parse_csv

    df = parse_csv(OPEN_METEO_CSV)
    assert list(df.columns[:3]) == ["observed_at", "temperature_2m", "relative_humidity_2m"]
    assert df.boundary_layer_height.tolist() == [120, 95]
    without_pbl = "\n".join(line.rsplit(",", 1)[0] if line.startswith(("time", "2025")) else line
                            for line in OPEN_METEO_CSV.splitlines())
    with pytest.raises(ValueError, match="missing"):
        parse_csv(without_pbl)


def test_weather_ingest_is_idempotent_and_closed_years_are_immutable(tmp_data):
    from aire.weather import ingest_text

    assert ingest_text(OPEN_METEO_CSV, 2025, mutable=False).status == "ingested"
    assert ingest_text(OPEN_METEO_CSV, 2025, mutable=False).status == "unchanged"
    assert load_manifest()["weather-era5-2025"]["hours"] == 2
    assert (config.WEATHER_BRONZE_DIR / "weather-era5-2025.parquet").exists()
    with pytest.raises(IntegrityError):
        ingest_text(OPEN_METEO_CSV.replace("3.1,88", "3.2,88"), 2025, mutable=False)


def test_madrid_central_reads_the_deweathered_panel(tmp_path):
    from aire.analysis import madrid_central as mc

    months = pd.date_range("2015-01-01", "2020-02-01", freq="MS")
    rows = [{"month_start": m, "station_code": code, "observed": 30.0, "normalised": 28.0 + i,
             "n_days": 30}
            for i, code in enumerate([35, 8, 4]) for m in months]
    df = pd.DataFrame(rows)
    df.loc[(df.station_code == 4) & (df.month_start.dt.year == 2016), "n_days"] = 3  # outage
    path = tmp_path / "deweathered_station_monthly.csv"
    df.to_csv(path, index=False)
    panel = mc.load_deweathered_panel(path)
    assert sorted(panel.columns) == ["35", "8"]  # a year-long outage can't be filled
    assert len(panel) == len(months) and panel["35"].eq(28.0).all()
    assert mc.load_deweathered_panel(tmp_path / "missing.csv") is None



def test_weather_retries_when_rate_limited(monkeypatch):
    from aire import weather

    calls = []

    class Resp:
        def __init__(self, code):
            self.status_code, self.headers, self.text = code, {"Retry-After": "1"}, "ok"

        def raise_for_status(self):
            if self.status_code >= 400:
                raise weather.requests.HTTPError(str(self.status_code))

    def fake_get(*a, **k):
        calls.append(1)
        return Resp(429 if len(calls) < 3 else 200)

    monkeypatch.setattr(weather.requests, "get", fake_get)
    monkeypatch.setattr(weather.time, "sleep", lambda s: None)
    assert weather.fetch_year(2025, today=__import__("datetime").date(2026, 6, 1)) == "ok"
    assert len(calls) == 3


def test_a_weather_year_closes_only_once_era5_is_final(monkeypatch, tmp_data):
    from datetime import date

    from aire import weather

    seen = {}
    monkeypatch.setattr(weather, "fetch_year", lambda year, today: OPEN_METEO_CSV)
    monkeypatch.setattr(weather, "ingest_text",
                        lambda text, year, mutable: seen.setdefault(year, mutable) and None
                        or weather.WeatherResult(str(year), "ingested", 2))
    monkeypatch.setattr(weather, "FIRST_YEAR", 2025)
    weather.download_and_ingest(today=date(2026, 1, 20))
    assert seen[2025] is True  # December 2025 is still preliminary in January
    seen.clear()
    weather.download_and_ingest(today=date(2026, 5, 1))
    assert seen[2025] is False



def test_a_spent_daily_quota_fails_at_once(monkeypatch):
    from aire import weather

    class Resp:
        status_code, headers, text = 429, {"Retry-After": "29810"}, ""

    monkeypatch.setattr(weather.requests, "get", lambda *a, **k: Resp())
    monkeypatch.setattr(weather.time, "sleep", lambda s: pytest.fail("should not wait"))
    with pytest.raises(weather.RateLimited, match="resets in about 8 hours"):
        weather.fetch_year(2025, today=__import__("datetime").date(2026, 6, 1))


def test_weather_writes_nothing_unless_every_year_arrives(monkeypatch, tmp_data):
    from datetime import date

    from aire import weather

    def fetch(year, today):
        if year == 2026:
            raise weather.RateLimited("quota")
        return OPEN_METEO_CSV

    monkeypatch.setattr(weather, "fetch_year", fetch)
    monkeypatch.setattr(weather, "FIRST_YEAR", 2025)
    with pytest.raises(weather.RateLimited):
        weather.download_and_ingest(today=date(2026, 6, 1))
    assert not weather.has_bronze()



def test_long_term_compares_whole_years_only():
    idx = pd.date_range("2015-01-01", "2026-11-01", freq="MS")
    t = pd.DataFrame({"observed": 30.0, "normalised": 28.0, "n_days": 30}, index=idx)
    t.loc[t.index.year == 2025, ["observed", "normalised"]] = [20.0, 21.0]
    t.loc["2016-03-01", "n_days"] = 4  # 2016 has a broken month: still fine, it's not an end
    lt = dw.compare_long_term(t)
    assert (lt["from_year"], lt["to_year"]) == (2015, 2025)  # 2026 isn't whole yet
    assert lt["observed_change_pct"] == pytest.approx(-33.3, abs=0.1)
    assert lt["normalised_change_pct"] == pytest.approx(-25.0, abs=0.1)



def test_weather_retries_a_dropped_connection(monkeypatch):
    from aire import weather

    calls = []

    class Resp:
        status_code, headers, text = 200, {}, "ok"

        def raise_for_status(self):
            pass

    def flaky_get(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise weather.requests.Timeout("read timed out")
        return Resp()

    monkeypatch.setattr(weather.requests, "get", flaky_get)
    monkeypatch.setattr(weather.time, "sleep", lambda s: None)
    assert weather.fetch_year(2025, today=__import__("datetime").date(2026, 6, 1)) == "ok"
    assert len(calls) == 3


def test_missing_mixing_height_is_estimated_and_flagged():
    """ERA5 via Open-Meteo has no mixing height for Jan-Jun 2024; the gap is filled from the
    other weather, flagged, and close to the truth when the truth is known."""
    from aire.weather import MIXING, fill_mixing_height

    rng = np.random.default_rng(1)
    days = pd.date_range("2018-01-01", "2023-12-31", freq="D")
    n = len(days)
    wind = rng.gamma(2, 1.2, n)
    sun = 15 + 10 * np.sin(2 * np.pi * (days.dayofyear.to_numpy() - 80) / 365.25) + rng.normal(0, 2, n)
    w = pd.DataFrame({
        "wind_speed_mean_ms": wind, "wind_speed_max_ms": wind * 1.8, "wind_u_ms": rng.normal(0, 1, n),
        "wind_v_ms": rng.normal(0, 1, n), "temperature_mean_c": rng.normal(15, 6, n),
        "temperature_range_c": rng.uniform(4, 16, n), "humidity_mean_pct": rng.uniform(30, 90, n),
        "precipitation_mm": rng.exponential(1, n), "pressure_mean_hpa": rng.normal(940, 5, n),
        "radiation_mj_m2": sun, "cloud_cover_mean_pct": rng.uniform(0, 100, n),
    }, index=days)
    truth = 150 * wind + 25 * sun + rng.normal(0, 40, n)
    w["boundary_layer_mean_m"], w["boundary_layer_min_m"], w["boundary_layer_max_m"] = \
        truth, truth * 0.15, truth * 2.5
    gap = (days >= "2022-01-01") & (days < "2022-07-01")
    holed = w.copy()
    holed.loc[gap, MIXING] = np.nan
    filled = fill_mixing_height(holed)
    assert filled.mixing_estimated.sum() == gap.sum() and not filled[MIXING].isna().any().any()
    err = (filled.loc[gap, "boundary_layer_mean_m"] - truth[gap]).abs().mean()
    assert err < 0.25 * truth[gap].std()
    assert (filled.loc[~gap, MIXING] == w.loc[~gap, MIXING]).all().all()  # known days untouched
