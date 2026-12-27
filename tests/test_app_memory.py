"""The app runs for weeks on a small host, so nothing it caches per file version may pile up."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
VERSIONED = {"stamp", "mtime"}  # arguments that change whenever a deploy replaces a file


def _caches() -> dict[str, tuple[set[str], set[str]]]:
    """function -> (its arguments, the options of its st.cache_* decorator)"""
    out = {}
    for path in APP.glob("*.py"):
        for f in ast.walk(ast.parse(path.read_text())):
            if isinstance(f, ast.FunctionDef):
                for d in f.decorator_list:
                    if "st.cache_" in ast.unparse(d):
                        options = {k.arg for k in d.keywords} if isinstance(d, ast.Call) else set()
                        out[f.name] = ({a.arg for a in f.args.args}, options)
    return out


def test_every_cache_of_a_file_version_is_bounded():
    versioned = {n: options for n, (args, options) in _caches().items() if args & VERSIONED}
    assert {"_db", "_q", "_read_json", "cached_answer"} <= set(versioned)
    assert [n for n, options in versioned.items() if not options & {"max_entries", "ttl"}] == []


def test_only_one_copy_of_the_database_is_kept():
    source = (APP / "streamlit_app.py").read_text()
    assert "@st.cache_resource(max_entries=1)\ndef _db(" in source
    assert source.count("open_published()") == 1  # questions use the page's copy, not their own


@pytest.mark.parametrize("sql,ok", [("select count(*) from dim_station", True),
                                    ("select * from read_csv('/etc/passwd')", False)])
def test_a_question_on_the_shared_copy_is_as_locked_as_its_own(sql, ok):
    import duckdb

    from aire.warehouse import open_published
    con = open_published().cursor()
    if ok:
        assert con.execute(sql).fetchone()[0] > 0
    else:
        with pytest.raises(duckdb.Error):
            con.execute(sql)
