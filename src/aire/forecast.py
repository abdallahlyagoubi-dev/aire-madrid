"""Next-day NO2 forecast for every station, judged against simple baselines.

The question a city air-quality team actually asks is "how bad will tomorrow be?",
because NO2 protocols (traffic restrictions) are announced the day before.

Rules this module follows:
* Only information available on day t is used to predict day t+1 (no leakage).
* The model must beat two baselines that cost nothing:
    - persistence: tomorrow = today
    - weekly seasonal naive: tomorrow = the same weekday last week
* Evaluation is a rolling-origin backtest: to score year Y, train on every year before
  Y only. That mimics how the model would have been used in practice.

Weather: wind and the height of the mixing layer drive most day-to-day NO2 swings in
Madrid, so the main model also sees the target day's weather. In the backtest that is
ERA5, the weather that happened, i.e. a perfect forecast; live (aire.live) it is ECMWF's
forecast, which is a little off. So the backtest is an upper bound on live skill, and
the live forecasts are logged and scored against what was then measured.

Two horizons: 1 (the day after the last complete day: "today" when issued just after
midnight) and 2 ("tomorrow"). The baseline for both is the last complete day.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import holidays
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from aire import config, viz

log = logging.getLogger(__name__)

EXCEEDANCE = 50.0  # EU 2030 daily limit for NO2, µg/m³
MADRID_CITY_HOLIDAYS = [(5, 15), (11, 9)]  # San Isidro, Almudena (not in regional calendars)

NUMERIC_FEATURES = [
    "no2_t", "no2_t1", "no2_t2", "no2_t6", "no2_t13", "no2_roll7", "no2_roll28",
    "no_t", "o3_t", "city_no2_t", "city_no2_t1", "city_no2_roll7",
    "target_dow", "target_month", "target_doy_sin", "target_doy_cos",
    "target_is_weekend", "target_is_holiday", "today_is_holiday",
]
CATEGORICAL_FEATURES = ["station_code"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

# Weather on the target day (w1_), on the last complete day (w0_), and the change.
WEATHER_TARGET = [
    "wind_speed_mean_ms", "wind_speed_max_ms", "wind_u_ms", "wind_v_ms",
    "boundary_layer_mean_m", "boundary_layer_min_m", "temperature_mean_c",
    "temperature_range_c", "humidity_mean_pct", "precipitation_mm", "pressure_mean_hpa",
    "radiation_mj_m2", "cloud_cover_mean_pct",
]
WEATHER_TODAY = ["wind_speed_mean_ms", "boundary_layer_mean_m", "precipitation_mm"]
WEATHER_FEATURES = ([f"w1_{c}" for c in WEATHER_TARGET] + [f"w0_{c}" for c in WEATHER_TODAY]
                    + ["w_wind_change", "w_blh_change"])
WEATHER_MODEL_FEATURES = FEATURES + WEATHER_FEATURES
INTERVAL_BINS = [20.0, 30.0, 40.0, 50.0, float("inf")]  # by forecast value: errors grow with it
INTERVAL = (0.10, 0.90)  # an 80% range

LGBM_PARAMS = dict(
    objective="regression",
    learning_rate=0.03,
    n_estimators=600,
    num_leaves=31,
    min_child_samples=40,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.8,
    reg_lambda=1.0,
    random_state=42,
    verbose=-1,
)


def load_daily(con) -> pd.DataFrame:
    return con.execute(
        """
        select station_code, measured_on, pollutant, value
        from fct_daily_measurement
        where pollutant in ('NO2', 'NO', 'O3')
        """
    ).df()


def holiday_calendar(years: range) -> set[pd.Timestamp]:
    days = {pd.Timestamp(d) for d in holidays.Spain(subdiv="MD", years=list(years))}
    days |= {pd.Timestamp(year=y, month=m, day=d) for y in years for m, d in MADRID_CITY_HOLIDAYS}
    return days


def build_features(daily: pd.DataFrame, horizon: int = 1) -> pd.DataFrame:
    """One row per station and day t, with features known on t and the target at t+horizon."""
    daily = daily.assign(measured_on=pd.to_datetime(daily["measured_on"]))
    wide = daily.pivot_table(
        index=["station_code", "measured_on"], columns="pollutant", values="value"
    )
    days = pd.date_range(daily.measured_on.min(), daily.measured_on.max(), freq="D")
    no2_stations = daily.loc[daily.pollutant == "NO2", "station_code"].unique()

    city = (
        daily[daily.pollutant == "NO2"].groupby("measured_on")["value"].mean().reindex(days)
    )
    hols = holiday_calendar(range(days[0].year, days[-1].year + 2))

    frames = []
    for station in sorted(no2_stations):
        s = wide.loc[station].reindex(days)  # gaps become NaN, so shifts stay calendar-true
        no2 = s["NO2"]
        f = pd.DataFrame(index=days)
        f["station_code"] = station
        f["no2_t"] = no2
        f["no2_t1"] = no2.shift(1)
        f["no2_t2"] = no2.shift(2)
        f["no2_t6"] = no2.shift(6)  # same weekday as the target day
        f["no2_t13"] = no2.shift(13)
        f["no2_roll7"] = no2.rolling(7, min_periods=4).mean()
        f["no2_roll28"] = no2.rolling(28, min_periods=14).mean()
        f["no_t"] = s.get("NO")
        f["o3_t"] = s.get("O3")
        f["city_no2_t"] = city
        f["city_no2_t1"] = city.shift(1)
        f["city_no2_roll7"] = city.rolling(7, min_periods=4).mean()
        f["target"] = no2.shift(-horizon)
        frames.append(f)

    df = pd.concat(frames).rename_axis("date").reset_index()
    target_date = df["date"] + pd.Timedelta(days=horizon)
    df["target_date"] = target_date
    df["target_dow"] = target_date.dt.dayofweek
    df["target_month"] = target_date.dt.month
    doy = target_date.dt.dayofyear
    df["target_doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    df["target_doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    df["target_is_weekend"] = (df["target_dow"] >= 5).astype(int)
    df["target_is_holiday"] = target_date.isin(hols).astype(int)
    df["today_is_holiday"] = df["date"].isin(hols).astype(int)
    df["station_code"] = df["station_code"].astype("category")
    return df


def prepare_weather(w: pd.DataFrame, fill: bool = True) -> pd.DataFrame:
    """fct_weather_daily rows (ERA5, or a forecast run through the same SQL), by date.
    `fill` estimates missing mixing heights from the other weather (see aire.weather);
    it needs a long record, so a few forecast days skip it."""
    from aire.weather import fill_mixing_height

    w = w.assign(measured_on=pd.to_datetime(w["measured_on"])).set_index("measured_on")
    w = w.sort_index()
    w["temperature_range_c"] = w["temperature_max_c"] - w["temperature_min_c"]
    return fill_mixing_height(w) if fill else w


def add_weather(features: pd.DataFrame, weather: pd.DataFrame) -> pd.DataFrame:
    """Join the target day's and the last complete day's weather onto the features."""
    target = weather[WEATHER_TARGET].add_prefix("w1_")
    today = weather[WEATHER_TODAY].add_prefix("w0_")
    out = (features.merge(target, left_on="target_date", right_index=True, how="left")
                   .merge(today, left_on="date", right_index=True, how="left"))
    out["w_wind_change"] = out["w1_wind_speed_mean_ms"] - out["w0_wind_speed_mean_ms"]
    out["w_blh_change"] = out["w1_boundary_layer_mean_m"] - out["w0_boundary_layer_mean_m"]
    return out


def fit_weather_model(features: pd.DataFrame, **params) -> lgb.LGBMRegressor:
    usable = features.dropna(subset=["target", "w1_wind_speed_mean_ms"])
    model = lgb.LGBMRegressor(**{**LGBM_PARAMS, **params})
    return model.fit(usable[WEATHER_MODEL_FEATURES], usable["target"],
                     categorical_feature=CATEGORICAL_FEATURES)


def interval_table(predicted: np.ndarray, actual: np.ndarray) -> list[dict]:
    """Backtest errors by forecast size: an 80% range to put around a live forecast."""
    rows, lower = [], -np.inf
    err = actual - predicted
    for upper in INTERVAL_BINS:
        in_bin = (predicted > lower) & (predicted <= upper)
        e = err[in_bin] if in_bin.sum() >= 50 else err  # thin bins borrow the overall spread
        rows.append({"upto": None if np.isinf(upper) else upper, "n": int(in_bin.sum()),
                     "low": round(float(np.quantile(e, INTERVAL[0])), 2),
                     "high": round(float(np.quantile(e, INTERVAL[1])), 2)})
        lower = upper
    return rows


def interval_for(value: float, table: list[dict]) -> tuple[float, float]:
    row = next(r for r in table if r["upto"] is None or value <= r["upto"])
    return max(0.0, float(value) + row["low"]), float(value) + row["high"]


def _ridge() -> object:
    pre = ColumnTransformer(
        [
            ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()),
             NUMERIC_FEATURES),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_FEATURES),
        ]
    )
    return make_pipeline(pre, Ridge(alpha=1.0))


def _metrics(y: np.ndarray, pred: np.ndarray, persistence_mae: float) -> dict:
    err = pred - y
    high = y > EXCEEDANCE
    actual_exc, pred_exc = high, pred > EXCEEDANCE
    tp = int((actual_exc & pred_exc).sum())
    return {
        "mae": round(float(np.abs(err).mean()), 2),
        "rmse": round(float(np.sqrt((err**2).mean())), 2),
        "skill_vs_persistence_pct": round((1 - np.abs(err).mean() / persistence_mae) * 100, 1),
        "mae_on_days_above_50": round(float(np.abs(err[high]).mean()), 2) if high.any() else None,
        "exceedance_recall": round(tp / actual_exc.sum(), 2) if actual_exc.any() else None,
        "exceedance_precision": round(tp / pred_exc.sum(), 2) if pred_exc.any() else None,
        "n": int(len(y)),
    }


def backtest(features: pd.DataFrame, test_years: list[int],
             weather: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rolling-origin evaluation of next-day forecasts. Returns (predictions, metrics)."""
    usable = features.dropna(subset=["target"])
    if weather is not None:
        usable = add_weather(usable, weather)
    models = ["persistence", "seasonal_naive", "ridge", "lightgbm"]
    if weather is not None:
        models.append("lightgbm_weather")
    preds, rows = [], []
    for year in test_years:
        train = usable[usable.target_date.dt.year < year]
        # Score every model on exactly the same rows: those where both baselines exist.
        test = usable[(usable.target_date.dt.year == year)].dropna(subset=["no2_t", "no2_t6"])
        if train.empty or test.empty:
            continue

        lgbm = lgb.LGBMRegressor(**LGBM_PARAMS)
        lgbm.fit(train[FEATURES], train["target"], categorical_feature=CATEGORICAL_FEATURES)
        ridge = _ridge().fit(train[FEATURES], train["target"])

        p = test[["station_code", "date", "target_date", "target"]].copy()
        p["persistence"] = test["no2_t"]
        p["seasonal_naive"] = test["no2_t6"]
        p["ridge"] = ridge.predict(test[FEATURES])
        p["lightgbm"] = lgbm.predict(test[FEATURES])
        if weather is not None:
            p["lightgbm_weather"] = fit_weather_model(train).predict(test[WEATHER_MODEL_FEATURES])
        p["test_year"] = year
        preds.append(p)
        rows += _score(p, models, year, horizon=1)

    predictions = pd.concat(preds, ignore_index=True)
    rows += _score(predictions, models, "all", horizon=1)
    return predictions, pd.DataFrame(rows)


def backtest_weather(features: pd.DataFrame, test_years: list[int],
                     horizon: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The weather model against persistence at any horizon (features already joined)."""
    usable = features.dropna(subset=["target"])
    preds, rows = [], []
    for year in test_years:
        train = usable[usable.target_date.dt.year < year]
        test = usable[(usable.target_date.dt.year == year)].dropna(subset=["no2_t"])
        if train.empty or test.empty:
            continue
        p = test[["station_code", "date", "target_date", "target"]].copy()
        p["persistence"] = test["no2_t"]
        p["lightgbm_weather"] = fit_weather_model(train).predict(test[WEATHER_MODEL_FEATURES])
        p["test_year"] = year
        preds.append(p)
        rows += _score(p, ["persistence", "lightgbm_weather"], year, horizon)
    predictions = pd.concat(preds, ignore_index=True)
    rows += _score(predictions, ["persistence", "lightgbm_weather"], "all", horizon)
    return predictions, pd.DataFrame(rows)


def _city_means(p: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    city = p.groupby("target_date")[["lightgbm_weather", "target"]].mean()
    return city["lightgbm_weather"].to_numpy(), city["target"].to_numpy()


def _score(p: pd.DataFrame, models: list[str], year, horizon: int) -> list[dict]:
    pers_mae = float(np.abs(p["persistence"] - p["target"]).mean())
    return [{"test_year": year, "horizon": horizon, "model": m,
             **_metrics(p["target"].to_numpy(), p[m].to_numpy(), pers_mae)} for m in models]


def feature_importance(features: pd.DataFrame, weather: pd.DataFrame | None = None) -> pd.Series:
    """Gain importance from a model trained on all available history."""
    usable = features.dropna(subset=["target"])
    names = FEATURES
    if weather is not None:
        usable = add_weather(usable, weather).dropna(subset=["w1_wind_speed_mean_ms"])
        names = WEATHER_MODEL_FEATURES
    model = lgb.LGBMRegressor(**LGBM_PARAMS, importance_type="gain")
    model.fit(usable[names], usable["target"], categorical_feature=CATEGORICAL_FEATURES)
    imp = pd.Series(model.feature_importances_, index=names)
    return (imp / imp.sum() * 100).sort_values(ascending=False).round(1)


def default_test_years(features: pd.DataFrame, n: int = 4) -> list[int]:
    """The last n complete calendar years in the data."""
    last = features["date"].max()
    last_complete = last.year if last.month == 12 and last.day == 31 else last.year - 1
    first = features["date"].min().year + 2  # keep at least two years of training data
    return [y for y in range(last_complete - n + 1, last_complete + 1) if y >= first]


def load_weather_daily(con) -> pd.DataFrame | None:
    try:
        return prepare_weather(con.execute("select * from fct_weather_daily").df())
    except Exception:  # noqa: BLE001 - no weather table: the forecast runs without weather
        return None


def run(con, out_dir: Path | None = None, test_years: list[int] | None = None) -> pd.DataFrame:
    out_dir = Path(out_dir or config.REPORTS_DIR)
    daily = load_daily(con)
    features = build_features(daily)
    weather = load_weather_daily(con)
    test_years = test_years or default_test_years(features)
    if not test_years:
        raise ValueError("Not enough history for a backtest (need 3+ years)")
    predictions, metrics = backtest(features, test_years, weather)
    report = {
        "test_years": test_years,
        "training_starts": str(features["date"].min().date()),
        "weather": weather is not None,
    }
    if weather is not None:
        preds2, metrics2 = backtest_weather(add_weather(build_features(daily, 2), weather),
                                            test_years, horizon=2)
        metrics = pd.concat([metrics, metrics2], ignore_index=True)
        recent1 = predictions[predictions.test_year.isin(test_years[-2:])]
        preds2 = preds2[preds2.test_year.isin(test_years[-2:])]
        # Ranges come from the two latest test years: closest to how the model runs now.
        report["intervals"] = {
            "1": interval_table(recent1.lightgbm_weather.to_numpy(), recent1.target.to_numpy()),
            "2": interval_table(preds2.lightgbm_weather.to_numpy(), preds2.target.to_numpy()),
        }
        # The city figure is an average of stations, so its errors partly cancel.
        report["city_intervals"] = {
            str(h): interval_table(*_city_means(p)) for h, p in ((1, recent1), (2, preds2))
        }
    importance = feature_importance(features, weather)
    report["metrics"] = metrics.to_dict(orient="records")
    report["feature_importance_pct"] = importance.head(12).to_dict()
    (out_dir / "forecast.json").write_text(json.dumps(report, indent=2))

    overall = metrics[(metrics.test_year == "all") & (metrics.horizon == 1)].set_index("model")
    _plot_mae(overall, out_dir / "figures" / "forecast_mae.png")
    _plot_example(predictions, out_dir / "figures" / "forecast_example.png")
    log.info("Forecast backtest:\n%s", overall)
    return metrics


def _plot_mae(overall: pd.DataFrame, path: Path) -> None:
    labels = {"persistence": "Persistence\n(tomorrow = today)",
              "seasonal_naive": "Same weekday\nlast week",
              "ridge": "Ridge\nregression", "lightgbm": "LightGBM",
              "lightgbm_weather": "LightGBM\n+ weather"}
    order = [m for m in ["seasonal_naive", "persistence", "ridge", "lightgbm", "lightgbm_weather"]
             if m in overall.index]
    fig, ax = viz.plt.subplots(figsize=(7.6, 3.8))
    vals = overall.loc[order, "mae"]
    colors = [viz.CONTEXT] * (len(order) - 1) + [viz.SERIES[0]]
    bars = ax.bar([labels[m] for m in order], vals, color=colors, width=0.6)
    ax.bar_label(bars, labels=[f"{v:.1f}" for v in vals], padding=3, fontsize=9,
                 color=viz.TEXT)
    ax.set_title("Next-day NO₂ forecast error, all stations (MAE, µg/m³, lower is better)")
    ax.set_ylabel("µg/m³")
    viz.save(fig, path)


def _plot_example(predictions: pd.DataFrame, path: Path, station: int = 56) -> None:
    """Three winter months at one traffic station, where errors matter most."""
    last_year = predictions["test_year"].max()
    p = predictions[(predictions.station_code == station) & (predictions.test_year == last_year)]
    if p.empty:
        return
    p = p[p.target_date.dt.month.isin([1, 2, 3])].sort_values("target_date")
    fig, ax = viz.plt.subplots(figsize=(9, 4))
    ax.plot(p.target_date, p.target, color=viz.TEXT, linewidth=1.6, label="Actual")
    ax.plot(p.target_date, p.lightgbm, color=viz.SERIES[0], label="LightGBM")
    ax.plot(p.target_date, p.persistence, color=viz.SERIES[1], linewidth=1.2,
            label="Persistence")
    viz.reference_line(ax, EXCEEDANCE, "EU 2030 daily limit")
    ax.set_title(f"Plaza Elíptica, Jan–Mar {last_year}: next-day NO₂ (µg/m³)")
    ax.set_ylabel("µg/m³")
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper right", ncols=3)
    viz.save(fig, path)
