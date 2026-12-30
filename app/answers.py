"""What "ask the data" adds to the model's sentence: the ranking or comparison behind it as a
small table, and what its figures rest on."""

from __future__ import annotations

import html
import re

import pandas as pd
from i18n import T, num

MAX_ROWS, MAX_COLUMNS = 10, 5
_LIMIT = re.compile(r"\blimit\s+\d+\s*$", re.IGNORECASE)


def heading(column: str) -> str:
    """The columns the model is told to use, in words; any other as it named it."""
    known = {"neighbourhood": T("Neighbourhood"), "station_name": T("Station"), "year": T("Year"),
             "pollutant": T("Pollutant"), "fair_or_better_days": T("Clean days"),
             "days_rated": T("Days rated"), "no2_mean": T("Average NO₂, µg/m³"),
             "ozone_days_above_120": T("Days of high ozone"), "clean_rank": T("Rank")}
    return known.get(column.lower(), column.replace("_", " ").capitalize())


def _cell(v) -> str:
    if pd.isna(v):
        return "–"
    if isinstance(v, bool | str):
        return html.escape(str(v))
    if pd.api.types.is_number(v):
        return f"{int(v)}" if float(v).is_integer() else num(float(v), 1)
    return html.escape(str(v))


def basis(sql: str) -> str:
    """What the reader must know about neighbourhood figures, whatever the model wrote."""
    if "mart_neighbourhood_year" not in sql.lower():
        return ""
    return ('<p class="note">' + T("Neighbourhood figures are estimates worked out from the city's "
                                   "stations. A clean day is one rated good or fair by the European "
                                   "Air Quality Index.") + "</p>")


def answer_table(result: pd.DataFrame, sql: str) -> str:
    """Two to ten rows, numbered when the query asked for a top; "" for anything else, which
    stays in "How this was answered"."""
    if not (2 <= len(result) <= MAX_ROWS and 2 <= result.shape[1] <= MAX_COLUMNS):
        return ""
    numeric = [pd.api.types.is_numeric_dtype(result[c]) for c in result.columns]
    top = bool(_LIMIT.search(sql.strip().rstrip("; \n"))) and not numeric[0]
    top = top and "clean_rank" not in result.columns
    head = "".join(f'<th{" class=r" if n else ""}>{html.escape(heading(c))}</th>'
                   for c, n in zip(result.columns, numeric, strict=True))
    body = "".join(
        "<tr>" + (f'<td class="k">{i}</td>' if top else "")
        + "".join(f'<td{" class=r" if n else ""}>{_cell(v)}</td>'
                  for v, n in zip(row, numeric, strict=True)) + "</tr>"
        for i, row in enumerate(result.itertuples(index=False), start=1))
    return (f'<div class="tablewrap"><table class="tests found"><tr>{"<th></th>" if top else ""}'
            f"{head}</tr>{body}</table></div>")
