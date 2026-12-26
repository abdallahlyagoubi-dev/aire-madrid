"""Sulphur dioxide (SO2): its hourly readings summed up per day, and its own forecast.

SO2 needs its own model. It has nearly gone from Madrid (about 3 µg/m³, where "Good" goes up
to 20), only a few stations still measure it, and it hardly moves from one day to the next,
so the recipe of the other pollutants (aire.forecast_all) does worse than "same as
yesterday". What beats it (see `compare`, scored in reports/forecast_all.json):

* the hourly readings. The city's daily files round SO2 to whole numbers, which is a third
  of its level; the hourly archive gives the exact mean and how the day ended;
* forecasting the change from yesterday instead of the level;
* learning from the last five years only, since the older years were several times higher;
* aiming at the typical error, so that a rare spike doesn't pull every quiet day up.

The table is written by `aire so2`, next to ozone's: closed years are read back, and only
the file that is republished every month is downloaded again.
"""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import HuberRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from aire import config, forecast, ozone

log = logging.getLogger(__name__)

NAME, CODE = "SO2", 1  # the city's code for it
TABLE = "fct_so2_daily"
MIN_HOURS = 18  # valid hours for a day to count, the city's own rule
YEARS = 5  # how far back the model learns from
HORIZONS = (1, 2)

# One day of hourly readings: the exact mean, how it ended, and its range.
DAY = ["value", "last3", "last6", "last12", "first12", "lowest", "highest", "median", "last"]
LEVELS = [*DAY, "d1", "d2", "avg3", "avg7", "avg28", "smooth"]
WEATHER = ["w1_wind_speed_mean_ms", "w1_boundary_layer_mean_m", "w1_temperature_mean_c",
           "w1_precipitation_mm", "w1_humidity_mean_pct", "w_wind_change", "w_blh_change",
           "w1_radiation_mj_m2", "w1_pressure_mean_hpa", "w0_boundary_layer_mean_m",
           "w0_wind_speed_mean_ms"]
CALENDAR = ["target_dow", "target_doy_sin", "target_doy_cos", "target_is_weekend",
            "target_is_holiday"]
FEATURES = LEVELS + WEATHER + CALENDAR
PARAMS = {**forecast.LGBM_PARAMS, "objective": "l1", "num_leaves": 15, "min_child_samples": 50,
          "learning_rate": 0.03, "n_estimators": 500}


# --- The daily table -------------------------------------------------------------------------
def daily(raw: pd.DataFrame) -> pd.DataFrame:
    """Hourly rows in the city's layout -> station_code, measured_on and the columns of DAY."""
    hours = ozone._hours_long(raw, CODE)
    v = hours[list(range(1, 25))].to_numpy(dtype=float)
    ok = (~np.isnan(v)).sum(axis=1) >= MIN_HOURS
    hours, v = hours[ok], v[ok]
    with warnings.catch_warnings():  # a stretch with no valid hour is expected
        warnings.simplefilter("ignore", RuntimeWarning)
        out = pd.DataFrame({
            "station_code": hours.station_code.to_numpy(dtype=int),
            "measured_on": pd.to_datetime(hours.day).to_numpy(),
            "value": np.nanmean(v, axis=1), "last3": np.nanmean(v[:, 21:], axis=1),
            "last6": np.nanmean(v[:, 18:], axis=1), "last12": np.nanmean(v[:, 12:], axis=1),
            "first12": np.nanmean(v[:, :12], axis=1), "lowest": np.nanmin(v, axis=1),
            "highest": np.nanmax(v, axis=1), "median": np.nanmedian(v, axis=1),
            "last": pd.DataFrame(v).ffill(axis=1)[23].to_numpy()}) if len(v) else \
            pd.DataFrame({"station_code": pd.Series(dtype=int),
                          "measured_on": pd.Series(dtype="datetime64[ns]"),
                          **{c: pd.Series(dtype=float) for c in DAY}})
    return (out.round({c: 3 for c in DAY}).sort_values(["station_code", "measured_on"])
            .reset_index(drop=True))


def table_path(published: Path | None = None) -> Path:
    return Path(published or config.PUBLISHED_DIR) / f"{TABLE}.parquet"


def load(published: Path | None = None) -> pd.DataFrame:
    d = pd.read_parquet(table_path(published))
    return d.assign(measured_on=pd.to_datetime(d.measured_on))


def update(*, force: bool = False) -> pd.DataFrame:
    """Download what's missing from the hourly archive and write the published table."""
    path = table_path()
    old = load() if path.exists() and not force else None
    have = set(old.measured_on.dt.year) if old is not None else set()
    frames = [old[old.measured_on.dt.year == year] if raw is None else daily(raw)
              for year, raw in ozone.archive(have)]
    out = (pd.concat(frames, ignore_index=True)
           .drop_duplicates(["station_code", "measured_on"], keep="last")
           .sort_values(["station_code", "measured_on"]).reset_index(drop=True))
    out["measured_on"] = pd.to_datetime(out.measured_on).dt.date
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(path, index=False)
    log.info("%s: %d station-days, %s to %s", path.name, len(out), out.measured_on.min(),
             out.measured_on.max())
    return out


def as_measurements(days: pd.DataFrame) -> pd.DataFrame:
    """The exact daily means in the shape of the other pollutants' measurements."""
    return days[["station_code", "measured_on", "value"]].assign(pollutant=NAME)


# --- The model -------------------------------------------------------------------------------
@dataclass(frozen=True)
class Model:
    booster: lgb.LGBMRegressor
    typical: float  # an average day in the years it learned from


def build_features(days: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """One row per station and day t: what is known at the end of t, and the mean of
    t + horizon. The weather is added by forecast.add_weather."""
    frames = []
    for code, g in days.groupby("station_code"):
        g = g.set_index("measured_on").sort_index()
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        v = g.value
        frames.append(g[DAY].assign(
            station_code=int(code), d1=v.shift(1), d2=v.shift(2),
            avg3=v.rolling(3, min_periods=2).mean(), avg7=v.rolling(7, min_periods=4).mean(),
            avg28=v.rolling(28, min_periods=14).mean(),
            smooth=v.ewm(halflife=1, min_periods=2).mean(), target=v.shift(-horizon)))
    if not frames:
        return pd.DataFrame(columns=["date", "station_code", "target", "target_date",
                                     *LEVELS, *CALENDAR])
    df = pd.concat(frames).rename_axis("date").reset_index()
    when = df.date + pd.Timedelta(days=horizon)
    holidays = forecast.holiday_calendar(range(when.min().year, when.max().year + 1))
    doy = when.dt.dayofyear
    return df.assign(target_date=when, target_dow=when.dt.dayofweek,
                     target_doy_sin=np.sin(2 * np.pi * doy / 365.25),
                     target_doy_cos=np.cos(2 * np.pi * doy / 365.25),
                     target_is_weekend=(when.dt.dayofweek >= 5).astype(int),
                     target_is_holiday=when.isin(holidays).astype(int))


def inputs(rows: pd.DataFrame, columns: list[str] = FEATURES) -> pd.DataFrame:
    """The model's inputs. Every level but the first is written as its distance from
    yesterday's mean: what matters is where SO2 is heading, not where a sensor sits."""
    x = rows[columns].copy()
    for c in columns:
        if c in LEVELS and c != "value":
            x[c] = rows[c].fillna(rows.value) - rows.value
    return x.astype(float)


def _recent(rows: pd.DataFrame) -> pd.DataFrame:
    rows = rows.dropna(subset=["target", "value", "w1_wind_speed_mean_ms"])
    return rows[rows.target_date > rows.target_date.max() - pd.DateOffset(years=YEARS)]


def fit(rows: pd.DataFrame, columns: list[str] = FEATURES) -> Model:
    r = _recent(rows)
    booster = lgb.LGBMRegressor(**PARAMS).fit(inputs(r, columns), r.target - r.value)
    return Model(booster, float(r.target.mean()))


def predict(model: Model, rows: pd.DataFrame, columns: list[str] = FEATURES) -> np.ndarray:
    change = model.booster.predict(inputs(rows, columns))
    return np.clip(rows.value.to_numpy() + change, 0, None)


def train(days: pd.DataFrame, weather: pd.DataFrame) -> dict[int, Model]:
    return {h: fit(forecast.add_weather(build_features(days, h), weather)) for h in HORIZONS}


def drivers(model: Model, rows: pd.DataFrame,
            groups: dict[str, list[str]]) -> tuple[float, list[dict]]:
    """(an average day, what moves today away from it), like the other pollutants'. The
    starting level counts under "Recent levels", since the model only forecasts a change."""
    c = pd.DataFrame(model.booster.predict(inputs(rows), pred_contrib=True),
                     columns=[*FEATURES, "_base"]).mean()
    out = [{"group": g, "ugm3": float(c[[x for x in cols if x in c.index]].sum())}
           for g, cols in groups.items() if g != "Recent levels"]
    start = float(rows.value.mean()) - model.typical + float(c[[*LEVELS, "_base"]].sum())
    out.append({"group": "Recent levels", "ugm3": start})
    out = [{**d, "ugm3": round(d["ugm3"], 1)} for d in out]
    return round(model.typical, 1), sorted(out, key=lambda d: -abs(d["ugm3"]))


# --- Tests on years it never saw ----------------------------------------------------------------
def _test_rows(days: pd.DataFrame, weather: pd.DataFrame, horizon: int) -> pd.DataFrame:
    rows = forecast.add_weather(build_features(days, horizon), weather)
    return rows.dropna(subset=["target", "value", "w1_wind_speed_mean_ms"])


def backtest(days: pd.DataFrame, weather: pd.DataFrame, years: list[int]) -> dict:
    """Each test year forecast by a model trained only on the years before it."""
    from aire.forecast_all import ranges

    out = {}
    for h in HORIZONS:
        rows = _test_rows(days, weather, h)
        parts = []
        for y in years:
            past, test = rows[rows.target_date.dt.year < y], rows[rows.target_date.dt.year == y]
            if len(past) and len(test):
                parts.append(test[["station_code", "target_date", "target", "value"]]
                             .assign(pred=predict(fit(past), test)))
        r = pd.concat(parts)
        city = r.groupby("target_date")[["pred", "target"]].mean()
        mae = float((r.pred - r.target).abs().mean())
        same = float((r.value - r.target).abs().mean())
        out[str(h)] = {"mae": round(mae, 2), "persistence_mae": round(same, 2),
                       "skill_pct": round((1 - mae / same) * 100, 1), "n": len(r),
                       "ranges": ranges(r.pred.to_numpy(), r.target.to_numpy()),
                       "city_ranges": ranges(city.pred.to_numpy(), city.target.to_numpy())}
        log.info("SO2, %d day(s) ahead: off by %.2f, same as yesterday %.2f", h, mae, same)
    return out


CHOSEN = "Its own model, from hourly readings"


def compare(days: pd.DataFrame, others: pd.DataFrame, weather: pd.DataFrame,
            choose: tuple[int, ...] = (2021, 2022, 2023, 2024), judge_from: int = 2025) -> dict:
    """Why this model: every candidate on the same station-days. The choice was made on the
    `choose` years; the later ones only judge it. `others` is forecast_all's daily table,
    for the recipe the other pollutants use."""
    from aire import forecast_all as shared

    no_hours = [c for c in FEATURES if c not in DAY[1:]]
    whole = as_measurements(days)  # as the city's daily files have it
    recipe_days = pd.concat([others[others.pollutant != NAME],
                             whole.assign(value=whole.value.round())])
    results = []
    for h in HORIZONS:
        rows = _test_rows(days, weather, h)
        recipe = forecast.add_weather(shared.build_features(recipe_days, NAME, h), weather)
        last = int(rows.target_date.dt.year.max())
        for y in [*choose, *range(judge_from, last + 1)]:
            past, test = rows[rows.target_date.dt.year < y], rows[rows.target_date.dt.year == y]
            near = _recent(past)
            linear = make_pipeline(StandardScaler(), HuberRegressor(epsilon=1.05, max_iter=1000)).fit(
                inputs(near).fillna(0), near.target - near.value)
            theirs = recipe[recipe.target_date.dt.year == y]
            booster = shared.fit(recipe[recipe.target_date.dt.year < y])
            theirs = theirs.assign(p=np.clip(booster.predict(theirs[shared.FEATURES]), 0, None),
                                   station_code=theirs.station_code.astype(int))
            by_key = theirs.set_index(["station_code", "target_date"]).p
            predictions = {
                "Same as yesterday": test.value.to_numpy(),
                "Average of the last week": test.avg7.fillna(test.value).to_numpy(),
                "The other pollutants' recipe": by_key.reindex(
                    pd.MultiIndex.from_frame(test[["station_code", "target_date"]])).to_numpy(),
                "A straight-line model": np.clip(
                    test.value + linear.predict(inputs(test).fillna(0)), 0, None).to_numpy(),
                "Its own model, without the hours": predict(fit(past, no_hours), test, no_hours),
                CHOSEN: predict(fit(past), test)}
            for name, p in predictions.items():
                results.append(pd.DataFrame({
                    "horizon": h, "part": "chosen_on" if y in choose else "judged_on", "model": name,
                    "error": np.abs(p - test.target.to_numpy())}))
    r = pd.concat(results).dropna()
    mae = r.groupby(["model", "part", "horizon"]).error.mean()
    models = [{"model": m, "chosen": m == CHOSEN,
               **{part: {str(h): round(float(mae[m, part, h]), 3) for h in HORIZONS}
                  for part in ("chosen_on", "judged_on")}} for m in mae.index.get_level_values(0).unique()]
    return {"chosen_on": list(choose), "judged_from": judge_from,
            "judged_to": str(days.measured_on.max().date()),
            "models": sorted(models, key=lambda m: m["judged_on"]["1"])}
