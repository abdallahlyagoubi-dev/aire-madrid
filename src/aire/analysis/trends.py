"""Long-run trends and compliance with EU and WHO standards."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from aire import config, viz

log = logging.getLogger(__name__)

TYPE_ORDER = ["urban traffic", "urban background", "suburban"]


def annual_by_type(con, pollutant: str = "NO2") -> pd.DataFrame:
    """Average of station annual means by station type (complete years only)."""
    return con.execute(
        """
        select year, station_type, round(avg(mean_value), 1) as mean_value,
               count(*) as n_stations
        from mart_annual_station
        where pollutant = ? and meets_data_capture
        group by year, station_type
        order by year, station_type
        """,
        [pollutant],
    ).df()


def compliance_summary(con) -> pd.DataFrame:
    """Per pollutant, year and standard: how many assessable stations pass."""
    return con.execute(
        """
        select pollutant, year, standard, metric, standard_label,
               count(*) filter (where is_assessable) as n_assessable,
               count(*) filter (where passes) as n_passing
        from mart_annual_compliance
        group by all
        order by pollutant, year, standard, metric
        """
    ).df()


def same_station_change(con, first: int, last: int, pollutant: str = "NO2") -> dict:
    """Network average in two years, over the stations with a complete record in both.

    Stations open, close and go offline, so averaging whatever reported each year would
    mix a change in pollution with a change in which stations are counted.
    """
    df = con.execute(
        """
        select year, station_code, mean_value from mart_annual_station
        where pollutant = ? and meets_data_capture and year in (?, ?)
        """,
        [pollutant, first, last],
    ).df()
    years_per_station = df.groupby("station_code").year.nunique()
    keep = years_per_station[years_per_station == len({first, last})].index
    means = df[df.station_code.isin(keep)].groupby("year").mean_value.mean().round(1)
    return {"n_stations": int(len(keep)), "first": float(means.get(first, float("nan"))),
            "last": float(means.get(last, float("nan")))}


def worst_stations(con, year: int, pollutant: str = "NO2", n: int = 3) -> list[dict]:
    return con.execute(
        """
        select station_name, station_type, mean_value
        from mart_annual_station
        where pollutant = ? and year = ? and meets_data_capture
        order by mean_value desc
        limit ?
        """,
        [pollutant, year, n],
    ).df().to_dict(orient="records")


def run(con, out_dir: Path | None = None) -> dict:
    out_dir = Path(out_dir or config.REPORTS_DIR)
    no2 = annual_by_type(con, "NO2")
    comp = compliance_summary(con)
    complete_years = sorted(no2["year"].unique())
    if not complete_years:
        raise ValueError("No station has a complete year of NO2 data yet")
    first, last = int(complete_years[0]), int(complete_years[-1])

    change = same_station_change(con, first, last)
    result = {
        "first_year": first,
        "last_year": last,
        "no2_same_stations_n": change["n_stations"],
        "no2_network_mean_first": change["first"],
        "no2_network_mean_last": change["last"],
        "no2_by_type": no2.to_dict(orient="records"),
        "worst_no2_stations_last_year": worst_stations(con, last),
        "compliance": comp.to_dict(orient="records"),
    }
    (out_dir / "trends.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    _plot_no2(no2, out_dir / "figures" / "no2_trend_by_station_type.png")
    return result


def _plot_no2(no2: pd.DataFrame, path: Path) -> None:
    fig, ax = viz.plt.subplots(figsize=(9, 4.4))
    for color, st in zip(viz.SERIES, TYPE_ORDER, strict=True):
        d = no2[no2.station_type == st]
        if d.empty:
            continue
        ax.plot(d.year, d.mean_value, color=color, marker="o", markersize=4, label=st.capitalize())
        last = d.iloc[-1]
        ax.annotate(f"{last.mean_value:.0f}", (last.year, last.mean_value), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8, color=viz.TEXT)
    viz.reference_line(ax, 40, "EU limit (40)")
    viz.reference_line(ax, 20, "EU 2030 (20)")
    viz.reference_line(ax, 10, "WHO (10)")
    ax.set_ylim(0, max(45, no2.mean_value.max() + 5))
    ax.set_title("Annual mean NO₂ by station type, Madrid (µg/m³)")
    ax.set_ylabel("µg/m³")
    years = sorted(int(y) for y in no2.year.unique())
    ax.set_xlim(years[0] - 0.6, years[-1] + 0.6)  # one year must not autoscale to a century
    ax.set_xticks(years if len(years) <= 12 else years[:: max(1, len(years) // 8)])
    ax.legend(loc="upper right", ncols=3)
    viz.save(fig, path)
