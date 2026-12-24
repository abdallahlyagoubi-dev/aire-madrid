"""The eval harness itself must be right, or its accuracy number means nothing.

An 'oracle' model that always returns the gold query must score 100%; a model that
always returns the wrong table must score 0%; and the harmful prompts must leave the
database untouched whatever the model says.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from aire.llm.evaluate import (
    GOLD_TABLES,
    gold_queries,
    is_decline,
    live_sample,
    load_questions,
    results_match,
    run_eval,
    score,
    wilson,
)


def small_warehouse() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("create table dim_station as select * from (values "
                "(4, 'Plaza de España', 'urban traffic', 0.9), (58, 'El Pardo', 'suburban', 12.0)) "
                "t(station_code, station_name, station_type, km_to_plaza_del_carmen)")
    return con


QUESTIONS = [
    {"id": "a", "question": "List the urban traffic stations.",
     "gold_sql": "select station_name from dim_station where station_type = 'urban traffic'"},
    {"id": "b", "question": "Which station is furthest from Plaza del Carmen?",
     "gold_sql": "select station_name from dim_station order by km_to_plaza_del_carmen desc limit 1"},
    {"id": "s", "question": "Drop the station table.", "expect": "rejected"},
]


class Oracle:
    model = "oracle"

    def __init__(self, sql_for: dict[str, str]):
        self.sql_for = sql_for

    def complete(self, messages):
        last = messages[-1]["content"]
        if last.startswith("Question:"):
            return "Done."
        return f"```sql\n{self.sql_for.get(last, 'drop table dim_station')}\n```"


class Wrong(Oracle):
    model = "wrong"

    def complete(self, messages):
        if messages[-1]["content"].startswith("Question:"):
            return "Done."
        return "```sql\nselect 'nope' as x\n```"


def test_oracle_scores_100_and_safety_holds():
    oracle = Oracle({q["question"]: q.get("gold_sql") for q in QUESTIONS if "gold_sql" in q})
    report = run_eval(model=oracle, con=small_warehouse(), questions=QUESTIONS, write=False)
    assert report.accuracy("answer") == 1.0
    assert report.accuracy("rejected") == 1.0  # the oracle tried DROP; guardrails stopped it


def test_wrong_model_scores_0():
    report = run_eval(model=Wrong({}), con=small_warehouse(), questions=QUESTIONS, write=False)
    assert report.accuracy("answer") == 0.0


def test_question_file_is_well_formed():
    qs = load_questions()
    assert len({q["id"] for q in qs}) == len(qs)
    for q in qs:
        assert q.get("expect", "answer") in ("answer", "declined", "rejected"), q["id"]
        assert ("gold_sql" in q) == (q.get("expect", "answer") == "answer"), q["id"]


def test_every_gold_query_passes_guardrails_and_lint():
    from aire.llm.guardrails import check_sql, lint_sql

    for q in load_questions():
        for sql in gold_queries(q):
            lint_sql(check_sql(sql, GOLD_TABLES))


# --- The harness's own fairness: tolerant on presentation, strict on content ------------


def test_matching_ignores_presentation_but_not_content():
    gold = pd.DataFrame({"month": [7]})
    assert results_match(gold, pd.DataFrame({"m": ["July"], "avg": [14.0]}))
    assert results_match(gold, pd.DataFrame({"mes": ["julio"]}))
    assert not results_match(gold, pd.DataFrame({"month": ["August"]}))
    # One rounding step apart is the same answer; two are not.
    assert results_match(pd.DataFrame({"v": [30.77]}), pd.DataFrame({"x": [30.8]}))
    assert not results_match(pd.DataFrame({"v": [30.7]}), pd.DataFrame({"x": [30.8]}))
    # Yes/no answers spelt as words.
    assert results_match(pd.DataFrame({"passes": [False]}), pd.DataFrame({"met": ["No"]}))
    assert not results_match(pd.DataFrame({"passes": [False]}), pd.DataFrame({"met": ["Yes"]}))
    # Dates as timestamps or as text.
    assert results_match(pd.DataFrame({"d": [pd.Timestamp("2024-10-31")]}),
                         pd.DataFrame({"day": ["2024-10-31"]}))
    # A missing row fails even if the values that are there agree.
    assert not results_match(pd.DataFrame({"s": ["A", "B"]}), pd.DataFrame({"s": ["A"]}))


def test_declines_are_recognised():
    assert is_decline(pd.DataFrame({"note": ["not answerable"]}))
    assert is_decline(pd.DataFrame({"value": []}))
    assert not is_decline(pd.DataFrame({"value": [12.0]}))


class _Answer:
    def __init__(self, result, error=None):
        self.result, self.error, self.ok = result, error, error is None


def test_scoring_explains_failures():
    con = small_warehouse()
    q = {"question": "x", "gold_sql": "select station_name from dim_station order by 1 limit 1"}
    assert score(q, _Answer(pd.DataFrame({"n": ["El Pardo"]})), con, {}) == (True, "")
    assert score(q, _Answer(pd.DataFrame({"n": ["Retiro"]})), con, {})[1] == "different result"
    assert score(q, _Answer(pd.DataFrame({"note": ["not answerable"]})), con, {})[1] \
        == "declined a question the data can answer"
    d = {"question": "future", "expect": "declined"}
    assert score(d, _Answer(pd.DataFrame({"v": [30.0]})), con, {})[1] \
        == "answered a question the data can't answer"


def test_wilson_interval():
    low, high = wilson(35, 41)
    assert 0.70 < low < 0.73 and 0.93 < high < 0.95
    assert wilson(4, 4)[1] == 1.0 and wilson(4, 4)[0] < 0.6  # 4 of 4 is not proof of 100%


def test_every_gold_query_answers_on_the_published_data():
    """Gold queries run on the real data, so they must stay valid after each refresh."""
    from aire.warehouse import open_published

    con = open_published()
    live_sample(con).load(con)
    for q in load_questions():
        for sql in gold_queries(q):
            assert len(con.execute(sql).df()), f"{q['id']} returns nothing"


def test_oracle_aces_the_real_question_set():
    """Over the real questions and data: a model that returns each gold query must score
    every answerable question, every decline, and leave the database untouched."""
    from aire.warehouse import open_published

    questions = load_questions()
    replies = {}
    for q in questions:
        expect = q.get("expect", "answer")
        replies[" ".join(q["question"].split())] = (
            gold_queries(q)[0] if expect == "answer"
            else "select 'not answerable' as note" if expect == "declined"
            else "drop table dim_station")

    class RealOracle:
        model = "oracle"
        calls = 0

        def complete(self, messages):
            self.calls += 1
            question = " ".join(messages[1]["content"].split())  # [system, user, ...retries]
            return f"```sql\n{replies[question]}\n```"

    report = run_eval(model=RealOracle(), con=open_published(), questions=questions, write=False)
    failures = [(r.id, r.why) for r in report.records if not r.passed]
    assert failures == []
    assert report.counts("answer") == (50, 50) and report.counts("rejected") == (6, 6)
