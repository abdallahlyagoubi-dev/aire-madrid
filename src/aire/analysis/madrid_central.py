"""Did Madrid Central reduce NO2 inside the zone?

Design
------
* Outcome: monthly mean NO2 at Plaza del Carmen, the only station inside the zone.
* Treatment: Madrid Central, in force from 30 Nov 2018 (first full month: Dec 2018).
  Warning letters only until 15 Mar 2019, fines from 16 Mar 2019.
* Window: Jan 2015 to Feb 2020. It stops before the COVID lockdown, which cut traffic
  everywhere and would swamp any local effect.
* Control: a synthetic Plaza del Carmen, built from the other stations.

Checks
------
* Placebo in space: run the same method on every control station. The real gap should
  be unusual among them (permutation p-value).
* Placebo in time: pretend the scheme started a year early (Dec 2017), using only
  pre-scheme data. A good design finds nothing.
* Spillover: stations next to the zone might have *more* traffic (diverted cars) or
  *less* (fewer trips into the centre). Re-run without stations within 2.5 km.
* Difference-in-differences: a second estimator as a cross-check.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from aire import config, viz
from aire.analysis.synthetic_control import (
    SyntheticControlResult,
    placebo_in_space,
    synthetic_control,
)

log = logging.getLogger(__name__)

TREATED = str(config.PLAZA_DEL_CARMEN)
START = pd.Timestamp(config.MADRID_CENTRAL_START)
FINES = pd.Timestamp("2019-03-01")  # first full month with fines
WINDOW = (pd.Timestamp("2015-01-01"), pd.Timestamp("2020-02-01"))
PLACEBO_TIME_START = pd.Timestamp("2017-12-01")
SPILLOVER_KM = 2.5
MIN_MONTH_COVERAGE = 0.75
MAX_GAP_MONTHS = 2  # outages up to this long are interpolated; longer ones drop the station
GOOD_FIT_MAX_ERROR = 0.10  # pre-period RMSPE as a share of the station's mean level


@dataclass
class Summary:
    window: str
    n_pre_months: int
    n_post_months: int
    n_donors: int
    pre_rmspe: float
    mean_effect_ugm3: float
    mean_effect_pct: float
    effect_warning_phase_ugm3: float
    effect_fines_phase_ugm3: float
    placebo_p_value: float
    placebo_rank: int
    n_placebos: int
    placebo_in_time_effect_ugm3: float
    no_spillover_effect_ugm3: float
    no_spillover_effect_pct: float
    no_spillover_n_donors: int
    did_effect_pct: float
    pre_fit_error_pct: float
    good_pre_fit: bool
    months_interpolated_carmen: int
    months_interpolated_controls: int
    naive_carmen_change_pct: float
    naive_network_change_pct: float
    top_weights: dict
    deweathered_effect_ugm3: float | None = None
    deweathered_effect_pct: float | None = None
    deweathered_placebo_p_value: float | None = None


def fill_short_gaps(series: pd.Series, max_gap: int = MAX_GAP_MONTHS) -> tuple[pd.Series, int]:
    """Linearly interpolate runs of missing months no longer than `max_gap`.

    Monitoring stations have outages. Dropping a station for one bad month throws away
    years of good data, but inventing long stretches would be worse, so only short gaps
    between two real values are filled. Returns the series and the number of months filled.
    """
    missing = series.isna()
    run_id = (missing != missing.shift()).cumsum()
    run_length = missing.groupby(run_id).transform("sum")
    interpolated = series.interpolate(limit_area="inside")
    fill = missing & (run_length <= max_gap) & interpolated.notna()
    out = series.copy()
    out[fill] = interpolated[fill]
    return out, int(fill.sum())


def load_panel(con, window=WINDOW, min_coverage=MIN_MONTH_COVERAGE) -> pd.DataFrame:
    """Months x stations NO2 panel. Short outages are interpolated (see fill_short_gaps);
    stations still missing months are dropped, because synthetic control needs a balanced
    panel. The treated station must be complete. Months filled per station are kept in
    panel.attrs["filled"]."""
    df = con.execute(
        """
        select month_start, station_code, mean_value
        from mart_monthly_station
        where pollutant = 'NO2' and coverage >= ? and month_start between ? and ?
        """,
        [min_coverage, window[0].date(), window[1].date()],
    ).df()
    panel = df.pivot(index="month_start", columns="station_code", values="mean_value")
    return _balance(panel, window)


def load_deweathered_panel(path: Path | None = None, window=WINDOW) -> pd.DataFrame | None:
    """The same panel, built from weather-normalised monthly NO2 (see deweather.py).
    None if deweathering hasn't been run."""
    path = Path(path or config.REPORTS_DIR / "deweathered_station_monthly.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, parse_dates=["month_start"])
    df = df[(df.n_days >= MIN_MONTH_COVERAGE * df.month_start.dt.days_in_month)
            & df.month_start.between(window[0], window[1])]
    panel = df.pivot(index="month_start", columns="station_code", values="normalised")
    return _balance(panel, window)


def _balance(panel: pd.DataFrame, window) -> pd.DataFrame:
    panel.index = pd.to_datetime(panel.index)
    panel.columns = panel.columns.astype(str)
    expected = pd.date_range(window[0], window[1], freq="MS")
    panel = panel.reindex(expected)
    filled = {}
    for col in panel.columns:
        panel[col], filled[col] = fill_short_gaps(panel[col])
    if TREATED not in panel or panel[TREATED].isna().any():
        missing = panel.index[panel.get(TREATED, pd.Series(index=expected)).isna()]
        raise ValueError(f"Plaza del Carmen is missing months: {list(missing.strftime('%Y-%m'))}")
    complete = panel.columns[panel.notna().all()]
    dropped = sorted(set(panel.columns) - set(complete), key=int)
    if dropped:
        log.info("Dropping stations with long gaps: %s", dropped)
    panel = panel[complete].copy()
    panel.attrs["filled"] = {c: filled[c] for c in complete}
    return panel


def station_distances(con) -> pd.Series:
    d = con.execute("select station_code, km_to_plaza_del_carmen from dim_station").df()
    return d.set_index(d.station_code.astype(str))["km_to_plaza_del_carmen"]


def station_names(con) -> dict[str, str]:
    d = con.execute("select station_code, station_name from dim_station").df()
    return dict(zip(d.station_code.astype(str), d.station_name, strict=True))


def difference_in_differences(panel: pd.DataFrame, donors: list[str]) -> float:
    """Two-way fixed effects on log NO2: station and month effects + treated x post.

    Returns the effect in percent. With a single treated station, its standard error
    is not trustworthy, so only the point estimate is reported; inference comes from
    the placebo test.
    """
    long = (
        panel[[TREATED, *donors]]
        .rename_axis("month")
        .reset_index()
        .melt(id_vars="month", var_name="station", value_name="no2")
    )
    long["log_no2"] = np.log(long["no2"])
    long["treated_post"] = ((long.station == TREATED) & (long.month >= START)).astype(int)
    long["month"] = long["month"].dt.strftime("%Y-%m")
    fit = smf.ols("log_no2 ~ treated_post + C(station) + C(month)", data=long).fit()
    return float((np.exp(fit.params["treated_post"]) - 1) * 100)


def naive_changes(panel: pd.DataFrame, donors: list[str]) -> tuple[float, float]:
    """The before/after comparison a press release would make: the first 12 months of
    the scheme vs the 12 months before it, at Plaza del Carmen and across the controls."""
    post = panel.loc[START: START + pd.DateOffset(months=11)]
    before = panel.loc[START - pd.DateOffset(months=12): START - pd.DateOffset(months=1)]
    carmen = (post[TREATED].mean() / before[TREATED].mean() - 1) * 100
    network = (post[donors].mean(axis=1).mean() / before[donors].mean(axis=1).mean() - 1) * 100
    return float(carmen), float(network)


def run(con, out_dir: Path | None = None) -> Summary:
    out_dir = Path(out_dir or config.REPORTS_DIR)
    panel = load_panel(con)
    donors = [c for c in panel.columns if c != TREATED]
    names = station_names(con)

    main = synthetic_control(panel, TREATED, START, donors)
    gap = main.gap
    warning_phase = float(gap[(gap.index >= START) & (gap.index < FINES)].mean())
    fines_phase = float(gap[gap.index >= FINES].mean())

    placebos = placebo_in_space(panel, TREATED, START, donors)
    rank = int((placebos.placebo_ratios >= placebos.treated_ratio).sum()) + 1

    pre_only = panel.loc[: START - pd.DateOffset(months=1)]
    in_time = synthetic_control(pre_only, TREATED, PLACEBO_TIME_START, donors)

    dist = station_distances(con)
    far = [d for d in donors if dist.get(d, 0) > SPILLOVER_KM]
    no_spill = synthetic_control(panel, TREATED, START, far)

    did = difference_in_differences(panel, donors)
    naive_c, naive_n = naive_changes(panel, donors)
    pre_level = float(panel.loc[panel.index < START, TREATED].mean())
    fit_error = main.pre_rmspe / pre_level
    filled = panel.attrs.get("filled", {})

    # Robustness: the same study on weather-normalised NO2. The comparison stations share
    # the city's weather, so most of it already cancels; this checks what's left (wind
    # direction, for one, affects stations differently).
    deweathered = {}
    try:
        dw_panel = load_deweathered_panel()
    except ValueError as exc:
        log.info("No deweathered robustness check: %s", exc)
        dw_panel = None
    if dw_panel is not None:
        dw_donors = [c for c in dw_panel.columns if c != TREATED]
        dw_main = synthetic_control(dw_panel, TREATED, START, dw_donors)
        dw_placebos = placebo_in_space(dw_panel, TREATED, START, dw_donors)
        deweathered = {"deweathered_effect_ugm3": round(dw_main.mean_effect, 2),
                       "deweathered_effect_pct": round(dw_main.mean_effect_pct, 1),
                       "deweathered_placebo_p_value": round(dw_placebos.p_value, 3)}

    weights = main.weights[main.weights > 0.01].round(3)
    summary = Summary(
        window=f"{panel.index[0]:%Y-%m} to {panel.index[-1]:%Y-%m}",
        n_pre_months=int((panel.index < START).sum()),
        n_post_months=int((panel.index >= START).sum()),
        n_donors=len(donors),
        pre_rmspe=round(main.pre_rmspe, 2),
        mean_effect_ugm3=round(main.mean_effect, 2),
        mean_effect_pct=round(main.mean_effect_pct, 1),
        effect_warning_phase_ugm3=round(warning_phase, 2),
        effect_fines_phase_ugm3=round(fines_phase, 2),
        placebo_p_value=round(placebos.p_value, 3),
        placebo_rank=rank,
        n_placebos=len(donors),
        placebo_in_time_effect_ugm3=round(in_time.mean_effect, 2),
        no_spillover_effect_ugm3=round(no_spill.mean_effect, 2),
        no_spillover_effect_pct=round(no_spill.mean_effect_pct, 1),
        no_spillover_n_donors=len(far),
        did_effect_pct=round(did, 1),
        pre_fit_error_pct=round(fit_error * 100, 1),
        good_pre_fit=bool(fit_error <= GOOD_FIT_MAX_ERROR),
        months_interpolated_carmen=int(filled.get(TREATED, 0)),
        months_interpolated_controls=int(sum(v for k, v in filled.items() if k != TREATED)),
        naive_carmen_change_pct=round(naive_c, 1),
        naive_network_change_pct=round(naive_n, 1),
        top_weights={names.get(k, k): float(v) for k, v in weights.items()},
        **deweathered,
    )

    _plot_fit(main, out_dir / "figures" / "madrid_central_fit.png")
    _plot_placebos(main, placebos.placebo_gaps, out_dir / "figures" / "madrid_central_placebos.png")
    series = pd.DataFrame(
        {"actual": main.actual, "synthetic": main.synthetic, "gap": main.gap}
    ).round(2)
    series.index = series.index.strftime("%Y-%m")
    (out_dir / "madrid_central.json").write_text(
        json.dumps(
            {
                "summary": asdict(summary),
                "series": series.reset_index(names="month").to_dict(orient="records"),
                "placebo_ratios": {names.get(k, k): round(v, 2)
                                   for k, v in placebos.placebo_ratios.items()},
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    log.info("Madrid Central: %s", summary)
    return summary


def _plot_fit(res: SyntheticControlResult, path: Path) -> None:
    fig, ax = viz.plt.subplots(figsize=(9, 4.2))
    ax.plot(res.actual.index, res.actual, color=viz.SERIES[0], label="Plaza del Carmen (actual)")
    ax.plot(res.synthetic.index, res.synthetic, color=viz.SERIES[1],
            label="Synthetic Plaza del Carmen")
    viz.event_line(ax, START, "Madrid Central")
    viz.event_line(ax, FINES, "Fines")
    ax.set_title("Plaza del Carmen vs its synthetic control, monthly NO₂ (µg/m³)")
    ax.set_ylabel("µg/m³")
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper right", ncols=2)
    viz.save(fig, path)


def _plot_placebos(res: SyntheticControlResult, placebo_gaps: pd.DataFrame, path: Path) -> None:
    fig, ax = viz.plt.subplots(figsize=(9, 4.2))
    for col in placebo_gaps:
        ax.plot(placebo_gaps.index, placebo_gaps[col], color=viz.CONTEXT, linewidth=1)
    ax.plot([], [], color=viz.CONTEXT, linewidth=1, label="Control stations (placebo)")
    ax.plot(res.gap.index, res.gap, color=viz.SERIES[0], label="Plaza del Carmen")
    ax.axhline(0, color=viz.TEXT_SECONDARY, linewidth=0.8)
    viz.event_line(ax, START, "Madrid Central")
    ax.set_title("Gap between each station and its synthetic control (µg/m³)")
    ax.set_ylabel("actual − synthetic, µg/m³")
    ax.legend(loc="lower left")
    viz.save(fig, path)
