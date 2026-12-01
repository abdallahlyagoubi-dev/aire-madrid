"""A small, dependency-free synthetic control implementation.

Synthetic control (Abadie, Diamond & Hainmueller, 2010) builds a "synthetic" version of
a treated unit as a weighted average of untreated units, choosing weights that make it
track the treated unit as closely as possible *before* the intervention. After the
intervention, the gap between the real unit and its synthetic twin is the estimated
effect.

Why it suits Madrid Central: there is exactly one station inside the zone, so standard
regression inference (clustered standard errors) is unreliable. Synthetic control comes
with a natural inference method instead: pretend each control station was treated and
see whether the real gap stands out from those placebo gaps.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import nnls


@dataclass
class SyntheticControlResult:
    treated: str
    weights: pd.Series  # donor -> weight, sums to 1
    actual: pd.Series  # treated outcome, indexed by period
    synthetic: pd.Series  # weighted donors, same index
    pre_rmspe: float
    post_rmspe: float
    mean_effect: float  # mean post-period gap (actual - synthetic)
    mean_effect_pct: float  # mean gap relative to the synthetic post-period mean

    @property
    def gap(self) -> pd.Series:
        return self.actual - self.synthetic

    @property
    def rmspe_ratio(self) -> float:
        return self.post_rmspe / self.pre_rmspe if self.pre_rmspe > 0 else np.inf


def fit_weights(y_pre: np.ndarray, donors_pre: np.ndarray) -> np.ndarray:
    """Solve min ||y - D w||^2 subject to w >= 0 and sum(w) = 1.

    The constraints keep the synthetic unit an interpolation of real stations (no
    extrapolation, no negative weights), which is what makes it interpretable.

    Solved as non-negative least squares with the sum-to-one constraint added as one
    heavily weighted extra equation. That is deterministic and has no line search to
    fail, unlike a general-purpose optimiser (SLSQP failed on some placebo runs).
    """
    scale = float(np.abs(donors_pre).mean()) or 1.0
    d, y = donors_pre / scale, y_pre / scale
    penalty = 1e3 * np.sqrt(len(y))
    a = np.vstack([d, penalty * np.ones((1, d.shape[1]))])
    b = np.concatenate([y, [penalty]])
    w, _ = nnls(a, b, maxiter=50 * d.shape[1])
    if w.sum() <= 0:  # pragma: no cover - impossible with the penalty row
        raise RuntimeError("Synthetic control produced all-zero weights")
    return w / w.sum()


def synthetic_control(
    panel: pd.DataFrame, treated: str, treatment_start, donors: list[str] | None = None
) -> SyntheticControlResult:
    """Run synthetic control on a wide panel (rows = periods, columns = units)."""
    donors = [c for c in (donors or panel.columns) if c != treated]
    if panel[[treated, *donors]].isna().any().any():
        raise ValueError("Panel has missing values; drop or fill them before fitting")
    pre = panel.index < treatment_start
    post = ~pre
    if pre.sum() < 12 or post.sum() < 1:
        raise ValueError("Need at least 12 pre-treatment periods and 1 post period")

    y = panel[treated].to_numpy(float)
    d = panel[donors].to_numpy(float)
    w = fit_weights(y[pre], d[pre])
    synth = d @ w
    gap = y - synth

    synth_s = pd.Series(synth, index=panel.index, name="synthetic")
    return SyntheticControlResult(
        treated=treated,
        weights=pd.Series(w, index=donors, name="weight").sort_values(ascending=False),
        actual=panel[treated].rename("actual"),
        synthetic=synth_s,
        pre_rmspe=float(np.sqrt(np.mean(gap[pre] ** 2))),
        post_rmspe=float(np.sqrt(np.mean(gap[post] ** 2))),
        mean_effect=float(gap[post].mean()),
        mean_effect_pct=float(gap[post].mean() / synth[post].mean() * 100),
    )


@dataclass
class PlaceboResult:
    treated_ratio: float
    placebo_ratios: pd.Series  # donor -> post/pre RMSPE ratio when "treated"
    placebo_gaps: pd.DataFrame  # periods x donor
    p_value: float  # share of units whose ratio is at least the treated one's


def placebo_in_space(
    panel: pd.DataFrame, treated: str, treatment_start, donors: list[str]
) -> PlaceboResult:
    """Re-run the method pretending each donor was treated (the real treated unit is
    left out of every placebo's donor pool). If the real effect is genuine, its
    post/pre RMSPE ratio should be among the largest.
    """
    real = synthetic_control(panel, treated, treatment_start, donors)
    ratios, gaps = {}, {}
    for placebo in donors:
        pool = [d for d in donors if d != placebo]
        r = synthetic_control(panel, placebo, treatment_start, pool)
        ratios[placebo] = r.rmspe_ratio
        gaps[placebo] = r.gap
    ratios_s = pd.Series(ratios, name="rmspe_ratio").sort_values(ascending=False)
    # Rank-based permutation p-value, counting the treated unit itself.
    p = (1 + int((ratios_s >= real.rmspe_ratio).sum())) / (1 + len(ratios_s))
    return PlaceboResult(real.rmspe_ratio, ratios_s, pd.DataFrame(gaps), p)
