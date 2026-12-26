"""Today's and tomorrow's ozone, PM10, PM2.5 and SO2 at every station that measures them.

The same recipe as the NO2 forecast (aire.forecast): a gradient-boosted model per horizon,
fed the station's recent levels, the calendar and the target day's weather, tested on years
it never saw against "same as yesterday". Two differences:

* ozone is forecast as the day's highest 8-hour mean, the figure its limits use;
* each pollutant also sees the station's NO2 and NO, which destroy ozone and travel with
  the particles from traffic.

Particles have a blind spot: Saharan dust arrives from outside the city and its weather, so
the model only sees it once the stations have.

SO2 is scored here with the others, but the shared recipe loses to "same as yesterday" on it,
so its model lives in aire.so2.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from aire import config, forecast, ozone, so2

log = logging.getLogger(__name__)

TARGETS = ("O3", "PM10", "PM2.5")  # forecast with the recipe below
ISSUED = (*TARGETS, so2.NAME)  # every pollutant forecast beside NO2
HORIZONS = (1, 2)
CALENDAR = ["target_dow", "target_month", "target_doy_sin", "target_doy_cos",
            "target_is_weekend", "target_is_holiday"]
HISTORY = ["t", "t1", "t2", "t6", "roll7", "roll28", "city_t", "city_t1", "city_roll7",
           "no2_t", "no_t"]
FEATURES = HISTORY + CALENDAR + ["station_code"] + forecast.WEATHER_FEATURES
MIN_BIN = 200  # backtest errors needed for a range of its own


def daily_table(measurements: pd.DataFrame, ozone_daily: pd.DataFrame) -> pd.DataFrame:
    """station_code, measured_on, pollutant, value for the targets and their helpers, with
    ozone's 24-hour mean replaced by its highest 8-hour mean."""
    keep = measurements[measurements.pollutant.isin(["NO2", "NO", "PM10", "PM2.5"])]
    o3 = ozone_daily.assign(pollutant="O3")
    out = pd.concat([keep[["station_code", "measured_on", "pollutant", "value"]],
                     o3[["station_code", "measured_on", "pollutant", "value"]]])
    return out.assign(measured_on=pd.to_datetime(out.measured_on),
                      station_code=out.station_code.astype(int))


def build_features(daily: pd.DataFrame, target: str, horizon: int) -> pd.DataFrame:
    """One row per station and day t: what is known on t, and the target at t + horizon."""
    wide = daily.pivot_table(index=["station_code", "measured_on"], columns="pollutant",
                             values="value")
    days = pd.date_range(daily.measured_on.min(), daily.measured_on.max(), freq="D")
    mine = daily[daily.pollutant == target]
    city = mine.groupby("measured_on").value.mean().reindex(days)
    frames = []
    for code in sorted(mine.station_code.unique()):
        s = wide.loc[code].reindex(days)
        v = s[target]
        frames.append(pd.DataFrame({
            "station_code": code, "t": v, "t1": v.shift(1), "t2": v.shift(2), "t6": v.shift(6),
            "roll7": v.rolling(7, min_periods=4).mean(),
            "roll28": v.rolling(28, min_periods=14).mean(),
            "city_t": city, "city_t1": city.shift(1),
            "city_roll7": city.rolling(7, min_periods=4).mean(),
            "no2_t": s.get("NO2"), "no_t": s.get("NO"), "target": v.shift(-horizon)}, index=days))
    df = pd.concat(frames).rename_axis("date").reset_index()
    when = df["date"] + pd.Timedelta(days=horizon)
    holidays = forecast.holiday_calendar(range(days[0].year, days[-1].year + 2))
    doy = when.dt.dayofyear
    return df.assign(
        target_date=when, target_dow=when.dt.dayofweek, target_month=when.dt.month,
        target_doy_sin=np.sin(2 * np.pi * doy / 365.25),
        target_doy_cos=np.cos(2 * np.pi * doy / 365.25),
        target_is_weekend=(when.dt.dayofweek >= 5).astype(int),
        target_is_holiday=when.isin(holidays).astype(int),
        station_code=df["station_code"].astype("category"))


def fit(features: pd.DataFrame) -> lgb.LGBMRegressor:
    usable = features.dropna(subset=["target", "w1_wind_speed_mean_ms"])
    model = lgb.LGBMRegressor(**forecast.LGBM_PARAMS)
    return model.fit(usable[FEATURES], usable["target"], categorical_feature=["station_code"])


def train(daily: pd.DataFrame, weather: pd.DataFrame) -> dict[str, dict[int, object]]:
    return {p: {h: fit(forecast.add_weather(build_features(daily, p, h), weather))
                for h in HORIZONS} for p in TARGETS}


def ranges(predicted: np.ndarray, actual: np.ndarray) -> list[dict]:
    """An 80% range by size of forecast, from the backtest's errors: four equal groups."""
    edges = [*np.quantile(predicted, [0.25, 0.5, 0.75]), np.inf]
    err, rows, lower = actual - predicted, [], -np.inf
    for upper in edges:
        inside = (predicted > lower) & (predicted <= upper)
        e = err[inside] if inside.sum() >= MIN_BIN else err
        rows.append({"upto": None if np.isinf(upper) else round(float(upper), 1),
                     "low": round(float(np.quantile(e, forecast.INTERVAL[0])), 2),
                     "high": round(float(np.quantile(e, forecast.INTERVAL[1])), 2)})
        lower = upper
    return rows


def backtest(daily: pd.DataFrame, weather: pd.DataFrame, years: list[int]) -> dict:
    """Each test year predicted by a model trained only on the years before it."""
    out = {}
    for p in TARGETS:
        out[p] = {}
        for h in HORIZONS:
            feats = forecast.add_weather(build_features(daily, p, h), weather)
            usable = feats.dropna(subset=["target", "t", "w1_wind_speed_mean_ms"])
            parts = []
            for y in years:
                past = usable[usable.target_date.dt.year < y]
                test = usable[usable.target_date.dt.year == y]
                if past.empty or test.empty:
                    continue
                parts.append(test[["station_code", "target_date", "target", "t"]]
                             .assign(pred=np.clip(fit(past).predict(test[FEATURES]), 0, None)))
            r = pd.concat(parts)
            city = r.groupby("target_date")[["pred", "target"]].mean()
            mae = float((r.pred - r.target).abs().mean())
            same = float((r.t - r.target).abs().mean())
            out[p][str(h)] = {"mae": round(mae, 2), "persistence_mae": round(same, 2),
                              "skill_pct": round((1 - mae / same) * 100, 1), "n": len(r),
                              "ranges": ranges(r.pred.to_numpy(), r.target.to_numpy()),
                              "city_ranges": ranges(city.pred.to_numpy(), city.target.to_numpy())}
            log.info("%s, %d day(s) ahead: off by %.2f, same as yesterday %.2f", p, h, mae, same)
    return out


def run(con, out_dir: Path | None = None, years: list[int] | None = None) -> dict:
    weather = forecast.load_weather_daily(con)
    if weather is None:
        raise ValueError("no weather table: run `aire weather` and `aire build`")
    m = con.execute("select station_code, measured_on, pollutant, value from "
                    "fct_daily_measurement where pollutant in ('NO2', 'NO', 'PM10', 'PM2.5')").df()
    daily = daily_table(m, ozone.load())
    if years is None:
        last = daily.measured_on.max()
        last_full = last.year if (last.month, last.day) == (12, 31) else last.year - 1
        years = list(range(last_full - 2, last_full + 1))
    report = {"test_years": years, "ozone": "highest 8-hour mean of the day",
              "pollutants": backtest(daily, weather, years)}
    if so2.table_path().exists():
        hours = so2.load()
        report["pollutants"][so2.NAME] = so2.backtest(hours, weather, years)
        report["so2_models"] = so2.compare(hours, daily, weather)
    (Path(out_dir or config.REPORTS_DIR) / "forecast_all.json").write_text(
        json.dumps(report, indent=1) + "\n")
    return report
