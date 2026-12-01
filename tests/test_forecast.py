from __future__ import annotations

import numpy as np
import pandas as pd

from aire.forecast import backtest, build_features


def synthetic_daily(years=(2019, 2023), stations=(4, 8, 56), seed=0) -> pd.DataFrame:
    """AR(1) NO2 with a weekly cycle (lower at weekends), plus NO and O3."""
    rng = np.random.default_rng(seed)
    days = pd.date_range(f"{years[0]}-01-01", f"{years[1]}-12-31", freq="D")
    rows = []
    for s in stations:
        level = 30 + s / 4
        weekly = np.where(days.dayofweek >= 5, -8, 3)
        x = np.zeros(len(days))
        for i in range(1, len(days)):
            x[i] = 0.7 * x[i - 1] + rng.normal(0, 5)
        no2 = np.clip(level + weekly + x, 1, None)
        for pol, v in (("NO2", no2), ("NO", no2 * 0.5), ("O3", 80 - no2)):
            rows.append(pd.DataFrame({"station_code": s, "measured_on": days.date,
                                      "pollutant": pol, "value": v}))
    return pd.concat(rows, ignore_index=True)


def test_features_use_only_the_past_and_target_is_tomorrow():
    daily = synthetic_daily(years=(2022, 2022), stations=(8,))
    f = build_features(daily).set_index("date")
    no2 = daily[daily.pollutant == "NO2"].set_index(pd.to_datetime(
        daily[daily.pollutant == "NO2"].measured_on))["value"]
    d = pd.Timestamp("2022-03-10")
    assert f.loc[d, "target"] == no2[d + pd.Timedelta(days=1)]
    assert f.loc[d, "no2_t"] == no2[d]
    assert f.loc[d, "no2_t6"] == no2[d - pd.Timedelta(days=6)]
    # same weekday as the target day
    assert (d - pd.Timedelta(days=6)).dayofweek == (d + pd.Timedelta(days=1)).dayofweek


def test_gaps_stay_gaps():
    daily = synthetic_daily(years=(2022, 2022), stations=(8,))
    daily = daily[~((daily.pollutant == "NO2") & (daily.measured_on == pd.Timestamp("2022-05-01").date()))]
    f = build_features(daily).set_index("date")
    assert np.isnan(f.loc[pd.Timestamp("2022-05-01"), "no2_t"])
    assert np.isnan(f.loc[pd.Timestamp("2022-05-02"), "no2_t1"])


def test_model_beats_baselines_on_learnable_data():
    features = build_features(synthetic_daily())
    _, metrics = backtest(features, test_years=[2022, 2023])
    overall = metrics[metrics.test_year == "all"].set_index("model")["mae"]
    assert overall["lightgbm"] < overall["persistence"]
    assert overall["lightgbm"] < overall["seasonal_naive"]
