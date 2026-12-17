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
"""

from __future__ import annotations

import datetime as dt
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

from aire import config, forecast, gapfill, weather
from aire.geo import ORIGIN

log = logging.getLogger(__name__)

FEED_URL = ("https://ciudadesabiertas.madrid.es/dynamicAPI/API/query/"
            "calair_tiemporeal_ult.csv?pageSize=5000")
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_MODEL = "ecmwf_ifs"
MADRID = ZoneInfo("Europe/Madrid")
POLLUTANTS = {8: "NO2", 7: "NO", 14: "O3"}  # the city's magnitude codes
MIN_STATIONS = 15  # a day counts as measured when this many stations have a valid NO2 mean
HISTORY_DAYS = 60  # recent days needed to build the model's inputs (it reads up to 28 back)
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


def fetch_weather_forecast() -> str:
    return _get(FORECAST_URL, {
        "latitude": ORIGIN[1], "longitude": ORIGIN[0], "hourly": ",".join(weather.HOURLY),
        "models": FORECAST_MODEL, "timezone": "Europe/Madrid", "wind_speed_unit": "ms",
        "past_days": 3, "forecast_days": 3, "format": "csv",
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
        "where pollutant in ('NO2', 'NO', 'O3')", [str(path)]).df()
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
def train(official: pd.DataFrame, era5: pd.DataFrame) -> dict[int, object]:
    models = {}
    for h in (1, 2):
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


def drivers(model, rows: pd.DataFrame) -> tuple[float, list[dict]]:
    """(average-day baseline, contributions by group) for the mean of the stations."""
    contrib = model.predict(rows[forecast.WEATHER_MODEL_FEATURES], pred_contrib=True)
    contrib = pd.DataFrame(contrib, columns=[*forecast.WEATHER_MODEL_FEATURES, "_base"]).mean()
    groups = [{"group": g, "ugm3": round(float(contrib[cols].sum()), 1)}
              for g, cols in DRIVER_GROUPS.items()]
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
def barrio_forecast(per_station: list[dict], names: pd.DataFrame) -> list[dict]:
    """Spread the day's station forecasts over the 128 neighbourhoods with the yearly map's
    method (a city-wide gradient, roadside stations adjusted). Hiding each station in turn
    over 120 days of 2025, it missed a measured day by about 4.1 µg/m³, against 4.7 for the
    city average. The range adds the forecast's own uncertainty to the gradient's."""
    from aire.analysis import neighbourhoods as nb

    rows = pd.DataFrame([{"station_code": s["code"], "station_name": s["name"],
                          "station_type": s["type"], "value": s["value"],
                          "longitude": names.longitude.get(s["code"]),
                          "latitude": names.latitude.get(s["code"])} for s in per_station]).dropna()
    if len(rows) < 8:
        return []
    est = nb.estimate_barrios(nb.fit(rows, "gradient"), nb.load_barrios(), rows)
    halves = [(s["high"] - s["low"]) / 2 for s in per_station if s["low"] is not None]
    f_half = float(np.median(halves)) if halves else 0.0
    out = []
    for r in est.itertuples():
        half = float(np.hypot(r.half_width, f_half))
        out.append({"name": r.name, "lon": r.lon, "lat": r.lat, "estimate": r.estimate,
                    "low": round(max(r.estimate - half, 0.0), 1), "high": round(r.estimate + half, 1),
                    "rank": int(r.rank), "nearest_station": r.nearest_station,
                    "nearest_km": r.nearest_km})
    return out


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
    feed = feed_daily(feed_text if feed_text is not None else fetch_feed())
    weather_text = weather_text if weather_text is not None else fetch_weather_forecast()
    weather_fc = weather_forecast_daily(weather_text)
    weather_hourly = weather.parse_csv(weather_text)
    official = official_daily(published)
    era5 = era5_weather(published)
    daily = combine(official, feed)
    based_on = last_complete_day(feed, now.date())

    backtest = json.loads((out_dir / "forecast.json").read_text()) \
        if (out_dir / "forecast.json").exists() else {}
    stations = duckdb.connect().execute(
        "select station_code, station_name, station_type, longitude, latitude from read_parquet(?)",
        [str(Path(published or config.PUBLISHED_DIR) / "dim_station.parquet")]).df()
    names = stations.set_index("station_code")

    models = train(official, era5)
    days, log_rows = [], []
    for h, model in models.items():
        target = based_on + pd.Timedelta(days=h)
        if target not in weather_fc.index:
            raise ValueError(f"the weather forecast doesn't cover {target.date()}")
        rows = _rows_for(daily, weather_fc, based_on, h)
        pred = np.clip(model.predict(rows[forecast.WEATHER_MODEL_FEATURES]), 0, None)
        table = backtest.get("intervals", {}).get(str(h))
        city_table = backtest.get("city_intervals", {}).get(str(h))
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
            "barrios": barrio_forecast(per_station, names),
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
        "weather_model": "ECMWF IFS via Open-Meteo",
        "observed": {"date": str(based_on.date()),
                     "city": round(float(observed.value.mean()), 1),
                     "stations": int(observed.station_code.nunique())},
        "weather_based_on": {**weather_summary(weather_fc.loc[based_on], era5)}
        if based_on in weather_fc.index else None,
        "days": days,
        "track_record": track_record(log_df),
    }
    if write:
        (out_dir / "live_forecast.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        if not refresh:
            log_df.to_csv(log_path, index=False, float_format="%.1f", date_format="%Y-%m-%d")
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
    return "\n".join(lines)


__all__ = ["issue", "summary", "feed_daily", "weather_forecast_daily", "update_log"]

if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    print(summary(issue()))
