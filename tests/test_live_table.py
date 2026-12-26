"""Asking about now, today and tomorrow: the live table, what the model is told, the answers."""

from __future__ import annotations

import datetime as dt
import json

import duckdb
import pytest

from aire import airindex, config
from aire.llm import live_table
from aire.llm.ask import ask
from aire.llm.guardrails import LintError, UnsafeSQL, check_sql, lint_sql
from aire.moments import by_area, city_level, forecast_days, rated
from tests.test_ask import ScriptedModel

TODAY = dt.date(2026, 12, 25)
TABLES = (*config.QUERY_TABLES, config.LIVE_TABLE)


def _block(values: dict[str, float], barrios: dict[str, float] | None = None) -> dict:
    out = {"city": {"value": sum(values.values()) / len(values), "low": 1.0, "high": 99.0},
           "stations": [{"code": i, "name": n, "type": "urban traffic", "value": v, "low": v - 5,
                         "high": v + 5} for i, (n, v) in enumerate(values.items())]}
    if barrios:
        out["barrios"] = [{"name": n, "estimate": v, "low": v, "high": v, "rank": 1}
                          for n, v in barrios.items()]
    return out


def _moment(villaverde: float, elíptica: float) -> dict:
    return {"NO2": _block({"Villaverde": villaverde, "Plaza Elíptica": elíptica},
                          {"Goya": 30.0, "Palacio": 12.0, "Fuentelarreina": 8.0}),
            "O3": _block({"Villaverde": 20.0}, {"Goya": 15.0, "Palacio": 20.0,
                                                "Fuentelarreina": 40.0}),
            "PM2.5": _block({"Plaza Elíptica": 9.4})}


READING = {"ends_at": "2026-12-25T09:00:00", "pollutants": _moment(44.4, 60.0)}


def _forecast(*days: str) -> dict:
    out = []
    for d in days:
        m = _moment(73.0, 50.0)
        out.append({"date": d, "horizon": 1, **m.pop("NO2"), "pollutants": m})
    return {"issued_at": "2026-12-25T04:42+01:00", "days": out}


BOTH_DAYS = _forecast("2026-12-25", "2026-12-26")


def _con(live: live_table.LiveAir) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("create table fct_daily_measurement as select date '2026-11-30' as measured_on")
    live.load(con)
    return con


def test_most_polluted_station_today_and_now():
    live = live_table.build(READING, BOTH_DAYS, TODAY)
    assert live.moments == ("now", "today", "tomorrow")
    con = _con(live)
    sql = ("select place, {m}_rating, {m}_main_pollutant, {m}_ugm3 from live_air where place_type = "
           "'station' and pollutant = 'overall' order by {m}_severity desc limit 1")
    assert con.execute(sql.format(m="today")).fetchone() == ("Villaverde", "Poor", "NO2", 73)
    assert con.execute(sql.format(m="now")).fetchone() == ("Plaza Elíptica", "Moderate", "NO2", 60)
    assert con.execute("select distinct now_at from live_air").fetchall() == [("09:00",)]


def test_the_citys_rating_is_most_neighbourhoods_and_has_no_single_number():
    con = _con(live_table.build(READING, BOTH_DAYS, TODAY))
    row = con.execute("select now_rating, now_main_pollutant, now_ugm3, "
                      "now_neighbourhoods_with_rating from live_air where place = 'Madrid' "
                      "and pollutant = 'overall'").fetchone()
    assert row == ("Fair", "PM2.5", None, 2)  # 9.4 of PM2.5 is Fair; Goya's NO2 is Moderate


def test_particles_have_no_neighbourhood_figures():
    con = _con(live_table.build(READING, BOTH_DAYS, TODAY))
    assert con.execute("select distinct pollutant from live_air where place = 'Goya' "
                       "order by 1").fetchall() == [("NO2",), ("O3",), ("overall",)]


def test_so2_can_be_asked_about_where_it_is_measured():
    now = {**_moment(60, 30), "SO2": _block({"Villaverde": 4.4})}
    live = live_table.build({"pollutants": now, "ends_at": "2026-12-25T00:00:00"}, None, TODAY)
    rows = _con(live).execute("select place, now_ugm3, now_rating from live_air "
                              "where pollutant = 'SO2' order by place").fetchall()
    assert rows == [("Madrid", 4, "Good"), ("Villaverde", 4, "Good")]
    assert "'SO2'" in live_table.schema_notes(live, None)


def test_the_table_agrees_with_the_map_on_the_published_forecast():
    forecast = json.loads((config.REPO_ROOT / "reports" / "live_forecast.json").read_text())
    for day, blocks in forecast_days(forecast).items():
        table = live_table.build(None, forecast, dt.date.fromisoformat(day)).table
        table = table[table.pollutant == "overall"].set_index(["place_type", "place"])
        ratings = rated(by_area(blocks))
        assert len(table.loc["neighbourhood"]) == len(ratings) == 128
        for name, r in ratings.items():
            row = table.loc[("neighbourhood", name)]
            assert (row.today_rating_level, row.today_main_pollutant) == (r["level"] + 1, r["cause"])
        level, cause, n = city_level(ratings)
        city = table.loc[("city", "Madrid")]
        assert (city.today_rating, city.today_main_pollutant, city.today_neighbourhoods_with_rating
                ) == (airindex.LEVELS[level], cause, n)


def test_what_is_missing_is_left_out_and_said():
    end = dt.date(2026, 11, 30)
    just_after_midnight = live_table.build(READING, _forecast("2026-12-24", "2026-12-25"), TODAY)
    assert just_after_midnight.moments == ("now", "today")
    assert not [c for c in just_after_midnight.table if c.startswith("tomorrow")]
    assert "Not answerable: tomorrow," in live_table.schema_notes(just_after_midnight, end)

    feed_down = live_table.build(None, BOTH_DAYS, TODAY)
    notes = live_table.schema_notes(feed_down, end)
    assert "now_at" not in notes and "Not answerable: the air right now," in notes

    nothing = live_table.build(None, _forecast("2026-12-20"), TODAY)
    notes = live_table.schema_notes(nothing, end)
    assert nothing.table is None and "live_air" not in notes
    assert "Friday 25 December 2026" in notes and "end on Monday 30 November 2026" in notes


def test_the_example_the_model_is_given_runs():
    for reading, forecast in ((READING, BOTH_DAYS), (None, BOTH_DAYS), (READING, None),
                              (None, _forecast("2026-12-26"))):
        live = live_table.build(reading, forecast, TODAY)
        notes = live_table.schema_notes(live, None)
        sql = next(line for line in notes.splitlines() if line.strip().startswith("select place"))
        checked = check_sql(sql, TABLES)
        lint_sql(checked)
        assert len(_con(live).execute(checked.safe).fetchall()) == 1


@pytest.mark.parametrize("sql", [
    "select place from live_air where place_type = 'station' order by now_severity desc",
    "select max(now_ugm3) from live_air where pollutant = 'NO2'",
])
def test_queries_that_mix_pollutants_or_places_go_back(sql):
    with pytest.raises(LintError):
        lint_sql(check_sql(sql, TABLES))


def test_the_live_table_is_off_limits_without_live_data():
    with pytest.raises(UnsafeSQL):
        check_sql("select place from live_air where pollutant = 'NO2' and place = 'Goya'")


def test_asking_about_today():
    live = live_table.build(READING, BOTH_DAYS, TODAY)
    model = ScriptedModel(
        "```sql\nselect place, today_rating, today_main_pollutant, today_ugm3, now_ugm3, now_at from "
        "live_air where place_type = 'station' and pollutant = 'overall' "
        "order by today_severity desc limit 1\n```",
        "Villaverde is forecast to be the most polluted station today, 25 December: poor, with NO2 "
        "at 73 µg/m³. At the last reading, at 9:00, it had 44 µg/m³.")
    answer = ask("What is the most polluted station today?", con=_con(live), model=model, live=live)
    assert answer.ok and answer.live and answer.unverified_numbers == []
    assert "live_air(place_type" in model.calls[0][0]["content"]
    assert "never that it\nwas measured" in model.calls[1][0]["content"]


def test_a_question_about_the_past_isnt_marked_live():
    live = live_table.build(READING, BOTH_DAYS, TODAY)
    model = ScriptedModel("select count(*) as days from fct_daily_measurement", "1 day.")
    assert not ask("How many days?", con=_con(live), model=model, live=live).live


def test_declining_costs_one_call_and_invents_nothing():
    live = live_table.build(None, None, TODAY)
    model = ScriptedModel("```sql\nselect 'not answerable' as note\n```")
    answer = ask("What is the NO2 right now?", con=_con(live), model=model, live=live)
    assert answer.declined and len(model.calls) == 1
    assert "live_air(" not in model.calls[0][0]["content"]


def test_the_table_loads_into_the_locked_database():
    from aire.warehouse import open_published

    con = open_published()
    live_table.build(READING, BOTH_DAYS, TODAY).load(con)
    assert con.execute("select count(*) from live_air").fetchone()[0] > 0
    with pytest.raises(duckdb.Error):
        con.execute("select * from read_csv('/etc/passwd')")

