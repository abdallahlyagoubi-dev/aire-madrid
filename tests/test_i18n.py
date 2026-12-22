"""The Spanish site: every sentence the app writes has a Spanish version with the same
{placeholders}, and the number and date helpers write Spanish the way Spain does."""

from __future__ import annotations

import ast
import datetime as dt
import re
import string
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
i18n = pytest.importorskip("i18n")
from i18n_es import ES  # noqa: E402

# Dicts whose values (or keys, for TABS) go through T() as variables, not as literals.
VARIABLE_KEYS = {"DRIVER_WORDS": "values", "STANDARDS": "values", "STANDARDS_IN_TEXT": "values",
                 "TABS": "keys", "POLLUTANT_NAMES": "values", "LEVEL_NAMES": "values",
                 "LEVEL_WORDS": "values", "METHOD_NAMES": "values"}


def _keys() -> dict[str, str]:
    """Every English text the app passes to T(), with the file it is in."""
    found: dict[str, str] = {}
    for path in sorted(APP.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "T":
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.setdefault(arg.value, path.name)
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and getattr(node.targets[0], "id", None) in VARIABLE_KEYS):
                table = ast.literal_eval(node.value)
                part = VARIABLE_KEYS[node.targets[0].id]
                for v in (table.keys() if part == "keys" else table.values()):
                    for text in (v if isinstance(v, tuple) else (v,)):
                        found.setdefault(text, path.name)
    return found


def _fields(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


def test_every_sentence_has_spanish():
    missing = sorted(f"{where}: {text!r}" for text, where in _keys().items() if text not in ES)
    assert not missing, "No Spanish for:\n" + "\n".join(missing)


def test_spanish_keeps_the_placeholders():
    wrong = [en for en, es in ES.items() if _fields(en) != _fields(es)]
    assert not wrong, wrong


def test_no_spanish_left_over():
    used = set(_keys())
    assert not sorted(set(ES) - used)


def test_spanish_keeps_the_markup():
    tags = re.compile(r"</?\w+")
    wrong = [en for en, es in ES.items() if sorted(tags.findall(en)) != sorted(tags.findall(es))]
    assert not wrong, wrong


@pytest.fixture
def spanish(monkeypatch):
    monkeypatch.setattr(i18n, "lang", lambda: "es")


def test_numbers_in_spanish(spanish):
    assert i18n.num(9.46, 1) == "9,5"
    assert i18n.num(1245.2) == "1245"      # four digits: no thousands dot in Spanish
    assert i18n.num(12450.0) == "12.450"
    assert i18n.signed(-3.25) == "−3,2"
    assert i18n.pct(0.78) == "78\u00a0%"
    assert i18n.ordinal(57) == "57.º"
    assert i18n.value(9.5) == "9,5" and i18n.value(21.4) == "21"


def test_dates_in_spanish(spanish):
    d = dt.date(2026, 12, 17)
    assert i18n.date_long(d) == "jueves 17 de diciembre"
    assert i18n.date_short(d) == "jue 17 dic"
    assert i18n.month_year(d) == "diciembre de 2026"
    assert i18n.day_name(d, d) == "Hoy" and i18n.day_name(d, dt.date(2026, 12, 16)) == "Mañana"
    assert i18n.day_name(dt.date(2026, 12, 19), d) == "Sábado"
    assert i18n.compass("north-east") == "noreste"


def test_spanish_contracts_a_el_and_de_el(spanish):
    assert (i18n.T("Expect less {pollutant} than on an average day thanks to {down}.",
                   pollutant="NO₂", down="el viento")
            == "Habrá menos NO₂ que un día normal gracias al viento.")
    assert i18n.T("Wind from the {where}", where="este") == "Viento del este"
    # not before a place's name
    assert "en El Pardo" in i18n.T("From <strong>{lo}</strong> in {lo_name} to <strong>{hi}"
                                   "</strong> µg/m³ in {hi_name}.", lo="17", lo_name="El Pardo",
                                   hi="35", hi_name="Sol")


def test_english_is_unchanged(monkeypatch):
    monkeypatch.setattr(i18n, "lang", lambda: "en")
    assert i18n.num(1245.2, 1) == "1,245.2"
    assert i18n.ordinal(22) == "22nd"
    assert i18n.T("{n} of {total}", n=3, total=22) == "3 of 22"


def test_weather_tiles_in_spanish(spanish):
    from tests.test_app_pictures import _day
    wxtiles = pytest.importorskip("wxtiles")
    out = wxtiles.weather_tiles(_day(), 55.3, "diciembre", now_h=13.5, full=True)
    assert "Techo del aire" in out and "muy bajo para diciembre" in out
    assert "Del noreste" in out and "0,8<small>mm</small>" in out
    assert "El sol se pone a las 17:49." in out
