"""Ask the warehouse a question in plain English.

Flow:  question -> LLM writes SQL -> guardrails -> run -> LLM writes a short answer
       -> every number in that answer is checked against the result table.

Two design choices worth defending:
* The SQL and the result table are always shown next to the answer, so a reader can
  check the work instead of trusting it.
* If the SQL fails, the model gets exactly one retry with the error message. Bounded
  retries: an agent that loops until it "succeeds" is how you get confident nonsense.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import duckdb
import numpy as np
import pandas as pd

from aire import config
from aire.llm.client import ChatModel, OpenAICompatibleChat
from aire.llm.guardrails import UnsafeSQL, check_sql, lint_ranking, lint_sql, run_checked
from aire.warehouse import open_published

SCHEMA_NOTES = """\
Domain notes:
- Source: Madrid city council air-quality network, 24 stations, DAILY values only (no
  hourly data). Units are µg/m³ except CO (mg/m³). Every value is the day's 24-hour mean,
  except fct_ozone_daily.max_8h_mean.
- pollutant values: 'NO2','NO','NOx','O3','PM10','PM2.5','SO2','CO','BEN','TOL','EBE', ...
- station_type values: 'urban traffic', 'urban background', 'suburban'.
- Station names include accents, e.g. 'Plaza Elíptica', 'Ramón y Cajal', 'Méndez Álvaro',
  'Plaza de España'. Plaza del Carmen (station_code 35) is the only station inside the
  Madrid Central low-emission zone.
- mart_annual_station.meets_data_capture = enough valid days to judge the year.
- mart_annual_compliance: one row per station, pollutant, year, standard and metric.
  standard in ('eu_2008' = EU limit in force, 'eu_2030' = stricter EU limit from 2030,
  'who_2021' = WHO guideline). metric in ('annual_mean','daily_mean'): ALWAYS filter on
  metric. "Annual limit" or "guideline" means metric = 'annual_mean'; "daily limit" or
  "days above" means metric = 'daily_mean'. passes is NULL when the year is not
  assessable.
- For "city-wide average per day" use mart_city_daily.mean_value.
- Every value belongs to ONE pollutant, in its own unit: always filter on pollutant (or
  group by it). Never average across pollutants.
- fct_ozone_daily.max_8h_mean is the day's highest 8-hour mean of ozone at a station, the
  figure ozone's limits use. "Too much ozone", "above the limit/target" or "days above 120"
  means max_8h_mean > 120 (EU target; at most 25 days a year at a station, 18 from 2030);
  the WHO guideline is 100. 'O3' in the other tables is a 24-hour mean: use it only for
  averages. "How many days" for the whole city, with no station named: average the count
  per station.
- mart_rating_daily: one row per day for the whole city, all pollutants together. rating is
  the European Air Quality Index in most of its 128 neighbourhoods; rating_level is 1 Good,
  2 Fair, 3 Moderate, 4 Poor, 5 Very poor, 6 Extremely poor. main_pollutant ('NO2','O3',
  'PM10','PM2.5') sets the rating. no2, ozone_8h, pm10 and pm25 are the city's averages.
- "Clean air", "cleanest", "dirtiest", "good air", "air quality" or "pollution" with no
  pollutant and no neighbourhood named: use mart_rating_daily. A clean or good day is rating_level <= 2. The
  cleanest month or year has the highest SHARE of such days, avg((rating_level <= 2)::int),
  because months differ in length; the dirtiest has the lowest. Order by the share, and
  return the number of such days as fair_or_better_days and of all days as days_in_period.
- mart_neighbourhood_year: one row per neighbourhood (barrio) and complete year, estimated
  from the stations. Use it for every question about neighbourhoods, barrios or areas, and
  always filter on year; with no year named use (select max(year) from
  mart_neighbourhood_year). clean_rank 1 is the year's cleanest neighbourhood, 128 the most
  polluted, by fair_or_better_days out of days_rated. "Cleanest" or "least polluted":
  SELECT neighbourhood, fair_or_better_days, days_rated ... ORDER BY clean_rank. "Dirtiest"
  or "most polluted": the same, ORDER BY clean_rank DESC. Only if NO2 or ozone is named, rank
  by no2_mean or ozone_days_above_120 instead and return that. Match a typed name with
  strip_accents(lower(neighbourhood)) = 'goya', without accents. Neighbourhoods have nothing
  for a single day or month, nor for particles: those can't be answered.
- To compare STATIONS with no pollutant named, use NO2.
"""

DECLINE_NOTE = "not answerable"

SYSTEM_PROMPT = """\
You translate questions about Madrid air quality into ONE DuckDB SQL query.
Rules:
- Use only the tables and columns listed below. Never invent columns.
- Read-only SELECT (CTEs allowed). No file functions, no PRAGMA, no DDL or DML.
- Prefer the most aggregated table that answers the question.
- Round averages to 1 decimal place.
- Return the value that answers the question next to its label (for example the month
  AND its average), not the label alone. "Which station had the most days ..." returns
  the station AND its number of days.
- A plural superlative with no number ("the cleanest neighbourhoods", "the most polluted
  stations", "los barrios más limpios") means the top 3: ORDER BY the figure, LIMIT 3. "The
  cleanest neighbourhood" is one: LIMIT 1. A number in the question ("top 5") wins.
- If the question cannot be answered from these tables, return: SELECT 'not answerable' AS note
Return only the SQL inside a ```sql code block.

{schema}
{notes}"""

ANSWER_PROMPT = """\
Question: {question}
SQL that was run:
{sql}
Result (CSV, first {n} rows):
{table}

Answer the question in one or two sentences of plain text (no markdown, no asterisks), in
the language of the question, using ONLY numbers that appear in the result. Write µg/m³
only after a concentration: a number of days, stations or a rank has no unit. Write months
as names (July, or julio in Spanish; not 7). {note}"""

# What the answer must say about its basis, by the table the query used.
_RATING_NOTE = """\
This result is the European Air Quality Index, which rates NO2, ozone, PM10 and PM2.5
together: say it goes by that index, never that it is for nitrogen dioxide, and give no
µg/m³. rating_level <= 2 or fair_or_better_days means days when the air was fair or better."""
_NEIGHBOURHOOD_NOTE = """\
Name every neighbourhood in the result, in its order, each with its figure (if there are more
than five, the first five). These are estimates worked out from the city's stations: say so
in a few words. fair_or_better_days are the days of the year when the air was fair or better
by the European Air Quality Index, out of days_rated: write "<days> of <days_rated> days".
no2_mean is an average of NO2 in µg/m³."""
_OZONE_NOTE = """\
Days above 120 are days when ozone passed the EU's 120 µg/m³ over 8 hours. If the SQL
averages a count over stations, say "at an average station"."""
_ONE_POLLUTANT_NOTE = """\
Name the pollutant. If the question named none and the SQL used NO2, say that the answer
is for nitrogen dioxide."""

_SQL_BLOCK = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d{1,2}(?!\d))")  # 22,5 in a Spanish answer is 22.5
_POLLUTANT_TOKENS = re.compile(r"PM2\.5|PM10|NO2|NOx|SO2|O3|µg/m³|mg/m³|m³|m3", re.IGNORECASE)


@dataclass
class Answer:
    question: str
    text: str
    sql: str | None = None
    result: pd.DataFrame | None = None
    attempts: int = 0
    error: str | None = None
    unverified_numbers: list[str] = field(default_factory=list)
    declined: bool = False  # the data can't answer it, or has nothing that matches

    @property
    def ok(self) -> bool:
        return self.error is None

    def render(self) -> str:
        lines = [self.text]
        if self.unverified_numbers:
            lines.append(f"\n⚠ Not found in the result table: {', '.join(self.unverified_numbers)}")
        if self.sql:
            lines += ["", "SQL:", self.sql]
        if self.result is not None:
            lines += ["", self.result.head(20).to_string(index=False)]
        return "\n".join(lines)


def describe_schema(con: duckdb.DuckDBPyConnection) -> str:
    cols = con.execute(
        "select table_name, column_name, data_type from information_schema.columns "
        "order by table_name, ordinal_position"
    ).df()
    cols = cols[cols.table_name.isin(config.QUERY_TABLES)]
    parts = []
    for table, group in cols.groupby("table_name", sort=False):
        columns = ", ".join(f"{c} {t.lower()}" for c, t in zip(group.column_name, group.data_type,
                                                               strict=True))
        parts.append(f"{table}({columns})")
    return "Tables:\n" + "\n".join(parts)


def found_nothing(result: pd.DataFrame) -> bool:
    """No rows, or only empty cells (the average of no rows)."""
    return bool(result.isna().all(axis=None))


def nothing_to_say(result: pd.DataFrame) -> bool:
    """The model said the data can't answer, or its query found nothing."""
    return (found_nothing(result)
            or DECLINE_NOTE in " ".join(result.astype(str).to_numpy().ravel()).lower())


def answer_note(tables: tuple[str, ...]) -> str:
    if "mart_neighbourhood_year" in tables:
        return _NEIGHBOURHOOD_NOTE
    if "mart_rating_daily" in tables:
        return _RATING_NOTE
    return _OZONE_NOTE if "fct_ozone_daily" in tables else _ONE_POLLUTANT_NOTE


def extract_sql(text: str) -> str:
    match = _SQL_BLOCK.search(text)
    return (match.group(1) if match else text).strip()


def grounding_check(answer: str, result: pd.DataFrame, question: str = "") -> list[str]:
    """Numbers in the answer that can't be found in the result (or the question).

    A cheap hallucination check: it can't prove the sentence is right, but a number
    that appears nowhere in the data is a red flag worth showing the reader.
    """
    def numbers(text: str) -> list[str]:
        return _NUMBER.findall(_DECIMAL_COMMA.sub(".", _POLLUTANT_TOKENS.sub(" ", text)))

    known_text = " ".join([*result.astype(str).to_numpy().ravel(), question,
                           *(c.replace("_", " ") for c in result.columns)])  # days_above_120
    known_tokens = set(numbers(known_text))
    numeric = result.select_dtypes(include="number").to_numpy(dtype=float).ravel()
    numeric = numeric[~np.isnan(numeric)]

    flagged = []
    for token in numbers(answer):
        if token in known_tokens:
            continue
        value = float(token)
        decimals = len(token.split(".")[1]) if "." in token else 0
        if numeric.size and np.any(np.isclose(np.round(numeric, decimals), value)):
            continue
        flagged.append(token)
    return flagged


def ask(question: str, con: duckdb.DuckDBPyConnection | None = None,
        model: ChatModel | None = None, max_attempts: int = 2,
        write_answer: bool = True) -> Answer:
    """`write_answer=False` stops after the query has run: the evaluation scores the
    query's result, and skipping the second call halves its use of the free quota."""
    con = con or open_published()
    model = model or OpenAICompatibleChat.from_env()
    system = SYSTEM_PROMPT.format(schema=describe_schema(con), notes=SCHEMA_NOTES)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": question}]

    sql, result, error = None, None, None
    attempts = 0
    while attempts < max_attempts:
        attempts += 1
        reply = model.complete(messages)
        sql = extract_sql(reply)
        try:
            checked = check_sql(sql)
            lint_sql(checked)
            lint_ranking(question, checked)
            result = run_checked(con, checked)
            error = None
            if not found_nothing(result) or attempts == max_attempts:
                break
            # Often a filter on a value that doesn't exist, not a question without an answer
            messages += [
                {"role": "assistant", "content": reply},
                {"role": "user", "content": "That query ran but found nothing. If a filter is wrong "
                                            "(a name, a spelling, a condition the question didn't "
                                            "ask for), return a corrected query. If the data can't "
                                            f"answer the question, return: SELECT '{DECLINE_NOTE}' "
                                            "AS note"},
            ]
        except (UnsafeSQL, duckdb.Error) as exc:
            error = f"{type(exc).__name__}: {exc}"
            messages += [
                {"role": "assistant", "content": reply},
                {"role": "user", "content": f"That query failed with: {error}\n"
                                            "Return a corrected query, following the rules."},
            ]

    if error is not None:
        return Answer(question, "I couldn't produce a safe, working query for that question.",
                      sql=sql, attempts=attempts, error=error)

    if nothing_to_say(result):  # no sentence to write about it: saves a call
        return Answer(question, "The data can't answer that.", sql=sql, result=result,
                      attempts=attempts, declined=True)
    if not write_answer:
        return Answer(question, "", sql=sql, result=result, attempts=attempts)
    table = result.head(30).to_csv(index=False)
    text = model.complete([{"role": "user", "content": ANSWER_PROMPT.format(
        question=question, sql=sql, n=min(30, len(result)), table=table,
        note=answer_note(checked.tables))}]).strip().replace("**", "")
    return Answer(question, text, sql=sql, result=result, attempts=attempts,
                  unverified_numbers=grounding_check(text, result.head(30), question))
