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

Limitation, stated up front: there is no weather forecast in the features. Wind and
atmospheric stability drive most day-to-day NO2 swings in Madrid, so this is a floor on
what a forecast could do, not a ceiling.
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


def build_features(daily: pd.DataFrame) -> pd.DataFrame:
    """One row per station and day t, with features known on t and the target at t+1."""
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
        f["target"] = no2.shift(-1)
        frames.append(f)

    df = pd.concat(frames).rename_axis("date").reset_index()
    target_date = df["date"] + pd.Timedelta(days=1)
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


def backtest(features: pd.DataFrame, test_years: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rolling-origin evaluation. Returns (predictions, metrics)."""
    usable = features.dropna(subset=["target"])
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
        p["test_year"] = year
        preds.append(p)

        pers_mae = float(np.abs(p["persistence"] - p["target"]).mean())
        for model in ("persistence", "seasonal_naive", "ridge", "lightgbm"):
            rows.append({"test_year": year, "model": model,
                         **_metrics(p["target"].to_numpy(), p[model].to_numpy(), pers_mae)})

    predictions = pd.concat(preds, ignore_index=True)
    pers_all = float(np.abs(predictions["persistence"] - predictions["target"]).mean())
    for model in ("persistence", "seasonal_naive", "ridge", "lightgbm"):
        rows.append({"test_year": "all", "model": model,
                     **_metrics(predictions["target"].to_numpy(), predictions[model].to_numpy(),
                                pers_all)})
    return predictions, pd.DataFrame(rows)


def feature_importance(features: pd.DataFrame) -> pd.Series:
    """Gain importance from a model trained on all available history."""
    usable = features.dropna(subset=["target"])
    model = lgb.LGBMRegressor(**LGBM_PARAMS, importance_type="gain")
    model.fit(usable[FEATURES], usable["target"], categorical_feature=CATEGORICAL_FEATURES)
    imp = pd.Series(model.feature_importances_, index=FEATURES)
    return (imp / imp.sum() * 100).sort_values(ascending=False).round(1)


def default_test_years(features: pd.DataFrame, n: int = 4) -> list[int]:
    """The last n complete calendar years in the data."""
    last = features["date"].max()
    last_complete = last.year if last.month == 12 and last.day == 31 else last.year - 1
    first = features["date"].min().year + 2  # keep at least two years of training data
    return [y for y in range(last_complete - n + 1, last_complete + 1) if y >= first]


def run(con, out_dir: Path | None = None, test_years: list[int] | None = None) -> pd.DataFrame:
    out_dir = Path(out_dir or config.REPORTS_DIR)
    features = build_features(load_daily(con))
    test_years = test_years or default_test_years(features)
    if not test_years:
        raise ValueError("Not enough history for a backtest (need 3+ years)")
    predictions, metrics = backtest(features, test_years)
    importance = feature_importance(features)

    overall = metrics[metrics.test_year == "all"].set_index("model")
    (out_dir / "forecast.json").write_text(
        json.dumps(
            {
                "test_years": test_years,
                "training_starts": str(features["date"].min().date()),
                "metrics": metrics.to_dict(orient="records"),
                "feature_importance_pct": importance.head(10).to_dict(),
            },
            indent=2,
        )
    )
    _plot_mae(overall, out_dir / "figures" / "forecast_mae.png")
    _plot_example(predictions, out_dir / "figures" / "forecast_example.png")
    log.info("Forecast backtest:\n%s", overall)
    return metrics


def _plot_mae(overall: pd.DataFrame, path: Path) -> None:
    labels = {"persistence": "Persistence\n(tomorrow = today)",
              "seasonal_naive": "Same weekday\nlast week",
              "ridge": "Ridge\nregression", "lightgbm": "LightGBM"}
    order = ["seasonal_naive", "persistence", "ridge", "lightgbm"]
    fig, ax = viz.plt.subplots(figsize=(7, 3.8))
    vals = overall.loc[order, "mae"]
    colors = [viz.CONTEXT, viz.CONTEXT, viz.CONTEXT, viz.SERIES[0]]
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
