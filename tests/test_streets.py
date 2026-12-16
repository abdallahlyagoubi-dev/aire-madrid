"""Street search: forgiving about how people write addresses, strict about where they are.

The fixture is cut from the city's street directory (latin-1, ';', coordinates in
degrees-minutes-seconds), so the parsing is tested on the real format.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aire import geo, streets

RAW = (Path(__file__).parent / "fixtures" / "callejero_sample.csv").read_bytes()


@pytest.fixture(scope="module")
def addresses():
    return streets.build(RAW)


def test_build_reads_the_real_layout(addresses):
    row = addresses[(addresses.street == "Calle de Alcalá") & (addresses.number == 120)].iloc[0]
    assert 40.42 < row.lat < 40.43 and -3.68 < row.lon < -3.66  # west longitudes are negative
    assert "Plaza de la Puerta del Sol" in set(addresses.street)


@pytest.mark.parametrize("typed", ["Calle de Alcalá 120", "c/ alcala, 120", "ALCALÁ 120",
                                   "calle alcala nº 120", "Calle Alcalaa 120"])
def test_the_same_door_however_it_is_written(addresses, typed):
    f = streets.find(typed, addresses)
    assert f.ok and f.street == "Calle de Alcalá" and f.number == 120


def test_floor_and_door_after_the_number_are_ignored(addresses):
    assert streets.find("Calle Mayor 5, 3º A", addresses).number == 5


def test_a_number_inside_the_name_is_not_the_house_number(addresses):
    f = streets.find("26 de abril 2", addresses)
    assert f.street == "Calle del 26 de Abril" and f.number == 2


def test_the_type_typed_picks_between_same_named_streets(addresses):
    assert streets.find("Plaza Mayor 1", addresses).street == "Plaza Mayor"
    assert streets.find("Calle Mayor 1", addresses).street == "Calle Mayor"
    # no type: the street with the most numbers, the main one
    assert streets.find("castellana 100", addresses).street == "Paseo de la Castellana"
    assert streets.find("calle castellana 1", addresses).street.startswith("Calle")


def test_missing_numbers_snap_to_the_same_side(addresses):
    f = streets.find("Calle de Alcalá 9999", addresses)
    assert f.ok and f.number % 2 == 1 and "no number 9999" in f.note


def test_no_number_gives_a_point_on_the_street(addresses):
    f = streets.find("puerta del sol", addresses)
    assert f.ok and f.number is None and f.lat is not None and "midway" in f.note


def test_an_unknown_street_gets_suggestions_not_a_guess(addresses):
    f = streets.find("calle inventada 3", addresses)
    assert not f.ok and f.suggestions and f.asked == 3


def test_the_point_lands_in_the_right_neighbourhood(addresses):
    areas = json.loads((Path(__file__).parents[1] / "app" / "assets" /
                        "madrid_barrios.json").read_text())
    alcala = streets.find("Calle de Alcalá 120", addresses)
    gran_via = streets.find("Gran Vía 32", addresses)
    assert geo.area_of(alcala.lon, alcala.lat, areas) == "Goya"
    assert geo.area_of(gran_via.lon, gran_via.lat, areas) == "Sol"
    assert geo.area_of(-3.0, 41.0, areas) is None  # far outside the city


def test_point_in_outline_handles_a_hole():
    square = [[0, 0], [10, 0], [10, 10], [0, 10]]
    hole = [[4, 4], [6, 4], [6, 6], [4, 6]]
    assert geo.contains([square, hole], 2, 2)
    assert not geo.contains([square, hole], 5, 5)
    assert not geo.contains([square], 11, 5)
