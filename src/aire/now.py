"""The air right now: the city's latest hour, for every pollutant and neighbourhood.

The app calls this itself (cached for a quarter of an hour), so "Now" is never older than
the city's own feed, which publishes each hour about ten to twenty minutes after it ends.
Hourly readings are what the European index is defined on, so this is the index proper.
"""

from __future__ import annotations

import datetime as dt
import io

import numpy as np
import pandas as pd
import requests

from aire.analysis import spread as sp

# The dashboard imports this module, so it stays clear of the pipeline's heavier packages.
FEED_URL = ("https://ciudadesabiertas.madrid.es/dynamicAPI/API/query/"
            "calair_tiemporeal_ult.csv?pageSize=5000")
HOURS = [f"H{i:02d}" for i in range(1, 25)]
FLAGS = [f"V{i:02d}" for i in range(1, 25)]
CODES = {8: "NO2", 14: "O3", 10: "PM10", 9: "PM2.5", 1: "SO2"}
# Stations needed to call an hour complete. SO2 isn't waited for: only two still measure it.
ENOUGH = {"NO2": 15, "O3": 8, "PM10": 8, "PM2.5": 6}
MAX_AGE_HOURS = 6  # older than this isn't "now"


def fetch(timeout: int = 20) -> str:
    resp = requests.get(FEED_URL, timeout=timeout, headers={
        "User-Agent": "aire-madrid/0.1 (+https://github.com/abdallahlyagoubi-dev/aire-madrid)"})
    resp.raise_for_status()
    return resp.content.decode("utf-8-sig")


def hourly(feed_text: str) -> pd.DataFrame:
    """Valid readings as station_code, pollutant, ends_at (when the hour ends), value."""
    d = pd.read_csv(io.StringIO(feed_text.lstrip("\ufeff")), sep=";")
    d = d[d.MAGNITUD.isin(CODES)]
    v = d[HOURS].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float).copy()
    v[d[FLAGS].to_numpy() != "V"] = np.nan
    day = pd.to_datetime(dict(year=d.ANO, month=d.MES, day=d.DIA)).to_numpy()
    n = len(d)
    out = pd.DataFrame({
        "station_code": np.repeat(d.ESTACION.astype(int).to_numpy(), 24),
        "pollutant": np.repeat(d.MAGNITUD.map(CODES).to_numpy(), 24),
        "ends_at": np.repeat(day, 24) + np.tile(np.arange(1, 25), n).astype("timedelta64[h]"),
        "value": v.ravel()})
    return out.dropna(subset=["value"])


def latest_hour(readings: pd.DataFrame, now: pd.Timestamp) -> pd.Timestamp | None:
    """The most recent hour that enough stations have reported for every pollutant."""
    recent = readings[(readings.ends_at <= now + pd.Timedelta(hours=1))
                      & (readings.ends_at > now - pd.Timedelta(hours=MAX_AGE_HOURS))]
    counts = recent.groupby(["ends_at", "pollutant"]).station_code.nunique().unstack(fill_value=0)
    ok = pd.Series(True, index=counts.index)
    for p, n in ENOUGH.items():
        ok &= counts.get(p, pd.Series(0, index=counts.index)) >= n
    return ok[ok].index.max() if ok.any() else None


def snapshot(feed_text: str, stations: pd.DataFrame, now: dt.datetime) -> dict | None:
    """The latest complete hour in the shape of a forecast day: city, stations, barrios.
    `stations` is indexed by code. None if the feed has nothing recent enough."""
    r = hourly(feed_text)
    hour = latest_hour(r, pd.Timestamp(now).tz_localize(None))
    if hour is None:
        return None
    r = r[(r.ends_at == hour) & r.station_code.isin(stations.index)]
    by = {p: g.set_index("station_code").value for p, g in r.groupby("pollutant")}
    spread = sp.spread(by, stations, ozone="hour")
    out = {"ends_at": hour.isoformat(), "pollutants": {}}
    for p, s in by.items():
        here = stations.loc[s.index]
        block = {"city": {"value": round(float(s.mean()), 1), "low": None, "high": None},
                 "stations": sorted(({"code": int(c), "name": here.station_name[c],
                                      "type": here.station_type[c], "value": round(float(v), 1),
                                      "low": None, "high": None} for c, v in s.items()),
                                    key=lambda x: -x["value"])}
        if p in spread and "estimate" in spread[p]:
            block["barrios"] = sp.barrio_rows(spread[p]["estimate"], spread[p]["half"], here)
        elif p in spread:
            c, h = spread[p]["city"], spread[p]["half"]
            block["city"] |= {"low": round(max(c - h, 0), 1), "high": round(c + h, 1)}
        out["pollutants"][p] = block
    return out
