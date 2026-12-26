"""Every pollutant, every neighbourhood, every year: what the map shows beyond NO2.

Writes reports/pollutants.json:

* `tests`: the hidden-station test behind each pollutant's method, on single days and on
  whole years, with the methods that lost;
* `years`: per complete year, ozone as days above the EU's 120 µg/m³ target in each
  neighbourhood, PM10, PM2.5 and SO2 as the city's average, and `overall`: how many days of the
  year each neighbourhood spent at each level of the European index (aire.airindex).

The index is made for single days, not for a yearly average, so a year is rated by counting
its days. Every day since 2014 is estimated in every neighbourhood to do it.

The same estimates give data/published/mart_rating_daily.parquet: one row a day with the
rating most neighbourhoods had, what set it and the city averages. It is the city's
rating everywhere (the map's headline and the Today page count neighbourhoods the same way),
and what "ask the data" uses for "clean air".
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from aire import airindex, config, ozone
from aire.analysis import spread as sp

log = logging.getLogger(__name__)

MIN_DAYS_OZONE = 300  # days with a valid 8-hour maximum for a station's year to count
MIN_DAYS_RATED = 330  # rated days for a year to be shown
TEST_FROM, TEST_EVERY = "2024-01-01", 5  # the daily test: one day in five of recent years
RATING_TABLE = "mart_rating_daily"
# the city averages in that table; ozone is the highest 8-hour mean of the day
RATING_COLUMNS = {"NO2": "no2", "O3": "ozone_8h", "PM10": "pm10", "PM2.5": "pm25", "SO2": "so2"}
AVERAGED = ("PM10", "PM2.5", "SO2")  # one value for the city


def load_stations(con) -> pd.DataFrame:
    s = con.execute("select station_code, station_name, station_type, longitude, latitude "
                    "from dim_station").df()
    return s.assign(station_code=s.station_code.astype(int)).set_index("station_code")


def load_daily(con) -> dict[str, pd.DataFrame]:
    """pollutant -> table of days × stations. Ozone is the highest 8-hour mean of the day."""
    d = con.execute("select station_code, measured_on, pollutant, value from "
                    "fct_daily_measurement where pollutant in ('NO2', 'PM10', 'PM2.5', 'SO2')").df()
    d["measured_on"] = pd.to_datetime(d.measured_on)
    out = {p: g.pivot(index="measured_on", columns="station_code", values="value")
           for p, g in d.groupby("pollutant")}
    out["O3"] = ozone.load().pivot(index="measured_on", columns="station_code", values="value")
    for t in out.values():
        t.columns = t.columns.astype(int)
    return out


def readings_on(daily: dict[str, pd.DataFrame], day: pd.Timestamp) -> dict[str, pd.Series]:
    return {p: t.loc[day] for p, t in daily.items() if day in t.index}


def levels_of(estimates: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Overall level of each neighbourhood, and which pollutant sets it (as an index into
    airindex.POLLUTANTS)."""
    pos = np.full((len(airindex.POLLUTANTS), len(sp.areas().names)), -1.0)
    for i, p in enumerate(airindex.POLLUTANTS):
        if p in estimates:
            v = np.floor(np.broadcast_to(estimates[p], pos.shape[1:]) + 0.5)
            bands = np.array((0, *airindex.BANDS[p], 2 * airindex.BANDS[p][-1]), dtype=float)
            lvl = (v[:, None] > bands[None, 1:-1]).sum(axis=1)
            pos[i] = lvl + np.clip((v - bands[lvl]) / (bands[lvl + 1] - bands[lvl]), 0, 0.999)
    return np.floor(pos.max(axis=0)).astype(int), pos.argmax(axis=0)


def city_rating(level: np.ndarray, cause: np.ndarray) -> tuple[int, int]:
    """The rating most neighbourhoods have, and the pollutant that sets it in most of those.
    A tie goes to the worse rating."""
    n = np.bincount(level, minlength=len(airindex.LEVELS))
    top = len(n) - 1 - int(np.argmax(n[::-1]))
    return top, int(np.bincount(cause[level == top]).argmax())


def rate_days(daily: dict[str, pd.DataFrame],
              stations: pd.DataFrame) -> tuple[dict[int, dict], pd.DataFrame]:
    """(year -> {days rated, counts (neighbourhoods × 6 levels), causes (days above Fair set
    by each pollutant)}, one row per day for the whole city). A day counts when every pollutant
    but the optional ones could be estimated."""
    n_areas, n_pol = len(sp.areas().names), len(airindex.POLLUTANTS)
    needed = set(airindex.POLLUTANTS) - set(airindex.OPTIONAL)
    years: dict[int, dict] = {}
    rows = []
    for day in daily["NO2"].index:
        s = sp.spread(readings_on(daily, day), stations)
        if not needed <= set(s):
            continue
        level, cause = levels_of({p: r["estimate"] if "estimate" in r else np.array(r["city"])
                                  for p, r in s.items()})
        y = years.setdefault(day.year, {"days": 0, "counts": np.zeros((n_areas, 6), int),
                                        "causes": np.zeros((n_areas, n_pol), int)})
        y["days"] += 1
        y["counts"][np.arange(n_areas), level] += 1
        bad = level >= 2
        y["causes"][np.flatnonzero(bad), cause[bad]] += 1
        top, by = city_rating(level, cause)
        rows.append({"measured_on": day.date(), "year": day.year, "month": day.month,
                     "rating": airindex.LEVELS[top], "rating_level": top + 1,
                     "main_pollutant": airindex.POLLUTANTS[by],
                     "neighbourhoods_fair_or_better": int((level <= 1).sum()),
                     **{RATING_COLUMNS[p]: round(float(daily[p].loc[day].mean()), 1)
                        if p in s else None for p in airindex.POLLUTANTS}})
    return years, pd.DataFrame(rows)


def ozone_days(daily: pd.DataFrame, year: int) -> pd.Series:
    t = daily[daily.index.year == year]
    return (t > ozone.TARGET).sum().where(t.notna().sum() >= MIN_DAYS_OZONE).dropna()


def annual_means(con, pollutant: str, year: int) -> pd.Series:
    d = con.execute("select station_code, mean_value from mart_annual_station "
                    "where pollutant = ? and year = ? and meets_data_capture",
                    [pollutant, year]).df()
    return pd.Series(d.mean_value.to_numpy(dtype=float), index=d.station_code.astype(int))


def station_rows(values: pd.Series, stations: pd.DataFrame, digits: int = 1) -> list[dict]:
    s = stations.loc[[c for c in values.index if c in stations.index]]
    return [{"station_name": r.station_name, "station_type": r.station_type,
             "longitude": round(r.longitude, 4), "latitude": round(r.latitude, 4),
             "value": round(float(values[c]), digits)} for c, r in s.iterrows()]


def run(con, out_dir: Path | None = None, published: Path | None = None) -> dict:
    stations, daily = load_stations(con), load_daily(con)
    names = list(sp.areas().names)

    test_days = [d for d in daily["NO2"].index if d >= pd.Timestamp(TEST_FROM)][::TEST_EVERY]
    if not test_days:
        raise ValueError(f"no days since {TEST_FROM} to test the methods on")
    by_day = pd.concat([sp.hidden_errors(readings_on(daily, d), stations) for d in test_days])
    # finished years only: summer is ozone's season and winter NO2's, so eleven months can't
    # be compared with twelve
    last_day = daily["NO2"].index.max()
    complete = [int(y) for y, n in daily["NO2"].groupby(daily["NO2"].index.year).size().items()
                if n >= MIN_DAYS_RATED and last_day >= pd.Timestamp(year=y, month=12, day=31)]
    by_year = pd.concat([sp.hidden_errors(
        {"NO2": annual_means(con, "NO2", y), "O3": ozone_days(daily["O3"], y),
         **{p: annual_means(con, p, y) for p in AVERAGED}},
        stations, ozone="days_over") for y in complete])
    tests = {"day": {"days": len(test_days), "since": TEST_FROM, "scores": sp.summarise(by_day)},
             "year": {"years": complete, "scores": sp.summarise(by_year)}}

    rated, by_date = rate_days(daily, stations)
    published = Path(published or config.PUBLISHED_DIR)
    published.mkdir(parents=True, exist_ok=True)
    by_date.to_parquet(published / f"{RATING_TABLE}.parquet", index=False)
    years = {}
    for y in complete:
        no2, days_over = annual_means(con, "NO2", y), ozone_days(daily["O3"], y)
        s = sp.spread({"NO2": no2, "O3": days_over, **{p: annual_means(con, p, y) for p in AVERAGED}},
                      stations, ozone="days_over")
        out = {}
        if "O3" in s:
            here = stations.loc[days_over.index]
            out["O3"] = {"barrios": sp.barrio_rows(s["O3"]["estimate"], s["O3"]["half"], here, 0),
                         "stations": station_rows(days_over, stations, 0)}
        for p in AVERAGED:
            if p in s:
                values = annual_means(con, p, y)
                c, h = s[p]["city"], s[p]["half"]
                out[p] = {"city": round(c, 1), "low": round(max(c - h, 0), 1),
                          "high": round(c + h, 1), "stations": station_rows(values, stations)}
        r = rated.get(y)
        if r and r["days"] >= MIN_DAYS_RATED:
            out["overall"] = {"days": r["days"], "barrios": {
                n: {"levels": r["counts"][i].tolist(), "causes": r["causes"][i].tolist()}
                for i, n in enumerate(names)}}
        years[str(y)] = out

    result = {"levels": list(airindex.LEVELS), "pollutants": list(airindex.POLLUTANTS),
              "ozone_target": ozone.TARGET, "tests": tests, "years": years}
    out_dir = Path(out_dir or config.REPORTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "pollutants.json").write_text(json.dumps(result, ensure_ascii=False,
                                                        separators=(",", ":")) + "\n")
    for p, rows in tests["day"]["scores"].items():
        log.info("%s, hidden stations over %d days: %s", p, len(test_days),
                 ", ".join(f"{r['method']} {r['mae']}" for r in rows))
    return result
