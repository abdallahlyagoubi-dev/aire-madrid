"""Validate and run SQL written by a language model.

An LLM's SQL is untrusted input. The rules are allow-lists, not deny-lists, because a
deny-list is only as good as the attacks you thought of:

1. exactly one statement, and it must be a query (SELECT / WITH / UNION ...);
2. every table it reads must be one of the published marts (or a CTE it defines);
3. no table functions at all (read_csv, glob, duckdb_settings ...);
4. no scalar functions that touch the environment or the file system;
5. a row cap is always applied;
6. execution has a time limit.

These rules sit on top of the database-level lock in `warehouse.open_published`
(external access off, configuration locked). Either layer alone should hold; both
together mean one bug is not enough.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

import duckdb
import pandas as pd
import sqlglot
from sqlglot import exp

from aire import config

MAX_ROWS = 500
TIMEOUT_SECONDS = 10.0

_DENIED_FUNCTION_PREFIXES = ("READ_", "DUCKDB_", "PRAGMA_", "PARQUET_", "ICEBERG_", "DELTA_")
_DENIED_FUNCTIONS = {
    "GLOB", "GETENV", "QUERY", "QUERY_TABLE", "SNIFF_CSV", "CURRENT_SETTING",
    "SET_CONFIG", "LOAD", "INSTALL", "SQL_AUTO_COMPLETE", "WHICH_SECRET",
}


class UnsafeSQL(ValueError):
    """The query broke a guardrail and was not run."""


@dataclass(frozen=True)
class CheckedSQL:
    original: str
    safe: str  # what actually runs: the query wrapped in a row cap
    tables: tuple[str, ...]


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).upper()
    return node.sql_name().upper()


def check_sql(sql: str, allowed_tables: tuple[str, ...] = config.QUERY_TABLES,
              max_rows: int = MAX_ROWS) -> CheckedSQL:
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQL("Empty query")
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQL(f"Could not parse SQL: {exc}") from exc
    if len(statements) != 1:
        raise UnsafeSQL("Only a single statement is allowed")
    stmt = statements[0]
    if not isinstance(stmt, exp.Query):
        raise UnsafeSQL(f"Only read queries are allowed, got {type(stmt).__name__.upper()}")

    forbidden_nodes = (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter,
                       exp.Command, exp.Pragma, exp.Copy, exp.Attach, exp.Detach, exp.Set,
                       exp.Merge, exp.Install)
    for node in stmt.walk():
        if isinstance(node, forbidden_nodes):
            raise UnsafeSQL(f"{type(node).__name__.upper()} is not allowed")

    cte_names = {cte.alias_or_name.lower() for cte in stmt.find_all(exp.CTE)}
    allowed = {t.lower() for t in allowed_tables}
    used = set()
    for table in stmt.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeSQL("Table functions are not allowed")
        if table.catalog or (table.db and table.db.lower() != "main"):
            raise UnsafeSQL("Only tables in the main schema are allowed")
        name = table.name.lower()
        if name in cte_names:
            continue
        if name not in allowed:
            raise UnsafeSQL(f"Table '{table.name}' is not one of the published tables")
        used.add(name)

    for func in stmt.find_all(exp.Func):
        name = _function_name(func)
        if name in _DENIED_FUNCTIONS or name.startswith(_DENIED_FUNCTION_PREFIXES):
            raise UnsafeSQL(f"Function {name} is not allowed")

    inner = stmt.sql(dialect="duckdb")
    safe = f"SELECT * FROM ({inner}) AS llm_query LIMIT {int(max_rows)}"
    return CheckedSQL(original=sql, safe=safe, tables=tuple(sorted(used)))


class LintError(UnsafeSQL):
    """The query is safe but falls into a known trap in this schema. The message is fed
    back to the model as a hint for its one retry."""


# Tables whose rows mix several pollutants, each in its own unit.
MULTI_POLLUTANT_TABLES = {
    "fct_daily_measurement", "mart_city_daily", "mart_monthly_station",
    "mart_annual_station", "mart_annual_compliance",
}
# Their measured values. Counting rows or listing stations is fine without a pollutant;
# touching one of these is not.
VALUE_COLUMNS = {
    "value", "mean_value", "min_value", "max_value", "median_value", "max_daily_value",
    "observed_value", "threshold", "exceedance_days",
}


def _compares_ozone_with_its_limit(stmt: exp.Expression) -> bool:
    if not any(lit.is_string and lit.name.upper() == "O3" for lit in stmt.find_all(exp.Literal)):
        return False
    for node in stmt.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE):
        for side, other in ((node.left, node.right), (node.right, node.left)):
            if (isinstance(side, exp.Literal) and not side.is_string
                    and float(side.name) in (100.0, 120.0, 180.0, 240.0)
                    and {c.name.lower() for c in other.find_all(exp.Column)} & VALUE_COLUMNS):
                return True
    return False


def lint_sql(checked: CheckedSQL) -> None:
    """Domain rules for mistakes that are safe to run but give wrong answers.

    Each rule here exists because the model actually made the mistake. The rule turns
    a silently wrong number into a retry with a precise hint.
    """
    stmt = sqlglot.parse_one(checked.original, read="duckdb")
    columns = {c.name.lower() for c in stmt.find_all(exp.Column)}
    mixes_pollutants = (set(checked.tables) & MULTI_POLLUTANT_TABLES
                        and columns & VALUE_COLUMNS and "pollutant" not in columns)
    if mixes_pollutants:
        # Found in the live app: "which month had the cleanest air?" averaged NO2, ozone,
        # particles and carbon monoxide (a different unit) together and answered "March".
        raise LintError(
            "These tables hold several pollutants, each in its own unit, so their values "
            "must never be averaged or compared across pollutants. Filter on pollutant or "
            "group by pollutant. For how clean the city's air was with no pollutant named, use "
            "mart_rating_daily; to compare stations with none named, use pollutant = 'NO2'."
        )
    if (set(checked.tables) & MULTI_POLLUTANT_TABLES and "fct_ozone_daily" not in checked.tables
            and _compares_ozone_with_its_limit(stmt)):
        # These tables hold ozone's 24-hour mean, which never reaches the limits: "days above
        # 120" would come back as zero, when an average station had 52 in 2025.
        raise LintError(
            "Ozone's limits (120 and 100 µg/m³) are for the day's highest 8-hour mean. Use "
            "fct_ozone_daily.max_8h_mean; the ozone in the other tables is a 24-hour mean."
        )
    if ("mart_neighbourhood_year" in checked.tables and "year" not in columns
            and not any(stmt.find_all(exp.AggFunc))):
        raise LintError(
            "mart_neighbourhood_year has a row per neighbourhood AND year, so this mixes the "
            "years. Filter on year: the one asked about, or the latest, (select max(year) from "
            "mart_neighbourhood_year)."
        )
    if "mart_annual_compliance" in checked.tables:
        # Found in the live app: "met the EU 2030 annual limit" was answered without a
        # metric filter, mixing annual-mean and daily-mean checks (18 instead of 6).
        if "metric" not in columns:
            raise LintError(
                "mart_annual_compliance holds two kinds of check per standard. Filter on "
                "metric: 'annual_mean' for annual limits/guidelines, 'daily_mean' for "
                "daily limits (days above a threshold)."
            )
        if "standard" not in columns:
            raise LintError(
                "mart_annual_compliance holds several standards. Filter on standard: "
                "'eu_2008' (limit in force), 'eu_2030' (2030 limit) or 'who_2021' (WHO)."
            )


# What each figure of mart_neighbourhood_year says about clean air: is more of it better?
_MORE_IS_CLEANER = {"clean_rank": False, "fair_or_better_days": True, "no2_mean": False,
                    "ozone_days_above_120": False}
_CLEANEST = re.compile(r"\b(clean(est|er)?|least (polluted|pollution|contaminated)|less "
                       r"(polluted|pollution)|best|purest|(más|mas) limpi[oa]s?|menos "
                       r"(contaminad[oa]s?|contaminaci[oó]n)|mejor(es)?)\b", re.IGNORECASE)
_DIRTIEST = re.compile(r"\b(dirt(y|iest|ier)|most (polluted|pollution|contaminated)|more "
                       r"polluted|worst|(más|mas) (contaminad[oa]s?|suci[oa]s?|contaminaci[oó]n)|menos "
                       r"limpi[oa]s?|peor(es)?)\b", re.IGNORECASE)
_NAMES_A_POLLUTANT = re.compile(r"\bno ?2\b|no₂|nitrogen|nitr[oó]geno|ozon|\bo3\b|traffic|"
                                r"tr[aá]fico", re.IGNORECASE)


def lint_ranking(question: str, checked: CheckedSQL) -> None:
    """Neighbourhoods sorted the wrong way round for the question, or by one pollutant when
    it named none. A small model did both at once: asked for the cleanest neighbourhoods, it
    sorted by NO2 from the top and named the most polluted ones."""
    if "mart_neighbourhood_year" not in checked.tables:
        return
    order = sqlglot.parse_one(checked.original, read="duckdb").args.get("order")
    first = order.expressions[0] if order else None
    column = first.this.name.lower() if first and isinstance(first.this, exp.Column) else ""
    if column not in _MORE_IS_CLEANER:
        return
    if (column in ("no2_mean", "ozone_days_above_120") and not _NAMES_A_POLLUTANT.search(question)):
        raise LintError(
            f"The question names no pollutant, so don't rank by {column}: use clean_rank, which "
            "counts them all. ORDER BY clean_rank for the cleanest neighbourhoods, ORDER BY "
            "clean_rank DESC for the most polluted.")
    clean, dirty = bool(_CLEANEST.search(question)), bool(_DIRTIEST.search(question))
    if clean == dirty:  # neither, or both: the direction can't be told from the words
        return
    cleanest_first = bool(first.args.get("desc")) == _MORE_IS_CLEANER[column]
    if cleanest_first != clean:
        raise LintError(
            f"This is sorted the wrong way round: it lists the {'most polluted' if clean else 'cleanest'} "
            f"neighbourhoods. Sort {column} {'ASC' if first.args.get('desc') else 'DESC'}.")


def run_checked(con: duckdb.DuckDBPyConnection, checked: CheckedSQL,
                timeout: float = TIMEOUT_SECONDS) -> pd.DataFrame:
    """Execute with a wall-clock limit: a watchdog interrupts long-running queries."""
    timer = threading.Timer(timeout, con.interrupt)
    timer.start()
    try:
        return con.execute(checked.safe).df()
    except duckdb.InterruptException as exc:
        raise UnsafeSQL(f"Query exceeded {timeout:.0f}s and was stopped") from exc
    finally:
        timer.cancel()
