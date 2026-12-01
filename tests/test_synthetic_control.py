from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from aire.analysis.synthetic_control import fit_weights, placebo_in_space, synthetic_control

START = pd.Timestamp("2019-01-01")


def make_panel(effect: float = -6.0, seed: int = 0) -> pd.DataFrame:
    """Ten stations sharing a seasonal cycle and trend; 'T' is 0.6*A + 0.4*B (+ noise),
    and drops by `effect` from START onwards."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2015-01-01", "2020-02-01", freq="MS")
    t = np.arange(len(idx))
    season = 12 * np.cos(2 * np.pi * (idx.month - 1) / 12)
    panel = {}
    for i, name in enumerate("ABCDEFGHIJ"):
        level = 25 + 3 * i
        panel[name] = level + season * (1 + 0.05 * i) - 0.1 * t + rng.normal(0, 0.8, len(t))
    panel = pd.DataFrame(panel, index=idx)
    panel["T"] = 0.6 * panel["A"] + 0.4 * panel["B"] + rng.normal(0, 0.5, len(t))
    panel.loc[idx >= START, "T"] += effect
    return panel


def test_weights_are_a_convex_combination():
    rng = np.random.default_rng(1)
    donors = rng.normal(30, 5, size=(40, 6))
    y = donors @ np.array([0.5, 0.5, 0, 0, 0, 0])
    w = fit_weights(y, donors)
    assert w.min() >= 0
    assert w.sum() == pytest.approx(1)
    assert w[:2] == pytest.approx([0.5, 0.5], abs=1e-3)


def test_recovers_a_planted_effect():
    res = synthetic_control(make_panel(effect=-6), "T", START)
    assert res.mean_effect == pytest.approx(-6, abs=1)
    assert res.weights[["A", "B"]].sum() > 0.8
    assert res.pre_rmspe < 1.0


def test_no_effect_means_no_effect():
    res = synthetic_control(make_panel(effect=0), "T", START)
    assert abs(res.mean_effect) < 1


def test_placebo_test_flags_a_real_effect():
    panel = make_panel(effect=-8)
    donors = [c for c in panel.columns if c != "T"]
    placebo = placebo_in_space(panel, "T", START, donors)
    assert placebo.p_value <= 1 / 11 + 1e-9  # treated unit ranks first of 11


def test_missing_values_are_refused():
    panel = make_panel()
    panel.iloc[3, 0] = np.nan
    with pytest.raises(ValueError, match="missing"):
        synthetic_control(panel, "T", START)
