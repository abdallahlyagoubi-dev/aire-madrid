"""What the Today tab says: the live reading, a card per forecast day, your street, the
stations, and how good the forecasts are.

The day's rating is the one most neighbourhoods have, the same count as the Map's headline,
so the two tabs can't disagree. It is a word, not a number: the pollutant that sets it
changes with the season (NO₂ in winter, ozone in summer) and their µg/m³ can't be compared.
Functions here only turn numbers into words and pictures; streamlit_app.py lays them out.
"""

from __future__ import annotations

import html
import random
from functools import lru_cache

import pandas as pd
from airmap import (
    advice,
    dot,
    good_days,
    in_text,
    level_name,
    level_word,
    name_of,
    the,
)
from i18n import T, es, joined, num, ordinal, pct, value

from aire import airindex
from aire.moments import by_area, by_station, city_level, rated
from aire.theme import HAIRLINE, INDEX, MUTED, NIGHT, RAISED, SKY, TEXT, dim, index_color

EU_DAILY_NO2 = 50.0  # EU daily limit from 2030


# --- The day in one rating -----------------------------------------------------------------
def rate(blocks: dict[str, dict]) -> dict:
    """The city's rating for a moment: {level, cause, n, total, position}. `position` places
    the main pollutant's city average on the index, within the rating, for colours."""
    ratings = rated(by_area(blocks))
    level, cause, n = city_level(ratings)
    where = airindex.position(cause, blocks[cause]["city"]["value"])
    return {"level": level, "cause": cause, "n": n, "total": len(ratings),
            "position": min(max(where, level), level + 0.999)}


def spread_of(r: dict) -> str:
    """How much of the city has the rating."""
    return (T("in every neighbourhood") if r["n"] == r["total"] else
            T("in {n} of {total} neighbourhoods", n=r["n"], total=r["total"]))


def because(r: dict) -> str:
    return T("mainly {cause}", cause=in_text(r["cause"])) if r["level"] else T("every pollutant is low")


def source(pollutant: str) -> str:
    """The pollutant after "because of", with what it is or where it comes from: the first
    sentence of the site can't count on anyone knowing what NO₂ or PM2.5 mean."""
    return {"NO2": T("NO₂ from traffic"), "PM10": T("PM10 particles"),
            "PM2.5": T("fine particles (PM2.5)")}.get(pollutant) or the(pollutant)


def lede(days: list[tuple[str, dict]], stale: bool = False) -> str:
    """Today's air quality and tomorrow's, in a sentence. `days`: ("today", rating), ..."""
    def word(r: dict) -> str:
        return f'<strong>{level_name(r["level"]).lower()}</strong>'

    def cause(r: dict) -> str:
        return T(", mainly because of {cause}", cause=source(r["cause"])) if r["level"] else ""

    ratings = [r for _, r in days]
    one_level = len({r["level"] for r in ratings}) == 1
    one_cause = len({r["cause"] for r in ratings}) == 1 or not any(r["level"] for r in ratings)
    if one_level and one_cause:
        said = f"{word(ratings[0])} {joined([when for when, _ in days])}{cause(ratings[0])}"
    elif one_cause and all(r["level"] for r in ratings):
        said = (joined([f"{word(r)} {when}" for when, r in days])
                + T(", both mainly because of {cause}", cause=source(ratings[0]["cause"])))
    else:
        parts = [f"{word(r)} {when}{cause(r)}" for when, r in days]
        comma = "," if cause(ratings[0]) and not es() else ""
        said = f"{parts[0]}{comma}{T(' and ')}{parts[1]}"
    return (T("Air quality forecast: {days}.", days=said) if stale else
            T("Air quality is forecast to be {days}.", days=said))


# --- Why the main pollutant is high or low --------------------------------------------------
# What moves NO₂'s forecast, in words: (when it pushes NO₂ up, when it pulls it down).
DRIVER_WORDS = {
    "Recent NO₂": ("pollution already in the air", "cleaner air yesterday"),
    "Wind": ("little wind", "wind"),
    "Mixing height": ("a low lid of air over the city", "air mixing high"),
    "Temperature and sun": ("cold weather", "mild weather"),
    "Rain, cloud and humidity": ("dry weather", "the rain"),
    "Air pressure": ("high pressure", "low pressure"),
    "Day of the week": ("a working day", "the weekend or a holiday"),
}


def _fits(group: str, up: bool, day: dict) -> bool:
    """Whether the day's weather bears out NO₂'s wording. The model compares with a whole
    year, so on a cold day a little winter sun can count as "temperature" pulling NO₂ down;
    saying "mild weather" at 8 degrees would be wrong."""
    w = day["weather"]
    lid, wind = w.get("mixing_rank", 0.5), w.get("wind_rank", 0.5)
    low = w["mixing_mean_m"] < 230  # below the Cuatro Torres, as the page draws it
    return {
        "Wind": wind <= 0.65 if up else wind >= 0.35,
        "Mixing height": lid <= 0.6 or low if up else lid >= 0.4 and not low,
        "Temperature and sun": w["temperature_max_c"] < 18 if up else w["temperature_max_c"] >= 15,
        "Rain, cloud and humidity": (w["precipitation_mm"] < 1) == up,
        "Air pressure": w.get("pressure_rank", 0.5) >= 0.4 if up else w.get("pressure_rank", 0.5) <= 0.6,
    }.get(group, True)


# How much a cause must move the forecast to be worth a mention, µg/m³.
WORTH_SAYING = {"NO2": 1.5, "O3": 3.0, "PM10": 1.0, "PM2.5": 0.5}


def _weather_word(group: str, up: bool, pollutant: str, day: dict) -> str | None:
    """The other pollutants don't react to the weather in one direction all year (wind lowers
    ozone in summer and raises it in winter), so this names the day's actual weather."""
    w = day["weather"]
    if group == "Recent levels":
        if pollutant == "O3":
            return T("high ozone in recent days") if up else T("low ozone in recent days")
        return T("particles already in the air") if up else T("cleaner air yesterday")
    if group == "Wind":
        return T("little wind") if w.get("wind_rank", 0.5) < 0.5 else T("wind")
    if group == "Mixing height":
        return (T("a low lid of air over the city") if w.get("mixing_rank", 0.5) < 0.5
                else T("air mixing high"))
    if group == "Temperature and sun":
        if w["temperature_max_c"] >= 26:
            return T("sun and heat") if w["cloud_cover_pct"] < 60 else T("the heat")
        return T("mild weather") if w["temperature_max_c"] >= 18 else T("cold weather")
    if group == "Rain, cloud and humidity":
        if w["precipitation_mm"] >= 1:
            return T("the rain")
        return T("cloudy skies") if w["cloud_cover_pct"] >= 70 else T("dry weather")
    if group == "Air pressure":
        return T("high pressure") if w.get("pressure_rank", 0.5) >= 0.5 else T("low pressure")
    if group == "Day of the week":
        # less traffic means less exhaust to destroy ozone, so ozone goes the other way
        weekend, quiet = pd.Timestamp(day["date"]).dayofweek >= 5, up == (pollutant == "O3")
        return (T("the weekend") if quiet else None) if weekend else \
            (None if quiet else T("a working day"))
    if group == "Season" and pollutant == "O3":
        return T("the time of year")
    return None


def why(day: dict, pollutant: str) -> str:
    """What makes the pollutant higher or lower than on an average day; "" if not known."""
    if pollutant == "NO2":
        source, now = day, day["city"]["value"]
    else:
        source = day.get("pollutants", {}).get(pollutant, {})
        now = source.get("city", {}).get("value")
    if not source.get("drivers"):
        return ""
    up, down = [], []
    for d in source["drivers"]:
        if abs(d["ugm3"]) < WORTH_SAYING[pollutant]:
            continue
        rises = d["ugm3"] > 0
        if pollutant == "NO2":
            pair = DRIVER_WORDS.get(d["group"])
            word = T(pair[0 if rises else 1]) if pair and _fits(d["group"], rises, day) else None
        else:
            word = _weather_word(d["group"], rises, pollutant, day)
        if word and word not in up + down:
            (up if rises else down).append(word)
    up, down, p = up[:3], down[:3], in_text(pollutant)
    if now >= source["baseline"] and up:
        if down:
            return T("Expect more {pollutant} than on an average day because of {up}, despite {down}.",
                     pollutant=p, up=joined(up), down=down[0])
        return T("Expect more {pollutant} than on an average day because of {up}.", pollutant=p,
                 up=joined(up))
    if now < source["baseline"] and down:
        if up:
            return T("Expect less {pollutant} than on an average day thanks to {down}, despite {up}.",
                     pollutant=p, down=joined(down), up=up[0])
        return T("Expect less {pollutant} than on an average day thanks to {down}.", pollutant=p,
                 down=joined(down))
    return T("Expect about as much {pollutant} as on an average day.", pollutant=p)


def against_who(blocks: dict[str, dict]) -> str:
    """The day against the WHO's daily guidelines, which are where "Fair" ends."""
    over = [p for p in airindex.POLLUTANTS if p in blocks
            and airindex.level(p, blocks[p]["city"]["value"]) > 1]
    if not over:
        return T("Every pollutant is within the WHO's daily guidelines.")
    return T("Above the WHO's daily guideline: {list}.", list=joined(
        [T("{pollutant} ({v}, guideline {who})", pollutant=in_text(p),
           v=value(blocks[p]["city"]["value"]), who=airindex.BANDS[p][1]) for p in over]))


# --- The four pollutants ----------------------------------------------------------------------
_STEPS = ", ".join(f"{dim(c, 0.5)} {i / 6 * 100:.2f}% {(i + 1) / 6 * 100:.2f}%"
                   for i, c in enumerate(INDEX))


def pollutant_rows(blocks: dict[str, dict], cause: str | None, ranges: bool) -> str:
    """Each pollutant on its own scale, all drawn on the same six steps: the furthest along
    sets the rating."""
    rows = []
    for p in airindex.POLLUTANTS:
        if p not in blocks:
            continue
        c = blocks[p]["city"]
        at = airindex.position(p, c["value"])
        between = (f'<small>{value(c["low"])}–{value(c["high"])}</small>'
                   if ranges and c.get("low") is not None else "")
        rows.append(
            f'<li{" class=main" if p == cause else ""}><span class="pn">{name_of(p)}</span>'
            f'<span class="ptrack" aria-hidden="true"><i style="left:{at / 6 * 100:.1f}%;'
            f'background:{index_color(at)}"></i></span>'
            f'<b>{value(c["value"])}{between}</b>'
            f'<span class="pl">{level_word(airindex.level(p, c["value"]))}</span></li>')
    return f'<ul class="pols">{"".join(rows)}</ul>'


@lru_cache(maxsize=1)
def _grains() -> str:
    """The particles of the air band: few in clean air, thick in dirty air, coloured by their
    place on the index. Placed in percent, so they stay round at any width."""
    rng, shades = random.Random(7), 18
    dots: list[list[str]] = [[] for _ in range(shades)]
    while sum(map(len, dots)) < 470:
        x, y = rng.random(), rng.gauss(0.5, 0.27)
        if not 0.07 < y < 0.93 or rng.random() > 0.05 + 0.95 * x ** 1.7:
            continue
        r = 0.7 + rng.random() * (0.7 + 1.3 * x)
        dots[int(x * shades)].append(f'<circle cx="{x * 100:.1f}%" cy="{y * 100:.0f}%" r="{r:.1f}" '
                                     f'opacity=".{rng.randint(38, 95)}"/>')
    return "".join(f'<g fill="{index_color((i + 0.5) / shades * 6)}">{"".join(d)}</g>'
                   for i, d in enumerate(dots))


def air_band(r: dict | None) -> str:
    """From clean air to the dirtiest: the European index as a strip of air, with a mark where
    Madrid is. It shows at a glance that the page's words rate pollution, not the weather."""
    here, names = "", ""
    if r:
        here = (f'<i class="here" style="left:{r["position"] / 6 * 100:.1f}%;'
                f'--c:{INDEX[r["level"]]}"></i>')
    for i in range(len(INDEX)):
        names += f'<span{" class=on" if r and i == r["level"] else ""}>{level_name(i)}</span>'
    label = (T("Air quality scale, from good to extremely poor: now {word}",
               word=level_name(r["level"]).lower()) if r else
             T("Air quality scale, from good to extremely poor"))
    return (f'<div class="airband" role="img" aria-label="{html.escape(label)}"><div class="air">'
            f'<svg aria-hidden="true">{_grains()}</svg>{here}</div>'
            f'<div class="steps" aria-hidden="true">{names}</div></div>')


def now_strip(hour: dict | None, *, waiting: bool = False) -> str:
    """The city's latest hour, across the top of the page."""
    if hour is None:
        text = (T("Reading the city's stations…") if waiting else
                T("The city's live readings aren't answering right now; the forecast is below."))
        return (f'<div class="nowbar empty{" waiting" if waiting else ""}">'
                f'<div class="nrow"><span>{text}</span></div>'
                f'{air_band(None)}</div>')
    blocks, at = hour["pollutants"], pd.Timestamp(hour["ends_at"])
    r = rate(blocks)
    cells = "".join(
        f'<div{" class=main" if p == r["cause"] and r["level"] else ""}><span>{name_of(p)}</span>'
        f'<b>{value(blocks[p]["city"]["value"])}</b>'
        f'<em>{dot(INDEX[airindex.level(p, blocks[p]["city"]["value"])])}'
        f'{level_word(airindex.level(p, blocks[p]["city"]["value"]))}</em></div>'
        for p in airindex.POLLUTANTS if p in blocks)
    return (f'<div class="nowbar"><div class="nrow"><div class="nw"><span class="nt">'
            f'{T("Air quality right now")}'
            f'<small>{T("measured at {hour}", hour=f"{at:%H:%M}")}</small></span>'
            f'<b class="nword"><i style="background:{INDEX[r["level"]]}"></i>{level_name(r["level"])}</b>'
            f'<span class="nc">{because(r)}, {spread_of(r)}</span></div>'
            f'<div class="nq"><span class="nu">{T("Pollution in the air, µg/m³")}</span>'
            f'<div class="np">{cells}</div></div></div>{air_band(r)}</div>')


def day_body(day: dict, blocks: dict[str, dict], r: dict, *, main: bool) -> dict[str, str]:
    """The parts of a forecast day's card: heading, details and explanation."""
    limit = (" " + T("NO₂ passes the EU daily limit at <strong>{n} of {total}</strong> stations.",
                     n=len(day["above_limit"]), total=len(day["stations"]))
             if day["above_limit"] else "")
    word = level_name(r["level"])
    long = " long" if max(map(len, word.split())) > 9 else ""  # "Razonablemente", "Desfavorable"
    return {
        "head": (f'<div class="rword"><span class="n{long}">{word}</span>'
                 f'<span class="u">{because(r)}<br>{spread_of(r)}</span></div>'),
        "body": (pollutant_rows(blocks, r["cause"] if r["level"] else None, ranges=main)
                 + f'<p class="punit">{T("City averages in µg/m³, each on its own scale.")}</p>'
                 + f'<p class="why">{why(day, r["cause"])}</p>'
                 + f"<p>{against_who(blocks)}{limit}"
                 + (f" {advice(r['level'])}" if main or r["level"] >= 2 else "") + "</p>"),
    }


# --- Your street --------------------------------------------------------------------------------
def street_stats(name: str, now: dict | None, today: dict | None, year: dict | None,
                 year_name: str) -> str:
    """A neighbourhood now, today and usually."""
    def stat(big: str, label: str, color: str | None = None, word: bool = False) -> str:
        i = f'<i style="background:{color}"></i>' if color else ""
        return f'<div><b{" class=w" if word else ""}>{i}{big}</b><span>{label}</span></div>'

    out = []
    for blocks, when in ((now, T("Now")), (today, T("Today"))):
        ps = by_area(blocks).get(name) if blocks else None
        r = airindex.overall({p: v["value"] for p, v in ps.items()}) if ps else None
        if r:
            cause = T("{when}, mainly {cause} ({v} µg/m³)", when=when,
                      cause=in_text(r["cause"]), v=value(ps[r["cause"]]["value"]))
            out.append(stat(level_name(r["level"]), cause, INDEX[r["level"]], word=True))
    rows = (year or {}).get("overall", {}).get("barrios", {})
    if name in rows:
        order = sorted(rows, key=lambda k: -good_days(rows[k]["levels"]))
        out.append(stat(
            f'{good_days(rows[name]["levels"])}<small>{T("days")}</small>',
            T("fair or better in {year}: {rank} best of {total} neighbourhoods", year=year_name,
              rank=ordinal(order.index(name) + 1), total=len(rows))))
    return f'<div class="pstats">{"".join(out)}</div>'


# --- Every station --------------------------------------------------------------------------------
def station_frame(blocks: dict[str, dict], label: str) -> dict:
    """Every station on the index's common scale, placed by its worst pollutant."""
    rows = []
    for s in by_station(blocks).values():
        r = airindex.overall({p: v["value"] for p, v in s["values"].items()})
        at = airindex.position(r["cause"], s["values"][r["cause"]]["value"])
        tip = (f'<b>{level_name(r["level"])}</b>, {because(r)}<br>' + "<br>".join(
            f'{name_of(p)} {value(v["value"])} µg/m³' for p, v in s["values"].items()))
        rows.append([s["code"], round(at, 3), None, None, index_color(at), tip,
                     level_word(r["level"])])
    c = rate(blocks)
    return {"label": label, "values": rows,
            "mark": {"label": T("City"), "value": round(c["position"], 3),
                     "text": level_word(c["level"])}}


def station_table(blocks: dict[str, dict], first: str | None = None) -> str:
    """Station by station: the rating, and each pollutant it measures in its rating's colour."""
    stations = by_station(blocks)

    def worst(n: str) -> float:
        v = stations[n]["values"]
        return max(airindex.position(p, x["value"]) for p, x in v.items())

    names = sorted(stations, key=lambda n: -worst(n))
    if first in stations:
        names = [first, *(n for n in names if n != first)]
    head = "".join(f"<th>{name_of(p)}</th>" for p in airindex.POLLUTANTS)
    body = []
    for n in names:
        s, cells = stations[n], []
        for p in airindex.POLLUTANTS:
            if p not in s["values"]:
                cells.append('<td class="na">–</td>')
                continue
            v = s["values"][p]
            lvl = airindex.level(p, v["value"])
            cells.append(f'<td style="background:{dim(INDEX[lvl], 0.45)}" '
                         f'title="{level_name(lvl)}">{value(v["value"])}</td>')
        road = f' <small>{T("roadside")}</small>' if s["type"] == "urban traffic" else ""
        body.append(f'<tr{" class=pick" if n == first else ""}><th class="st">{html.escape(n)}{road}'
                    f'</th>{"".join(cells)}</tr>')
    return (f'<div class="tablewrap"><table class="lim four"><thead><tr><th class="st">{T("Station")}'
            f'</th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


# --- How good the forecasts are --------------------------------------------------------------------
def skill_table(no2: dict | None, others: dict | None, live: dict) -> str:
    """Each pollutant's typical error, on past years and since the site went live."""
    rows = []
    if no2:
        m = {(x["horizon"], x["model"]): x for x in no2["metrics"] if x["test_year"] == "all"}
        a, b = m.get((1, "lightgbm_weather")), m.get((2, "lightgbm_weather"))
        if a and b:
            rows.append(("NO2", a["mae"], b["mae"], a["skill_vs_persistence_pct"],
                         live.get("track_record", {}).get("1", {})))
    for p, t in (others or {}).get("pollutants", {}).items():
        rows.append((p, t["1"]["mae"], t["2"]["mae"], t["1"]["skill_pct"],
                     live.get("track_record_all", {}).get(p, {}).get("1", {})))
    if not rows:
        return ""

    def so_far(t: dict) -> str:
        if t.get("days", 0) < 3:
            return "–"
        return T("{v} over {n} days", v=num(t["mae"], 1), n=t["days"])

    body = "".join(f'<tr><td>{name_of(p)}</td><td class="r">{num(a, 1)}</td><td class="r">{num(b, 1)}</td>'
                   f'<td class="r">{pct(s / 100)}</td><td class="r">{so_far(t)}</td></tr>'
                   for p, a, b, s, t in rows)
    return (f'<table class="tests skill"><thead><tr><th></th><th class="r">{T("Today")}</th>'
            f'<th class="r">{T("Tomorrow")}</th><th class="r">{T("Closer than “same as yesterday”")}'
            f'</th><th class="r">{T("Live so far")}</th></tr></thead><tbody>{body}</tbody></table>')


# the haze behind the particles, in each rating's own colour
_AIR = ", ".join(f"{c}{alpha} {(i + 0.5) / 6 * 100:.1f}%" for i, (c, alpha) in enumerate(
    zip(INDEX, ("4D", "3D", "3B", "47", "54", "61"), strict=True)))

CSS = f"""
.nowbar {{ background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 18px;
  padding: 20px 26px 17px; margin: 0 0 1rem; box-sizing: border-box; }}
.nowbar .nrow {{ display: flex; align-items: center; justify-content: space-between; gap: 18px 40px;
  min-height: 94px; }}
.nowbar .nq {{ flex: 0 0 auto; }}
.nowbar .nu {{ display: block; color: {MUTED}; font-size: 0.84rem; margin: 0 0 7px 18px; }}

/* the air band: particles thicken from clean to dirty air, and the mark is Madrid now */
.airband {{ margin-top: 17px; }}
.airband .air {{ position: relative; height: 38px; border-radius: 19px; background: {NIGHT};
  background: linear-gradient(90deg, {_AIR}), {NIGHT}; }}
.airband svg {{ position: absolute; inset: 0; width: 100%; height: 100%; border-radius: 19px;
  overflow: hidden; }}
.airband svg g {{ animation: air-drift 11s ease-in-out infinite alternate; }}
.airband svg g:nth-child(3n+1) {{ animation-duration: 15s; animation-direction: alternate-reverse; }}
.airband svg g:nth-child(3n) {{ animation-duration: 19s; }}
@keyframes air-drift {{ from {{ transform: translate(-5px, 1.5px); }}
  to {{ transform: translate(6px, -1.5px); }} }}
@media (prefers-reduced-motion: reduce) {{ .airband svg g {{ animation: none; }} }}
.airband .here {{ position: absolute; top: 50%; width: 20px; height: 20px; margin: -10px 0 0 -10px;
  border-radius: 50%; background: var(--c); border: 2.5px solid {TEXT}; box-sizing: border-box;
  box-shadow: 0 0 0 4px rgba(14, 26, 38, 0.55), 0 0 26px 5px var(--c); }}
.airband .steps {{ display: grid; grid-template-columns: repeat(6, 1fr); margin-top: 8px; }}
.airband .steps span {{ color: {MUTED}; font-size: 0.8rem; line-height: 1.25; text-align: center;
  padding: 0 4px; }}
.airband .steps .on {{ color: {TEXT}; font-weight: 600; }}
.nowbar.empty {{ color: {MUTED}; }}
.nowbar .nw {{ display: flex; flex-direction: column; min-width: 0; }}
.nowbar .nt {{ color: {TEXT}; font-size: 0.95rem; font-weight: 600; }}
.nowbar .nt small {{ color: {MUTED}; font-weight: 400; font-size: 0.86rem; margin-left: 8px; }}
.nowbar .nword {{ display: flex; align-items: center; gap: 11px; color: {TEXT}; font-size: 1.7rem;
  font-weight: 650; letter-spacing: -0.025em; line-height: 1.15; margin: 5px 0 3px; }}
.nowbar .nword i {{ flex: 0 0 auto; width: 15px; height: 15px; border-radius: 4px; }}
.nowbar .nc {{ color: {MUTED}; font-size: 0.9rem; line-height: 1.4; }}
.nowbar .np {{ display: grid; grid-template-columns: repeat(4, minmax(86px, auto)); gap: 0;
  flex: 0 0 auto; }}
.nowbar .np > div {{ display: flex; flex-direction: column; gap: 2px; padding: 2px 0 2px 18px;
  border-left: 1px solid {HAIRLINE}; }}
.nowbar .np span {{ color: {MUTED}; font-size: 0.84rem; }}
.nowbar .np b {{ color: {TEXT}; font-size: 1.32rem; font-weight: 600; letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums; line-height: 1.2; }}
.nowbar .np em {{ font-style: normal; color: {MUTED}; font-size: 0.8rem; padding-right: 14px;
  line-height: 1.3; }}
.nowbar .np .ix {{ width: 9px; height: 9px; margin-right: 6px; vertical-align: 0; }}
.nowbar .np .main span {{ color: {TEXT}; font-weight: 600; }}

.rword {{ min-width: 0; margin: 0.7rem 0 0.2rem; }}
.rword .n {{ display: block; color: {TEXT}; font-size: clamp(2.1rem, 4.6vw, 3.1rem); font-weight: 650;
  letter-spacing: -0.035em; line-height: 1.02; text-wrap: balance; overflow-wrap: normal;
  word-break: normal; }}
.card.quiet .rword .n {{ font-size: clamp(1.8rem, 3.2vw, 2.3rem); }}
.rword .n.long {{ font-size: clamp(1.45rem, 3.3vw, 2.6rem); }}
.card.quiet .rword .n.long {{ font-size: clamp(1.35rem, 2.1vw, 1.7rem); }}
.rword .u {{ display: block; color: {MUTED}; font-size: 0.95rem; line-height: 1.45; margin-top: 9px; }}
.pols {{ list-style: none; padding: 0; margin: 1.1rem 0 0; }}
.pols li {{ display: grid; grid-template-columns: 4rem minmax(40px, 1fr) 6.6rem 5.4rem;
  align-items: center; column-gap: 14px; margin: 0; padding: 7px 0; color: {MUTED};
  font-size: 0.92rem; }}
.pols .ptrack {{ position: relative; height: 5px; border-radius: 3px;
  background: linear-gradient(90deg, {_STEPS}); }}
.pols .ptrack i {{ position: absolute; top: 50%; width: 13px; height: 13px; margin: -6.5px 0 0 -6.5px;
  border-radius: 50%; box-shadow: 0 0 0 2.5px {RAISED}; }}
.pols b {{ display: grid; grid-template-columns: 2.4rem 1fr; column-gap: 8px; align-items: baseline;
  color: {TEXT}; font-weight: 600; text-align: right; font-variant-numeric: tabular-nums;
  white-space: nowrap; }}
.pols b small {{ color: {MUTED}; font-weight: 400; font-size: 0.8rem; text-align: left; }}
.pols .pl {{ line-height: 1.25; overflow-wrap: normal; word-break: normal; }}
.pols .main .pn, .pols .main .pl {{ color: {TEXT}; font-weight: 600; }}
.card.quiet .pols li {{ grid-template-columns: 3.4rem minmax(30px, 1fr) 2.2rem 5rem;
  column-gap: 11px; font-size: 0.89rem; }}
.card.quiet .pols b {{ display: block; }}
.card p.punit {{ font-size: 0.8rem; margin: 0.35rem 0 0; }}
.pstats b.w {{ font-size: 1.45rem; letter-spacing: -0.02em; line-height: 1.2; }}
table.lim.four td {{ min-width: 48px; }}
table.lim.four th.st small {{ color: {MUTED}; font-size: 0.74rem; margin-left: 4px; }}
table.lim.four tr.pick th.st {{ color: {SKY}; }}
.tests.skill {{ max-width: 700px; }}
@media (max-width: 760px) {{
  /* one column: the rating, the band it sits on, then the four pollutants */
  .nowbar {{ display: flex; flex-direction: column; padding: 18px; gap: 17px; }}
  .nowbar .nrow {{ display: contents; }}
  .nowbar.waiting {{ min-height: 316px; }}  /* so the page doesn't jump when the reading lands */
  .nowbar .airband {{ order: 1; margin-top: 0; }}
  .nowbar .nq {{ order: 2; }}
  .nowbar .nu {{ margin-left: 0; }}
  .airband .steps {{ display: flex; justify-content: space-between; }}
  .airband .steps span {{ display: none; padding: 0; }}
  .airband .steps span:first-child, .airband .steps span:last-child {{ display: block; }}
  .airband svg circle:nth-child(3n) {{ display: none; }}
  .nowbar .np {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
  .nowbar .np > div {{ padding-left: 9px; }}
  .nowbar .np > div:first-child {{ padding-left: 0; border-left: none; }}
  .nowbar .np em {{ padding-right: 4px; font-size: 0.74rem; overflow-wrap: anywhere; }}
  .nowbar .np .ix {{ display: none; }}
  .pols li, .card.quiet .pols li {{ column-gap: 10px; font-size: 0.86rem; }}
  .pols li {{ grid-template-columns: 3.2rem minmax(34px, 1fr) 5.7rem 5.5rem; }}
  .card.quiet .pols li {{ grid-template-columns: 3.2rem minmax(34px, 1fr) 2.1rem 5.5rem; }}
  .pols b {{ grid-template-columns: 2rem 1fr; column-gap: 6px; }}
  .pstats b.w {{ font-size: 1.12rem; }}
  .rword .n, .card.quiet .rword .n, .rword .n.long, .card.quiet .rword .n.long {{
    font-size: clamp(1.45rem, 7vw, 2rem); }}
  .tests.skill th, .tests.skill td {{ padding-right: 8px; font-size: 0.8rem; }}
}}
/* tablets: the two days still sit side by side, so the smaller card gives its picture's room
   to the word */
@media (min-width: 641px) and (max-width: 960px) {{
  .card.quiet .scene {{ display: none; }}
  .rword .n.long, .card.quiet .rword .n, .card.quiet .rword .n.long {{ font-size: 1.5rem; }}
}}
"""
