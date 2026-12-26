"""The European index: bands, ties, and the worst pollutant."""

from __future__ import annotations

import pytest

from aire import airindex as ix


@pytest.mark.parametrize("pollutant, value, level", [
    ("NO2", 10, 0), ("NO2", 10.4, 0), ("NO2", 10.5, 1), ("NO2", 25, 1), ("NO2", 26, 2),
    ("NO2", 151, 5), ("O3", 100, 1), ("O3", 120.6, 3), ("PM10", 45, 1), ("PM2.5", 15.4, 1),
    ("PM2.5", 16, 2), ("PM2.5", 0, 0), ("SO2", 20, 0), ("SO2", 40, 1), ("SO2", 41, 2)])
def test_bands(pollutant, value, level):
    assert ix.level(pollutant, value) == level


def test_the_same_amount_is_rated_differently():
    assert [ix.level(p, 30) for p in ("O3", "PM10", "NO2", "PM2.5")] == [0, 1, 2, 2]


def test_the_worst_pollutant_sets_the_rating():
    r = ix.overall({"NO2": 22, "PM10": 20, "PM2.5": 8, "O3": 105})
    assert (r["level"], r["cause"]) == (2, "O3")
    assert r["levels"] == {"NO2": 1, "PM10": 1, "PM2.5": 1, "O3": 2}


def test_a_tie_names_the_pollutant_further_into_its_band():
    assert ix.overall({"NO2": 58, "PM2.5": 17})["cause"] == "NO2"
    assert ix.overall({"NO2": 27, "PM2.5": 48})["cause"] == "PM2.5"


def test_missing_pollutants_are_left_out():
    assert ix.overall({"NO2": None, "O3": float("nan"), "PM10": 12})["cause"] == "PM10"
    assert ix.overall({"NO2": None}) is None


def test_position_rises_with_the_value():
    for p in ix.POLLUTANTS:
        values = [ix.position(p, v) for v in range(0, 400, 3)]
        assert values == sorted(values) and values[-1] < 6
