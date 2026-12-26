"""What the Map tab shows, for any pollutant and any moment: colours, labels, cards, legends.

A moment is "now" (the city's latest hour), a forecast day, or a past year. Now and the
forecast days share one shape, a dict of pollutant -> {city, stations, barrios}, where the
particles and SO2 have no `barrios` because they get one value for the whole city. The functions
here only turn those numbers into words and pictures; streamlit_app.py lays them out.
"""

from __future__ import annotations

import html
from collections import Counter

import numpy as np
import plotly.graph_objects as go
from i18n import T, es, num, ordinal, pct, value

from aire import airindex
from aire.theme import INDEX, MUTED, NIGHT, TEXT, haze, index_color

ALL = "all"
PICKER = (ALL, *airindex.POLLUTANTS)
POLLUTANT_NAMES = {"all": "Overall", "NO2": "NO₂", "O3": "Ozone", "PM10": "PM10", "PM2.5": "PM2.5",
                   "SO2": "SO₂"}
LEVEL_NAMES = {0: "Good", 1: "Fair", 2: "Moderate", 3: "Poor", 4: "Very poor", 5: "Extremely poor"}
LEVEL_WORDS = {0: "good", 1: "fair", 2: "moderate", 3: "poor", 4: "very poor", 5: "extremely poor"}
OZONE_NOW, OZONE_2030 = 25, 18  # days a year above 120 µg/m³ the EU allows, today and from 2030
MEASURED_AS = {"NO2": "24-hour average", "O3": "highest 8-hour average", "PM10": "24-hour average",
               "PM2.5": "24-hour average", "SO2": "24-hour average"}


def name_of(pollutant: str) -> str:
    return T(POLLUTANT_NAMES[pollutant])


def in_text(pollutant: str) -> str:
    """The pollutant inside a sentence: "ozone", but "NO₂"."""
    return name_of(pollutant).lower() if pollutant == "O3" else name_of(pollutant)


def the(pollutant: str) -> str:
    """The same after "because of" or as a subject, where Spanish needs its article."""
    if es():
        masculine = {"NO2": "el NO₂", "O3": "el ozono", "SO2": "el SO₂"}
        return masculine.get(pollutant, f"las {name_of(pollutant)}")
    return in_text(pollutant)


def level_name(level: int) -> str:
    return T(LEVEL_NAMES[level])


def level_word(level: int) -> str:
    """The rating beside a number, in lower case and short enough for a phone: Spain's
    "razonablemente buena" becomes "razonable"."""
    return T(LEVEL_WORDS[level])


def dot(color: str) -> str:
    return f'<i class="ix" style="background:{color}"></i>'


# --- One moment, rated -------------------------------------------------------------------
def by_area(blocks: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """neighbourhood -> pollutant -> {value, low, high}; the city's value for the particles and SO2."""
    names = next((  # NO2 is always spread; ozone too, except on a night its stations failed
        [r["name"] for r in b["barrios"]] for b in blocks.values() if b.get("barrios")), [])
    out: dict[str, dict[str, dict]] = {n: {} for n in names}
    for p, b in blocks.items():
        if b.get("barrios"):
            for r in b["barrios"]:
                out[r["name"]][p] = {"value": r["estimate"], "low": r["low"], "high": r["high"]}
        else:
            for n in names:
                out[n][p] = b["city"]
    return out


def rated(areas: dict[str, dict[str, dict]]) -> dict[str, dict]:
    return {n: airindex.overall({p: v["value"] for p, v in ps.items()}) for n, ps in areas.items()}


def city_level(ratings: dict[str, dict]) -> tuple[int, str, int]:
    """(the rating most neighbourhoods have, what sets it in most of them, how many have it).
    A tie goes to the worse rating, as in aire.analysis.pollutants.city_rating."""
    levels = Counter(r["level"] for r in ratings.values())
    top = max(levels, key=lambda k: (levels[k], k))
    causes = Counter(r["cause"] for r in ratings.values() if r["level"] == top)
    return top, causes.most_common(1)[0][0], levels[top]


def headline(ratings: dict[str, dict], when: str) -> str:
    """The city in one sentence: "Fair in 125 of 128 neighbourhoods right now, mainly because
    of ozone." """
    top, cause, n = city_level(ratings)
    if n == len(ratings):
        return (T("<strong>{level}</strong> in every neighbourhood {when}, mainly because of {cause}.",
                  level=level_name(top), when=when, cause=the(cause)) if top else
                T("<strong>{level}</strong> in every neighbourhood {when}.",
                  level=level_name(top), when=when))
    if not top:
        return T("<strong>{level}</strong> in {n} of {total} neighbourhoods {when}.",
                 level=level_name(top), n=n, total=len(ratings), when=when)
    return T("<strong>{level}</strong> in {n} of {total} neighbourhoods {when}, mainly because of "
             "{cause}.", level=level_name(top), n=n, total=len(ratings), when=when,
             cause=the(cause))


def level_bar(ratings: dict[str, dict]) -> str:
    """How many neighbourhoods are at each rating, as one bar with its key."""
    levels = Counter(r["level"] for r in ratings.values())
    total = sum(levels.values())
    parts = "".join(f'<span style="width:{levels[i] / total * 100:.2f}%;background:{INDEX[i]}"></span>'
                    for i in range(6) if levels[i])
    keys = "".join(f"<span>{dot(INDEX[i])}{level_name(i)} <b>{levels[i]}</b></span>"
                   for i in range(6) if levels[i])
    return f'<div class="lvbar" aria-hidden="true">{parts}</div><div class="lvkeys">{keys}</div>'


# --- The map's colours and labels ----------------------------------------------------------
def shaded(position: float) -> str:
    """A rating's colour, leaning up to a quarter of the way towards the next one as the air
    gets closer to it: neighbourhoods with the same rating still differ, and the step from
    one rating to the next stays plain."""
    level = int(position)
    return index_color(level + 0.5 + (position - level - 0.5) / 2)


def map_areas(pollutant: str, areas: dict[str, dict[str, dict]],
              ratings: dict[str, dict]) -> dict[str, dict]:
    out = {}
    for n, ps in areas.items():
        if pollutant == ALL:
            r = ratings[n]
            worst = airindex.position(r["cause"], ps[r["cause"]]["value"])
            out[n] = {"fill": shaded(worst), "big": level_name(r["level"]),
                      "small": T("main cause: {cause}", cause=in_text(r["cause"])) if r["level"]
                      else T("every pollutant is low")}
        elif pollutant in ps:
            v = ps[pollutant]
            out[n] = {"fill": index_color(airindex.position(pollutant, v["value"])),
                      "big": f'{value(v["value"])} µg/m³',
                      "small": T("likely {lo} to {hi}", lo=value(v["low"]), hi=value(v["high"]))}
    return out


def map_stations(pollutant: str, blocks: dict[str, dict], where: dict[str, dict],
                 note: str) -> list[dict]:
    """The dots: every station that measures the pollutant (any of them, on Overall), in the
    colour of its own reading."""
    seen: dict[str, dict[str, float]] = {}
    for p, b in blocks.items():
        if pollutant in (ALL, p):
            for s in b["stations"]:
                seen.setdefault(s["name"], {})[p] = s["value"]
    out = []
    for n, values in seen.items():
        if n not in where:
            continue
        at, road = where[n], where[n]["station_type"] == "urban traffic"
        by_road = T(", by a busy road") if road else ""
        if pollutant == ALL:
            r = airindex.overall(values)
            big, fill = level_name(r["level"]), INDEX[r["level"]]
            small = "<br>".join(f"{name_of(p)} {value(values[p])} µg/m³"
                                for p in airindex.POLLUTANTS if p in values)
            small += f"<br>{note}{by_road}"
        else:
            v = values[pollutant]
            big, fill = f"{value(v)} µg/m³", index_color(airindex.position(pollutant, v))
            small = f"{note}{by_road}"
        out.append({"name": n, "lon": at["longitude"], "lat": at["latitude"], "fill": fill,
                    "big": big, "small": small})
    return out


def legend_overall(dots: bool) -> str:
    return (f'<div class="legend"><div class="lt">{T("European Air Quality Index")}</div>'
            f"{level_key()}{_dot_key(dots)}</div>")


def legend_pollutant(pollutant: str, when: str, dots: bool) -> str:
    """One pollutant's key: its own µg/m³ under the index's colours, one step per rating."""
    b, steps = airindex.BANDS[pollutant], 4
    stops = ", ".join(f"{index_color(i / 4)} {i / 4 / steps * 100:.1f}%" for i in range(4 * steps + 1))
    who = T("WHO guideline")
    ticks = (f'<span style="left:0">0</span><span style="left:25%">{b[0]}</span>'
             f'<span style="left:50%">{b[1]}<br>{who}</span><span style="left:75%">{b[2]}</span>'
             f'<span style="left:100%">{b[3]}+</span>')
    title = T("{pollutant}, µg/m³, {when}", pollutant=name_of(pollutant), when=when)
    return (f'<div class="legend"><div class="lt">{title}</div>'
            f'<div class="ramp" style="background:linear-gradient(90deg,{stops})"></div>'
            f'<div class="ticks">{ticks}</div>{_dot_key(dots)}</div>')


def legend_year(title: str, lo: float, hi: float, ticks: list[tuple[float, str]], dots: bool,
                *, reverse: bool = False, plus: bool = True) -> str:
    def color(v: float) -> str:
        return haze(lo + hi - v, lo, hi) if reverse else haze(v, lo, hi)

    stops = ", ".join(f"{color(lo + (hi - lo) * i / 8)} {i / 8 * 100:.0f}%" for i in range(9))
    marks = "".join(f'<span style="left:{(v - lo) / (hi - lo) * 100:.1f}%">{v:g}'
                    f'{"+" if plus and v == hi else ""}{f"<br>{t}" if t else ""}</span>'
                    for v, t in ticks)
    return (f'<div class="legend"><div class="lt">{title}</div>'
            f'<div class="ramp" style="background:linear-gradient(90deg,{stops})"></div>'
            f'<div class="ticks">{marks}</div>{_dot_key(dots)}</div>')


def _dot_key(dots: bool) -> str:
    if not dots:
        return ""
    return (f'<div class="keys"><span><i style="background:{NIGHT};box-shadow:inset 0 0 0 2px #F4F7FA">'
            f'</i>{T("Station, in the colour of its own reading")}</span></div>')


# --- Cards: now and the forecast days --------------------------------------------------------
def _pollutant_facts(values: dict[str, dict]) -> str:
    rows = []
    for p in airindex.POLLUTANTS:
        if p in values:
            v = values[p]["value"]
            lvl = airindex.level(p, v)
            rows.append(f'<li><span>{dot(INDEX[lvl])}{name_of(p)}</span><b>{value(v)} µg/m³, '
                        f"{level_word(lvl)}</b></li>")
    return "".join(rows)


def city_card(pollutant: str, blocks: dict[str, dict], areas: dict, ratings: dict, when: str) -> str:
    """Nothing picked yet: the whole city."""
    tap = f'<p>{T("Tap a neighbourhood, or search above.")}</p>'
    if pollutant == ALL:
        cities = {p: b["city"] for p, b in blocks.items()}
        return (f'<div class="card quiet"><p class="say">{headline(ratings, when)}</p>'
                f'{level_bar(ratings)}<ul class="facts">{_pollutant_facts(cities)}</ul>'
                f'<p>{T("City averages. The worst pollutant sets the rating.")}</p>{tap}</div>')
    if pollutant not in blocks:
        return missing_card(pollutant)
    b = blocks[pollutant]
    lvl = airindex.level(pollutant, b["city"]["value"])
    if not b.get("barrios"):
        c = b["city"]
        return ('<div class="card quiet"><p class="say">'
                + T("About <strong>{v} µg/m³</strong> of {pollutant} across the whole city {when}: "
                    "<strong>{level}</strong>.", v=value(c["value"]), pollutant=in_text(pollutant),
                    when=when, level=level_name(lvl).lower())
                + f"</p><p>{same_everywhere(pollutant)}</p></div>")
    lo = min(b["barrios"], key=lambda r: r["estimate"])
    hi = max(b["barrios"], key=lambda r: r["estimate"])
    who = airindex.BANDS[pollutant][1]
    over = sum(airindex.level(pollutant, r["estimate"]) > 1 for r in b["barrios"])
    return ('<div class="card quiet"><p class="say">'
            + T("From <strong>{lo}</strong> in {lo_name} to <strong>{hi}</strong> µg/m³ in {hi_name}.",
                lo=value(lo["estimate"]), lo_name=html.escape(lo["name"]),
                hi=value(hi["estimate"]), hi_name=html.escape(hi["name"]))
            + "</p><p>"
            + (T("<strong>{n} of {total}</strong> neighbourhoods are above the WHO's short-term "
                 "guideline ({who} µg/m³).", n=over, total=len(b["barrios"]), who=who) if over else
               T("Every neighbourhood is within the WHO's short-term guideline ({who} µg/m³).", who=who))
            + f"</p>{tap}</div>")


def same_everywhere(pollutant: str) -> str:
    if pollutant == "SO2":
        return T("SO₂ comes mostly from burning fuel with sulphur in it, such as coal or heavy oil. "
                 "Madrid has little of it and few stations still measure it, so the city gets one "
                 "value. Turn on the stations to see each reading.")
    return T("{pollutant} comes mostly from the wider region and barely changes from one "
             "neighbourhood to the next, so the city gets one value. Turn on the stations to see "
             "each reading.", pollutant=name_of(pollutant))


def missing_card(pollutant: str) -> str:
    return ('<div class="card quiet"><p>'
            + T("There aren't enough {pollutant} readings to show this right now.",
                pollutant=in_text(pollutant)) + "</p></div>")


def area_card(pollutant: str, name: str, blocks: dict, areas: dict, ratings: dict, when: str, *,
              opener: str, near: tuple[str, float] | None, measured: bool) -> str:
    """One neighbourhood. `near` is the nearest station that measures the pollutant."""
    ps, r = areas[name], ratings[name]
    if pollutant == ALL:
        why = (T("Main cause: <b>{cause}</b>", cause=in_text(r["cause"])) if r["level"]
               else T("Every pollutant is low"))
        return (f'<div class="card">{opener}<div class="name">'
                f'<i style="background:{INDEX[r["level"]]}"></i>{html.escape(name)}</div>'
                f'<div class="big word"><span class="n">{level_name(r["level"])}</span></div>'
                f'<div class="level"><span>{why}, {when}</span></div>'
                f'<ul class="facts">{_pollutant_facts(ps)}</ul>'
                f'<p>{T("The worst pollutant sets the rating.")} {advice(r["level"])}</p></div>')
    if pollutant not in ps:
        return missing_card(pollutant)
    v = ps[pollutant]
    lvl, who = airindex.level(pollutant, v["value"]), airindex.BANDS[pollutant][1]
    color = index_color(airindex.position(pollutant, v["value"]))
    against = (T("within the WHO's short-term guideline ({who})", who=who) if lvl <= 1
               else T("above the WHO's short-term guideline ({who})", who=who))
    facts = ""
    rows = blocks[pollutant].get("barrios")
    if rows:
        rank = next(x["rank"] for x in rows if x["name"] == name)
        facts += (f'<li><span>{T("Compared with the city")}</span><b>'
                  + T("{rank} lowest of {total}", rank=ordinal(rank), total=len(rows)) + "</b></li>")
    if near:
        s = next((x for x in blocks[pollutant]["stations"] if x["name"] == near[0]), None)
        if s:
            label = (T("Measured at {station}, {km} km away", station=html.escape(near[0]),
                       km=num(near[1], 1)) if measured else
                     T("Forecast at {station}, {km} km away", station=html.escape(near[0]),
                       km=num(near[1], 1)))
            facts += f'<li><span>{label}</span><b class="nw">{value(s["value"])} µg/m³</b></li>'
    note = "" if rows else f"<p>{same_everywhere(pollutant)}</p>"
    kind = when if measured else T("forecast, {when}", when=when)
    return (f'<div class="card">{opener}<div class="name"><i style="background:{color}"></i>'
            f'{html.escape(name)}</div><div class="big small"><span class="n">{value(v["value"])}</span>'
            f'<span class="u">µg/m³ {in_text(pollutant)}<br>{kind}</span></div>'
            f'<div class="level"><i style="background:{color}"></i><span><b>{level_name(lvl)}</b>: '
            f"{against}</span></div><p>"
            + T("Likely between {lo} and {hi}.", lo=value(v["low"]), hi=value(v["high"]))
            + f'</p>{note}<ul class="facts">{facts}</ul></div>')


def advice(level: int) -> str:
    """What the rating means for a day outside, after the EEA's health messages."""
    if level <= 1:
        return T("A normal day outdoors for almost everyone.")
    if level == 2:
        return T("Fine for most people; if you have asthma or a heart condition, watch for symptoms "
                 "during hard exercise.")
    return T("Worth cutting down on hard exercise outdoors, above all for children, older people and "
             "anyone with asthma or a heart condition.")


# --- Past years: days at each rating -----------------------------------------------------------
def good_days(levels: list[int]) -> int:
    return levels[0] + levels[1]


def typical(y: dict) -> int:
    """Days rated Fair or better in the middle neighbourhood of the city."""
    return int(np.median([good_days(b["levels"]) for b in y["overall"]["barrios"].values()]))


def causes_sentence(causes: np.ndarray) -> str:
    total = causes.sum()
    if not total:
        return ""
    order = np.argsort(-causes)
    first, second = (airindex.POLLUTANTS[i] for i in order[:2])
    return T("On the other days the rating was set by {first} {a} of the time and by {second} {b}.",
             first=the(first), a=pct(causes[order[0]] / total), second=the(second),
             b=pct(causes[order[1]] / total))


def year_card(y: dict, year: str, name: str | None, opener: str) -> str:
    rows = y["overall"]["barrios"]
    days = y["overall"]["days"]
    if not name:
        lo = min(rows, key=lambda n: good_days(rows[n]["levels"]))
        hi = max(rows, key=lambda n: good_days(rows[n]["levels"]))
        causes = np.sum([b["causes"] for b in rows.values()], axis=0)
        return ('<div class="card quiet"><p class="say">'
                + T("In {year} the air was fair or better on <strong>{n}</strong> of {days} days in a "
                    "typical neighbourhood.", year=year, n=typical(y), days=days)
                + "</p><p>" + T("From <strong>{lo}</strong> days in {lo_name} to <strong>{hi}</strong> "
                                "in {hi_name}.", lo=good_days(rows[lo]["levels"]),
                                lo_name=html.escape(lo), hi=good_days(rows[hi]["levels"]),
                                hi_name=html.escape(hi))
                + f"</p><p>{causes_sentence(causes)}</p>"
                + f'<p>{T("Tap a neighbourhood, or search above.")}</p></div>')
    b = rows[name]
    n = good_days(b["levels"])
    order = sorted(rows, key=lambda k: -good_days(rows[k]["levels"]))
    facts = "".join(f"<li><span>{dot(INDEX[i])}{level_name(i)}</span><b>"
                    + T("{n} days", n=b["levels"][i]) + "</b></li>"
                    for i in range(6) if b["levels"][i])
    return (f'<div class="card">{opener}<div class="name"><i style="background:{year_color(n)}"></i>'
            f'{html.escape(name)}</div><div class="big small"><span class="n">{n}</span>'
            f'<span class="u">{T("days fair or better", )}<br>'
            + T("of {days} in {year}", days=days, year=year) + "</span></div><p>"
            + T("{rank} best of {total} neighbourhoods.", rank=ordinal(order.index(name) + 1),
                total=len(rows)) + f' {causes_sentence(np.array(b["causes"]))}</p>'
            f'<ul class="facts">{facts}</ul></div>')


GOOD_DAYS_SCALE = (0, 240)


def year_color(days: float) -> str:
    lo, hi = GOOD_DAYS_SCALE
    return haze(hi + lo - days, lo, hi)


def year_bars(years: dict[str, dict], name: str | None) -> go.Figure:
    """Every rated day since 2014, stacked by rating: one bar a year, as a share of its days."""
    shown = [y for y in sorted(years) if "overall" in years[y]]
    fig = go.Figure()
    for i in range(6):
        share, n = [], []
        for y in shown:
            o = years[y]["overall"]
            d = (o["barrios"][name]["levels"][i] if name else
                 float(np.mean([b["levels"][i] for b in o["barrios"].values()])))
            share.append(d / o["days"] * 100)
            n.append(round(d))
        if max(n) >= 1:
            fig.add_bar(x=shown, y=share, name=level_name(i), customdata=n,
                        marker=dict(color=INDEX[i], line=dict(color=NIGHT, width=1)),
                        hovertemplate="%{customdata} " + T("days") + ", %{y:.0f}%")
    fig.update_layout(barmode="stack", bargap=0.18, showlegend=False)  # level_key() is its key
    # every other year, counting back from the latest, so the labels fit on a phone
    fig.update_xaxes(type="category", tickangle=0, tickvals=shown[::-1][::2][::-1])
    fig.update_yaxes(range=[0, 100], ticksuffix="%")
    return fig


def level_key() -> str:
    return ('<div class="lvkeys">' + "".join(f"<span>{dot(INDEX[i])}{level_name(i)}</span>"
                                             for i in range(6)) + "</div>")


def ozone_card(y: dict, year: str, name: str | None, opener: str) -> str:
    rows = y["O3"]["barrios"]
    if not name:
        lo, hi = min(rows, key=lambda r: r["estimate"]), max(rows, key=lambda r: r["estimate"])
        over = sum(r["estimate"] > OZONE_NOW for r in rows)
        return ('<div class="card quiet"><p class="say">'
                + T("From <strong>{lo}</strong> days in {lo_name} to <strong>{hi}</strong> in "
                    "{hi_name}.", lo=f"{lo['estimate']:.0f}", lo_name=html.escape(lo["name"]),
                    hi=f"{hi['estimate']:.0f}", hi_name=html.escape(hi["name"]))
                + "</p><p>" + T("Days in {year} when ozone went above 120 µg/m³ for 8 hours. The EU "
                                "allows {now} a year today and {then} from 2030, averaged over three "
                                "years.", year=year, now=OZONE_NOW, then=OZONE_2030)
                + "</p><p>" + T("<strong>{n} of {total}</strong> neighbourhoods had more than {now}.",
                                n=over, total=len(rows), now=OZONE_NOW)
                + f'</p><p>{T("Ozone is highest away from traffic, because exhaust fumes destroy it.")}'
                + f'</p><p>{T("Tap a neighbourhood, or search above.")}</p></div>')
    r = next(x for x in rows if x["name"] == name)
    s = next((x for x in y["O3"]["stations"] if x["station_name"] == r["nearest_station"]), None)
    facts = (f'<li><span>{T("Compared with the city")}</span><b>'
             + T("{rank} fewest of {total}", rank=ordinal(r["rank"]), total=len(rows)) + "</b></li>")
    if s:
        facts += ("<li><span>" + T("Measured at {station}, {km} km away",
                                   station=html.escape(r["nearest_station"]),
                                   km=num(r["nearest_km"], 1))
                  + '</span><b class="nw">' + T("{n} days", n=f"{s['value']:.0f}") + "</b></li>")
    return (f'<div class="card">{opener}<div class="name"><i style="background:'
            f'{haze(r["estimate"], 0, 70)}"></i>{html.escape(name)}</div>'
            f'<div class="big small"><span class="n">{r["estimate"]:.0f}</span><span class="u">'
            f'{T("days above the ozone target")}<br>{T("in {year}", year=year)}</span></div><p>'
            + T("Likely between {lo} and {hi}.", lo=f"{r['low']:.0f}", hi=f"{r['high']:.0f}") + " "
            + T("The EU allows {now} a year today and {then} from 2030, averaged over three years.",
                now=OZONE_NOW, then=OZONE_2030) + f'</p><ul class="facts">{facts}</ul></div>')


def so2_card(y: dict, year: str, lim: dict[str, float]) -> str:
    c, eu30 = y["SO2"], lim["eu_2030"]
    v, at = c["city"], [s["value"] for s in c["stations"]]
    verdict = (T("within the 2030 limit ({eu})", eu=f"{eu30:g}") if v <= eu30 else
               T("above the 2030 limit ({eu})", eu=f"{eu30:g}"))
    return ('<div class="card quiet"><p class="say">'
            + T("About <strong>{v} µg/m³</strong> of {pollutant} across the city in {year}.",
                v=value(v), pollutant=name_of("SO2"), year=year)
            + f"</p><p>{T('That is')} {verdict}. "
            + T("There is no yearly health limit today, and the WHO only sets a daily guideline, "
                "{who}.", who=airindex.BANDS["SO2"][1])
            + f'</p><p>{same_everywhere("SO2")}</p><p>'
            + T("Its {n} stations averaged from {lo} to {hi} µg/m³.", n=len(at), lo=value(min(at)),
                hi=value(max(at))) + "</p></div>")


def particles_card(y: dict, year: str, pollutant: str, lim: dict[str, float]) -> str:
    c = y[pollutant]
    who, eu30, eu = lim["who_2021"], lim["eu_2030"], lim["eu_2008"]
    v = c["city"]
    if v <= who:
        verdict = T("within the WHO guideline ({who})", who=f"{who:g}")
    elif v <= eu30:
        verdict = T("above the WHO guideline ({who}), within the 2030 limit ({eu})", who=f"{who:g}",
                    eu=f"{eu30:g}")
    else:
        verdict = T("above the 2030 limit ({eu30}), within today's ({eu})", eu30=f"{eu30:g}",
                    eu=f"{eu:g}")
    # EEA, burden of disease in the EU in 2022: 239,000 deaths from PM2.5, 70,000 from ozone
    # and 48,000 from NO₂. The daily rating can't show harm that builds up over years.
    harm = ("<p>" + T("Over the years PM2.5 does the most harm: in 2022 it was linked to about "
                      "239,000 deaths in the EU, against 70,000 for ozone and 48,000 for NO₂ "
                      "(European Environment Agency).") + "</p>" if pollutant == "PM2.5" else "")
    return ('<div class="card quiet"><p class="say">'
            + T("About <strong>{v} µg/m³</strong> of {pollutant} across the city in {year}.",
                v=value(v), pollutant=name_of(pollutant), year=year)
            + f"</p><p>{T('That is')} {verdict}.</p>{harm}<p>{same_everywhere(pollutant)}</p><p>"
            + T("From {lo} to {hi} µg/m³ at the {n} stations that measure it.",
                lo=value(min(s["value"] for s in c["stations"])),
                hi=value(max(s["value"] for s in c["stations"])), n=len(c["stations"]))
            + "</p></div>")


# --- How the map is made --------------------------------------------------------------------------
METHOD_NAMES = {"traffic": "Position and nearby traffic", "slope": "Position in the city",
                "from NO2": "Worked out from NO₂", "average": "City average"}


def tests_table(tests: dict) -> str:
    """Each pollutant's methods and how far off they were on hidden stations."""
    rows = []
    for p in airindex.POLLUTANTS:
        for r in tests["day"]["scores"].get(p, []):
            mark = f' <b>{T("(used)")}</b>' if r["chosen"] else ""
            rows.append(f"<tr><td>{name_of(p)}</td><td>{T(METHOD_NAMES[r['method']])}{mark}</td>"
                        f'<td class="r">{num(r["mae"], 1)}</td></tr>')
    return (f'<table class="tests"><thead><tr><th>{T("Pollutant")}</th><th>{T("Method")}</th>'
            f'<th class="r">{T("Typical error, µg/m³")}</th></tr></thead><tbody>{"".join(rows)}'
            "</tbody></table>")


CSS = f"""
.ix {{ display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 8px;
  vertical-align: -1px; }}
.card p.say {{ color: {TEXT}; font-size: 1.08rem; margin: 0; }}
.lvbar {{ display: flex; gap: 2px; height: 12px; margin: 1rem 0 0.6rem; }}
.lvbar span {{ border-radius: 3px; min-width: 3px; }}
.lvkeys {{ display: flex; flex-wrap: wrap; gap: 5px 16px; color: {MUTED}; font-size: 0.84rem; }}
.lvkeys b {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; }}
.big.word .n {{ font-size: clamp(2rem, 4.2vw, 2.7rem); line-height: 1.05; }}
.level b {{ color: {TEXT}; }}
.facts li b.nw {{ white-space: nowrap; }}
.tests {{ border-collapse: collapse; width: 100%; max-width: 560px; font-size: 0.9rem;
  margin: 0.6rem 0 0.4rem; }}
.tests th {{ text-align: left; color: {MUTED}; font-weight: 500; }}
.tests th, .tests td {{ padding: 7px 14px 7px 0; border: 0; border-bottom: 1px solid #22364A; }}
.tests .r {{ text-align: right; padding-right: 0; font-variant-numeric: tabular-nums; }}
"""

