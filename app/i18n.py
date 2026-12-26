"""The site in English and in Spanish (Castilian).

Every sentence a visitor reads goes through T(), which takes the English text as its key:

    T("{n} of {total} stations", n=3, total=22)

and returns the Spanish from i18n_es.py when Spanish is chosen. A test checks that every
T() in the app has a Spanish version with the same {placeholders}. Dates, numbers, ordinals
and compass points have their own helpers, because Spanish writes them differently:
"jueves 17 de diciembre", "9,5", "57.º", "del noreste".

The language comes from ?lang= in the address (so a link can be shared in either), then
from the browser's language, then English.
"""

from __future__ import annotations

import datetime as dt
import re

import pandas as pd
import streamlit as st
from i18n_es import ES

LANGS = {"en": "English", "es": "Español"}  # each named in itself

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]
MONTHS_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
             "septiembre", "octubre", "noviembre", "diciembre"]
MONTHS_SHORT_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov",
                   "dic"]
DAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DAYS_SHORT_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
COMPASS_ES = {"north": "norte", "north-east": "noreste", "east": "este", "south-east": "sureste",
              "south": "sur", "south-west": "suroeste", "west": "oeste", "north-west": "noroeste"}


def init_language() -> None:
    """Pick the language once per visit: ?lang=, else the browser's, else English."""
    if "language" in st.session_state:
        return
    asked = st.query_params.get("lang")
    if asked in LANGS:
        st.session_state["language"] = asked
        return
    try:
        browser = (st.context.locale or "").lower()
    except Exception:  # noqa: BLE001 - older Streamlit, or no browser context
        browser = ""
    st.session_state["language"] = "es" if browser.startswith("es") else "en"


def set_language(code: str | None) -> None:
    if code in LANGS:
        st.session_state["language"] = code
        st.query_params["lang"] = code


def lang() -> str:
    return st.session_state.get("language", "en")


def es() -> bool:
    return lang() == "es"


def T(en: str, /, **kw) -> str:  # noqa: N802 - short on purpose: it wraps every sentence
    """The visitor's language for this English text, with {placeholders} filled in."""
    if not es():
        return en.format(**kw) if kw else en
    text = ES.get(en, en)
    text = text.format(**kw) if kw else text
    # "a el viento" is "al viento" and "de el norte" "del norte" (not before a name: "de El Pardo")
    return _CONTRACT.sub(lambda m: m[1] + "l", text) if kw else text


_CONTRACT = re.compile(r"\b([aA]|[dD]e) el\b")


# --- Numbers --------------------------------------------------------------------------------
def num(v: float, digits: int = 0) -> str:
    """1,245.5 in English; 1245,5 in Spanish (a dot groups thousands only from 10 000)."""
    if not es():
        return f"{v:,.{digits}f}"
    whole, _, frac = f"{abs(v):.{digits}f}".partition(".")
    if len(whole) > 4:
        whole = f"{int(whole):,}".replace(",", ".")
    return ("-" if v < 0 else "") + whole + ("," + frac if frac else "")


def value(v: float) -> str:
    """One decimal below 10 (9.5 isn't 10 when the WHO guideline is 10), none above or at 0."""
    return num(v, 1) if 0 < v < 10 else num(v, 0)


def signed(v: float, digits: int = 1) -> str:
    """+3.2 / −3.2 with a real minus sign (and a comma in Spanish)."""
    sign = "+" if v >= 0 else "−"
    return sign + num(abs(v), digits)


def pct(v: float) -> str:
    """A share as a percentage: 78% (English), 78 % (Spanish, with a space that won't break)."""
    return f"{v * 100:.0f}" + PERCENT[lang()]


PERCENT = {"en": "%", "es": "\u00a0%"}


def ordinal(n: int) -> str:
    if es():
        return f"{n}.º"
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def joined(items: list[str]) -> str:
    """a, b and c / a, b y c."""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + T(" and ") + items[-1]


def compass(word: str) -> str:
    """A compass point as the forecast names it ("north-east"), in the visitor's language."""
    return COMPASS_ES.get(word, word) if es() else word


# --- Dates ----------------------------------------------------------------------------------
def _ts(d) -> pd.Timestamp:
    return pd.Timestamp(d)


def month_name(m: int) -> str:
    return (MONTHS_ES if es() else MONTHS_EN)[m - 1]


def weekday(d) -> str:
    d = _ts(d)
    return (DAYS_ES if es() else DAYS_EN)[d.weekday()]


def date_long(d) -> str:
    """Thursday 17 December / jueves 17 de diciembre."""
    d = _ts(d)
    if es():
        return f"{DAYS_ES[d.weekday()]} {d.day} de {MONTHS_ES[d.month - 1]}"
    return f"{DAYS_EN[d.weekday()]} {d.day} {MONTHS_EN[d.month - 1]}"


def date_short(d) -> str:
    """Thu 17 Dec / jue 17 dic."""
    d = _ts(d)
    if es():
        return f"{DAYS_SHORT_ES[d.weekday()]} {d.day} {MONTHS_SHORT_ES[d.month - 1]}"
    return f"{d:%a} {d.day} {d:%b}"


def day_month(d) -> str:
    """17 December / 17 de diciembre."""
    d = _ts(d)
    return f"{d.day} de {MONTHS_ES[d.month - 1]}" if es() else f"{d.day} {MONTHS_EN[d.month - 1]}"


def month_year(d) -> str:
    """December 2026 / diciembre de 2026."""
    d = _ts(d)
    return f"{MONTHS_ES[d.month - 1]} de {d.year}" if es() else f"{MONTHS_EN[d.month - 1]} {d.year}"


def day_in_text(d, today: dt.date) -> str:
    """The same inside a sentence: today, tomorrow, on Monday / el lunes."""
    if -1 <= (_ts(d).date() - today).days <= 1:
        return day_name(d, today).lower()
    return f"el {weekday(d)}" if es() else f"on {weekday(d)}"


def day_name(d, today: dt.date) -> str:
    """Today, Tomorrow, Yesterday, or the weekday."""
    offset = (_ts(d).date() - today).days
    return {0: T("Today"), 1: T("Tomorrow"), -1: T("Yesterday")}.get(offset) or weekday(d).capitalize()
