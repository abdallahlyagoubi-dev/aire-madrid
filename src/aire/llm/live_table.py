"""The air now, today and tomorrow, as one table "ask the data" can query.

The published history ends with the last month the city has checked, so a question about
today used to have no answer. This puts what the Today and Map pages show into a table:
the last hour measured, and the forecast for today and tomorrow, for the city, every
neighbourhood and every station. It is rebuilt for each question from the same data and
the same functions as those pages, so the answers agree with them.

Either part can be missing (the city's feed is down, tomorrow's forecast isn't out yet).
Its columns are then left out of the table and the model is told so: a question about it
gets "the data can't answer that", not a guess.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import duckdb
import pandas as pd

from aire import airindex, config
from aire.moments import by_area, by_station, city_level, forecast_days, rated

OVERALL = "overall"
KEYS = ["place_type", "place", "pollutant"]
MOMENTS = ("now", "today", "tomorrow")
_TEXT = ("place_type", "place", "station_type", "pollutant")


def _whole(v: float | None) -> int | None:
    return None if v is None or math.isnan(float(v)) else math.floor(float(v) + 0.5)


def _cells(prefix: str, pollutant: str, block: dict) -> dict:
    """The columns of one place at one moment, for the pollutant whose value is `block`."""
    v = float(block["value"])
    level = airindex.level(pollutant, v)
    out = {"rating": airindex.LEVELS[level], "rating_level": level + 1,
           "main_pollutant": pollutant, "ugm3": _whole(v),
           "severity": round(airindex.position(pollutant, v), 3)}
    if prefix != "now":  # a measurement has no range
        out |= {"low": _whole(block.get("low")), "high": _whole(block.get("high"))}
    return {f"{prefix}_{k}": x for k, x in out.items()}


def _rows(prefix: str, blocks: dict[str, dict]) -> list[dict]:
    rows = []

    def add(place_type: str, place: str, values: dict[str, dict], kind: str | None = None) -> None:
        for p in values:
            rows.append({"place_type": place_type, "place": place, "station_type": kind,
                         "pollutant": p, **_cells(prefix, p, values[p])})
        overall = airindex.overall({p: b["value"] for p, b in values.items()})
        if overall and place_type != "city":
            rows.append({"place_type": place_type, "place": place, "station_type": kind,
                         "pollutant": OVERALL,
                         **_cells(prefix, overall["cause"], values[overall["cause"]])})

    # A forecast block keeps extra keys, and a value can be missing on a bad night.
    good = {p: b for p, b in blocks.items() if b["city"]["value"] is not None}
    for name, s in by_station(good).items():
        add("station", name, s["values"], s["type"])
    areas = by_area(good)
    spread = [p for p, b in good.items() if b.get("barrios")]
    ratings = rated(areas)
    for name, values in areas.items():
        add("neighbourhood", name, {p: values[p] for p in spread})
        # The overall rating counts the particles and SO2 too, as the map does.
        r = ratings[name]
        rows[-1] |= _cells(prefix, r["cause"], values[r["cause"]])
    add("city", "Madrid", {p: b["city"] for p, b in good.items()})
    if ratings:
        level, cause, n = city_level(ratings)
        # Most neighbourhoods' rating, so no single µg/m³ belongs beside it.
        rows.append({"place_type": "city", "place": "Madrid", "station_type": None,
                     "pollutant": OVERALL, f"{prefix}_rating": airindex.LEVELS[level],
                     f"{prefix}_rating_level": level + 1, f"{prefix}_main_pollutant": cause,
                     f"{prefix}_neighbourhoods_with_rating": n})
    return rows


@dataclass(frozen=True)
class LiveAir:
    table: pd.DataFrame | None  # None when there's neither a reading nor a forecast
    today: dt.date
    moments: tuple[str, ...] = ()  # which of now, today and tomorrow the table has
    stamp: tuple = ()  # changes when the answer to a live question could change

    def load(self, con: duckdb.DuckDBPyConnection) -> None:
        if self.table is not None:
            cur = con.cursor()  # its own cursor: the caller may have a result still open
            cur.register("_live", self.table)
            cur.execute(f"create or replace table {config.LIVE_TABLE} as select * from _live")
            cur.close()


def build(now: dict | None, forecast: dict | None, today: dt.date) -> LiveAir:
    """`now` is aire.now.snapshot(), `forecast` is reports/live_forecast.json."""
    days = forecast_days(forecast)
    blocks = {"now": (now or {}).get("pollutants"), "today": days.get(str(today)),
              "tomorrow": days.get(str(today + dt.timedelta(days=1)))}
    here = tuple(m for m in MOMENTS if blocks[m])
    stamp = (str(today), (now or {}).get("ends_at"), (forecast or {}).get("issued_at"))
    if not here:
        return LiveAir(None, today, (), stamp)
    table = None
    for m in here:
        rows = pd.DataFrame(_rows(m, blocks[m]))
        if table is None:
            table = rows
            continue
        table = table.merge(rows, on=KEYS, how="outer", suffixes=("", "_"))
        table["station_type"] = table.station_type.fillna(table.pop("station_type_"))
    if "now" in here:
        table["now_at"] = dt.datetime.fromisoformat(now["ends_at"]).strftime("%H:%M")
    whole = [c for c in table if c.endswith(("_ugm3", "_level", "_low", "_high", "_with_rating"))]
    table[whole] = table[whole].astype("Int64")
    order = [*_TEXT, *(c for m in here for c in table if c.startswith(f"{m}_"))]
    return LiveAir(table[order].sort_values(KEYS, ignore_index=True), today, here, stamp)


# --- What the model is told ------------------------------------------------------------------
def _day(d: dt.date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


NAMES = {"now": "the air right now", "today": "today", "tomorrow": "tomorrow"}

_NOTES = """\
- live_air is the only table that knows {has}. One row per place and pollutant.
  place_type: 'station' (24), 'neighbourhood' (128, estimates between the stations) or 'city'
  (place = 'Madrid'). ALWAYS filter on place_type or place, and ALWAYS on pollutant.
  pollutant: 'overall' (the worst of all pollutants: use it whenever none is named), 'NO2',
  'O3', 'PM10', 'PM2.5', 'SO2'. Neighbourhoods have 'overall', 'NO2' and 'O3' only.
{columns}
  For each: _rating (Good, Fair, Moderate, Poor, Very poor, Extremely poor), _rating_level (1
  to 6), _main_pollutant (what sets the rating), _ugm3 (its µg/m³; empty for the whole city's
  'overall'), and _severity: how far up the index, comparable across pollutants. "Most
  polluted" is the highest severity and "cleanest" the lowest: order by it, don't return it.
- Return the place, rating, main pollutant and µg/m³ together{both}. For
  example, the most polluted station {word}:
  {example}
- Compare names without accents or capitals: strip_accents(lower(place)) = 'embajadores'.
  Everyday names: Malasaña is the neighbourhood Universidad, Chueca is Justicia, Lavapiés is
  Embajadores, La Latina is Palacio, Las Letras is Cortes.
"""
_COLUMNS = {
    "now": "  now_*: the last hour measured; now_at is when that hour ended. For \"now\", "
           "\"currently\", \"at the moment\".",
    "today": "  today_*: the forecast for the whole of today, {day}, with _low and _high.",
    "tomorrow": "  tomorrow_*: the forecast for the whole of tomorrow, {day}, with _low and _high.",
}


def _example(m: str, others: tuple[str, ...]) -> str:
    cols = [f"{x}_{c}" for x in (m, *others) for c in ("rating", "main_pollutant", "ugm3")]
    if "now" in (m, *others):
        cols.append("now_at")
    return (f"select place, {', '.join(cols)} from live_air where place_type = 'station' "
            f"and pollutant = 'overall' order by {m}_severity desc limit 1")


def schema_notes(live: LiveAir, history_end: dt.date | None) -> str:
    """What the model needs to know about dates, and about live_air when there is one."""
    ends = (f"The history tables end on {_day(history_end)}. " if history_end else "")
    lines = [f"- Today is {_day(live.today)}. {ends}Never use current_date or now()."]
    missing = [NAMES[m] for m in MOMENTS if m not in live.moments]
    if live.moments:
        days = {"now": "", "today": _day(live.today),
                "tomorrow": _day(live.today + dt.timedelta(days=1))}
        first = "today" if "today" in live.moments else live.moments[0]
        others = ("now",) if first == "today" and "now" in live.moments else ()
        lines.append(_NOTES.format(
            has=_joined([NAMES[m] for m in live.moments]), word=first if first != "now" else "now",
            columns="\n".join(_COLUMNS[m].format(day=days[m]) for m in live.moments),
            both=", and for \"today\" also the last reading" if others else "",
            example=_example(first, others)).rstrip())
    gap = "a day between the end of the history and today, a later day, or an hour of the day"
    lines.append(f"- Not answerable: {', '.join([*missing, gap])}. Never answer those from "
                 "another date.")
    return "\n".join(lines) + "\n"


def _joined(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


# What the sentence must say about live figures.
ANSWER_NOTE = """\
This is live data. now_ columns were measured: say "at the last reading" with the hour in now_at.
today_ and tomorrow_ columns are a forecast for the whole day: say it is forecast, never that it
was measured. If the result has both, give the forecast first, then the last reading. Put each
µg/m³ beside its pollutant's name (NO2 is nitrogen dioxide, O3 is ozone, SO2 is sulphur
dioxide; PM10 and PM2.5 are particles). An overall rating goes by the European Air Quality
Index. A neighbourhood's figures are estimates."""


def current(today: dt.date | None = None) -> LiveAir:
    """Straight from the feed and the forecast file, for the command line."""
    import json
    from zoneinfo import ZoneInfo

    from aire import now as latest
    from aire.warehouse import open_published

    clock = dt.datetime.now(ZoneInfo("Europe/Madrid"))
    try:
        stations = open_published().execute(
            "select station_code, station_name, station_type, longitude, latitude "
            "from dim_station").df().set_index("station_code")
        reading = latest.snapshot(latest.fetch(), stations, clock)
    except Exception:  # noqa: BLE001 - the city's service is down: the forecast is enough
        reading = None
    path = config.REPORTS_DIR / "live_forecast.json"
    forecast = json.loads(path.read_text()) if path.exists() else None
    return build(reading, forecast, today or clock.date())
