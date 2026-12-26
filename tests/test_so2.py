"""SO2: exact days from the hours, a forecast that can't see the future, and never in the way."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from aire import config, forecast_all, live, so2
from aire.analysis import pollutants
from aire.analysis import spread as sp


def _hours(day: int, values: list[float], valid: int = 24, station: int = 8) -> dict:
    row = {"ESTACION": str(station), "MAGNITUD": "1", "ANO": "2026", "MES": "12", "DIA": str(day)}
    for h, v in enumerate(values, 1):
        row |= {f"H{h:02d}": str(v), f"V{h:02d}": "V" if h <= valid else "N"}
    return row


def test_a_day_is_summed_up_from_its_hours():
    raw = pd.DataFrame([_hours(1, [2] * 12 + [4] * 9 + [10] * 3), _hours(2, [3] * 24, valid=17),
                        _hours(3, [3] * 24, valid=18)])
    d = so2.daily(raw).set_index("measured_on")
    assert [t.day for t in d.index] == [1, 3]  # the 2nd has one valid hour too few
    first = d.iloc[0]
    assert first.value == pytest.approx((24 + 36 + 30) / 24, abs=1e-3)  # not rounded to 4
    assert (first.first12, first.last3, first.last6, first["last"]) == (2, 10, 7, 10)
    assert so2.daily(raw.iloc[1:2]).empty


def _days(n: int = 400, stations=(8, 36)) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    out = []
    for s in stations:
        level = np.abs(3 + np.cumsum(rng.normal(0, 0.2, n)))
        out.append(pd.DataFrame({"station_code": s, "measured_on": pd.date_range("2024-01-01", periods=n),
                                 **{c: level for c in so2.DAY}}))
    return pd.concat(out, ignore_index=True)


@pytest.mark.parametrize("horizon", [1, 2])
def test_the_inputs_never_see_the_day_they_forecast(horizon):
    d, day = _days(), pd.Timestamp("2024-10-10")

    def row(days):
        f = so2.build_features(days, horizon)
        return f[(f.station_code == 8) & (f.date == day)].iloc[0]

    before = row(d)
    truth = d[d.station_code == 8].set_index("measured_on").value
    assert before.value == truth[day] and before.target == truth[day + pd.Timedelta(days=horizon)]
    changed = d.copy()
    changed.loc[changed.measured_on > day, so2.DAY] = 99.0
    known = so2.LEVELS + so2.CALENDAR
    pd.testing.assert_series_equal(before[known], row(changed)[known], check_names=False)


def _weather(days: pd.DataFrame) -> pd.DataFrame:
    era5 = live.era5_weather()
    w = era5.iloc[-(days.measured_on.nunique() + 5):].copy()
    w.index = pd.date_range(days.measured_on.min(), periods=len(w), name=era5.index.name)
    return w


def test_the_reasons_add_up_to_the_forecast():
    d = _days()
    weather = _weather(d)
    model = so2.train(d, weather)[1]
    f = so2.build_features(d, 1)
    rows = live.forecast.add_weather(f[f.date == f.date.max()], weather)
    base, parts = so2.drivers(model, rows, live.DRIVER_GROUPS_ALL)
    assert {p["group"] for p in parts} == set(live.DRIVER_GROUPS_ALL)
    total = base + sum(p["ugm3"] for p in parts)
    assert total == pytest.approx(so2.predict(model, rows).mean(), abs=0.4)  # each is rounded


def test_no_forecast_when_no_station_measured_yesterday():
    d = _days(60)
    late = d.measured_on.max() + pd.Timedelta(days=1)
    assert live.forecast_so2(d, None, None, late, None, {}) == {}


def test_the_published_days_agree_with_the_citys_own():
    ours = so2.load()
    city = pd.read_parquet(config.PUBLISHED_DIR / "fct_daily_measurement.parquet")
    city = city[city.pollutant == "SO2"].assign(measured_on=lambda x: pd.to_datetime(x.measured_on),
                                                station_code=lambda x: x.station_code.astype(int))
    both = ours.merge(city, on=["station_code", "measured_on"], suffixes=("", "_city"))
    assert len(both) > 0.95 * len(ours)
    assert (both.value - both.value_city).abs().max() < 1  # the city rounds to whole numbers


def test_the_model_on_the_site_is_the_one_that_won():
    r = json.loads((config.REPORTS_DIR / "forecast_all.json").read_text())
    models = r["so2_models"]["models"]
    chosen = next(m for m in models if m["chosen"])
    for part in ("chosen_on", "judged_on"):
        for h in ("1", "2"):
            assert chosen[part][h] == min(m[part][h] for m in models)
    assert set(r["pollutants"]) == set(forecast_all.ISSUED)
    assert r["pollutants"]["SO2"]["1"]["skill_pct"] > 0


# --- Everywhere else: shown when it's there, never needed --------------------------------------
@pytest.fixture(scope="module")
def stations() -> pd.DataFrame:
    s = pd.read_parquet(config.PUBLISHED_DIR / "dim_station.parquet")
    return s.assign(station_code=s.station_code.astype(int)).set_index("station_code")


def _readings(stations: pd.DataFrame, n: int) -> dict[str, pd.DataFrame]:
    days = pd.DatetimeIndex(["2026-11-01", "2026-11-02"], name="measured_on")
    levels = {"NO2": 30.0, "O3": 50.0, "PM10": 18.0, "PM2.5": 9.0}
    out = {p: pd.DataFrame(v, index=days, columns=stations.index) for p, v in levels.items()}
    out["SO2"] = pd.DataFrame(np.nan, index=days, columns=stations.index)
    out["SO2"].iloc[1, :n] = 3.0
    return out


def test_a_day_is_rated_with_or_without_so2(stations):
    years, rows = pollutants.rate_days(_readings(stations, 2), stations)
    assert years[2026]["days"] == 2
    assert rows.rating.nunique() == 1 and set(rows.main_pollutant) == {"NO2"}
    assert np.isnan(rows.so2[0]) and rows.so2[1] == 3.0


@pytest.mark.parametrize("n", [1, 2, 3])
def test_few_stations_give_a_wide_range(stations, n):
    out = sp.spread({"SO2": pd.Series(3.0, index=stations.index[:n])}, stations)["SO2"]
    assert out == {"city": 3.0, "half": 4.0}
    assert sp.so2_half(20) == 13  # wider when there's more of it


def test_so2_has_never_set_the_citys_rating():
    """How it works says so."""
    r = pd.read_parquet(config.PUBLISHED_DIR / "mart_rating_daily.parquet")
    assert r.so2.max() <= 20 and "SO2" not in set(r.main_pollutant)
