"""Today's and tomorrow's NO2 at every station: the live forecast.

Runs every night just after midnight, Madrid time, on GitHub Actions:

1. The city's real-time feed holds the last 31 days, hourly, for every station. It gives
   yesterday (the last complete day) and the recent history the model reads; days the
   official daily files already cover are taken from those instead.
2. ECMWF's forecast, via Open-Meteo, gives the weather for yesterday, today and tomorrow.
   It is turned into daily values by the very SQL that builds fct_weather_daily from
   ERA5, so the model sees the same quantities it was trained on. ECMWF is asked for by
   name: ERA5 comes from ECMWF too, and mixing height is defined differently by other
   weather models.
3. Two models (today = 1 day ahead of yesterday, tomorrow = 2 days) are trained on every
   published day with its ERA5 weather, then fed the forecast weather.
4. reports/live_forecast.json holds the forecast, its 80% ranges (from the backtest), the
   weather, and what drives the number. reports/forecast_log.csv keeps every forecast
   issued and scores it once the day has been measured: the live track record, with the
   real forecast's errors in it, which the backtest (perfect weather) can't show.
5. Ozone, PM10 and PM2.5 get the same treatment from their own models (aire.forecast_all):
   they go under each day's "pollutants", with their own drivers (the page explains whichever
   pollutant sets the day's rating) and their own log, forecast_log_all.csv.
6. When the city's feed is down the forecast goes on from the last readings that arrived, kept
   in reports/recent_readings.csv: the models are trained to look as many days ahead as it
   takes to reach today. The newest weather does most of the work, so a week-old start costs
   little (the backtest's horizon 7 in forecast.json says how much). Nothing but the stations'
   own readings ever goes into the models.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import re
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import numpy as np
import pandas as pd
import requests

from aire import config, forecast, forecast_all, gapfill, ozone, weather
from aire import now as now_feed
from aire.geo import ORIGIN

log = logging.getLogger(__name__)

FEED_URL = now_feed.FEED_URL
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_MODEL = "ecmwf_ifs"
MADRID = ZoneInfo("Europe/Madrid")
POLLUTANTS = {8: "NO2", 7: "NO", 14: "O3", 10: "PM10", 9: "PM2.5"}  # the city's codes
MIN_STATIONS = 15  # a day counts as measured when this many stations have a valid NO2 mean
HISTORY_DAYS = 60  # recent days needed to build the model's inputs (it reads up to 28 back)
MAX_DAYS_WITHOUT = 14  # the longest the forecast goes on without readings: as far as it was tested
OZONE_8H = "O3_8h"  # ozone's highest 8-hour mean, kept beside its 24-hour mean ("O3")
READINGS = "recent_readings.csv"
EU_DAILY_LIMIT = forecast.EXCEEDANCE
LOG_COLUMNS = ["issued_on", "based_on", "target_date", "horizon", "station_code",
               "forecast", "persistence", "observed"]

# What moves the number, in words. SHAP contributions are added within a group.
DRIVER_GROUPS = {
    "Recent NO₂": ["no2_t", "no2_t1", "no2_t2", "no2_t6", "no2_t13", "no2_roll7", "no2_roll28",
                   "no_t", "o3_t", "city_no2_t", "city_no2_t1", "city_no2_roll7"],
    "Wind": ["w1_wind_speed_mean_ms", "w1_wind_speed_max_ms", "w1_wind_u_ms", "w1_wind_v_ms",
             "w0_wind_speed_mean_ms", "w_wind_change"],
    "Mixing height": ["w1_boundary_layer_mean_m", "w1_boundary_layer_min_m",
                      "w0_boundary_layer_mean_m", "w_blh_change"],
    "Temperature and sun": ["w1_temperature_mean_c", "w1_temperature_range_c",
                            "w1_radiation_mj_m2"],
    "Rain, cloud and humidity": ["w1_precipitation_mm", "w0_precipitation_mm",
                                 "w1_cloud_cover_mean_pct", "w1_humidity_mean_pct"],
    "Air pressure": ["w1_pressure_mean_hpa"],
    "Day of the week": ["target_dow", "target_is_weekend", "target_is_holiday",
                        "today_is_holiday"],
    "Season": ["target_month", "target_doy_sin", "target_doy_cos"],
    "Station": ["station_code"],
}
# The same for the other pollutants' models, which name their own history and calendar.
_WEATHER_GROUPS = ("Wind", "Mixing height", "Temperature and sun", "Rain, cloud and humidity",
                   "Air pressure")
DRIVER_GROUPS_ALL = {
    "Recent levels": forecast_all.HISTORY,
    **{g: DRIVER_GROUPS[g] for g in _WEATHER_GROUPS},
    "Day of the week": ["target_dow", "target_is_weekend", "target_is_holiday"],
    "Season": ["target_month", "target_doy_sin", "target_doy_cos"],
    "Station": ["station_code"],
}


# --- Fetching ------------------------------------------------------------------------------
def _get(url: str, params: dict | None = None, retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            resp = requests.get(url, params=params, timeout=90,
                                headers={"User-Agent": weather.USER_AGENT})
            if resp.status_code < 500 and resp.status_code != 429:
                resp.raise_for_status()
                return resp.content.decode("utf-8-sig")
        except (requests.Timeout, requests.ConnectionError):
            if attempt == retries - 1:
                raise
        time.sleep(10 * (attempt + 1))
    resp.raise_for_status()
    raise RuntimeError(f"{url} kept failing")


def fetch_feed() -> str:
    return _get(FEED_URL)


def fetch_weather_forecast(past_days: int = 3) -> str:
    return _get(FORECAST_URL, {
        "latitude": ORIGIN[1], "longitude": ORIGIN[0], "hourly": ",".join(weather.HOURLY),
        "models": FORECAST_MODEL, "timezone": "Europe/Madrid", "wind_speed_unit": "ms",
        "past_days": past_days, "forecast_days": 3, "format": "csv",
    })


# --- Parsing -------------------------------------------------------------------------------
def feed_daily(text: str) -> pd.DataFrame:
    """Daily means from the real-time feed, by the city's own rule: a day is valid with
    at least 18 valid hours. Columns: station_code, measured_on, pollutant, value."""
    hourly = gapfill.read_hourly(text.encode("utf-8"))
    hourly = hourly[hourly.MAGNITUD.isin(POLLUTANTS)]
    daily = gapfill.daily_from_hourly(hourly, decimals={})
    daily = daily[daily.validation_flag == "V"]
    return pd.DataFrame({
        "station_code": daily.station_code.astype(int),
        "measured_on": pd.to_datetime(daily.measured_on),
        "pollutant": daily.magnitude_code.map(POLLUTANTS),
        "value": daily.value.astype(float),
    }).reset_index(drop=True)


def city_readings(text: str) -> pd.DataFrame:
    """Everything the models read from the feed: each pollutant's daily mean, and ozone's
    highest 8-hour mean under a name of its own."""
    raw = pd.read_csv(io.StringIO(text), sep=";", dtype=str)
    eight = ozone.daily_max8h(raw).assign(pollutant=OZONE_8H)
    return pd.concat([feed_daily(text), eight], ignore_index=True)[
        ["station_code", "measured_on", "pollutant", "value"]]


def recent_readings(feed_text: str | None, path: Path, today: dt.date) -> tuple[pd.DataFrame, bool]:
    """(the stations' recent days, whether the city's feed answered). What the feed no longer
    has, or can't give because it is down, comes from the copy kept by earlier runs."""
    kept = pd.read_csv(path, parse_dates=["measured_on"]) if path.exists() else None
    try:
        fresh = city_readings(feed_text if feed_text is not None else fetch_feed())
        last_complete_day(fresh, today)
    except (requests.RequestException, ValueError, KeyError) as exc:  # down, or not a feed at all
        if kept is None:
            raise
        log.warning("the city's feed can't be read (%s): going on from the readings up to %s",
                    str(exc)[:160], kept.measured_on.max().date())
        return kept, False
    fresh = fresh[fresh.measured_on < pd.Timestamp(today)]  # today isn't over
    if kept is not None:
        fresh = pd.concat([fresh, kept[~kept.measured_on.isin(fresh.measured_on)]], ignore_index=True)
    first = pd.Timestamp(today) - pd.Timedelta(days=HISTORY_DAYS)
    return (fresh[fresh.measured_on >= first]
            .sort_values(["measured_on", "pollutant", "station_code"]).reset_index(drop=True)), True


def last_complete_day(feed: pd.DataFrame, today: dt.date) -> pd.Timestamp:
    no2 = feed[(feed.pollutant == "NO2") & (feed.measured_on < pd.Timestamp(today))]
    counts = no2.groupby("measured_on").station_code.nunique()
    complete = counts[counts >= MIN_STATIONS]
    if complete.empty:
        raise ValueError("the real-time feed has no complete day before today")
    return complete.index.max()


def _weather_sql() -> str:
    sql = (config.REPO_ROOT / "warehouse" / "models" / "marts" / "fct_weather_daily.sql").read_text()
    sql = re.sub(r"\{\{\s*config\(.*?\)\s*\}\}", "", sql, flags=re.DOTALL)
    return re.sub(r"\{\{\s*ref\('stg_weather_hourly'\)\s*\}\}", "stg", sql)


def weather_daily_from_hourly(hourly: pd.DataFrame) -> pd.DataFrame:
    """Hourly Open-Meteo rows -> fct_weather_daily rows, through the warehouse's own SQL."""
    stg = pd.DataFrame({
        "observed_at": hourly.observed_at,
        "observed_on": hourly.observed_at.dt.date,
        "temperature_c": hourly.temperature_2m,
        "humidity_pct": hourly.relative_humidity_2m,
        "precipitation_mm": hourly.precipitation,
        "pressure_hpa": hourly.surface_pressure,
        "cloud_cover_pct": hourly.cloud_cover,
        "wind_speed_ms": hourly.wind_speed_10m,
        "wind_direction_deg": hourly.wind_direction_10m,
        "radiation_wm2": hourly.shortwave_radiation,
        "boundary_layer_m": hourly.boundary_layer_height,
    })
    con = duckdb.connect()
    con.register("stg", stg)
    daily = con.execute(_weather_sql()).df()
    return daily[daily.n_hours >= 23].sort_values("measured_on").reset_index(drop=True)


def weather_forecast_daily(text: str) -> pd.DataFrame:
    return forecast.prepare_weather(weather_daily_from_hourly(weather.parse_csv(text)), fill=False)


# --- History -------------------------------------------------------------------------------
def official_daily(published: Path | None = None) -> pd.DataFrame:
    path = Path(published or config.PUBLISHED_DIR) / "fct_daily_measurement.parquet"
    d = duckdb.connect().execute(
        "select station_code, measured_on, pollutant, value from read_parquet(?) "
        "where pollutant in ('NO2', 'NO', 'O3', 'PM10', 'PM2.5')", [str(path)]).df()
    return d.assign(measured_on=pd.to_datetime(d.measured_on),
                    station_code=d.station_code.astype(int))


def era5_weather(published: Path | None = None) -> pd.DataFrame:
    path = Path(published or config.PUBLISHED_DIR) / f"{config.PUBLISHED_WEATHER}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing: run `aire weather`, `aire build`, `aire publish`")
    return forecast.prepare_weather(pd.read_parquet(path))


def combine(official: pd.DataFrame, feed: pd.DataFrame) -> pd.DataFrame:
    """Official values where they exist; the feed only for the days after them."""
    cutoff = official.measured_on.max()
    return pd.concat([official, feed[feed.measured_on > cutoff]], ignore_index=True)


# --- Model ---------------------------------------------------------------------------------
def train(official: pd.DataFrame, era5: pd.DataFrame,
          horizons: tuple[int, ...] = forecast_all.HORIZONS) -> dict[int, object]:
    models = {}
    for h in horizons:
        feats = forecast.add_weather(forecast.build_features(official, h), era5)
        models[h] = forecast.fit_weather_model(feats)
    return models


def _rows_for(daily: pd.DataFrame, weather_daily: pd.DataFrame, based_on: pd.Timestamp,
              horizon: int) -> pd.DataFrame:
    recent = daily[daily.measured_on > based_on - pd.Timedelta(days=HISTORY_DAYS)]
    recent = recent[recent.measured_on <= based_on]
    feats = forecast.build_features(recent, horizon)
    rows = feats[(feats.date == based_on) & feats.no2_t.notna()]
    return forecast.add_weather(rows, weather_daily)


def drivers(model, rows: pd.DataFrame, features: list[str] = forecast.WEATHER_MODEL_FEATURES,
            named: dict[str, list[str]] = DRIVER_GROUPS) -> tuple[float, list[dict]]:
    """(average-day baseline, contributions by group) for the mean of the stations."""
    contrib = model.predict(rows[features], pred_contrib=True)
    contrib = pd.DataFrame(contrib, columns=[*features, "_base"]).mean()
    groups = [{"group": g, "ugm3": round(float(contrib[cols].sum()), 1)}
              for g, cols in named.items()]
    return round(float(contrib["_base"]), 1), sorted(groups, key=lambda g: -abs(g["ugm3"]))


# --- Weather in words ----------------------------------------------------------------------
_COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west",
            "north-west"]


def _wind_from(u: float, v: float) -> str:
    # u, v are where the air goes; meteorology names where it comes from.
    bearing = (np.degrees(np.arctan2(-u, -v)) + 360) % 360
    return _COMPASS[int((bearing + 22.5) // 45) % 8]


def weather_summary(day: pd.Series, era5: pd.DataFrame) -> dict:
    """The forecast weather for one day, and how it compares with the same month's days."""
    same_month = era5[era5.index.month == day.name.month]

    def share_below(col: str) -> float:
        return round(float((same_month[col] < day[col]).mean()), 2)

    return {
        "temperature_min_c": round(float(day.temperature_min_c), 1),
        "temperature_max_c": round(float(day.temperature_max_c), 1),
        "wind_mean_kmh": round(float(day.wind_speed_mean_ms) * 3.6),
        "wind_max_kmh": round(float(day.wind_speed_max_ms) * 3.6),
        "wind_from": _wind_from(day.wind_u_ms, day.wind_v_ms),
        "precipitation_mm": round(float(day.precipitation_mm), 1),
        "rain_hours": int(day.rain_hours),
        "cloud_cover_pct": round(float(day.cloud_cover_mean_pct)),
        "mixing_mean_m": round(float(day.boundary_layer_mean_m)),
        "mixing_min_m": round(float(day.boundary_layer_min_m)),
        "mixing_max_m": round(float(day.boundary_layer_max_m)),
        "humidity_pct": round(float(day.humidity_mean_pct)),
        "pressure_hpa": round(float(day.pressure_mean_hpa)),
        # Share of same-month days (2014 on) that were calmer / had a lower lid than this.
        "wind_rank": share_below("wind_speed_mean_ms"),
        "mixing_rank": share_below("boundary_layer_mean_m"),
        "radiation_rank": round(float((era5.radiation_mj_m2 < day.radiation_mj_m2).mean()), 2),
        "pressure_rank": share_below("pressure_mean_hpa"),
    }


# --- The day hour by hour, and the sun ----------------------------------------------------
def sun_elevation(when: pd.DatetimeIndex, lat: float = ORIGIN[1], lon: float = ORIGIN[0]) -> np.ndarray:
    """Solar elevation in degrees for local Madrid times (NOAA's approximation, to about a
    minute: enough to shade the sky and name sunrise and sunset)."""
    utc = when.tz_localize(MADRID, nonexistent="shift_forward", ambiguous=False).tz_convert("UTC")
    doy = utc.dayofyear.to_numpy()
    hours = utc.hour.to_numpy() + utc.minute.to_numpy() / 60
    g = 2 * np.pi / 365 * (doy - 1 + (hours - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                       - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
            + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    tst = hours * 60 + eqtime + 4 * lon
    ha = np.radians(tst / 4 - 180)
    phi = np.radians(lat)
    cos_zen = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(ha)
    return 90 - np.degrees(np.arccos(np.clip(cos_zen, -1, 1)))


def sun_times(day: pd.Timestamp) -> dict:
    minutes = pd.date_range(day.normalize(), periods=24 * 60, freq="min")
    up = sun_elevation(minutes) > -0.833  # the sun's upper edge, with refraction
    rise = minutes[np.argmax(up)]
    sets = minutes[len(up) - 1 - np.argmax(up[::-1])]
    return {"rise": f"{rise:%H:%M}", "set": f"{sets:%H:%M}"}


def hourly_block(hourly: pd.DataFrame, day: pd.Timestamp) -> list[dict]:
    """The day's 24 hours as compact records for the page's sky picture."""
    h = hourly[hourly.observed_at.dt.normalize() == day.normalize()].sort_values("observed_at")
    elev = sun_elevation(pd.DatetimeIndex(h.observed_at + pd.Timedelta(minutes=30)))
    return [{"h": int(r.observed_at.hour), "t": round(float(r.temperature_2m), 1),
             "w": round(float(r.wind_speed_10m) * 3.6), "d": int(round(float(r.wind_direction_10m))),
             "p": round(float(r.precipitation), 1), "c": int(round(float(r.cloud_cover))),
             "rh": int(round(float(r.relative_humidity_2m))),
             "m": int(round(float(r.boundary_layer_height))), "e": round(float(e), 1)}
            for r, e in zip(h.itertuples(), elev, strict=True)]


# --- Neighbourhoods, for the map's Today and Tomorrow ---------------------------------------
def barrio_forecast(per_station: dict[str, list[dict]], names: pd.DataFrame) -> dict[str, list]:
    """Spread the day's station forecasts over the 128 neighbourhoods with the methods of
    aire.analysis.spread (NO2 by traffic, ozone from NO2). The particles aren't here: they
    get one value for the city. Ranges add the forecast's own uncertainty to the method's."""
    from aire.analysis import spread as sp

    readings = {p: pd.Series({s["code"]: s["value"] for s in rows}, dtype=float)
                for p, rows in per_station.items()}
    out = {}
    for p, r in sp.spread(readings, names).items():
        if "estimate" not in r:
            continue
        halves = [(s["high"] - s["low"]) / 2 for s in per_station[p] if s["low"] is not None]
        half = np.hypot(r["half"], float(np.median(halves)) if halves else 0.0)
        here = names.loc[[c for c in readings[p].index if c in names.index]]
        out[p] = sp.barrio_rows(r["estimate"], half, here)
    return out


# --- Ozone and particles ---------------------------------------------------------------------
def feed_all(feed: pd.DataFrame) -> pd.DataFrame:
    """The recent daily values for every pollutant on the map, ozone as its 8-hour maximum."""
    return forecast_all.daily_table(feed, feed[feed.pollutant == OZONE_8H])


def official_all(official: pd.DataFrame, published: Path | None = None) -> pd.DataFrame | None:
    """The same from the published tables; None until the ozone table has been built."""
    if not ozone.table_path(published).exists():
        return None
    return forecast_all.daily_table(official, ozone.load(published))


def forecast_others(official: pd.DataFrame, recent: pd.DataFrame, era5: pd.DataFrame,
                    weather_fc: pd.DataFrame, based_on: pd.Timestamp, names: pd.DataFrame,
                    backtest: dict, horizons: tuple[int, ...] = forecast_all.HORIZONS,
                    ) -> dict[int, dict[str, dict]]:
    """horizon -> pollutant -> {city, stations, rows for the log}."""
    # the feed only for the days after the official ones, separately for each pollutant:
    # the ozone table and the daily files can end on different days
    last = official.groupby("pollutant").measured_on.max()
    recent = recent[recent.measured_on > recent.pollutant.map(last).fillna(pd.Timestamp.min)]
    daily = pd.concat([official, recent], ignore_index=True)
    window = daily[(daily.measured_on > based_on - pd.Timedelta(days=HISTORY_DAYS))
                   & (daily.measured_on <= based_on)]
    models = forecast_all.train(official, era5, horizons)
    out: dict[int, dict[str, dict]] = {}
    for p, by_h in models.items():
        for h, model in by_h.items():
            f = forecast_all.build_features(window, p, h)
            rows = forecast.add_weather(f[(f.date == based_on) & f.t.notna()], weather_fc)
            if rows.empty:
                continue
            pred = np.clip(model.predict(rows[forecast_all.FEATURES]), 0, None)
            test = tested_at(backtest.get("pollutants", {}).get(p), h) or {}
            city = float(pred.mean())
            base, contributions = drivers(model, rows, forecast_all.FEATURES, DRIVER_GROUPS_ALL)
            out.setdefault(h, {})[p] = {
                "city": _with_range(city, test.get("city_ranges")),
                "baseline": base, "drivers": contributions,
                "stations": sorted((
                    {"code": int(c), "name": names.station_name.get(int(c), str(c)),
                     "type": names.station_type.get(int(c), ""), **_with_range(float(v), test.get("ranges"))}
                    for c, v in zip(rows.station_code, pred, strict=True)),
                    key=lambda s: -s["value"]),
                "log": pd.DataFrame({"pollutant": p, "horizon": h,
                                     "target_date": based_on + pd.Timedelta(days=h),
                                     "station_code": rows.station_code.astype(int).to_numpy(),
                                     "forecast": pred.round(1), "persistence": rows.t.to_numpy()})}
    return out


def tested_at(by_horizon: dict | None, h: int):
    """The backtest's figures for a horizon. Past two days ahead the errors barely grow, so
    every longer one shares the figures of a start that is a week old."""
    by_horizon = by_horizon or {}
    return by_horizon.get(str(h)) or by_horizon.get(str(forecast.LATE))


def _with_range(v: float, table: list[dict] | None) -> dict:
    low, high = forecast.interval_for(v, table) if table else (None, None)
    return {"value": round(v, 1), "low": None if low is None else round(low, 1),
            "high": None if high is None else round(high, 1)}


LOG_ALL = ["pollutant", *LOG_COLUMNS]


def update_log_all(path: Path, new: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """The other pollutants' log: add the night's forecasts, fill in what was measured."""
    old = (pd.read_csv(path, parse_dates=["issued_on", "based_on", "target_date"])[LOG_ALL]
           if path.exists() else pd.DataFrame(columns=LOG_ALL))
    parts = []
    for p in forecast_all.TARGETS:
        mine = daily[daily.pollutant == p].assign(pollutant="NO2")  # update_log's own name
        done = update_log(old[old.pollutant == p][LOG_COLUMNS],
                          new[new.pollutant == p].reindex(columns=LOG_COLUMNS), mine)
        parts.append(done.assign(pollutant=p)[LOG_ALL])
    return pd.concat(parts, ignore_index=True)


# --- Track record --------------------------------------------------------------------------
def read_log(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=LOG_COLUMNS)
    df = pd.read_csv(path, parse_dates=["issued_on", "based_on", "target_date"])
    return df[LOG_COLUMNS]


def update_log(log_df: pd.DataFrame, new: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Add today's forecasts (replacing any re-issue for the same day) and fill in what was
    measured for every logged day that has now happened."""
    keys = ["based_on", "horizon", "station_code"]
    frames = [f for f in (log_df, new) if not f.empty]
    out = pd.concat(frames, ignore_index=True) if frames else new.copy()
    for col in ("issued_on", "based_on", "target_date"):
        out[col] = pd.to_datetime(out[col])
    out = out.astype({"horizon": int, "station_code": int, "forecast": float,
                      "persistence": float, "observed": float})
    out = out.drop_duplicates(keys, keep="last")
    measured = (daily[daily.pollutant == "NO2"]
                .rename(columns={"measured_on": "target_date", "value": "measured"})
                [["target_date", "station_code", "measured"]])
    out = out.merge(measured, on=["target_date", "station_code"], how="left")
    out["observed"] = out["measured"].combine_first(out["observed"])
    return out.drop(columns="measured").sort_values(["based_on", "horizon", "station_code"])


def track_record(log_df: pd.DataFrame) -> dict:
    out = {}
    for h in (1, 2):
        done = log_df[(log_df.horizon == h) & log_df.observed.notna()]
        if done.empty:
            out[str(h)] = {"days": 0}
            continue
        out[str(h)] = {
            "days": int(done.target_date.nunique()),
            "since": str(done.target_date.min().date()),
            "mae": round(float((done.forecast - done.observed).abs().mean()), 2),
            "persistence_mae": round(float((done.persistence - done.observed).abs().mean()), 2),
        }
    return out


# --- Issue ---------------------------------------------------------------------------------
def issue(feed_text: str | None = None, weather_text: str | None = None, *,
          now: dt.datetime | None = None, published: Path | None = None,
          out_dir: Path | None = None, write: bool = True, refresh: bool = False) -> dict:
    """Forecast today and tomorrow. The nightly run logs its forecasts for the track record;
    the daytime refreshes (refresh=True) redo the page with ECMWF's newer runs and leave the
    log alone, so the track record keeps scoring what was forecast at night."""
    now = now or dt.datetime.now(MADRID)
    out_dir = Path(out_dir or config.REPORTS_DIR)
    recent, answered = recent_readings(feed_text, out_dir / READINGS, now.date())
    feed = recent[recent.pollutant != OZONE_8H]
    based_on = last_complete_day(feed, now.date())
    # normally yesterday, so today is 1 day ahead and tomorrow 2
    ahead = (pd.Timestamp(now.date()) - based_on).days
    if ahead > MAX_DAYS_WITHOUT:
        raise ValueError(f"no readings since {based_on.date()}: too old to forecast from")
    horizons = (ahead, ahead + 1)
    weather_text = weather_text if weather_text is not None else fetch_weather_forecast(ahead + 2)
    weather_fc = weather_forecast_daily(weather_text)
    weather_hourly = weather.parse_csv(weather_text)
    official = official_daily(published)
    era5 = era5_weather(published)
    daily = combine(official, feed)

    backtest = json.loads((out_dir / "forecast.json").read_text()) \
        if (out_dir / "forecast.json").exists() else {}
    stations = duckdb.connect().execute(
        "select station_code, station_name, station_type, longitude, latitude from read_parquet(?)",
        [str(Path(published or config.PUBLISHED_DIR) / "dim_station.parquet")]).df()
    names = stations.set_index("station_code")

    others: dict[int, dict[str, dict]] = {}
    history, measured_all = official_all(official, published), feed_all(recent)
    if history is not None:
        test = json.loads((out_dir / "forecast_all.json").read_text()) \
            if (out_dir / "forecast_all.json").exists() else {}
        others = forecast_others(history, measured_all, era5, weather_fc, based_on, names, test,
                                 horizons)

    models = train(official, era5, horizons)
    days, log_rows, log_others = [], [], []
    for h, model in models.items():
        target = based_on + pd.Timedelta(days=h)
        if target not in weather_fc.index:
            raise ValueError(f"the weather forecast doesn't cover {target.date()}")
        rows = _rows_for(daily, weather_fc, based_on, h)
        pred = np.clip(model.predict(rows[forecast.WEATHER_MODEL_FEATURES]), 0, None)
        table = tested_at(backtest.get("intervals"), h)
        city_table = tested_at(backtest.get("city_intervals"), h)
        per_station = []
        for code, value in zip(rows.station_code.astype(int), pred, strict=True):
            low, high = forecast.interval_for(value, table) if table else (None, None)
            per_station.append({
                "code": code, "name": names.station_name.get(code, str(code)),
                "type": names.station_type.get(code, ""), "value": round(float(value), 1),
                "low": None if low is None else round(low, 1),
                "high": None if high is None else round(high, 1)})
        city = float(pred.mean())
        c_low, c_high = forecast.interval_for(city, city_table) if city_table else (None, None)
        base, contributions = drivers(model, rows)
        more = others.get(h, {})
        log_others += [o.pop("log") for o in more.values()]
        spread = barrio_forecast({"NO2": per_station, **{p: o["stations"] for p, o in more.items()}},
                                 names)
        for p, o in more.items():
            if p in spread:
                o["barrios"] = spread[p]
        days.append({
            "date": str(target.date()), "horizon": h,
            "city": {"value": round(city, 1),
                     "low": None if c_low is None else round(c_low, 1),
                     "high": None if c_high is None else round(c_high, 1)},
            "above_limit": [s["name"] for s in per_station if s["value"] > EU_DAILY_LIMIT],
            "stations": sorted(per_station, key=lambda s: -s["value"]),
            "weather": weather_summary(weather_fc.loc[target], era5),
            "hourly": hourly_block(weather_hourly, target),
            "sun": sun_times(target),
            "barrios": spread.get("NO2", []),
            "pollutants": more,
            "baseline": base, "drivers": contributions,
        })
        log_rows.append(pd.DataFrame({
            "issued_on": pd.Timestamp(now.date()), "based_on": based_on, "target_date": target,
            "horizon": h, "station_code": rows.station_code.astype(int).to_numpy(),
            "forecast": pred.round(1), "persistence": rows.no2_t.to_numpy(), "observed": np.nan}))

    observed = daily[(daily.pollutant == "NO2") & (daily.measured_on == based_on)]
    log_path = out_dir / "forecast_log.csv"
    new_rows = pd.concat(log_rows, ignore_index=True)
    log_df = update_log(read_log(log_path), new_rows.iloc[0:0] if refresh else new_rows, daily)
    result = {
        "issued_at": now.isoformat(timespec="minutes"),
        "run": "refresh" if refresh else "night",
        "based_on": str(based_on.date()),
        "feed_answered": answered,
        "weather_model": "ECMWF IFS via Open-Meteo",
        "observed": {"date": str(based_on.date()),
                     "city": round(float(observed.value.mean()), 1),
                     "stations": int(observed.station_code.nunique())},
        "weather_based_on": {**weather_summary(weather_fc.loc[based_on], era5)}
        if based_on in weather_fc.index else None,
        "days": days,
        "track_record": track_record(log_df),
    }
    log_all = None
    if log_others:
        new = pd.concat(log_others, ignore_index=True).assign(
            issued_on=pd.Timestamp(now.date()), based_on=based_on, observed=np.nan)
        measured = pd.concat([history, measured_all], ignore_index=True).drop_duplicates(
            ["station_code", "measured_on", "pollutant"], keep="first")
        log_all = update_log_all(out_dir / "forecast_log_all.csv", new.iloc[0:0] if refresh else new,
                                 measured)
        result["track_record_all"] = {p: track_record(g) for p, g in log_all.groupby("pollutant")}
    if write:
        (out_dir / "live_forecast.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        if answered:
            recent.to_csv(out_dir / READINGS, index=False, float_format="%.1f",
                          date_format="%Y-%m-%d")
        if not refresh:
            log_df.to_csv(log_path, index=False, float_format="%.1f", date_format="%Y-%m-%d")
            if log_all is not None:
                log_all.to_csv(out_dir / "forecast_log_all.csv", index=False, float_format="%.1f",
                               date_format="%Y-%m-%d")
    return result


def summary(result: dict) -> str:
    lines = [f"Based on {result['based_on']} (measured city mean "
             f"{result['observed']['city']} µg/m³), issued {result['issued_at']}"]
    for d in result["days"]:
        c, w = d["city"], d["weather"]
        rng = f" ({c['low']} to {c['high']})" if c["low"] is not None else ""
        lines.append(f"{d['date']}: city {c['value']} µg/m³{rng}; wind {w['wind_mean_kmh']} km/h "
                     f"from the {w['wind_from']}, mixing {w['mixing_mean_m']} m, "
                     f"{w['temperature_min_c']} to {w['temperature_max_c']} °C; above 50: "
                     f"{', '.join(d['above_limit']) or 'none'}")
        if d.get("pollutants"):
            lines.append("    " + ", ".join(f"{p} {o['city']['value']}"
                                            for p, o in d["pollutants"].items()) + " µg/m³")
    return "\n".join(lines)


__all__ = ["issue", "summary", "feed_daily", "weather_forecast_daily", "update_log"]

if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    print(summary(issue()))
