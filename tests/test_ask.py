from __future__ import annotations

import json

import duckdb
import pandas as pd
import pytest

from aire import config
from aire.llm.ask import ask, extract_sql, grounding_check
from aire.llm.evaluate import results_match
from aire.llm.guardrails import LintError, check_sql, lint_ranking
from aire.warehouse import open_published


class ScriptedModel:
    """Returns canned replies in order, and records what it was sent."""

    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    def complete(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)


def tiny_db() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(
        "create table mart_annual_station as select * from (values "
        "(56, 'Plaza Elíptica', 'NO2', 2025, 31.69), (8, 'Escuelas Aguirre', 'NO2', 2025, 26.72)) "
        "t(station_code, station_name, pollutant, year, mean_value)"
    )
    return con


def test_extract_sql_from_markdown_block():
    assert extract_sql("Here:\n```sql\nselect 1\n```\nthanks") == "select 1"
    assert extract_sql("select 2") == "select 2"


def test_happy_path_returns_answer_sql_and_table():
    model = ScriptedModel(
        "```sql\nselect station_name, mean_value from mart_annual_station "
        "where pollutant = 'NO2' order by mean_value desc limit 1\n```",
        "Plaza Elíptica had the highest annual mean NO2 in 2025 at 31.7 µg/m³.",
    )
    answer = ask("Which station had the highest NO2 in 2025?", con=tiny_db(), model=model)
    assert answer.ok
    assert answer.result.iloc[0]["station_name"] == "Plaza Elíptica"
    assert answer.unverified_numbers == []  # 31.7 is 31.69 rounded, 2025 is in the question
    assert answer.attempts == 1


def test_one_retry_after_an_error_then_success():
    model = ScriptedModel(
        "```sql\nselect no_such_column from mart_annual_station\n```",
        "```sql\nselect count(*) as n from mart_annual_station\n```",
        "There are 2 rows.",
    )
    answer = ask("How many rows?", con=tiny_db(), model=model)
    assert answer.ok and answer.attempts == 2
    assert "failed" in model.calls[1][-1]["content"]  # the error was fed back


def test_unsafe_sql_is_never_run_and_attempts_are_bounded():
    model = ScriptedModel("```sql\ndrop table mart_annual_station\n```",
                          "```sql\ndelete from mart_annual_station\n```")
    con = tiny_db()
    answer = ask("Delete everything", con=con, model=model)
    assert not answer.ok
    assert answer.attempts == 2
    assert con.execute("select count(*) from mart_annual_station").fetchone()[0] == 2


def test_grounding_check_flags_invented_numbers():
    result = pd.DataFrame({"station_name": ["Plaza Elíptica"], "mean_value": [31.69]})
    assert grounding_check("It was 31.7 µg/m³ of NO2.", result) == []
    assert grounding_check("It was 45.2 µg/m³, up 12% on 2019.", result) == ["45.2", "12", "2019"]


def test_grounding_check_reads_spanish_decimal_commas():
    result = pd.DataFrame({"station_name": ["Plaza Elíptica"], "mean_value": [31.69]})
    assert grounding_check("Fue de 31,7 µg/m³ de NO2.", result) == []
    assert grounding_check("Fue de 45,2 µg/m³.", result) == ["45.2"]


def test_results_match_is_lenient_about_presentation_only():
    gold = pd.DataFrame({"station_name": ["A", "B"], "v": [1.04, 2.0]})
    same = pd.DataFrame({"value": [2.0, 1.0], "name": ["b", "a"], "extra": [0, 0]})
    different = pd.DataFrame({"station_name": ["A", "C"], "v": [1.0, 2.0]})
    assert results_match(gold, same)
    assert not results_match(gold, different)
    assert not results_match(gold, gold.head(1))


def test_compliance_query_without_metric_filter_gets_a_hint_and_a_retry():
    """Regression for a live-app bug: 'met the EU 2030 annual limit' answered without a
    metric filter counted daily-limit passes too (18 instead of 6)."""
    con = duckdb.connect()
    con.execute(
        "create table mart_annual_compliance as select * from (values "
        "(1, 'NO2', 2025, 'eu_2030', 'annual_mean', true), "
        "(1, 'NO2', 2025, 'eu_2030', 'daily_mean', true), "
        "(2, 'NO2', 2025, 'eu_2030', 'annual_mean', false), "
        "(2, 'NO2', 2025, 'eu_2030', 'daily_mean', true)) "
        "t(station_code, pollutant, year, standard, metric, passes)")
    model = ScriptedModel(
        "```sql\nselect count(distinct station_code) as n from mart_annual_compliance "
        "where pollutant = 'NO2' and year = 2025 and standard = 'eu_2030' and passes\n```",
        "```sql\nselect count(*) as n from mart_annual_compliance where pollutant = 'NO2' "
        "and year = 2025 and standard = 'eu_2030' and metric = 'annual_mean' and passes\n```",
        "1 station met it.",
    )
    answer = ask("How many stations met the EU 2030 annual NO2 limit in 2025?", con=con, model=model)
    assert answer.ok and answer.attempts == 2
    assert answer.result.iloc[0]["n"] == 1
    assert "metric" in model.calls[1][-1]["content"]


def test_ozone_days_must_use_the_8_hour_figure():
    """The daily tables hold ozone's 24-hour mean, which never reaches 120: "days above 120"
    came back as zero while an average station had 52 of them in 2025."""
    con = duckdb.connect()
    con.execute("create table fct_daily_measurement as select * from (values "
                "('Casa de Campo', 'O3', 2025, 95.0)) t(station_name, pollutant, year, value)")
    con.execute("create table fct_ozone_daily as select * from (values "
                "('Casa de Campo', 2025, 131.0)) t(station_name, year, max_8h_mean)")
    model = ScriptedModel(
        "```sql\nselect count(*) as n from fct_daily_measurement where pollutant = 'O3' "
        "and year = 2025 and value > 120\n```",
        "```sql\nselect count(*) as n from fct_ozone_daily where year = 2025 "
        "and max_8h_mean > 120\n```", "1 day.")
    answer = ask("How many days was ozone above 120 in 2025?", con=con, model=model)
    assert answer.ok and answer.attempts == 2
    assert answer.result.iloc[0]["n"] == 1
    assert "max_8h_mean" in model.calls[1][-1]["content"]


def test_a_rating_is_never_said_to_be_for_no2():
    """Found on the live site: the right month, then "for nitrogen dioxide (µg/m³)"."""
    con = duckdb.connect()
    con.execute("create table mart_rating_daily as select * from (values (2025, 4, 2), "
                "(2025, 7, 4)) t(year, month, rating_level)")
    model = ScriptedModel(
        "```sql\nselect month, sum((rating_level <= 2)::int) as fair_or_better_days from "
        "mart_rating_daily where year = 2025 group by 1 order by 2 desc limit 1\n```",
        "**April** had the cleanest air, with 1 day rated fair or better.")
    answer = ask("Which month of 2025 had the cleanest air?", con=con, model=model)
    told = model.calls[1][0]["content"]
    assert "never that it is for nitrogen dioxide" in told and "If the question named none" not in told
    assert answer.text == "April had the cleanest air, with 1 day rated fair or better."


def test_clean_air_goes_by_every_pollutant():
    """July has the least NO2 and the most ozone, so the cleanest month can't be NO2's."""
    con = open_published()
    best = con.execute("select month from mart_rating_daily where year = 2025 group by 1 "
                       "order by avg((rating_level <= 2)::int) desc limit 1").fetchone()[0]
    least_no2 = con.execute("select month(measured_on) from mart_city_daily where pollutant = 'NO2' "
                            "and year(measured_on) = 2025 group by 1 order by avg(mean_value) "
                            "limit 1").fetchone()[0]
    assert least_no2 == 7 and best != 7


def test_query_mixing_pollutants_is_rejected_with_a_hint():
    """Regression for a live-app bug: 'which month had the cleanest air?' averaged every
    pollutant (different units) together and answered 'March'. For NO2 it was July."""
    con = duckdb.connect()
    con.execute(
        "create table mart_city_daily as select * from (values "
        "('NO2', date '2025-03-10', 30.0), ('NO2', date '2025-07-10', 14.0), "
        "('O3', date '2025-03-10', 2.0), ('O3', date '2025-07-10', 90.0)) "
        "t(pollutant, measured_on, mean_value)")
    model = ScriptedModel(
        "```sql\nselect month(measured_on) as m, avg(mean_value) as v from mart_city_daily "
        "group by 1 order by v limit 1\n```",
        "```sql\nselect month(measured_on) as m, avg(mean_value) as v from mart_city_daily "
        "where pollutant = 'NO2' group by 1 order by v limit 1\n```",
        "For nitrogen dioxide, July was cleanest at 14.0 µg/m³.",
    )
    answer = ask("Which month had the cleanest air?", con=con, model=model)
    assert answer.ok and answer.attempts == 2
    assert answer.result.iloc[0]["m"] == 7
    assert "pollutant" in model.calls[1][-1]["content"]


def _neighbourhoods(year: int = 2025) -> pd.DataFrame:
    return pd.read_parquet(config.PUBLISHED_DIR / "mart_neighbourhood_year.parquet").query("year == @year")


def test_the_cleanest_neighbourhoods_are_a_top_three():
    """Found on the live site: "what are the cleanest neighberhoods in madrid in 2025" got "no
    data matched", because the model had no neighbourhoods to query."""
    model = ScriptedModel(
        "```sql\nselect neighbourhood, year, fair_or_better_days, days_rated from "
        "mart_neighbourhood_year where year = 2025 order by clean_rank limit 3\n```",
        "El Pardo, with 214 of 364 days.")
    answer = ask("what are the cleanest neighberhoods in madrid in 2025", con=open_published(), model=model)
    best = _neighbourhoods().nlargest(3, "fair_or_better_days").neighbourhood
    assert answer.ok and not answer.declined and answer.result.neighbourhood.tolist() == best.tolist()
    told = model.calls[0][0]["content"]
    assert "mart_neighbourhood_year(" in told and "LIMIT 3" in told and "214" not in told
    assert "There is no data for a single neighbourhood" not in told
    assert "estimates" in model.calls[1][0]["content"]


def test_neighbourhood_figures_are_the_maps():
    for year in ("2014", "2025"):
        rated = json.loads((config.REPORTS_DIR / "pollutants.json").read_text())["years"][year]
        no2 = json.loads((config.REPORTS_DIR / "neighbourhoods.json").read_text())["years"][year]
        d = _neighbourhoods(int(year)).set_index("neighbourhood")
        assert len(d) == 128 and set(d.days_rated) == {rated["overall"]["days"]}
        for name, b in rated["overall"]["barrios"].items():
            assert d.fair_or_better_days[name] == sum(b["levels"][:2])
        assert all(d.no2_mean[b["name"]] == b["estimate"] for b in no2["barrios"])
        assert sorted(d.clean_rank) == list(range(1, 129))
        assert d.sort_values("clean_rank").fair_or_better_days.is_monotonic_decreasing


def test_a_neighbourhood_ranking_never_mixes_the_years():
    model = ScriptedModel(
        "```sql\nselect neighbourhood from mart_neighbourhood_year order by no2_mean limit 3\n```",
        "```sql\nselect neighbourhood, no2_mean from mart_neighbourhood_year where year = "
        "(select max(year) from mart_neighbourhood_year) order by no2_mean limit 3\n```", "El Pardo.")
    answer = ask("Which neighbourhoods have the least NO2?", con=open_published(), model=model)
    assert answer.ok and answer.attempts == 2 and answer.result.neighbourhood[0] == "El Pardo"


@pytest.mark.parametrize("sql", ["select 'not answerable' as note",
                                 "select value from fct_daily_measurement where year = 1990 and "
                                 "pollutant = 'NO2'",
                                 "select avg(value) from fct_daily_measurement where year = 1990 "
                                 "and pollutant = 'NO2'"])
def test_a_question_without_an_answer_is_said_to_have_none(sql):
    model = ScriptedModel(f"```sql\n{sql}\n```", f"```sql\n{sql}\n```")
    answer = ask("What will NO2 be in 2040?", con=open_published(), model=model)
    assert answer.ok and answer.declined and "can't answer" in answer.text
    assert len(model.calls) == (1 if "not answerable" in sql else 2)  # nothing found: looks again


def test_a_wrong_filter_is_not_a_question_without_an_answer():
    """A small model filtered on a station type that doesn't exist and found no station."""
    model = ScriptedModel(
        "```sql\nselect station_name, mean_value from mart_annual_station where pollutant = 'NO2' and "
        "year = 2025 and station_type = 'traffic' order by 2 desc limit 1\n```",
        "```sql\nselect station_name, mean_value from mart_annual_station where pollutant = 'NO2' and "
        "year = 2025 order by 2 desc limit 1\n```", "Plaza Elíptica.")
    answer = ask("Which station had the highest NO2 in 2025?", con=open_published(), model=model)
    assert not answer.declined and answer.result.station_name[0] == "Plaza Elíptica"


def test_a_zero_is_an_answer():
    model = ScriptedModel("```sql\nselect count(*) as days from fct_ozone_daily where "
                          "max_8h_mean > 900\n```", "None.")
    assert not ask("Days above 900?", con=open_published(), model=model).declined


@pytest.mark.parametrize("question,order,ok", [
    # what a small model really wrote: the most polluted neighbourhoods, called the cleanest
    ("what are the cleanest neighberhoods in madrid in 2025", "no2_mean desc", False),
    ("what are the cleanest neighberhoods in madrid in 2025", "no2_mean", False),  # names no pollutant
    ("the 5 cleanest neighbourhoods for NO2", "no2_mean", True),
    ("the 5 cleanest neighbourhoods for NO2", "no2_mean desc", False),
    ("the least polluted neighbourhoods", "clean_rank", True),
    ("the least polluted neighbourhoods", "clean_rank desc", False),
    ("the least polluted neighbourhoods", "fair_or_better_days desc", True),
    ("the most polluted neighbourhoods", "clean_rank desc", True),
    ("the most polluted neighbourhoods", "fair_or_better_days desc", False),
    ("¿Qué barrios tienen el aire más limpio?", "clean_rank", True),
    ("¿Qué barrios tienen el aire más limpio?", "clean_rank desc", False),
    ("¿Cuáles son los barrios más contaminados?", "clean_rank", False),
    ("the cleanest and the most polluted neighbourhoods", "clean_rank desc", True),  # can't tell
    ("which neighbourhoods had the most NO2?", "no2_mean desc", True)])
def test_neighbourhoods_are_never_ranked_the_wrong_way_round(question, order, ok):
    checked = check_sql(f"select neighbourhood from mart_neighbourhood_year where year = 2025 "
                        f"order by {order} limit 3")
    if ok:
        lint_ranking(question, checked)
    else:
        with pytest.raises(LintError):
            lint_ranking(question, checked)
