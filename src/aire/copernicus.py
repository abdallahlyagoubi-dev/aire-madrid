"""Copernicus's forecast of Madrid's air, for when the city's own readings aren't there.

Copernicus (CAMS) is the European Union's air-quality service, and the source most weather
sites use. Open-Meteo serves it hour by hour, one value for each square of about 10 km, so
nine squares cover the 128 neighbourhoods. The site shows it in two places only:

* "right now", while the city's live service isn't answering;
* today and tomorrow, if the site's own forecast for today is missing.

It is shown and nothing else: it is never an input to the models, never used to train them
and never counted in their track record (tests/test_copernicus.py checks that they can't see
it). It is also the weaker of the two. Over 2025 and 2026 it gave the day's rating right 68%
of the time; the site's own forecast, started from readings a week old, 76%.
"""

from __future__ import annotations

import datetime as dt
import json
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import requests

from aire import config
from aire.geo import to_lonlat

URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
NAMES = {"nitrogen_dioxide": "NO2", "ozone": "O3", "pm10": "PM10", "pm2_5": "PM2.5"}
MADRID = ZoneInfo("Europe/Madrid")
FILE = "copernicus.json"
SOURCE = "copernicus"


@lru_cache(maxsize=1)
def _squares() -> tuple[list[dict], list[str]]:
    """(each neighbourhood with its square, the squares): Copernicus's grid is every 0.1°."""
    from aire.analysis.spread import areas

    a = areas()
    rows = [{"name": n, "lon": round(float(lon), 5), "lat": round(float(lat), 5),
             "square": f"{lat:.1f},{lon:.1f}"}
            for n, (lon, lat) in zip(a.names, to_lonlat(a.centre), strict=True)]
    return rows, sorted({r["square"] for r in rows})


def fetch(timeout: int = 20, now: dt.datetime | None = None) -> dict:
    """Yesterday to the day after tomorrow, hour by hour, in local time."""
    _, squares = _squares()
    resp = requests.get(URL, timeout=timeout, params={
        "latitude": ",".join(s.split(",")[0] for s in squares),
        "longitude": ",".join(s.split(",")[1] for s in squares),
        "hourly": ",".join(NAMES), "domains": "cams_europe", "timezone": "Europe/Madrid",
        "past_days": 1, "forecast_days": 3})
    resp.raise_for_status()
    return pack(resp.json(), now or dt.datetime.now(MADRID))


def pack(answer: list[dict], now: dt.datetime) -> dict:
    _, squares = _squares()
    return {"fetched_at": now.isoformat(timespec="minutes"), "hours": answer[0]["hourly"]["time"],
            "squares": {s: {p: a["hourly"][k] for k, p in NAMES.items()}
                        for s, a in zip(squares, answer, strict=True)}}


def save(out_dir: Path | None = None) -> None:
    """Kept by every forecast run, so the site has it even if it can't ask for it itself."""
    (Path(out_dir or config.REPORTS_DIR) / FILE).write_text(
        json.dumps(fetch(timeout=60), separators=(",", ":")) + "\n")


def _blocks(values: dict[str, dict[str, float]]) -> dict[str, dict] | None:
    """pollutant -> square -> value, in the shape of a forecast day's pollutants."""
    rows, _ = _squares()
    out = {}
    for p, by in values.items():
        barrios = [{"name": r["name"], "lon": r["lon"], "lat": r["lat"],
                    "estimate": round(by[r["square"]], 1), "low": None, "high": None} for r in rows]
        out[p] = {"city": {"value": round(float(np.mean([b["estimate"] for b in barrios])), 1),
                           "low": None, "high": None},
                  "stations": [], "barrios": barrios, "source": SOURCE}
    return out or None


def hour(saved: dict, now: dt.datetime) -> dict | None:
    """The hour that `now` falls in, or None if the forecast doesn't reach it."""
    at = f"{now:%Y-%m-%dT%H}:00"
    if at not in saved["hours"]:
        return None
    i = saved["hours"].index(at)
    values = {p: {s: v[p][i] for s, v in saved["squares"].items()} for p in NAMES.values()}
    values = {p: by for p, by in values.items() if None not in by.values()}
    blocks = _blocks(values)
    return blocks and {"starts_at": at, "source": SOURCE, "pollutants": blocks}


def day(saved: dict, date: dt.date) -> dict[str, dict] | None:
    """A whole day in the figures the index uses: 24-hour means, and ozone's highest 8-hour
    mean (each belongs to the day it ends on)."""
    at = [i for i, h in enumerate(saved["hours"]) if h.startswith(str(date))]
    if len(at) < 23:  # the spring change of hour leaves 23
        return None
    values: dict[str, dict[str, float]] = {}
    for p in NAMES.values():
        by = {}
        for s, v in saved["squares"].items():
            series = np.array([np.nan if x is None else x for x in v[p]], dtype=float)
            if p == "O3":
                ends = [series[i - 7:i + 1].mean() for i in at if i >= 7]
                by[s] = float(np.max(ends)) if ends else np.nan
            else:
                by[s] = float(series[at].mean())
        if not np.isnan(list(by.values())).any():
            values[p] = by
    return _blocks(values)
