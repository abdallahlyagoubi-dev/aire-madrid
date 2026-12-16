"""Remove the effect of weather from NO2 ("deweathering").

Why: from one day to the next, Madrid's NO2 depends on the weather as much as on traffic.
On a still winter day under a low lid of cold air it piles up; wind and rain clear it. So
when NO2 changes between two years, part of the change can simply be the weather, and a
comparison that ignores it can credit (or blame) people for the sky.

Method (Grange et al. 2018; Grange & Carslaw 2019; the R package rmweather, used by
air-quality agencies):

1. Learn. For each station, and for the city-wide average, gradient-boosted trees learn
   daily NO2 from that day's weather (wind, the height of the mixed layer, temperature,
   humidity, rain, pressure, sunshine, cloud, and the previous day's wind and mixing
   height), the calendar (day of year, weekday, public holiday) and a trend term (the
   date itself).
2. Normalise. For each day, predict NO2 many times, keeping the date fixed but swapping
   in the weather and calendar of days drawn at random from the whole record. The average
   is what NO2 would have been on that date under typical weather. The same random days
   are used for every date and station, so differences between them are never noise
   from the draw.
3. Check. Each model is scored on whole months it never saw (cross-validation by month).
   The same is done without the weather inputs; the gain in explained variance is how
   much of the day-to-day variation weather accounts for.

Which weather mattered is measured with SHAP values (LightGBM computes them exactly for
trees): on a typical day, how far each input pushed the prediction away from average,
in µg/m³.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupKFold

from aire import config
from aire.forecast import holiday_calendar
from aire.weather import fill_mixing_height

log = logging.getLogger(__name__)

POLLUTANT = "NO2"
N_SAMPLES = 200
MIN_DAYS = 365
MIN_DAYS_PER_MONTH = 20  # a month counts in comparisons only with this many days
N_FOLDS = 5
SEED = 42
N_RERUNS = 9  # extra fits with other seeds, to show how stable the weather-free change is
SHORT_RECORD_DAYS = 3 * 365  # below this, the trend term can't separate change from an odd year
CITY = "city"

WEATHER = [
    "wind_speed_mean_ms", "wind_speed_max_ms", "wind_u_ms", "wind_v_ms",
    "boundary_layer_mean_m", "boundary_layer_min_m",
    "temperature_mean_c", "temperature_range_c", "humidity_mean_pct",
    "precipitation_mm", "pressure_mean_hpa", "radiation_mj_m2", "cloud_cover_mean_pct",
    "wind_speed_prev_ms", "boundary_layer_prev_m",
]
CALENDAR = ["doy", "weekday", "is_holiday"]
TREND = "trend"
FEATURES = WEATHER + CALENDAR + [TREND]
# Readable groups for "what moves NO2", in µg/m³ (SHAP values are added within a group).
GROUPS = {
    "Wind speed": ["wind_speed_mean_ms", "wind_speed_max_ms", "wind_speed_prev_ms"],
    "Mixing height": ["boundary_layer_mean_m", "boundary_layer_min_m", "boundary_layer_prev_m"],
    "Wind direction": ["wind_u_ms", "wind_v_ms"],
    "Temperature": ["temperature_mean_c", "temperature_range_c"],
    "Humidity, rain and cloud": ["humidity_mean_pct", "precipitation_mm", "cloud_cover_mean_pct"],
    "Sunshine": ["radiation_mj_m2"],
    "Air pressure": ["pressure_mean_hpa"],
    "Weekday and holidays": ["weekday", "is_holiday"],
    "Season": ["doy"],
    "Long-term trend": [TREND],
}
LGBM_PARAMS = dict(objective="regression", learning_rate=0.03, n_estimators=500, num_leaves=31,
                   min_child_samples=20, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                   reg_lambda=1.0, random_state=SEED, verbose=-1)


# --- Data ---------------------------------------------------------------------------------
def load_weather(con) -> pd.DataFrame:
    try:
        w = con.execute("select * from fct_weather_daily order by measured_on").df()
    except Exception as exc:  # noqa: BLE001 - duckdb raises CatalogException
        raise ValueError("no weather data: run `aire weather`, then `aire build`") from exc
    return w


def weather_features(w: pd.DataFrame) -> pd.DataFrame:
    """Daily weather plus calendar features, indexed by date."""
    w = w.copy()
    w["measured_on"] = pd.to_datetime(w["measured_on"])
    w = w.set_index("measured_on").sort_index().asfreq("D")
    w["temperature_range_c"] = w.temperature_max_c - w.temperature_min_c
    w = fill_mixing_height(w)  # ERA5 lacks it for Jan-Jun 2024; see aire.weather
    w["wind_speed_prev_ms"] = w.wind_speed_mean_ms.shift(1)
    w["boundary_layer_prev_m"] = w.boundary_layer_mean_m.shift(1)
    years = range(w.index.min().year, w.index.max().year + 1)
    holidays = holiday_calendar(years)
    w["doy"] = w.index.dayofyear
    w["weekday"] = w.index.dayofweek
    w["is_holiday"] = w.index.isin(holidays).astype(int)
    w[TREND] = (w.index - pd.Timestamp("2000-01-01")).days
    return w[FEATURES].dropna()


def load_targets(con) -> dict[str, pd.Series]:
    """Daily NO2 for each station, and the city-wide average."""
    st = con.execute(
        "select station_code, measured_on, value from fct_daily_measurement where pollutant = ?",
        [POLLUTANT]).df()
    city = con.execute(
        "select measured_on, mean_value from mart_city_daily where pollutant = ?",
        [POLLUTANT]).df()
    out = {CITY: city.set_index(pd.to_datetime(city.measured_on)).mean_value.sort_index()}
    for code, g in st.groupby("station_code"):
        out[str(code)] = g.set_index(pd.to_datetime(g.measured_on)).value.sort_index()
    return out


# --- Model --------------------------------------------------------------------------------
def _month_groups(index: pd.DatetimeIndex) -> np.ndarray:
    return (index.year * 100 + index.month).to_numpy()


def cross_validate(x: pd.DataFrame, y: pd.Series, features: list[str]) -> dict:
    """Score on whole held-out months, so neighbouring days can't leak into the test."""
    groups = _month_groups(x.index)
    n_folds = min(N_FOLDS, len(np.unique(groups)))
    pred = pd.Series(np.nan, index=y.index)
    for train, test in GroupKFold(n_splits=n_folds).split(x, y, groups):
        model = lgb.LGBMRegressor(**LGBM_PARAMS).fit(x.iloc[train][features], y.iloc[train])
        pred.iloc[test] = model.predict(x.iloc[test][features])
    return {"r2": float(r2_score(y, pred)), "mae": float(mean_absolute_error(y, pred))}


def fit(x: pd.DataFrame, y: pd.Series, seed: int = SEED) -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(**{**LGBM_PARAMS, "random_state": seed}).fit(x[FEATURES], y)


def draw_typical_days(weather: pd.DataFrame, n: int = N_SAMPLES, seed: int = SEED) -> pd.DataFrame:
    """Random days from the whole record: their weather and calendar stand in for 'typical'."""
    rng = np.random.default_rng(seed)
    rows = rng.integers(0, len(weather), size=n)
    return weather.iloc[rows][WEATHER + CALENDAR].reset_index(drop=True)


def normalise(model: lgb.LGBMRegressor, dates: pd.DatetimeIndex, typical: pd.DataFrame,
              chunk: int = 500) -> pd.Series:
    """NO2 on each date under typical weather: the trend term is the date's own; the
    weather and calendar come from the typical days; the predictions are averaged."""
    trend = (dates - pd.Timestamp("2000-01-01")).days.to_numpy()
    out = np.empty(len(dates))
    n = len(typical)
    base = pd.concat([typical] * chunk, ignore_index=True)
    for start in range(0, len(dates), chunk):
        t = trend[start:start + chunk]
        x = base.iloc[: len(t) * n].copy()
        x[TREND] = np.repeat(t, n)
        out[start:start + len(t)] = model.predict(x[FEATURES]).reshape(len(t), n).mean(axis=1)
    return pd.Series(out, index=dates)


def drivers(model: lgb.LGBMRegressor, x: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute SHAP value per readable group, in µg/m³: how far, on a typical day,
    that input moved the prediction away from the average."""
    contrib = model.predict(x[FEATURES], pred_contrib=True)[:, :-1]
    shap = pd.DataFrame(contrib, columns=FEATURES, index=x.index)
    rows = [{"driver": g, "ugm3": float(shap[cols].sum(axis=1).abs().mean()),
             "kind": ("weather" if set(cols) <= set(WEATHER) else
                      "trend" if cols == [TREND] else "calendar")}
            for g, cols in GROUPS.items()]
    return pd.DataFrame(rows).sort_values("ugm3", ascending=False)


def effect_curve(model: lgb.LGBMRegressor, x: pd.DataFrame, group: str, feature: str,
                 bins: int = 12) -> list[dict]:
    """How much higher or lower than average NO2 runs, across the range of one weather
    variable (the group's SHAP values, averaged in equal-count bins of the feature)."""
    contrib = model.predict(x[FEATURES], pred_contrib=True)[:, :-1]
    shap = pd.DataFrame(contrib, columns=FEATURES, index=x.index)[GROUPS[group]].sum(axis=1)
    q = pd.qcut(x[feature], bins, duplicates="drop")
    df = pd.DataFrame({"x": x[feature], "effect": shap, "bin": q})
    curve = df.groupby("bin", observed=True).agg(x=("x", "median"), effect=("effect", "mean"),
                                                  lo=("effect", lambda s: s.quantile(0.25)),
                                                  hi=("effect", lambda s: s.quantile(0.75)))
    return curve.round(2).to_dict(orient="records")


# --- Comparisons --------------------------------------------------------------------------
def monthly(observed: pd.Series, normalised: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"observed": observed, "normalised": normalised}).dropna()
    m = df.resample("MS").agg(["mean", "count"])
    out = pd.DataFrame({"observed": m[("observed", "mean")],
                        "normalised": m[("normalised", "mean")],
                        "n_days": m[("observed", "count")]})
    return out[out.n_days > 0]


def compare_years(month_table: pd.DataFrame) -> dict | None:
    """The latest year against the one before, over the calendar months both have in
    full, so a missing winter can't pass for cleaner air."""
    full = month_table[month_table.n_days >= MIN_DAYS_PER_MONTH]
    years = sorted(full.index.year.unique())
    if len(years) < 2:
        return None
    last, prev = years[-1], years[-2]
    months = (set(full[full.index.year == last].index.month)
              & set(full[full.index.year == prev].index.month))
    if not months:
        return None
    pick = full[full.index.month.isin(sorted(months))]
    a, b = pick[pick.index.year == prev], pick[pick.index.year == last]
    obs = (b.observed.mean() / a.observed.mean() - 1) * 100
    norm = (b.normalised.mean() / a.normalised.mean() - 1) * 100
    return {
        "from_year": int(prev), "to_year": int(last), "months": sorted(int(m) for m in months),
        "observed_from": round(float(a.observed.mean()), 1),
        "observed_to": round(float(b.observed.mean()), 1),
        "normalised_from": round(float(a.normalised.mean()), 1),
        "normalised_to": round(float(b.normalised.mean()), 1),
        "observed_change_pct": round(float(obs), 1),
        "normalised_change_pct": round(float(norm), 1),
        "weather_contribution_pts": round(float(obs - norm), 1),
    }


def compare_long_term(month_table: pd.DataFrame) -> dict | None:
    """The first full year against the last: every month present in both (with
    MIN_DAYS_PER_MONTH days), so the two annual averages describe whole years."""
    full = month_table[month_table.n_days >= MIN_DAYS_PER_MONTH]
    complete = sorted(y for y, g in full.groupby(full.index.year) if len(g) == 12)
    if len(complete) < 3:
        return None
    first, last = complete[0], complete[-1]
    a, b = full[full.index.year == first], full[full.index.year == last]
    obs = (b.observed.mean() / a.observed.mean() - 1) * 100
    norm = (b.normalised.mean() / a.normalised.mean() - 1) * 100
    return {
        "from_year": int(first), "to_year": int(last),
        "observed_from": round(float(a.observed.mean()), 1),
        "observed_to": round(float(b.observed.mean()), 1),
        "normalised_from": round(float(a.normalised.mean()), 1),
        "normalised_to": round(float(b.normalised.mean()), 1),
        "observed_change_pct": round(float(obs), 1),
        "normalised_change_pct": round(float(norm), 1),
    }


# --- Run ----------------------------------------------------------------------------------
def deweather_series(y: pd.Series, weather: pd.DataFrame, typical: pd.DataFrame,
                     *, score: bool = True, seed: int = SEED) -> dict:
    x = weather.join(y.rename("y"), how="inner").dropna()
    if len(x) < MIN_DAYS:
        raise ValueError(f"only {len(x)} days with both NO2 and weather (need {MIN_DAYS})")
    target = x.pop("y")
    model = fit(x, target, seed=seed)
    out = {"model": model, "x": x, "observed": target,
           "normalised": normalise(model, x.index, typical)}
    if score:
        full = cross_validate(x, target, FEATURES)
        no_weather = cross_validate(x, target, CALENDAR + [TREND])
        out["metrics"] = {"n_days": len(x), "r2": round(full["r2"], 3), "mae": round(full["mae"], 2),
                          "r2_without_weather": round(no_weather["r2"], 3),
                          "weather_share": round(full["r2"] - no_weather["r2"], 3)}
    return out


def run(con, out_dir: Path | None = None) -> dict:
    out_dir = Path(out_dir or config.REPORTS_DIR)
    weather = weather_features(load_weather(con))
    if len(weather) < MIN_DAYS:
        raise ValueError(f"only {len(weather)} days of weather (need {MIN_DAYS})")
    typical = draw_typical_days(weather)
    targets = load_targets(con)
    names = dict(con.execute("select cast(station_code as varchar), station_name from dim_station")
                 .fetchall())

    city_y = targets.pop(CITY)
    city = deweather_series(city_y, weather, typical)
    city_month = monthly(city["observed"], city["normalised"])
    comparison = compare_years(city_month)
    if comparison:
        # How much does the weather-free change move if the model and the typical days are
        # drawn again? A wide range means the data can't pin it down.
        changes = [comparison["normalised_change_pct"]]
        for k in range(1, N_RERUNS + 1):
            rerun = deweather_series(city_y, weather, draw_typical_days(weather, seed=SEED + k),
                                     score=False, seed=SEED + k)
            changes.append(compare_years(monthly(rerun["observed"], rerun["normalised"]))
                           ["normalised_change_pct"])
        comparison["normalised_change_range"] = [min(changes), max(changes)]
        comparison["n_runs"] = len(changes)

    stations, station_rows = [], []
    for code, y in targets.items():
        try:
            res = deweather_series(y, weather, typical, score=False)
        except ValueError as exc:
            log.info("Station %s skipped: %s", code, exc)
            continue
        m = monthly(res["observed"], res["normalised"])
        m["station_code"] = int(code)
        station_rows.append(m)
        stations.append({"station_code": int(code), "station_name": names.get(code, code),
                         "comparison": compare_years(m)})

    station_month = (pd.concat(station_rows).rename_axis("month_start").reset_index()
                     if station_rows else pd.DataFrame())
    if not station_month.empty:
        out_dir.mkdir(parents=True, exist_ok=True)
        station_month.round({"observed": 2, "normalised": 2}).to_csv(
            out_dir / "deweathered_station_monthly.csv", index=False)

    daily = pd.DataFrame({"observed": city["observed"], "normalised": city["normalised"]}).round(2)
    result = {
        "pollutant": POLLUTANT,
        "weather_source": "ERA5 reanalysis (Copernicus), via the Open-Meteo archive API",
        "period": [f"{city['x'].index.min():%Y-%m-%d}", f"{city['x'].index.max():%Y-%m-%d}"],
        "n_typical_days": N_SAMPLES,
        # "Typical weather" is drawn from every day with complete weather, not just the
        # years with air data: a longer record is a better picture of what's typical.
        "weather_pool": {"first": f"{weather.index.min():%Y-%m-%d}",
                         "last": f"{weather.index.max():%Y-%m-%d}", "n_days": len(weather),
                         "n_calendar_days": (weather.index.max() - weather.index.min()).days + 1},
        "city": {
            "metrics": city["metrics"],
            "comparison": comparison,
            "long_term": compare_long_term(city_month),
            "short_record": city["metrics"]["n_days"] < SHORT_RECORD_DAYS,
            "drivers": drivers(city["model"], city["x"]).round(2).to_dict(orient="records"),
            "wind_curve": effect_curve(city["model"], city["x"], "Wind speed", "wind_speed_mean_ms"),
            "mixing_curve": effect_curve(city["model"], city["x"], "Mixing height",
                                         "boundary_layer_mean_m"),
            "monthly": city_month.round(2).rename_axis("month").reset_index()
                .assign(month=lambda d: d.month.dt.strftime("%Y-%m")).to_dict(orient="records"),
            "daily": daily.rename_axis("day").reset_index()
                .assign(day=lambda d: d.day.dt.strftime("%Y-%m-%d")).to_dict(orient="records"),
        },
        "stations": stations,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "deweather.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    c = result["city"]["comparison"]
    log.info("Deweathering: city R² %.2f (%.2f without weather)%s", city["metrics"]["r2"],
             city["metrics"]["r2_without_weather"],
             f"; {c['from_year']}→{c['to_year']} observed {c['observed_change_pct']:+.1f}%, "
             f"weather-normalised {c['normalised_change_pct']:+.1f}%" if c else "")
    return result
