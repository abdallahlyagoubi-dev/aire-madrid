"""The ozone and particle forecasts: no peeking at the future, and an honest log."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from aire import forecast_all, live


def _daily(days: int = 60) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    dates = pd.date_range("2026-01-01", periods=days, freq="D")
    return pd.concat([pd.DataFrame({"station_code": s, "measured_on": dates, "pollutant": p,
                                    "value": 40 + 10 * rng.random(days)})
                      for s in (8, 24) for p in ("O3", "NO2", "NO")], ignore_index=True)


@pytest.mark.parametrize("horizon", [1, 2])
def test_the_target_is_the_right_day_and_the_inputs_never_see_it(horizon):
    d = _daily()
    f = forecast_all.build_features(d, "O3", horizon)
    day = pd.Timestamp("2026-02-10")
    row = f[(f.station_code == 8) & (f.date == day)].iloc[0]
    truth = d[(d.station_code == 8) & (d.pollutant == "O3")].set_index("measured_on").value
    assert row.t == truth[day] and row.t1 == truth[day - pd.Timedelta(days=1)]
    assert row.target == truth[day + pd.Timedelta(days=horizon)]
    changed = d.copy()
    changed.loc[changed.measured_on > day, "value"] = 999.0
    after = forecast_all.build_features(changed, "O3", horizon)
    after = after[(after.station_code == 8) & (after.date == day)].iloc[0]
    inputs = forecast_all.HISTORY + forecast_all.CALENDAR
    pd.testing.assert_series_equal(row[inputs], after[inputs], check_names=False)


def test_ozone_uses_the_8_hour_figure():
    m = pd.DataFrame({"station_code": [8, 8], "measured_on": ["2026-07-01"] * 2,
                      "pollutant": ["O3", "NO2"], "value": [70.0, 20.0]})
    o = pd.DataFrame({"station_code": [8], "measured_on": ["2026-07-01"], "value": [118.0]})
    t = forecast_all.daily_table(m, o).set_index("pollutant").value
    assert t["O3"] == 118.0 and t["NO2"] == 20.0


def test_ranges_hold_about_80_percent():
    rng = np.random.default_rng(1)
    pred = rng.uniform(20, 120, 4000)
    actual = pred + rng.normal(0, pred / 10)
    table = forecast_all.ranges(pred, actual)
    from aire.forecast import interval_for
    inside = [lo <= a <= hi for a, (lo, hi) in
              zip(actual, (interval_for(p, table) for p in pred), strict=True)]
    assert np.mean(inside) == pytest.approx(0.8, abs=0.02)


def test_the_log_keeps_each_pollutant_apart_and_scores_it_later(tmp_path):
    def issued(value: float) -> pd.DataFrame:
        return pd.DataFrame([{"pollutant": p, "issued_on": pd.Timestamp("2026-12-22"),
                              "based_on": pd.Timestamp("2026-12-21"), "horizon": 1,
                              "target_date": pd.Timestamp("2026-12-22"), "station_code": 8,
                              "forecast": value + i, "persistence": 50.0, "observed": np.nan}
                             for i, p in enumerate(("O3", "PM10"))])

    path = tmp_path / "log.csv"
    nothing = pd.DataFrame({"station_code": [8], "measured_on": [pd.Timestamp("2026-12-01")],
                            "pollutant": ["O3"], "value": [1.0]})
    live.update_log_all(path, issued(60), nothing).to_csv(path, index=False)
    measured = pd.DataFrame({"station_code": [8, 8], "measured_on": [pd.Timestamp("2026-12-22")] * 2,
                             "pollutant": ["O3", "PM10"], "value": [64.0, 12.0]})
    done = live.update_log_all(path, issued(60).iloc[0:0], measured).set_index("pollutant")
    assert done.observed.to_dict() == {"O3": 64.0, "PM10": 12.0}
    assert done.forecast.to_dict() == {"O3": 60.0, "PM10": 61.0}
