"""The small table under an answer: a top is numbered, everything else stays plain."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import answers  # noqa: E402

TOP = pd.DataFrame({"neighbourhood": ["El Pardo", "<b>x</b>"], "year": [2025, 2025],
                    "fair_or_better_days": [214, 212], "no2_mean": [8.25, 11.0]})


def test_a_top_is_numbered_and_named_in_words():
    out = answers.answer_table(TOP, "select ... order by 3 desc limit 3;")
    assert '<td class="k">1</td><td>El Pardo</td>' in out and "Clean days" in out
    assert "&lt;b&gt;x&lt;/b&gt;" in out and "2,025" not in out and ">11<" in out


def test_a_comparison_is_not_a_ranking():
    pair = pd.DataFrame({"day_type": ["weekday", "weekend"], "avg_no2": [25.14, None]})
    out = answers.answer_table(pair, "select ... group by 1 order by 1")
    assert 'class="k"' not in out and "Day type" in out and "–" in out


def test_one_value_or_a_long_list_stays_in_the_details():
    assert answers.answer_table(TOP.head(1), "limit 1") == ""
    assert answers.answer_table(pd.concat([TOP] * 6), "limit 12") == ""
    assert answers.answer_table(pd.DataFrame({"a": [1, 2]}), "") == ""


def test_neighbourhood_figures_are_always_said_to_be_estimates():
    assert "estimates" in answers.basis("select 1 from MART_NEIGHBOURHOOD_YEAR")
    assert answers.basis("select 1 from mart_annual_station") == ""
