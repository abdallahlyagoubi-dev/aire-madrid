"""What the Today tab says: the live reading, a card per forecast day, your street, the
stations, and how good the forecasts are.

The day's rating is the one most neighbourhoods have, the same count as the Map's headline,
so the two tabs can't disagree. It is a word, not a number: the pollutant that sets it
changes with the season (NO₂ in winter, ozone in summer) and their µg/m³ can't be compared.
Functions here only turn numbers into words and pictures; streamlit_app.py lays them out.
"""

from __future__ import annotations

import html

import pandas as pd
from airmap import (
    advice,
    by_copernicus,
    city_level,
    dot,
    good_days,
    in_text,
    level_name,
    level_word,
    name_of,
    rated,
    the,
)
from airmap import by_area as areas_of
from i18n import T, es, joined, num, ordinal, pct, value

from aire import airindex
from aire.theme import HAIRLINE, INDEX, MUTED, RAISED, SKY, TEXT, dim, index_color

EU_DAILY_NO2 = 50.0  # EU daily limit from 2030


# --- The day in one rating -----------------------------------------------------------------
def rate(blocks: dict[str, dict]) -> dict:
    """The city's rating for a moment: {level, cause, n, total, position}. `position` places
    the main pollutant's city average on the index, within the rating, for colours."""
    ratings = rated(areas_of(blocks))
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


def lede(days: list[tuple[str, dict]]) -> str:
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
    return T("Air quality is forecast to be {days}.", days=said)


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


RECENT = ("Recent NO₂", "Recent levels")  # worded apart when the newest readings are days old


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


def old_readings(day: dict) -> bool:
    """Whether the forecast had to start from readings several days old. Two days ahead is
    normal: tomorrow's forecast, or today's in the small hours."""
    return day.get("horizon", 1) > 2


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
        if d["group"] in RECENT and old_readings(day):
            word = (T("high levels in the last readings") if rises else
                    T("low levels in the last readings"))
        elif pollutant == "NO2":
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


def now_strip(hour: dict | None, *, waiting: bool = False) -> str:
    """The city's latest hour, across the top of the page."""
    if hour is None:
        text = (T("Reading the city's stations…") if waiting else
                T("The city's live readings aren't answering right now; the forecast is below."))
        return f'<div class="nowbar empty"><span>{text}</span></div>'
    blocks, estimate = hour["pollutants"], "starts_at" in hour
    at = pd.Timestamp(hour["starts_at"] if estimate else hour["ends_at"])
    when = (T("Copernicus estimate for {hour}", hour=f"{at:%H:%M}") if estimate else
            T("measured at {hour}", hour=f"{at:%H:%M}"))
    instead = T("The city's stations aren't answering, so this is an estimate.") if estimate else ""
    instead = instead and f'<span class="nc">{instead}</span>'
    r = rate(blocks)
    cells = "".join(
        f'<div{" class=main" if p == r["cause"] and r["level"] else ""}><span>{name_of(p)}</span>'
        f'<b>{value(blocks[p]["city"]["value"])}</b>'
        f'<em>{dot(INDEX[airindex.level(p, blocks[p]["city"]["value"])])}'
        f'{level_word(airindex.level(p, blocks[p]["city"]["value"]))}</em></div>'
        for p in airindex.POLLUTANTS if p in blocks)
    c = INDEX[r["level"]]  # the card is the air: it takes the rating's colour, on the rating's side
    return (f'<div class="nowbar air" style="--air1:{c}70;--air2:{c}2E;--air0:{c}00;--edge:{c}55">'
            f'<div class="nw"><span class="nt">'
            f'{T("Air quality right now")}'
            f"<small>{when}</small></span>"
            f'<b class="nword"><i style="background:{INDEX[r["level"]]}"></i>{level_name(r["level"])}</b>'
            f'<span class="nc">{because(r)}, {spread_of(r)}</span>{instead}</div>'
            f'<div class="nq"><span class="nu">{T("Pollution in the air, µg/m³")}</span>'
            f'<div class="np">{cells}</div></div></div>')


def day_body(day: dict | None, blocks: dict[str, dict], r: dict, *, main: bool) -> dict[str, str]:
    """The parts of a forecast day's card: heading, details and explanation. `day` is None for
    Copernicus's figures, which come without stations, weather or reasons."""
    limit = (" " + T("NO₂ passes the EU daily limit at <strong>{n} of {total}</strong> stations.",
                     n=len(day["above_limit"]), total=len(day["stations"]))
             if day and day["above_limit"] else "")
    word = level_name(r["level"])
    long = " long" if max(map(len, word.split())) > 9 else ""  # "Razonablemente", "Desfavorable"
    return {
        "head": (f'<div class="rword"><span class="n{long}">{word}</span>'
                 f'<span class="u">{because(r)}<br>{spread_of(r)}</span></div>'),
        "body": (pollutant_rows(blocks, r["cause"] if r["level"] else None, ranges=main and bool(day))
                 + f'<p class="punit">{T("City averages in µg/m³, each on its own scale.")}</p>'
                 + (f'<p class="why">{why(day, r["cause"])}</p>' if day else "")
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
    estimate = bool(now) and by_copernicus(now)
    for blocks, when in ((now, T("Now (estimate)") if estimate else T("Now")), (today, T("Today"))):
        ps = areas_of(blocks).get(name) if blocks else None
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
def by_station(blocks: dict[str, dict]) -> dict[str, dict]:
    """station -> {code, type, values: {pollutant: {value, low, high}}}."""
    out: dict[str, dict] = {}
    for p in airindex.POLLUTANTS:
        for s in blocks.get(p, {}).get("stations", []):
            out.setdefault(s["name"], {"code": str(s["code"]), "type": s["type"], "values": {}})
            out[s["name"]]["values"][p] = s
    return out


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


CSS = f"""
.nowbar {{ display: flex; align-items: center; justify-content: space-between; gap: 18px 40px;
  background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 18px; padding: 18px 26px;
  margin: 0 0 1rem; min-height: 136px; box-sizing: border-box; }}
.nowbar.air {{ border-color: var(--edge); background: {RAISED};
  background: radial-gradient(ellipse 54% 190% at 0% 50%, var(--air1), var(--air2) 48%, var(--air0)),
    {RAISED}; }}
.nowbar.air .nc, .nowbar.air .nt small {{ color: #CDD7DF; }}
.nowbar .nq {{ flex: 0 0 auto; }}
.nowbar .nu {{ display: block; color: {MUTED}; font-size: 0.84rem; margin: 0 0 7px 18px; }}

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
  .nowbar {{ flex-direction: column; align-items: stretch; padding: 18px; gap: 16px; }}
  .nowbar.air {{ background: radial-gradient(ellipse 125% 58% at 0% 0%, var(--air1), var(--air2) 50%,
    var(--air0)), {RAISED}; }}
  .nowbar .nu {{ margin-left: 0; }}
  /* columns as wide as their words, so the colour squares fit beside "desfavorable" */
  .nowbar .np {{ grid-template-columns: repeat(4, minmax(0, auto)); justify-content: space-between; }}
  .nowbar .np > div {{ padding-left: 9px; }}
  .nowbar .np > div:first-child {{ padding-left: 0; border-left: none; }}
  .nowbar .np em {{ display: flex; align-items: baseline; gap: 5px; padding-right: 3px;
    font-size: 0.74rem; }}
  .nowbar .np .ix {{ flex: 0 0 auto; width: 8px; height: 8px; margin: 0; border-radius: 2px; }}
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
@media (max-width: 400px) {{
  .nowbar .np > div {{ padding-left: 7px; }}
  .nowbar .np em {{ gap: 4px; padding-right: 0; font-size: 0.68rem; }}
}}
"""
