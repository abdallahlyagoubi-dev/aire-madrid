"""The Today page's words: the city's rating, the pollutant behind it and the explanation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from aire import airindex
from aire.analysis.pollutants import city_rating
from aire.moments import by_area, rated

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
today = pytest.importorskip("today")
airmap = pytest.importorskip("airmap")


def _blocks(no2, o3, pm10=(10.0, 10.0, 10.0), pm25=4.0, so2=3.0) -> dict:
    """Three neighbourhoods and one station."""
    def block(values, barrios=True):
        c = {"value": float(np.mean(values)), "low": 1.0, "high": 2.0}
        out = {"city": c, "stations": [{"code": 1, "name": "A", "type": "urban traffic",
                                        "value": values[0], "low": 1.0, "high": 2.0}]}
        if barrios:
            out["barrios"] = [{"name": f"N{i}", "estimate": v, "low": v, "high": v, "rank": i + 1}
                              for i, v in enumerate(values)]
        return out
    return {"NO2": block(no2), "O3": block(o3), "PM10": block(pm10, False),
            "PM2.5": block([pm25], False), "SO2": block([so2], False)}


def _day(**weather) -> dict:
    w = {"temperature_max_c": 9, "cloud_cover_pct": 20, "precipitation_mm": 0, "wind_rank": 0.1,
         "mixing_rank": 0.1, "mixing_mean_m": 150, "pressure_rank": 0.8} | weather
    return {"date": "2026-12-22", "city": {"value": 45.0}, "baseline": 31.0, "weather": w,
            "drivers": [{"group": "Wind", "ugm3": 6.0}, {"group": "Temperature and sun", "ugm3": -4.0},
                        {"group": "Mixing height", "ugm3": 5.0}, {"group": "Station", "ugm3": 9.0}],
            "pollutants": {"O3": {"city": {"value": 150.0}, "baseline": 77.0, "drivers": [
                {"group": "Temperature and sun", "ugm3": 31.0}, {"group": "Wind", "ugm3": -4.0}]}}}


def test_the_main_pollutant_changes_with_the_day():
    winter = today.rate(_blocks([40, 45, 50], [40, 45, 50]))
    summer = today.rate(_blocks([15, 16, 17], [150, 155, 118]))
    assert (winter["cause"], winter["level"], winter["n"]) == ("NO2", 2, 3)
    assert (summer["cause"], summer["level"], summer["n"]) == ("O3", 3, 2)
    assert "mainly ozone" in today.because(summer) and "2 of 3" in today.spread_of(summer)


def test_today_and_the_map_give_the_same_rating():
    """The page's rating, the map's headline and the table behind "ask the data"."""
    live = json.loads((APP.parent / "reports" / "live_forecast.json").read_text())
    for d in live["days"]:
        blocks = {"NO2": d, **d["pollutants"]}
        ratings = rated(by_area(blocks))
        r = today.rate(blocks)
        assert airmap.level_name(r["level"]) in airmap.headline(ratings, "today")
        pol = list(airindex.POLLUTANTS)
        level = np.array([x["level"] for x in ratings.values()])
        cause = np.array([pol.index(x["cause"]) for x in ratings.values()])
        assert city_rating(level, cause) == (r["level"], pol.index(r["cause"]))


def test_a_tie_goes_to_the_worse_rating():
    ratings = {"a": {"level": 1, "cause": "NO2"}, "b": {"level": 2, "cause": "O3"}}
    assert airmap.city_level(ratings) == (2, "O3", 1)
    assert city_rating(np.array([1, 2]), np.array([0, 1])) == (2, 1)


def test_the_reasons_are_the_main_pollutants_own():
    no2, o3 = today.why(_day(), "NO2"), today.why(_day(temperature_max_c=36), "O3")
    assert no2.startswith("Expect more NO₂") and "little wind" in no2 and "low lid" in no2
    assert o3.startswith("Expect more ozone") and "sun and heat" in o3


def test_no_mild_weather_on_a_freezing_day():
    assert "mild" not in today.why(_day(temperature_max_c=9), "NO2")
    assert "mild" in today.why(_day(temperature_max_c=21), "NO2")


def test_no_reason_is_made_up_when_there_is_none():
    day = _day()
    del day["pollutants"]["O3"]["drivers"]  # a forecast made before the reasons were added
    assert today.why(day, "O3") == ""
    assert today.why(day, "PM10") == ""


def test_a_station_shows_only_what_it_measures():
    b = _blocks([40, 40, 40], [90, 90, 90])
    b["PM10"]["stations"] = []
    out = today.station_table(b)
    assert out.count('class="na"') == 1 and "roadside" in out
    row = today.station_frame(b, "Today")["values"][0]
    assert 2 <= row[1] < 3 and "PM10" not in row[5]


def _from_the_app(*names: str, **scope):
    """Functions of the app file, which can't be imported: it draws the page."""
    from ast import FunctionDef, parse, unparse

    for f in parse((APP / "streamlit_app.py").read_text()).body:
        if isinstance(f, FunctionDef) and f.name in names:
            exec(unparse(f), scope)
    return [scope[n] for n in names]


def test_so2_is_judged_by_days_where_it_has_no_yearly_limit():
    import pandas as pd

    from aire.warehouse import open_published
    con = open_published()
    _, daily_limit, compliance = _from_the_app(
        "limits", "daily_limit", "compliance", pd=pd,
        q=lambda sql, params=(): con.execute(sql, params).df())
    assert [daily_limit("SO2", s) for s in ("eu_2008", "eu_2030", "who_2021")] == [125, None, 40]
    assert daily_limit("NO2", "eu_2008") is None
    who = compliance("SO2", "who_2021").set_index(["station_name", "year"])
    assert who.observed_value["Moratalaz", 2018] == 1 and who.passes.all() and who.threshold.eq(3).all()
    yearly = compliance("SO2", "eu_2030")
    assert yearly.threshold.eq(20).all() and yearly.observed_value.between(1, 13).all()


def test_every_pollutant_is_on_the_live_card_and_in_the_table():
    b = _blocks([40, 40, 40], [90, 90, 90])
    strip = today.now_strip({"pollutants": b, "ends_at": "2026-12-25T23:00:00"})
    table = today.station_table(b)
    for p in airindex.POLLUTANTS:
        assert f"<span>{airmap.name_of(p)}</span>" in strip and f"<th>{airmap.name_of(p)}</th>" in table
    del b["SO2"]  # its two stations can fail: the rest still shows
    assert "SO₂" not in today.now_strip({"pollutants": b, "ends_at": "2026-12-25T23:00:00"})
    assert today.station_table(b).count('class="na"') == 1


def test_the_page_says_when_live_readings_are_missing():
    assert "aren't answering" in today.now_strip(None)
    assert "Reading" in today.now_strip(None, waiting=True)


def test_the_trends_dots_tell_the_two_stories():
    """The Overall / NO₂ / Ozone selector: every neighbourhood in every year, and the counts the
    page writes above the dots."""
    from ast import FunctionDef, parse, unparse

    source = (APP / "streamlit_app.py").read_text()
    code = next(unparse(f) for f in parse(source).body
                if isinstance(f, FunctionDef) and f.name == "neighbourhood_series")
    scope = {"airmap": airmap}
    exec(code, scope)  # the app file itself can't be imported: it draws the page
    n = json.loads((APP.parent / "reports" / "neighbourhoods.json").read_text())
    rated = json.loads((APP.parent / "reports" / "pollutants.json").read_text())["years"]
    series = {p: scope["neighbourhood_series"](p, n, rated) for p in ("all", "NO2", "O3")}
    for y in series.values():
        assert list(y) == sorted(y) and {len(v) for v in y.values()} == {128}
    mean = {p: [np.mean([v[0] for v in y[k].values()]) for k in ("2014", "2025")]
            for p, y in series.items()}
    assert mean["NO2"][1] < mean["NO2"][0]      # cleaner
    assert mean["O3"][1] > 2 * mean["O3"][0]    # worse
    assert mean["all"][1] > 2 * mean["all"][0]  # more fair days


# --- The first sentence: it has to say what the page is about ----------------------------------
def _r(level: int, cause: str = "NO2", position: float | None = None) -> dict:
    return {"level": level, "cause": cause, "n": 100, "total": 128,
            "position": level + 0.5 if position is None else position}


@pytest.mark.parametrize("ratings, said", [
    ((_r(2), _r(2)), "moderate today and tomorrow, mainly because of NO₂ from traffic."),
    ((_r(1), _r(3)), "fair today and poor tomorrow, both mainly because of NO₂ from traffic."),
    ((_r(1, "O3"), _r(3)),
     "fair today, mainly because of ozone, and poor tomorrow, mainly because of NO₂ from traffic."),
    ((_r(2, "PM10"), _r(2, "PM2.5")), "moderate today, mainly because of PM10 particles, and moderate "
                                      "tomorrow, mainly because of fine particles (PM2.5)."),
    ((_r(0), _r(0, "O3")), "good today and tomorrow."),  # nothing to blame in clean air
    ((_r(0), _r(2)), "good today and moderate tomorrow, mainly because of NO₂ from traffic."),
    ((_r(2),), "moderate today, mainly because of NO₂ from traffic."),  # no forecast for tomorrow
])
def test_the_first_sentence_says_air_quality(ratings, said):
    text = today.lede(list(zip(("today", "tomorrow"), ratings, strict=False)))
    assert text.replace("<strong>", "").replace("</strong>", "") == \
        f"Air quality is forecast to be {said}"


def test_an_old_forecast_isnt_called_a_forecast_of_today():
    assert today.lede([("yesterday", _r(3))], stale=True).startswith("Air quality forecast: ")


def test_the_live_card_takes_the_ratings_colour_and_the_pollutants_keep_theirs():
    blocks = _blocks([75.0, 70.0, 72.0], [20.0, 20.0, 20.0], pm25=17.0)
    card = today.now_strip({"pollutants": blocks, "ends_at": "2026-12-25T20:00:00"})
    poor, good, moderate = (airindex_colour(i) for i in (3, 0, 2))
    assert f"--air1:{poor}70" in card and "Air quality right now" in card
    dots = [d.split('"')[0] for d in card.split('class="ix" style="background:')[1:]]
    # NO₂, ozone, PM10, PM2.5, SO₂: each its own rating
    assert dots == [poor, good, good, moderate, good]
    assert "--air1" not in today.now_strip(None) and "--air1" not in today.now_strip(None, waiting=True)


def airindex_colour(level: int) -> str:
    return today.INDEX[level]


def test_the_colour_squares_show_on_phones_too():
    phone = today.CSS.split("@media (max-width: 760px)")[1]
    assert ".np .ix { display: none" not in phone and ".np .ix {" in phone
