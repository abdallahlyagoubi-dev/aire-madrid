"""One row per neighbourhood and year: the map's yearly estimates as a table to query.

The map draws these figures from two reports: neighbourhoods.json (average NO2) and
pollutants.json (days at each level of the European index, and days of ozone above the EU's
120 µg/m³). "Ask the data" reads tables, so without this one it couldn't say which
neighbourhood had the cleanest air. Built from the same reports, it can't disagree with the
map. Complete years only, like the map.

`clean_rank` is there so that nobody has to work out which way to sort: 1 is the year's
cleanest neighbourhood (the most days of fair air or better, then the least NO2).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from aire import config

log = logging.getLogger(__name__)

TABLE = "mart_neighbourhood_year"


def table(no2: dict, pollutants: dict) -> pd.DataFrame:
    rows = []
    for year in sorted(set(no2["years"]) | set(pollutants["years"])):
        average = {b["name"]: b["estimate"] for b in no2["years"].get(year, {}).get("barrios", [])}
        here = pollutants["years"].get(year, {})
        ozone = {b["name"]: b["estimate"] for b in here.get("O3", {}).get("barrios", [])}
        rated = here.get("overall", {"days": None, "barrios": {}})
        for name in dict.fromkeys([*average, *rated["barrios"]]):
            levels = rated["barrios"].get(name, {}).get("levels")
            rows.append({
                "neighbourhood": name, "year": int(year),
                "fair_or_better_days": sum(levels[:2]) if levels else None,
                "days_rated": rated["days"] if levels else None,
                "no2_mean": average.get(name), "ozone_days_above_120": ozone.get(name)})
    whole = ["fair_or_better_days", "days_rated", "ozone_days_above_120"]
    d = pd.DataFrame(rows)
    best = d[d.fair_or_better_days.notna()].sort_values(
        ["year", "fair_or_better_days", "no2_mean"], ascending=[True, False, True])
    d["clean_rank"] = best.groupby("year").cumcount() + 1
    return d.astype({c: "Int32" for c in [*whole, "clean_rank"]} | {"year": "int32"})


def run(_con=None, out_dir: Path | None = None, published: Path | None = None) -> pd.DataFrame:
    out_dir = Path(out_dir or config.REPORTS_DIR)
    d = table(*(json.loads((out_dir / f"{name}.json").read_text())
                for name in ("neighbourhoods", "pollutants")))
    published = Path(published or config.PUBLISHED_DIR)
    published.mkdir(parents=True, exist_ok=True)
    d.to_parquet(published / f"{TABLE}.parquet", index=False)
    log.info("%s: %d neighbourhoods, %d to %d", TABLE, d.neighbourhood.nunique(), d.year.min(),
             d.year.max())
    return d
