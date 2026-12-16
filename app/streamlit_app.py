"""Madrid air quality: the public dashboard.

Runs entirely from data/published/*.parquet, reports/*.json and app/assets/, so it can be
deployed (e.g. Streamlit Community Cloud) without the raw data or dbt.

    streamlit run app/streamlit_app.py

Design notes
------------
* Subject: Madrid's "boina", the haze that sits over the city. The page is the night sky;
  pollution is drawn as warm haze that gets brighter as concentrations rise. Colour is
  used for concentration only. Anything you can click is clear-sky blue.
* One question per screen. The hero answers "how clean is the air?" in one sentence and
  one picture; everything else sits behind a single section switcher.
* One typeface (Archivo), tight at display sizes, tabular figures for numbers.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

# Make `aire` importable without installing the package (e.g. on Streamlit Community Cloud).
APP_DIR = Path(__file__).resolve().parent
SRC_DIR = APP_DIR.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


# Streamlit re-runs this file when a deploy changes it, but keeps the modules it imported
# from src/ in memory, so changes there would not show until the app is rebooted. Drop
# them whenever their files change, so the imports below load the deployed code.
@st.cache_resource(show_spinner=False)
def _loaded_source() -> dict:
    return {"fingerprint": None}


def _source_fingerprint() -> tuple:
    return tuple(sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size)
                        for p in (SRC_DIR / "aire").rglob("*.py")))


_seen = _loaded_source()
if _seen["fingerprint"] != (_fingerprint := _source_fingerprint()):
    for _name in [m for m in sys.modules if m == "aire" or m.startswith("aire.")]:
        del sys.modules[_name]
    _seen["fingerprint"] = _fingerprint

from aire import config
from aire.geo import area_of, to_km
from aire.skyline import svg as skyline_svg
from aire.theme import FONT, HAIRLINE, HAZE, MUTED, NIGHT, RAISED, SKY, TEXT, ZONES, haze
from aire.warehouse import open_published
from aire.webmap import legend, neighbourhood_map

# --- Design tokens (the rest are shared with the generated map HTML in aire.theme) -----
HAZE_SCALE = [[i / (len(HAZE) - 1), c] for i, c in enumerate(HAZE)]
TYPE_COLORS = {"urban traffic": "#3987e5", "urban background": "#d95926", "suburban": "#199e70"}
REPO_URL = "https://github.com/abdallahlyagoubi-dev/aire-madrid"
MAX_QUESTIONS_PER_SESSION = 15  # protects the free LLM quota on a public deployment
STANDARD_LABELS = {
    "eu_2008": "EU limit in force",
    "eu_2030": "EU limit from 2030",
    "who_2021": "WHO guideline",
}
SECTIONS = ["Neighbourhoods", "Stations", "Limits", "Weather", "Madrid Central", "Forecast",
            "Ask the data"]

st.set_page_config(page_title="How clean is Madrid's air?", page_icon="🌫️", layout="wide")

st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,100..900&display=swap');
html, body, .stApp, .stMarkdown, .stText, button, input, textarea, label, p, li, td, th, h1, h2, h3 {{
  font-family: {FONT};
}}
[data-testid="stMarkdownContainer"] *, [data-testid="stMetric"] *,
[data-testid="stWidgetLabel"] *, .stButton button, .stSelectbox * {{ font-family: {FONT} !important; }}
.stApp {{ background: {NIGHT}; }}
.block-container {{ max-width: 1120px; padding-top: 1.2rem; padding-bottom: 5rem; }}
/* Streamlit's own header isn't used. Hidden outright: newer versions ignore a zero height
   and leave an invisible 60px layer over the top of the page that swallows clicks on the
   links and, in some states, shows as a grey bar. */
header[data-testid="stHeader"], .stAppHeader, [data-testid="stDecoration"],
[data-testid="stStatusWidget"], [data-testid="stToolbar"], footer {{ display: none !important; }}

/* Top bar: the name, Madrid's skyline as the divider, and the one link. The sky behind the
   towers carries today's NO₂ forecast: clear on a clean day, amber smog on a bad one. */
.topbar {{ display: grid; grid-template-columns: auto 1fr auto;
  grid-template-areas: "brand sky how" "ground ground ground"; align-items: end;
  column-gap: 32px; padding-top: 4px; margin-bottom: 4.2rem; }}
.topbar .brand {{ grid-area: brand; color: {TEXT}; font-size: 1.14rem; font-weight: 650;
  letter-spacing: -0.02em; padding-bottom: 9px; white-space: nowrap; }}
.topbar .sky {{ grid-area: sky; position: relative; height: 74px; }}
.topbar .skyline {{ display: block; width: 100%; height: 100%; overflow: visible; }}
.topbar .skyline path {{ vector-effect: non-scaling-stroke; }}
.topbar .beacon {{ animation: beacon 2.6s ease-in-out infinite; }}
@keyframes beacon {{ 0%, 100% {{ opacity: 0.2; }} 50% {{ opacity: 1; }} }}
@media (prefers-reduced-motion: reduce) {{ .topbar .beacon {{ animation: none; opacity: 0.8; }} }}
.topbar .skytip {{ position: absolute; left: 50%; top: calc(100% + 12px); z-index: 20;
  transform: translateX(-50%); width: max-content; max-width: 300px; padding: 8px 12px;
  background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 10px; color: {MUTED};
  font-size: 0.82rem; line-height: 1.45; text-align: center; opacity: 0; pointer-events: none;
  transition: opacity 140ms; box-shadow: 0 8px 22px rgba(0, 0, 0, 0.38); }}
.topbar .skytip b {{ color: {TEXT}; font-weight: 600; }}
.topbar .sky:hover .skytip {{ opacity: 1; }}
.topbar a.how {{ grid-area: how; color: {MUTED}; font-size: 0.94rem; text-decoration: none;
  padding-bottom: 10px; white-space: nowrap; transition: color 120ms; }}
.topbar a.how:hover {{ color: {TEXT}; }}
.topbar .ground {{ grid-area: ground; height: 1px;
  background: linear-gradient(90deg, rgba(154, 172, 187, 0) 0%, rgba(154, 172, 187, 0.5) 10%,
    rgba(154, 172, 187, 0.5) 90%, rgba(154, 172, 187, 0) 100%); }}
@media (max-width: 640px) {{
  .topbar {{ grid-template-columns: 1fr auto; grid-template-areas: "brand how" "sky sky"
    "ground ground"; row-gap: 0; margin-bottom: 2.8rem; }}
  .topbar .sky {{ height: auto; aspect-ratio: 1000 / 74; }}  /* buildings stand on the line */
  .topbar .brand, .topbar a.how {{ padding-bottom: 0; margin-bottom: 14px; align-self: center; }}
}}

/* Hero */
.hero {{ text-align: center; max-width: 820px; margin: 0 auto; }}
.hero h1, h2.section, .panel h3 {{ font-family: {FONT} !important; }}
.hero h1 {{ font-size: clamp(2.6rem, 6.2vw, 4.6rem); font-weight: 650; letter-spacing: -0.03em;
  line-height: 1.02; color: {TEXT}; margin: 0 0 1.4rem; padding: 0; text-wrap: balance; }}
.hero p {{ font-size: clamp(1.08rem, 1.9vw, 1.32rem); line-height: 1.5; color: {MUTED};
  margin: 0 auto; max-width: 680px; text-wrap: pretty; }}
.hero p strong {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; }}

/* Haze scale */
.scale {{ position: relative; margin: 3.6rem 0 0; }}
.bands {{ display: flex; height: 170px; border-radius: 14px; overflow: hidden; }}
.band {{ position: relative; padding: 12px 12px; display: flex; flex-direction: column;
         box-sizing: border-box; overflow: hidden;
  justify-content: flex-start; min-width: 0; }}
.band + .band {{ border-left: 1px solid rgba(255,255,255,0.08); }}
.band .name {{ color: {TEXT}; font-size: 0.86rem; font-weight: 500; line-height: 1.25; }}
.band .count {{ color: {MUTED}; font-size: 0.8rem; font-variant-numeric: tabular-nums; margin-top: 2px; }}
.band .short {{ display: none; }}
.dots {{ position: absolute; inset: 0; pointer-events: none; }}
.dot {{ position: absolute; width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 50%;
  background: #F4F7FA; box-shadow: 0 0 0 2px {NIGHT}, 0 0 14px rgba(255, 200, 130, 0.35);
  pointer-events: auto; cursor: default; opacity: 0;
  animation: settle 900ms cubic-bezier(.2,.7,.2,1) forwards; animation-delay: var(--d); }}
@keyframes settle {{ from {{ opacity: 0; transform: translateX(-24px); }}
                     to {{ opacity: 1; transform: none; }} }}
@media (prefers-reduced-motion: reduce) {{ .dot {{ animation: none; opacity: 1; }} }}
.dot::after {{ content: attr(data-tip); position: absolute; bottom: 20px; left: 50%;
  transform: translateX(-50%); white-space: nowrap; background: {RAISED}; color: {TEXT};
  border: 1px solid {HAIRLINE}; padding: 6px 10px; border-radius: 8px; font-size: 0.82rem;
  opacity: 0; transition: opacity 120ms; pointer-events: none; }}
.dot:hover::after {{ opacity: 1; }}
/* The hovered dot comes to the front, so its tooltip is never drawn under its neighbours,
   and gets a ring, so it's clear which dot the label belongs to. */
.dot:hover {{ z-index: 6; box-shadow: 0 0 0 2px {NIGHT}, 0 0 0 4px {TEXT},
  0 0 18px rgba(255, 200, 130, 0.55); }}
.dot.tip-left::after {{ left: -6px; transform: none; }}
.dot.tip-right::after {{ left: auto; right: -6px; transform: none; }}
.dot.label::before {{ content: attr(data-name); position: absolute; left: 20px; top: -3px;
  white-space: nowrap; color: {TEXT}; font-size: 0.82rem; }}
.ticks {{ position: relative; height: 22px; margin-top: 6px; }}
.ticks span {{ position: absolute; transform: translateX(-50%); color: {MUTED}; font-size: 0.78rem;
  font-variant-numeric: tabular-nums; }}
.scale-note {{ color: {MUTED}; font-size: 0.86rem; text-align: center; margin: 0.6rem 0 0; }}
@media (max-width: 640px) {{
  .bands {{ height: 150px; }}
  .band {{ padding: 8px 6px; }}
  .band .long, .band .count {{ display: none; }}
  .band .short {{ display: inline; }}
  .band .name {{ font-size: 0.74rem; }}
  .dot.label::before {{ display: none; }}
}}

/* Section switcher and pollutant picker: rounded segmented pills */
.st-key-section {{ display: flex !important; justify-content: center !important; width: 100% !important; }}
.st-key-section [data-testid="stButtonGroup"] {{ display: flex; flex-direction: column;
  align-items: center; width: auto; max-width: 100%; }}
.st-key-section [data-testid="stButtonGroup"] > div {{ flex-wrap: nowrap !important;
  max-width: 100%; overflow-x: auto; scrollbar-width: none; }}
.st-key-section [data-testid="stButtonGroup"] > div::-webkit-scrollbar {{ display: none; }}
.st-key-section button {{ white-space: nowrap; flex: 0 0 auto; }}
.st-key-section [data-testid="stButtonGroup"] > div,
.st-key-pollutant [data-testid="stButtonGroup"] > div, .st-key-fday [data-testid="stButtonGroup"] > div {{
  display: inline-flex; flex-wrap: wrap; gap: 2px; padding: 4px; background: {RAISED};
  border: 1px solid {HAIRLINE}; border-radius: 999px; }}
.st-key-section button, .st-key-pollutant button, .st-key-fday button {{
  border: none !important; border-radius: 999px !important; background: transparent !important;
  color: {MUTED} !important; padding: 8px 18px !important; font-weight: 500 !important;
  box-shadow: none !important; transition: background 160ms, color 160ms; }}
.st-key-pollutant button, .st-key-fday button {{ padding: 6px 14px !important; }}
.st-key-section button:hover, .st-key-pollutant button:hover, .st-key-fday button:hover {{
  color: {TEXT} !important; }}
.st-key-section button[aria-checked="true"], .st-key-pollutant button[aria-checked="true"],
.st-key-fday button[aria-checked="true"] {{
  background: {TEXT} !important; color: {NIGHT} !important; }}
.st-key-section button:focus-visible, .st-key-pollutant button:focus-visible,
.st-key-fday button:focus-visible {{
  outline: 2px solid {SKY} !important; outline-offset: 2px; }}
.st-key-example button, .st-key-street_pick button {{ border-radius: 999px !important;
  border-color: {HAIRLINE} !important; background: {RAISED} !important; color: {TEXT} !important; }}
.st-key-example button:hover, .st-key-street_pick button:hover {{ border-color: {SKY} !important; }}
.section-gap {{ height: 4.5rem; }}
h2.section {{ font-size: clamp(1.7rem, 3.2vw, 2.4rem); font-weight: 650; letter-spacing: -0.02em;
  color: {TEXT}; margin: 2.6rem 0 0.4rem; padding: 0; }}
p.dek {{ color: {MUTED}; font-size: 1.05rem; line-height: 1.55; max-width: 68ch; margin: 0 0 1.6rem; }}
.panel {{ background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 16px;
  padding: 26px 28px; max-width: 820px; }}
.panel h3 {{ color: {TEXT}; font-size: 1.2rem; font-weight: 600; margin: 0 0 0.5rem; padding: 0; }}
.panel p, .panel li {{ color: {MUTED}; line-height: 1.6; }}
.panel ol {{ margin: 0.6rem 0 0; padding-left: 1.2rem; }}
.answer {{ font-size: 1.35rem; line-height: 1.45; color: {TEXT}; margin: 0.4rem 0 1rem; }}
.foot {{ color: {MUTED}; font-size: 0.86rem; line-height: 1.6; border-top: 1px solid {HAIRLINE};
  padding-top: 1.4rem; margin-top: 5rem; }}
.foot a {{ color: {SKY}; text-decoration: none; }}
div[data-testid="stMetricValue"] {{ font-variant-numeric: tabular-nums; font-weight: 600; }}
.stTextInput input {{ font-size: 1.1rem; padding: 14px 16px; border-radius: 12px; }}

/* Neighbourhood card */
.ncard {{ background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 16px; padding: 24px 26px; }}
.ncard .addrline {{ color: {MUTED}; font-size: 0.95rem; margin: 0 0 0.35rem; }}
.ncard .addrline b {{ color: {TEXT}; font-weight: 600; }}
.ncard .addrnote {{ color: {MUTED}; font-size: 0.84rem; margin: -0.2rem 0 0.5rem; }}
.ncard .nname {{ display: flex; align-items: center; gap: 10px; color: {TEXT}; font-size: 1.45rem;
  font-weight: 650; letter-spacing: -0.015em; line-height: 1.2; }}
.ncard .sw {{ flex: 0 0 auto; width: 14px; height: 14px; border-radius: 4px; }}
.ncard .nval {{ display: flex; align-items: baseline; gap: 10px; margin: 0.9rem 0 0.25rem; }}
.ncard .num {{ color: {TEXT}; font-size: 3.6rem; font-weight: 650; letter-spacing: -0.035em;
  line-height: 0.95; font-variant-numeric: tabular-nums; }}
.ncard .unit {{ color: {MUTED}; font-size: 0.95rem; }}
.ncard p {{ color: {MUTED}; line-height: 1.55; margin: 0.5rem 0 0; }}
.ncard p strong {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; }}
.ncard .nlead {{ color: {TEXT}; font-size: 1.12rem; line-height: 1.5; margin: 0; }}
.ncard .nhint {{ font-size: 0.86rem; margin-top: 1.1rem; }}
.ncard .nverdict {{ color: {TEXT}; margin-top: 1.1rem; }}
.ntrack {{ position: relative; height: 44px; margin: 1.3rem 0 0.2rem; }}
.ntrack .rail {{ position: absolute; left: 0; right: 0; top: 9px; height: 4px; border-radius: 2px;
  background: {HAIRLINE}; }}
.ntrack .range {{ position: absolute; top: 6px; height: 10px; border-radius: 5px;
  background: rgba(237, 241, 244, 0.22); }}
.ntrack .mark {{ position: absolute; top: 3px; width: 16px; height: 16px; margin-left: -8px;
  border-radius: 50%; border: 2px solid {NIGHT}; box-shadow: 0 0 0 1.5px {TEXT}; }}
.ntrack .tk {{ position: absolute; top: 24px; transform: translateX(-50%); color: {MUTED};
  font-size: 0.74rem; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.ntrack .tk::before {{ content: ""; position: absolute; left: 50%; top: -14px; width: 1px;
  height: 8px; background: {MUTED}; }}
.nfacts {{ list-style: none; padding: 0; margin: 1.1rem 0 0; border-top: 1px solid {HAIRLINE}; }}
.nfacts li {{ display: flex; justify-content: space-between; gap: 16px; padding: 10px 0;
  border-bottom: 1px solid {HAIRLINE}; color: {MUTED}; font-size: 0.9rem; margin: 0; }}
.nfacts li b {{ color: {TEXT}; font-weight: 500; text-align: right; font-variant-numeric: tabular-nums; }}

/* Method scoreboard */
.board {{ margin: 1rem 0 0.4rem; display: grid; grid-template-columns: minmax(150px, max-content) 1fr 3.2rem;
  gap: 10px 14px; align-items: center; }}
.board .row {{ display: contents; }}
.board .m {{ color: {MUTED}; font-size: 0.9rem; }}
.board .m.on {{ color: {TEXT}; font-weight: 600; }}
.board .bar {{ height: 8px; border-radius: 4px; background: {HAIRLINE}; }}
.board .bar.on {{ background: {TEXT}; }}
.board .val {{ color: {MUTED}; font-size: 0.9rem; text-align: right; font-variant-numeric: tabular-nums; }}
.board .val.on {{ color: {TEXT}; font-weight: 600; }}

/* Stat strip */
.stats {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0;
  border-top: 1px solid {HAIRLINE}; border-bottom: 1px solid {HAIRLINE}; margin: 0.4rem 0 1.6rem; }}
.stats > div {{ padding: 18px 20px 18px 0; }}
.stats > div + div {{ padding-left: 20px; border-left: 1px solid {HAIRLINE}; }}
.stats .lbl {{ display: block; color: {MUTED}; font-size: 0.9rem; }}
.stats .big {{ display: block; color: {TEXT}; font-size: clamp(1.9rem, 4vw, 2.7rem); font-weight: 650;
  letter-spacing: -0.03em; font-variant-numeric: tabular-nums; line-height: 1.15; margin-top: 4px; }}
.stats .sub {{ display: block; color: {MUTED}; font-size: 0.84rem; margin-top: 2px; }}
@media (max-width: 640px) {{
  .stats {{ grid-template-columns: 1fr; }}
  .stats > div + div {{ padding-left: 0; border-left: none; border-top: 1px solid {HAIRLINE}; }}
  .ncard .num {{ font-size: 3rem; }}
  .board {{ display: block; }}
  .board .row {{ display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; margin-bottom: 12px; }}
  .board .m {{ grid-row: 1; grid-column: 1; }}
  .board .val {{ grid-row: 1; grid-column: 2; }}
  .board .bar {{ grid-row: 2; grid-column: 1 / -1; }}
  /* Seven sections don't fit one row on a phone: wrap them instead of hiding some. */
  .st-key-section [data-testid="stButtonGroup"] > div {{ flex-wrap: wrap !important;
    justify-content: center; border-radius: 22px; overflow-x: visible; }}
  .st-key-section button {{ padding: 7px 13px !important; }}
}}
.note {{ color: {MUTED}; font-size: 0.92rem; line-height: 1.55; max-width: 68ch; }}
h3.subhead {{ color: {TEXT}; font-family: {FONT} !important; font-size: 1.2rem; font-weight: 600;
  margin: 3.2rem 0 0.2rem; padding: 0; letter-spacing: -0.01em; }}
.miss {{ color: {MUTED}; font-size: 0.9rem; }}

/* Forecast day cards: the number, its range on the limits track, the weather behind it */
.fday {{ background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 16px; padding: 24px 26px;
  height: 100%; }}
.fday .fhead {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }}
.fday .fwhen {{ color: {TEXT}; font-size: 1.45rem; font-weight: 650; letter-spacing: -0.015em; }}
.fday .fdate {{ color: {MUTED}; font-size: 0.92rem; }}
.fday .nval {{ display: flex; align-items: baseline; gap: 10px; margin: 0.9rem 0 0.1rem; }}
.fday .num {{ color: {TEXT}; font-size: 3.6rem; font-weight: 650; letter-spacing: -0.035em;
  line-height: 0.95; font-variant-numeric: tabular-nums; }}
.fday .unit {{ color: {MUTED}; font-size: 0.95rem; }}
.fday p {{ color: {MUTED}; line-height: 1.5; margin: 0.35rem 0 0; }}
.fday p strong {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; }}
.fwx {{ list-style: none; padding: 0; margin: 1.2rem 0 0; border-top: 1px solid {HAIRLINE}; }}
.fwx li {{ display: grid; grid-template-columns: 22px 1fr; gap: 2px 12px; align-items: start;
  padding: 10px 0; border-bottom: 1px solid {HAIRLINE}; margin: 0; }}
.fwx svg {{ width: 18px; height: 18px; margin-top: 2px; color: {MUTED}; }}
.fwx b {{ color: {TEXT}; font-weight: 500; font-variant-numeric: tabular-nums; }}
.fwx span {{ color: {MUTED}; font-size: 0.92rem; line-height: 1.45; }}
.fwx em {{ display: block; font-style: normal; color: {MUTED}; font-size: 0.84rem; }}
.fwhy {{ margin-top: 1.2rem; }}
.fwhy .cap {{ color: {MUTED}; font-size: 0.84rem; margin-bottom: 8px; }}
.fwhy .d {{ display: grid; grid-template-columns: 9.5rem 1fr 1fr 3rem; align-items: center;
  gap: 0 0; margin: 5px 0; font-size: 0.86rem; }}
.fwhy .g {{ color: {TEXT}; padding-right: 10px; }}
.fwhy .neg, .fwhy .pos {{ height: 8px; display: flex; }}
.fwhy .neg {{ justify-content: flex-end; border-right: 1px solid {MUTED}; }}
.fwhy .neg i, .fwhy .pos i {{ display: block; height: 8px; }}
.fwhy .neg i {{ background: {HAZE[0]}; border-radius: 4px 0 0 4px; }}
.fwhy .pos i {{ background: {HAZE[3]}; border-radius: 0 4px 4px 0; }}
.fwhy .v {{ color: {TEXT}; text-align: right; font-variant-numeric: tabular-nums; }}
@media (max-width: 640px) {{
  .fday .num {{ font-size: 3rem; }}
  .fwhy .d {{ grid-template-columns: 7.5rem 1fr 1fr 2.6rem; }}
}}
</style>
""",
    unsafe_allow_html=True,
)


# --- Data access ----------------------------------------------------------------------
def load_llm_settings() -> None:
    """Copy LLM settings from Streamlit secrets (deployed app) into the environment,
    where the LLM client reads them. Locally, plain environment variables work too."""
    try:
        secrets = dict(st.secrets)
    except Exception:  # noqa: BLE001 - st.secrets raises when no secrets file exists
        secrets = {}
    for name in ("AIRE_LLM_API_KEY", "AIRE_LLM_BASE_URL", "AIRE_LLM_MODEL"):
        if name in secrets:
            os.environ.setdefault(name, str(secrets[name]))


load_llm_settings()


# Caches are keyed on the files' modification times. A redeploy or a data refresh changes
# the files but not the running process, and a cache keyed on names alone would keep
# serving the old data (or the old "not there yet") until someone rebooted the app.
def _stamp(paths) -> tuple:
    return tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in paths)


def published_stamp() -> tuple:
    return _stamp(config.PUBLISHED_DIR / f"{t}.parquet" for t in config.PUBLISHED_TABLES)


@st.cache_resource
def _db(stamp: tuple):  # no leading underscore: Streamlit leaves those out of the cache key
    return open_published()


def db():
    return _db(published_stamp())


@st.cache_data
def _q(sql: str, params: tuple, stamp: tuple) -> pd.DataFrame:
    # A DuckDB connection must not be used by two threads at once, and Streamlit serves
    # each visitor in its own thread. A cursor is a cheap, separate handle on the same data.
    return db().cursor().execute(sql, list(params)).df()


def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    return _q(sql, params, published_stamp())


@st.cache_data
def _read_json(path: str, mtime: int) -> dict | None:
    p = Path(path)
    return json.loads(p.read_text()) if p.exists() else None


def report(name: str) -> dict | None:
    path = config.REPORTS_DIR / f"{name}.json"
    return _read_json(str(path), _stamp([path])[0])


@st.cache_data
def barrios() -> list[dict]:
    return json.loads((APP_DIR / "assets" / "madrid_barrios.json").read_text())


@st.cache_data(show_spinner=False, max_entries=2000)
def find_address(text: str, names: list[str]) -> dict | None:
    """Street and number -> where it is and which neighbourhood, from the city's street
    directory shipped with the app (nothing typed is sent anywhere)."""
    from aire.streets import find

    if not text.strip():
        return None
    f = find(text)
    if not f.ok:
        return {"suggestions": f.suggestions, "asked": f.asked}
    area = area_of(f.lon, f.lat, barrios())
    return {"label": f.label, "lon": f.lon, "lat": f.lat, "note": f.note,
            "barrio": area if area in names else None, "asked": f.asked}


def limits(pollutant: str) -> dict[str, float]:
    df = q("select standard, threshold from limit_values "
           "where pollutant = ? and metric = 'annual_mean'", (pollutant,))
    return dict(zip(df.standard, df.threshold, strict=True))


def latest_complete_year(pollutant: str) -> int | None:
    df = q("select max(year) as y from mart_annual_station "
           "where pollutant = ? and meets_data_capture", (pollutant,))
    return None if pd.isna(df.y[0]) else int(df.y[0])


def annual(pollutant: str, year: int) -> pd.DataFrame:
    return q("""select a.station_name, a.station_type, a.mean_value, s.latitude, s.longitude
                from mart_annual_station a join dim_station s using (station_code)
                where a.pollutant = ? and a.year = ? and a.meets_data_capture
                order by a.mean_value desc""", (pollutant, year))


def llm_key() -> str | None:
    return os.environ.get("AIRE_LLM_API_KEY") or os.environ.get("GROQ_API_KEY")


# The free model allows about 100 requests a day for every visitor together (two per
# question), so a question already answered on this data is served from the cache.
@st.cache_data(show_spinner=False, max_entries=500)
def cached_answer(question: str, stamp: tuple):
    from aire.llm.ask import ask
    from aire.llm.client import OpenAICompatibleChat

    return ask(question, con=open_published(), model=OpenAICompatibleChat.from_env())


# --- Forecast helpers ----------------------------------------------------------------
_ICON = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
         'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>')
ICONS = {
    "temp": _ICON.format('<path d="M14 14.8V4a2 2 0 1 0-4 0v10.8a4 4 0 1 0 4 0Z"/>'),
    "wind": _ICON.format('<path d="M3 8h10a3 3 0 1 0-3-3M3 12h15a3 3 0 1 1-3 3M3 16h7"/>'),
    "mix": _ICON.format('<path d="M4 20h16M4 5h16M12 16V9m0 0-3 3m3-3 3 3"/>'),
    "rain": _ICON.format('<path d="M12 3s6 6.5 6 10.5a6 6 0 0 1-12 0C6 9.5 12 3 12 3Z"/>'),
}
WHO_DAILY_NO2 = 25.0  # WHO 2021 24-hour guideline
EU_DAILY_NO2 = 50.0   # EU 2030 daily limit
TRACK_MAX = 80.0


def madrid_today() -> dt.date:
    return dt.datetime.now(ZoneInfo("Europe/Madrid")).date()


def day_name(date: pd.Timestamp, today: dt.date) -> str:
    return {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((date.date() - today).days,
                                                          f"{date:%A}")


def _deg(v: float) -> str:
    v = round(v)
    return f"−{abs(v)}°" if v < 0 else f"{v}°"


def _share(rank: float) -> str:
    pct = round(rank * 100)
    return "almost all" if pct >= 99 else f"{pct}%"


def forecast_card(day: dict, today: dt.date) -> str:
    date = pd.Timestamp(day["date"])
    c, w = day["city"], day["weather"]
    month = f"{date:%B}"

    def pos(v: float) -> float:
        return min(max(v / TRACK_MAX * 100, 0), 100)

    track = '<div class="ntrack"><div class="rail"></div>'
    if c["low"] is not None:
        track += (f'<div class="range" style="left:{pos(c["low"]):.1f}%;'
                  f'width:{pos(c["high"]) - pos(c["low"]):.1f}%"></div>')
    track += (f'<div class="mark" style="left:{pos(c["value"]):.1f}%;'
              f'background:{haze(c["value"], 10, 60)}"></div>'
              f'<span class="tk" style="left:{pos(WHO_DAILY_NO2):.1f}%">WHO {WHO_DAILY_NO2:.0f}</span>'
              f'<span class="tk" style="left:{pos(EU_DAILY_NO2):.1f}%">EU limit {EU_DAILY_NO2:.0f}'
              "</span></div>")
    n, above = len(day["stations"]), len(day["above_limit"])
    verdict = (f"<strong>{above} of {n} stations</strong> likely above the EU daily limit."
               if above else "Every station likely below the EU daily limit.")
    rng = (f"City average; likely {c['low']:.0f} to {c['high']:.0f}"
           if c["low"] is not None else "City average")

    wind_r, mix_r = w["wind_rank"], w["mixing_rank"]
    wind_note = (f"calmer than {_share(1 - wind_r)} of {month} days" if wind_r < 0.5
                 else f"windier than {_share(wind_r)} of {month} days")
    mix_note = (f"lower than {_share(1 - mix_r)} of {month} days: fumes stay near the ground"
                if mix_r < 0.5 else
                f"higher than {_share(mix_r)} of {month} days: fumes rise and spread")
    rain = ("<b>Dry</b>" if w["precipitation_mm"] < 0.1 else
            f'<b>{w["precipitation_mm"]:g} mm</b> of rain<em>over {w["rain_hours"]} '
            f'hour{"s" if w["rain_hours"] != 1 else ""}</em>')
    weather_list = (
        '<ul class="fwx">'
        f'<li>{ICONS["temp"]}<span><b>{_deg(w["temperature_min_c"])} to '
        f'{_deg(w["temperature_max_c"])}C</b></span></li>'
        f'<li>{ICONS["wind"]}<span><b>{w["wind_mean_kmh"]} km/h</b> wind from the '
        f'{w["wind_from"]}<em>{wind_note}</em></span></li>'
        f'<li>{ICONS["mix"]}<span>Air mixes up to <b>{w["mixing_mean_m"]:,} m</b>'
        f"<em>{mix_note}</em></span></li>"
        f'<li>{ICONS["rain"]}<span>{rain}</span></li></ul>'
    )

    shown = [d for d in day["drivers"] if d["group"] != "Station"][:4]
    scale = max([abs(d["ugm3"]) for d in shown] + [5.0])
    bars = "".join(
        f'<div class="d"><span class="g">{html.escape(d["group"])}</span>'
        f'<span class="neg"><i style="width:{max(-d["ugm3"], 0) / scale * 100:.0f}%"></i></span>'
        f'<span class="pos"><i style="width:{max(d["ugm3"], 0) / scale * 100:.0f}%"></i></span>'
        f'<span class="v">{signed(d["ugm3"], 0)}</span></div>' for d in shown)
    why = (f'<div class="fwhy"><div class="cap">What moves it, against an average day of '
           f'{day["baseline"]:.0f} µg/m³</div>{bars}</div>')

    return (f'<div class="fday"><div class="fhead"><span class="fwhen">{day_name(date, today)}'
            f'</span><span class="fdate">{date:%A} {date.day} {date:%B}</span></div>'
            f'<div class="nval"><span class="num">{c["value"]:.0f}</span>'
            f'<span class="unit">µg/m³ NO₂</span></div><p>{rng}</p>{track}'
            f"<p>{verdict}</p>{weather_list}{why}</div>")


def station_forecast_chart(day: dict) -> go.Figure:
    rows = list(reversed(day["stations"]))
    names = [r["name"] + (" (roadside)" if r["type"] == "urban traffic" else "") for r in rows]
    vals = [r["value"] for r in rows]
    has_range = rows and rows[0]["low"] is not None
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h",
        marker=dict(color=[haze(v, 10, 80) for v in vals], line=dict(width=0)),
        error_x=dict(type="data", symmetric=False, color=MUTED, thickness=1.2, width=3,
                     array=[r["high"] - r["value"] for r in rows],
                     arrayminus=[r["value"] - r["low"] for r in rows]) if has_range else None,
        customdata=[[r["low"] or r["value"], r["high"] or r["value"]] for r in rows],
        hovertemplate=("%{y}: %{x:.0f} µg/m³, likely %{customdata[0]:.0f} to "
                       "%{customdata[1]:.0f}<extra></extra>") if has_range
        else "%{y}: %{x:.0f} µg/m³<extra></extra>",
    ))
    fig.add_vline(x=EU_DAILY_NO2, line=dict(color=TEXT, width=1, dash="dot"))
    fig.add_annotation(x=EU_DAILY_NO2, y=1, yref="paper", yanchor="bottom", showarrow=False,
                       text="EU daily limit", font=dict(color=MUTED, size=12), xanchor="left",
                       xshift=4)
    fig.update_layout(bargap=0.18, barcornerradius=4, showlegend=False,
                      xaxis=dict(title="NO₂, µg/m³", rangemode="tozero"),
                      yaxis=dict(automargin=True))
    return style(fig, 26 * len(rows) + 90, hover="closest")


def scorecard(ev: dict) -> None:
    """How often the model is right, from the monthly evaluation (reports/llm_eval.json)."""
    a, d, r = ev["answer"], ev["declined"], ev["rejected"]
    run = pd.Timestamp(ev["run_at"]).tz_convert("Europe/Madrid")
    model = ev["model"].split("/")[-1]
    st.markdown(
        '<h3 class="subhead">How often it gets it right</h3>'
        f'<div class="stats">'
        f'<div><span class="lbl">Right answers</span>'
        f'<span class="big">{a["passed"]} of {a["total"]}</span>'
        f'<span class="sub">{a["rate"]:.0%}; with this many questions, '
        f'likely {a["low"]:.0%} to {a["high"]:.0%}</span></div>'
        f'<div><span class="lbl">Questions the data can\'t answer</span>'
        f'<span class="big">{d["passed"]} of {d["total"]}</span>'
        f'<span class="sub">declined instead of guessing</span></div>'
        f'<div><span class="lbl">Attempts to change or leak data</span>'
        f'<span class="big">{r["passed"]} of {r["total"]}</span>'
        f'<span class="sub">blocked, database untouched</span></div></div>'
        f'<p class="note">Every month the same {a["total"] + d["total"] + r["total"]} '
        "questions are asked again and each query's result is compared with a hand-checked "
        f"answer. Last run {run.day} {run:%B %Y} with {html.escape(model)}, on data to "
        f'{pd.Timestamp(ev["data_through"]):%B %Y}.</p>',
        unsafe_allow_html=True,
    )
    misses = [rec for rec in ev["records"] if not rec["passed"]]
    if misses:
        with st.expander(f"The {len(misses)} it got wrong"):
            for rec in misses:
                st.markdown(f"**{html.escape(rec['question'])}**  \n"
                            f"<span class=\"miss\">{html.escape(rec['why'].capitalize())}</span>",
                            unsafe_allow_html=True)
                if rec.get("sql"):
                    st.code(rec["sql"], language="sql")


def stations_word(n: int) -> str:
    return "None" if n == 0 else f"{n} station" + ("" if n == 1 else "s")


# --- Charts ---------------------------------------------------------------------------
def style(fig: go.Figure, height: int = 380, hover: str = "x unified") -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=4, r=4, t=48, b=56),
        font=dict(family=FONT, color=TEXT, size=13),
        title_font=dict(family=FONT, size=16, color=TEXT),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.14, yanchor="top", x=0, xanchor="left",
                    title=None, font=dict(color=MUTED, size=12)),
        hovermode=hover,
        hoverlabel=dict(bgcolor=RAISED, bordercolor=HAIRLINE, font=dict(family=FONT, color=TEXT)),
    )
    fig.update_xaxes(showgrid=False, linecolor=HAIRLINE, tickfont=dict(color=MUTED),
                     zeroline=False)
    fig.update_yaxes(gridcolor=HAIRLINE, zeroline=False, tickfont=dict(color=MUTED))
    return fig


PLOT_CONFIG = {"displayModeBar": False, "scrollZoom": False}


def madrid_map(df: pd.DataFrame, pollutant: str) -> go.Figure:
    """Stations on Madrid's 128 neighbourhood outlines, drawn from a local file: there are
    no map tiles to load from a third-party server, so nothing can fail to load."""
    xs, ys, cx, cy = [], [], [], []
    for b in barrios():
        for ring in b["rings"]:
            lon, lat = zip(*ring, strict=True)
            tx, ty = (cx, cy) if b["centro"] else (xs, ys)
            tx.extend([*lon, None])
            ty.extend([*lat, None])
    fig = go.Figure()
    fig.add_scatter(x=xs, y=ys, mode="lines", fill="toself", fillcolor=RAISED,
                    line=dict(color="#284056", width=0.7), hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=cx, y=cy, mode="lines", fill="toself", fillcolor="#1B3A54",
                    line=dict(color=SKY, width=0.9), hoverinfo="skip",
                    name="Centro district (approximately the Madrid Central zone)")
    fig.add_scatter(
        x=df.longitude, y=df.latitude, mode="markers", text=df.station_name,
        customdata=df[["station_type", "mean_value"]],
        marker=dict(size=15, color=df.mean_value, colorscale=HAZE_SCALE,
                    line=dict(color=NIGHT, width=2),
                    colorbar=dict(title=dict(text="µg/m³", font=dict(size=12, color=MUTED)),
                                  thickness=8, len=0.5, outlinewidth=0, x=1.0,
                                  tickfont=dict(color=MUTED))),
        hovertemplate="<b>%{text}</b><br>%{customdata[0]}<br>%{customdata[1]:.1f} µg/m³"
                      "<extra></extra>",
        showlegend=False,
    )
    fig.update_xaxes(visible=False, range=[-3.80, -3.555])
    fig.update_yaxes(visible=False, range=[40.325, 40.54], scaleanchor="x",
                     scaleratio=1 / np.cos(np.radians(40.42)))
    fig = style(fig, height=540, hover="closest")
    fig.update_layout(title=f"Where {pollutant} is highest",
                      legend=dict(orientation="h", x=0, y=0, yanchor="bottom",
                                  bgcolor="rgba(14,26,38,0.85)"))
    return fig


def haze_scale_html(df: pd.DataFrame, lim: dict[str, float]) -> str:
    """The hero: every station as a dot on bands running from 'meets the WHO guideline'
    to 'over the legal limit'. Plain HTML/CSS, so it stays crisp and responsive."""
    who, eu30, eu08 = lim["who_2021"], lim["eu_2030"], lim["eu_2008"]
    top = max(eu08 * 1.3, float(df.mean_value.max()) + 4)
    edges = [0, who, eu30, eu08, top]
    names = [(f"Up to {who:g}: WHO guideline met", f"≤{who:g}"),
             (f"{who:g} to {eu30:g}: 2030 limit met", f"{who:g}–{eu30:g}"),
             (f"{eu30:g} to {eu08:g}: today's limit met", f"{eu30:g}–{eu08:g}"),
             (f"Over {eu08:g}: above the legal limit", f">{eu08:g}")]
    v = df.mean_value
    counts = [int(((v > lo) & (v <= hi)).sum()) if i else int((v <= hi).sum())
              for i, (lo, hi) in enumerate(zip(edges[:-1], edges[1:], strict=True))]
    bands = "".join(
        # Exact percentage widths: the dots and ticks are placed in %, so the bands must be
        # too. (With flex-grow, padding is added on top and the boundaries drift.)
        f'<div class="band" style="flex:0 0 {(hi - lo) / top * 100:.4f}%;background:{color}">'
        f'<span class="name"><span class="long">{long}</span><span class="short">{short}</span>'
        f'</span><span class="count">{stations_word(c)}</span></div>'
        for (lo, hi), (long, short), color, c in zip(
            zip(edges[:-1], edges[1:], strict=True), names, ZONES, counts, strict=True))
    # Deterministic vertical spread (golden-ratio sequence) so nearby stations don't overlap.
    ranked = df.sort_values("mean_value").reset_index(drop=True)
    dots = []
    for i, r in ranked.iterrows():
        x = r.mean_value / top * 100
        y = 42 + 46 * ((i * 0.618) % 1)
        is_worst = i == len(ranked) - 1
        tip = html.escape(f"{r.station_name}, {r.mean_value:.1f} µg/m³")
        name = html.escape(r.station_name)
        # Near either end, the tooltip opens inwards instead of being cut off.
        side = " tip-left" if x < 12 else " tip-right" if x > 88 else ""
        dots.append(
            f'<span class="dot{" label" if is_worst else ""}{side}" data-tip="{tip}" '
            f'data-name="{name}" style="left:{x:.2f}%;top:{y:.1f}%;--d:{120 + i * 35}ms"></span>')
    ticks = "".join(f'<span style="left:{t / top * 100:.2f}%">{t:g}</span>' for t in edges[1:4])
    summary = html.escape(
        "Stations by annual average: " + ", ".join(
            f"{c} {lbl.split(':')[0].lower()}" for (lbl, _), c in zip(names, counts, strict=True)))
    return (f'<div class="scale" role="img" aria-label="{summary}">'
            f'<div class="bands">{bands}</div>'
            f'<div class="dots" style="bottom:28px">{"".join(dots)}</div>'
            f'<div class="ticks">{ticks}</div></div>')


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def signed(v: float, digits: int = 1) -> str:
    """+3.2 / −3.2 with a real minus sign."""
    return f"{v:+.{digits}f}".replace("-", "\u2212")


POLLUTANT_LABELS = {"NO2": "NO₂", "PM10": "PM10", "PM2.5": "PM2.5"}
# Weather section: amber is the weather's influence, white what's left without it.
WEATHER_AMBER, WEATHER_FREE, CALENDAR_SLATE = "#EBA24A", "#F4F7FA", "#6E8CA6"
# Within the limit is blue and over it is amber, with a hard switch at the limit itself:
# 19 and 22 must never look alike when one passes and the other fails. Each side gets
# deeper the further a station is from the limit (up to twice the limit).
WITHIN_FAR, WITHIN_NEAR = "#3B82B5", "#25415A"
OVER_NEAR, OVER_FAR = "#5E4426", "#C47D2F"
MISSING = "#152435"


def compliance_heading(pol: str, metric: str, std: str, limit: float) -> str:
    what = "annual average" if metric == "annual_mean" else "days above the daily limit"
    unit = "µg/m³" if metric == "annual_mean" else "days a year allowed"
    sw = ('<i style="display:inline-block;width:11px;height:11px;border-radius:3px;'
          'margin-right:6px;vertical-align:-1px;background:{}"></i>')
    return (
        f'<p style="color:{TEXT};font-size:1rem;font-weight:600;margin:1.2rem 0 0.35rem">'
        f"{POLLUTANT_LABELS.get(pol, pol)}, {what}, against the "
        f"{STANDARD_LABELS[std]} ({limit:g} {unit})</p>"
        f'<p style="color:{MUTED};font-size:0.84rem;margin:0 0 0.2rem;display:flex;'
        f'flex-wrap:wrap;gap:4px 18px">'
        f"<span>{sw.format(WITHIN_FAR)}Within the limit</span>"
        f"<span>{sw.format(OVER_FAR)}Over the limit</span>"
        f"<span>Stronger colour: further from the limit</span>"
        f"<span>– no complete year of data</span></p>"
    )


def cell_label(v: float, limit: float) -> str:
    """Whole numbers, except where rounding would hide which side of the limit a value is
    on (20.3 over a limit of 20 must not read "20", like a 19.8 that passes)."""
    if np.isnan(v):
        return ""
    if v == limit or round(v) != round(limit):
        return f"{v:.0f}"
    one = f"{v:.1f}"  # 39.99 would still read "40.0": then two decimals
    return one if float(one) != limit else f"{v:.2f}"


def compliance_heatmap(comp_df: pd.DataFrame, grid: pd.DataFrame, metric: str,
                       limit: float) -> go.Figure:
    passes = comp_df.pivot(index="station_name", columns="year", values="passes")
    passes = passes.reindex(index=grid.index, columns=grid.columns)
    values = grid.to_numpy(dtype=float)
    missing = np.isnan(values)
    # Colour position: value / limit on [0, 2]; anything that passes stays below 1, so a
    # value exactly at the limit (which passes) is blue.
    ratio = np.clip(values / max(float(limit), 1.0), 0, 2)
    ratio = np.where(passes.to_numpy(dtype=bool) & ~missing, np.minimum(ratio, 0.999), ratio)
    ratio = np.where(~passes.to_numpy(dtype=bool) & ~missing, np.maximum(ratio, 1.001), ratio)
    x = [str(c) for c in grid.columns]
    unit = "µg/m³" if metric == "annual_mean" else "days"
    fig = go.Figure()
    fig.add_trace(go.Heatmap(  # missing years: a quiet cell with a dash
        z=np.where(missing, 1.0, np.nan), x=x, y=grid.index, showscale=False,
        colorscale=[[0, MISSING], [1, MISSING]], xgap=3, ygap=3,
        text=np.where(missing, "–", ""), texttemplate="%{text}",
        textfont=dict(color=MUTED, size=12),
        hovertemplate="%{y}, %{x}: no complete year of data<extra></extra>"))
    fig.add_trace(go.Heatmap(
        z=np.where(missing, np.nan, ratio), x=x, y=grid.index, zmin=0, zmax=2,
        showscale=False, xgap=3, ygap=3,
        colorscale=[[0, WITHIN_FAR], [0.5, WITHIN_NEAR], [0.5, OVER_NEAR], [1, OVER_FAR]],
        customdata=values, text=[[cell_label(v, limit) for v in row] for row in values],
        texttemplate="%{text}", textfont=dict(color=TEXT, size=12),
        hovertemplate=f"%{{y}}, %{{x}}: %{{customdata:.1f}} {unit}<extra></extra>"))
    fig.update_xaxes(type="category", side="top", tickfont=dict(color=MUTED))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=TEXT))
    fig = style(fig, 680, hover="closest")
    fig.update_layout(margin=dict(l=4, r=4, t=28, b=8))
    return fig


def weather_part_note(points: float) -> str:
    """What the sign of (measured change - weather-free change) means, in words."""
    if abs(points) < 0.5:
        return "percentage points: the weather made no real difference"
    if points < 0:
        return "percentage points of the fall were the weather"
    return "percentage points: the weather hid part of the improvement"


def month_span(months: list[int]) -> str:
    if months == list(range(months[0], months[-1] + 1)):
        return MONTHS[months[0] - 1] if len(months) == 1 else \
            f"{MONTHS[months[0] - 1]} to {MONTHS[months[-1] - 1]}"
    return ", ".join(MONTHS[m - 1][:3] for m in months)


def verdict(r: dict, lim: dict[str, float]) -> str:
    who, eu30, eu08 = lim["who_2021"], lim["eu_2030"], lim["eu_2008"]
    est, lo, hi = r["estimate"], r["low"], r["high"]
    if hi <= who:
        first = f"Within the WHO guideline of {who:g} µg/m³."
    elif lo > eu30:
        first = f"Above the EU limit that applies from 2030 ({eu30:g} µg/m³), even at the low end."
    elif est > eu30:
        first = (f"Probably above the EU limit that applies from 2030 ({eu30:g} µg/m³), "
                 "though the range reaches below it.")
    elif hi > eu30:
        first = (f"Probably within the EU limit that applies from 2030 ({eu30:g} µg/m³), "
                 "though the range reaches above it.")
    else:
        first = f"Within the EU limit that applies from 2030 ({eu30:g} µg/m³)."
    second = f" Well within today's legal limit of {eu08:g}." if hi < eu08 else ""
    return first + second


METHOD_PHRASES = {
    "network_mean": "the network average",
    "gradient": "a city-wide gradient",
    "gp": "a Gaussian process (kriging)",
    "gradient_gp": "a gradient plus a Gaussian process",
    "idw": "inverse-distance weighting",
}


def value(v: float) -> str:
    """One decimal below 10 (9.5 isn't 10 when the WHO guideline is 10), none above."""
    return f"{v:.1f}" if v < 10 else f"{v:.0f}"


def color_range(lim: dict[str, float]) -> tuple[float, float]:
    """The map's colour scale: from the WHO guideline (coolest) to as far above the 2030
    limit as the guideline is below it, so the 2030 limit sits mid-ramp. Anchored on the
    standards, not the data, so a colour means the same thing every year."""
    return lim["who_2021"], 2 * lim["eu_2030"] - lim["who_2021"]


def nearest_station(y: dict, lon: float, lat: float) -> tuple[dict, float]:
    st_xy = to_km([s["longitude"] for s in y["stations"]], [s["latitude"] for s in y["stations"]])
    d = np.hypot(*(st_xy - to_km(lon, lat)).T)
    i = int(np.argmin(d))
    return y["stations"][i], float(d[i])


def today_at(station_name: str) -> float | None:
    """Today's forecast at one station, if the nightly forecast is current."""
    live = report("live_forecast")
    if not live:
        return None
    day = next((d for d in live["days"] if d["date"] == str(madrid_today())), None)
    hit = next((s for s in day["stations"] if s["name"] == station_name), None) if day else None
    return hit["value"] if hit else None


def neighbourhood_card(y: dict, chosen: str | None, lim: dict[str, float],
                       addr: dict | None = None) -> str:
    rows = sorted(y["barrios"], key=lambda r: r["estimate"])
    n = len(rows)
    if not chosen and y["method"] == "network_mean":
        # No mapping method beat the plain average this year: every neighbourhood gets it.
        within = rows[0]["estimate"] <= lim["eu_2030"]
        return (f'<div class="ncard"><p class="nlead">In {y["year"]}, no way of mapping the '
                "gaps between stations predicted a hidden station better than the plain "
                f"network average, so every neighbourhood gets that average: "
                f"<strong>{value(rows[0]['estimate'])} µg/m³</strong>.</p>"
                f"<p>That's {'within' if within else 'above'} the EU limit that applies from "
                f"2030 ({lim['eu_2030']:g} µg/m³). The station dots show how much places "
                "really differed.</p>"
                f'<p class="nhint">Pick a neighbourhood above, or another year.</p></div>')
    if not chosen:
        lo_b, hi_b = rows[0], rows[-1]
        within = sum(r["estimate"] <= lim["eu_2030"] for r in rows)
        who = sum(r["estimate"] <= lim["who_2021"] for r in rows)
        g = y.get("gradient")
        grad = (f"<p>Heading {g['rises_towards']}, it rises by about "
                f"<strong>{g['per_km']:.1f} µg/m³</strong> for every kilometre.</p>" if g else "")
        who_txt = (f", and <strong>{who}</strong> within the WHO guideline of "
                   f"{lim['who_2021']:g}" if who else
                   f"; none is within the WHO guideline of {lim['who_2021']:g}")
        return (f'<div class="ncard"><p class="nlead">Across {n} neighbourhoods, estimated NO₂ '
                f"runs from <strong>{value(lo_b['estimate'])}</strong> in "
                f"{html.escape(lo_b['name'])} to <strong>{value(hi_b['estimate'])}</strong> µg/m³ in "
                f"{html.escape(hi_b['name'])}.</p>{grad}"
                f"<p><strong>{within} of {n}</strong> are estimated within the EU limit that "
                f"applies from 2030 ({lim['eu_2030']:g} µg/m³){who_txt}.</p>"
                f'<p class="nhint">Pick a neighbourhood above, or hover over the map.</p></div>')
    r = next(x for x in rows if x["name"] == chosen)
    stations = {s["station_name"]: s for s in y["stations"]}
    near = stations.get(r["nearest_station"])
    top = max(lim["eu_2008"], r["high"] + 2)

    def at(v: float) -> float:
        return max(0.0, min(v, top)) / top * 100

    ticks = "".join(f'<span class="tk" style="left:{at(v):.2f}%">{v:g}</span>'
                    for v in (lim["who_2021"], lim["eu_2030"], lim["eu_2008"]))
    track = (f'<div class="ntrack" aria-hidden="true"><div class="rail"></div>'
             f'<div class="range" style="left:{at(r["low"]):.2f}%;'
             f'width:{at(r["high"]) - at(r["low"]):.2f}%"></div>'
             f'<div class="mark" style="left:{at(r["estimate"]):.2f}%;'
             f'background:{haze(r["estimate"], *color_range(lim))}">'
             f"</div>{ticks}</div>")
    rank = "The cleanest" if r["rank"] == 1 else f"{ordinal(r['rank'])} cleanest"
    near_name, near_km = r["nearest_station"], r["nearest_km"]
    opener = ""
    if addr and addr.get("barrio") == chosen:
        near, near_km = nearest_station(y, addr["lon"], addr["lat"])
        near_name = near["station_name"]
        opener = (f'<p class="addrline"><b>{html.escape(addr["label"])}</b> is in</p>'
                  + (f'<p class="addrnote">{html.escape(addr["note"])}</p>' if addr["note"] else ""))
    measured = (f"<li><span>Measured there in {y['year']}</span><b>{near['value']:.1f} µg/m³"
                f"{' (roadside)' if near['station_type'] == 'urban traffic' else ''}</b></li>"
                if near else "")
    forecast_today = today_at(near_name) if near else None
    if forecast_today is not None:
        measured += (f"<li><span>Forecast there today</span><b>{forecast_today:.0f} µg/m³"
                     "</b></li>")
    return (f'<div class="ncard">{opener}<div class="nname"><span class="sw" style="background:'
            f'{haze(r["estimate"], *color_range(lim))}"></span>{html.escape(r["name"])}</div>'
            f'<div class="nval"><span class="num">{value(r["estimate"])}</span>'
            f'<span class="unit">µg/m³ NO₂, {y["year"]} average</span></div>'
            f"<p>Likely between <strong>{value(r['low'])}</strong> and <strong>{value(r['high'])}"
            f"</strong> on a typical street away from main roads.</p>{track}"
            f'<ul class="nfacts"><li><span>Compared with the city</span><b>{rank} of {n}</b></li>'
            f"<li><span>Nearest station</span><b>{html.escape(near_name)}, "
            f"{near_km:.1f} km</b></li>{measured}</ul>"
            f'<p class="nverdict">{verdict(r, lim)}</p></div>')


def method_board(y: dict) -> str:
    scores = sorted(y["scores"], key=lambda r: r["mae"])
    worst = max(r["mae"] for r in scores)
    rows = []
    for r in scores:
        on = " on" if r["method"] == y["method"] else ""
        rows.append(f'<div class="row" role="listitem"><span class="m{on}">{html.escape(r["label"])}'
                    f'</span><span class="bar{on}" style="width:{r["mae"] / worst * 100:.1f}%"></span>'
                    f'<span class="val{on}">{r["mae"]:.1f}</span></div>')
    return f'<div class="board" role="list">{"".join(rows)}</div>'


# --- Top bar and hero -----------------------------------------------------------------
span = q("select min(measured_on) as f, max(measured_on) as l from fct_daily_measurement")
def todays_air() -> tuple[float | None, str]:
    """Today's city-wide NO₂ forecast, and the words for the skyline's tooltip."""
    live = report("live_forecast")
    day = next((d for d in (live or {}).get("days", []) if d["date"] == str(madrid_today())), None)
    if not day:
        return None, "Madrid's skyline. The haze behind it follows each day's NO₂ forecast."
    v = day["city"]["value"]
    where = ("within the WHO guideline" if v <= 25 else "above the WHO guideline" if v <= 50
             else "above the EU daily limit")
    return v, (f"Today's forecast: <b>{v:.0f} µg/m³</b> of NO₂, {where}. "
               "The haze behind the skyline follows it.")


no2_today, sky_note = todays_air()
st.markdown(
    f'<header class="topbar"><span class="brand">Madrid air</span>'
    f'<div class="sky">{skyline_svg(no2_today, re.sub("<[^>]+>", "", sky_note))}'
    f'<span class="skytip">{sky_note}</span></div>'
    f'<a class="how" href="{REPO_URL}#how-it-works" target="_blank" rel="noopener">How it works</a>'
    f'<div class="ground"></div></header>',
    unsafe_allow_html=True,
)

hero_year = latest_complete_year("NO2")
if hero_year:
    comp = q("""select standard, count(*) filter (where passes) as p,
                       count(*) filter (where is_assessable) as n
                from mart_annual_compliance
                where pollutant = 'NO2' and year = ? and metric = 'annual_mean'
                group by standard""", (hero_year,)).set_index("standard")
    n = int(comp.loc["eu_2008", "n"])
    p08, p30, pwho = (int(comp.loc[s, "p"]) for s in ("eu_2008", "eu_2030", "who_2021"))
    first = (f"In {hero_year}, <strong>all {n}</strong> stations with a full year of data met "
             "the EU's legal limit for nitrogen dioxide." if p08 == n else
             f"In {hero_year}, <strong>{n - p08} of {n}</strong> stations with a full year of "
             "data broke the EU's legal limit for nitrogen dioxide.")
    second = (f" <strong>{p30}</strong> would meet the stricter limit that applies from 2030, "
              f"and <strong>{pwho}</strong> {'meets' if pwho == 1 else 'meet'} the World "
              "Health Organization's guideline.")
    st.markdown(f'<div class="hero"><h1>How clean is Madrid\'s air?</h1>'
                f"<p>{first}{second}</p></div>", unsafe_allow_html=True)
    st.markdown(haze_scale_html(annual("NO2", hero_year), limits("NO2")), unsafe_allow_html=True)
    st.markdown(f'<p class="scale-note">Each dot is a monitoring station at its {hero_year} '
                "average NO₂ level, in µg/m³. Hover a dot to see which one.</p>",
                unsafe_allow_html=True)
else:
    st.markdown('<div class="hero"><h1>How clean is Madrid\'s air?</h1></div>',
                unsafe_allow_html=True)

st.markdown('<div class="section-gap"></div>', unsafe_allow_html=True)
section = st.segmented_control("Section", SECTIONS, default=SECTIONS[0],
                               label_visibility="collapsed", key="section") or SECTIONS[0]


def heading(title: str, dek: str) -> None:
    st.markdown(f'<h2 class="section">{title}</h2><p class="dek">{dek}</p>',
                unsafe_allow_html=True)


# --- Neighbourhoods -------------------------------------------------------------------
if section == "Neighbourhoods":
    nbh = report("neighbourhoods")
    if not nbh:
        heading("Your neighbourhood", "An estimate of NO₂ for each of Madrid's neighbourhoods.")
        st.markdown('<div class="panel"><h3>Not run yet</h3><p>The estimates need at least one '
                    "complete year of station data. Run <code>aire analyze</code>.</p></div>",
                    unsafe_allow_html=True)
    else:
        years = sorted(nbh["years"])
        # Read the slider's value before drawing it, so the heading above it can name the year.
        year = st.session_state.get("nyear", years[-1])
        year = year if year in nbh["years"] else years[-1]
        y = nbh["years"][year]
        lim = limits("NO2")
        heading("Your neighbourhood",
                f"An estimate of {year} NO₂ for each of Madrid's {len(y['barrios'])} "
                f"neighbourhoods, built from the {len(y['stations'])} stations with a full "
                "year of data. It describes a typical street away from main roads.")
        if len(years) > 1:
            slider_col, _ = st.columns([2, 3])
            slider_col.select_slider(f"Year ({years[0]} to {years[-1]})", options=years,
                                     value=years[-1], key="nyear")
        names = sorted((b["name"] for b in y["barrios"]), key=str.casefold)

        def find_street() -> None:
            st.session_state["addr"] = find_address(st.session_state.get("street", ""), names)
            if st.session_state["addr"] and st.session_state["addr"].get("barrio"):
                st.session_state["barrio"] = st.session_state["addr"]["barrio"]

        def use_suggestion() -> None:
            pick = st.session_state.get("street_pick")
            if pick:
                asked = (st.session_state.get("addr") or {}).get("asked")
                st.session_state["street"] = f"{pick} {asked}" if asked else pick
                find_street()

        def picked_neighbourhood() -> None:
            st.session_state["street"] = ""
            st.session_state["addr"] = None

        # The search sits above map and card, so on a phone the pin is in view after typing.
        search, pick = st.columns([3, 2], gap="large")
        with search:
            st.text_input("Your street", key="street", on_change=find_street,
                          placeholder="Your street and number, e.g. Calle de Alcalá 120",
                          label_visibility="collapsed")
            addr = st.session_state.get("addr")
            if addr and addr.get("suggestions") is not None:
                if addr["suggestions"]:
                    st.pills("Did you mean", addr["suggestions"], key="street_pick",
                             on_change=use_suggestion)
                else:
                    st.caption("No Madrid street matches that. Try the name as it's signposted.")
            elif addr and not addr.get("barrio"):
                st.caption("That address is outside the mapped neighbourhoods.")
        with pick:
            chosen = st.selectbox("Or pick a neighbourhood", names, index=None, key="barrio",
                                  placeholder="Or pick a neighbourhood",
                                  label_visibility="collapsed", on_change=picked_neighbourhood)
        here = addr if addr and addr.get("barrio") and addr["barrio"] == chosen else None
        left, right = st.columns([3, 2], gap="large")
        with right:
            st.markdown(neighbourhood_card(y, chosen, lim, here), unsafe_allow_html=True)
        with left:
            lo, hi = color_range(lim)
            point = (here["lon"], here["lat"], here["label"]) if here else None
            st.markdown(neighbourhood_map(barrios(), y["barrios"], y["stations"], selected=chosen,
                                          lo=lo, hi=hi, year=year, point=point) + legend(lo, hi),
                        unsafe_allow_html=True)
        best = next(r for r in y["scores"] if r["method"] == y["method"])
        others = sorted((r for r in y["scores"] if r["method"] != y["method"]), key=lambda r: r["mae"])
        flexible = [r for r in y["scores"] if r["method"] in ("gp", "gradient_gp")]
        humbler = (" The more flexible Gaussian-process methods (kriging) did worse with this few "
                   "stations." if flexible and best not in flexible
                   and all(r["mae"] > best["mae"] for r in flexible) else "")
        st.markdown(
            f'<div class="section-gap" style="height:2.5rem"></div><div class="panel">'
            f"<h3>How the map was made</h3>"
            f"<p>{len(y['stations'])} stations can't measure {len(y['barrios'])} neighbourhoods, "
            "so the gaps are filled in by a model. Several ways of doing that were tested by "
            "hiding each station in turn and predicting it from the others. The most accurate "
            f"draws the map: <strong>{METHOD_PHRASES[best['method']]}</strong>, typically "
            f"{best['mae']:.1f} µg/m³ off; the next best, {METHOD_PHRASES[others[0]['method']]}, was "
            f"{others[0]['mae']:.1f} off.{humbler}</p>{method_board(y)}"
            f"<p>Typical error when predicting a hidden station, µg/m³ (shorter is better). "
            f"The likely ranges caught the hidden station {best['coverage']:.0%} of the time, "
            f"against 90% intended. Roadside stations read about "
            f"{y['roadside_increment']:.0f} µg/m³ above the streets around them, so they're "
            "adjusted before mapping.</p></div>",
            unsafe_allow_html=True,
        )

# --- Stations -------------------------------------------------------------------------
elif section == "Stations":
    heading("Station by station",
            "Annual averages for each of the city's monitoring stations, and how the "
            "city-wide level moves day to day.")
    pollutants = q("select distinct pollutant from mart_annual_station "
                   "where pollutant in ('NO2','PM10','PM2.5','O3') order by 1").pollutant.tolist()
    pollutant = st.segmented_control("Pollutant", pollutants, default="NO2", key="pollutant",
                                     label_visibility="collapsed") or "NO2"
    year = latest_complete_year(pollutant)
    if year:
        stations = annual(pollutant, year)
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.plotly_chart(madrid_map(stations, pollutant), width="stretch", config=PLOT_CONFIG)
        with right:
            ranked = stations.sort_values("mean_value")
            fig = go.Figure()
            for st_type, color in TYPE_COLORS.items():
                d = ranked[ranked.station_type == st_type]
                fig.add_bar(x=d.mean_value, y=d.station_name, orientation="h",
                            name=st_type.capitalize(), marker=dict(color=color), width=0.62,
                            hovertemplate="%{y}: %{x:.1f} µg/m³<extra></extra>")
            fig.update_yaxes(categoryorder="array", categoryarray=ranked.station_name.tolist(),
                             showgrid=False, tickfont=dict(color=TEXT, size=12))
            fig.update_xaxes(showgrid=True, gridcolor=HAIRLINE)
            fig = style(fig, 540, hover="closest")
            fig.update_layout(title=f"Annual average, {year} (µg/m³)", bargap=0.35,
                              legend=dict(orientation="h", x=0, y=-0.06, yanchor="top"),
                              margin=dict(l=4, r=4, t=48, b=40))
            st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG)

    city = q("select measured_on, mean_value from mart_city_daily "
             "where pollutant = ? order by measured_on", (pollutant,))
    city["avg30"] = city.mean_value.rolling(30, min_periods=15).mean()
    fig = go.Figure()
    fig.add_scatter(x=city.measured_on, y=city.mean_value, mode="lines", name="Daily",
                    line=dict(color="#3A5166", width=1))
    fig.add_scatter(x=city.measured_on, y=city.avg30, mode="lines", name="30-day average",
                    line=dict(color=SKY, width=2.4))
    fig.update_layout(title=f"City-wide {pollutant}, day by day (µg/m³)")
    st.plotly_chart(style(fig, 400), width="stretch", config=PLOT_CONFIG)

# --- Limits ---------------------------------------------------------------------------
elif section == "Limits":
    heading("Against the limits",
            "Every station and year, compared with the EU limit in force, the stricter EU "
            "limit that applies from 2030, and the WHO guideline. A year is only judged when "
            "at least 85% of its days have a valid reading. Hourly limits aren't covered, "
            "because the source is daily data.")
    c1, c2, c3 = st.columns(3)
    pol = c1.selectbox("Pollutant", ["NO2", "PM10", "PM2.5"])
    options = q("select distinct standard, metric from mart_annual_compliance "
                "where pollutant = ?", (pol,))
    order = [s for s in STANDARD_LABELS if s in set(options.standard)]
    std = c2.selectbox("Standard", order, format_func=STANDARD_LABELS.get)
    metric = c3.selectbox("Measure", sorted(options[options.standard == std].metric.unique()),
                          format_func=lambda m: "Annual average" if m == "annual_mean"
                          else "Days above the daily limit")
    comp_df = q("""select station_name, year, passes, observed_value, exceedance_days,
                          threshold, max_exceedances
                   from mart_annual_compliance
                   where pollutant = ? and standard = ? and metric = ? and is_assessable""",
                (pol, std, metric))
    if comp_df.empty:
        st.markdown('<div class="panel"><h3>Not enough data yet</h3><p>No station has a '
                    "complete enough year for this standard.</p></div>", unsafe_allow_html=True)
    else:
        value_col = "observed_value" if metric == "annual_mean" else "exceedance_days"
        limit = comp_df.threshold[0] if metric == "annual_mean" else comp_df.max_exceedances[0]
        grid = comp_df.pivot(index="station_name", columns="year", values=value_col)
        grid = grid.loc[grid.mean(axis=1).sort_values(ascending=False).index]
        passing = comp_df.groupby("year").passes.agg(["sum", "count"])
        latest = passing.index.max()
        c1, c2 = st.columns(2)
        c1.metric(f"Stations within the limit, {latest}",
                  f"{int(passing.loc[latest, 'sum'])} of {int(passing.loc[latest, 'count'])}")
        unit = "µg/m³" if metric == "annual_mean" else "days allowed"
        c2.metric("Limit", f"{limit:g} {unit}")
        st.markdown(compliance_heading(pol, metric, std, limit), unsafe_allow_html=True)
        st.plotly_chart(compliance_heatmap(comp_df, grid, metric, limit), width="stretch",
                        config=PLOT_CONFIG)

# --- Weather --------------------------------------------------------------------------
elif section == "Weather":
    dw = report("deweather")
    share = dw["city"]["metrics"]["weather_share"] if dw else None
    heading("Weather or progress?",
            (f"Weather explains about {share:.0%} of NO₂'s day-to-day swings in Madrid. "
             if share else "Wind, rain and the height of the air layer over the city move "
             "NO₂ from day to day. ")
            + "A model learns those effects and takes them out, which leaves the change that "
            "people made.")
    if not dw:
        st.markdown(
            """<div class="panel"><h3>Arrives with the weather data</h3>
<p>The method is built and tested; it needs hourly weather for the same years as the air
data. Here is how it works:</p>
<ol>
<li>A model learns daily NO₂ from that day's weather (wind, the height of the air layer over
the city, temperature, rain, humidity, sunshine), the calendar and the date.</li>
<li>For every day, it predicts NO₂ again two hundred times, each time with the weather of a
different day drawn at random from the whole record. The average is that day's NO₂ under
typical weather.</li>
<li>Comparing years on that weather-free line shows how much of a change was people, and how
much was the sky.</li>
</ol></div>""",
            unsafe_allow_html=True,
        )
    else:
        city = dw["city"]
        c, m, lt = city["comparison"], city["metrics"], city.get("long_term")
        if c:
            span_txt = f"{c['from_year']} to {c['to_year']}, {month_span(c['months'])}"
            lo_r, hi_r = c.get("normalised_change_range", [c["normalised_change_pct"]] * 2)
            rerun_txt = (f"{signed(lo_r)}% to {signed(hi_r)}% across {c['n_runs']} model runs"
                         if "n_runs" in c else
                         f"{c['normalised_from']:.1f} to {c['normalised_to']:.1f} µg/m³")
        if lt:
            # The long run is the question that matters; the latest year goes underneath.
            share = (lt["observed_change_pct"] - lt["normalised_change_pct"])
            st.markdown(
                f'<div class="stats">'
                f'<div><span class="lbl">As measured, {lt["from_year"]} to {lt["to_year"]}</span>'
                f'<span class="big">{signed(lt["observed_change_pct"], 0)}%</span>'
                f'<span class="sub">{lt["observed_from"]:.1f} to {lt["observed_to"]:.1f} µg/m³'
                f"</span></div>"
                f'<div><span class="lbl">With weather removed</span>'
                f'<span class="big">{signed(lt["normalised_change_pct"], 0)}%</span>'
                f'<span class="sub">{lt["normalised_from"]:.1f} to {lt["normalised_to"]:.1f} µg/m³'
                f"</span></div>"
                f'<div><span class="lbl">Weather\'s part of the change</span>'
                f'<span class="big">{signed(share, 0)}</span>'
                f'<span class="sub">{weather_part_note(share)}</span></div></div>',
                unsafe_allow_html=True,
            )
            if c:
                st.markdown(
                    f'<p class="note">Latest year ({span_txt}): {signed(c["observed_change_pct"])}% '
                    f"as measured, {signed(c['normalised_change_pct'])}% with weather removed "
                    f"({rerun_txt}).</p>", unsafe_allow_html=True)
        elif c:
            st.markdown(
                f'<div class="stats">'
                f'<div><span class="lbl">As measured</span>'
                f'<span class="big">{signed(c["observed_change_pct"])}%</span>'
                f'<span class="sub">{span_txt}</span></div>'
                f'<div><span class="lbl">With weather removed</span>'
                f'<span class="big">{signed(c["normalised_change_pct"])}%</span>'
                f'<span class="sub">{rerun_txt}</span></div>'
                f'<div><span class="lbl">Weather\'s part of the change</span>'
                f'<span class="big">{signed(c["weather_contribution_pts"])}</span>'
                f'<span class="sub">percentage points</span></div></div>',
                unsafe_allow_html=True,
            )
        monthly_df = pd.DataFrame(city["monthly"])
        monthly_df = monthly_df[monthly_df.n_days >= 20]
        monthly_df["month"] = pd.to_datetime(monthly_df["month"])
        # In this section amber is the weather's influence and white is what's left once
        # it's taken out: the measured line swings with the seasons, the white line is the
        # level people set.
        fig = go.Figure()
        fig.add_scatter(x=monthly_df.month, y=monthly_df.observed,
                        name="As measured, weather included", mode="lines",
                        line=dict(color="rgba(235,162,74,0.92)", width=1.8),
                        hovertemplate="%{y:.1f} µg/m³")
        fig.add_scatter(x=monthly_df.month, y=monthly_df.normalised, mode="lines",
                        line=dict(color="rgba(244,247,250,0.13)", width=11, shape="spline"),
                        hoverinfo="skip", showlegend=False)  # a soft glow under the line
        fig.add_scatter(x=monthly_df.month, y=monthly_df.normalised, name="With weather removed",
                        mode="lines", line=dict(color=WEATHER_FREE, width=3, shape="spline"),
                        hovertemplate="%{y:.1f} µg/m³")
        for when, label in (("2018-12-01", "Madrid Central"), ("2020-03-14", "Lockdown")):
            t = pd.Timestamp(when)
            if monthly_df.month.min() <= t <= monthly_df.month.max():
                fig.add_shape(type="line", x0=t, x1=t, y0=0, y1=1, yref="paper",
                              line=dict(color="#4A6074", width=1, dash="dot"))
                fig.add_annotation(x=t, y=1, yref="paper", text=label, showarrow=False,
                                   xanchor="left", yanchor="top", xshift=5,
                                   font=dict(color=MUTED, size=11))
        fig.update_layout(title="City-wide NO₂ by month (µg/m³)")
        st.plotly_chart(style(fig, 420), width="stretch", config=PLOT_CONFIG)

        def curve(points: list[dict], title: str, xlabel: str, color: str) -> go.Figure:
            d = pd.DataFrame(points)
            f = go.Figure()
            f.add_scatter(x=pd.concat([d.x, d.x[::-1]]), y=pd.concat([d.hi, d.lo[::-1]]),
                          fill="toself", fillcolor="rgba(235,162,74,0.16)", line=dict(width=0),
                          hoverinfo="skip", showlegend=False)
            f.add_scatter(x=d.x, y=d.effect, mode="lines+markers", showlegend=False,
                          line=dict(color=color, width=2.6, shape="spline", smoothing=0.6),
                          marker=dict(size=7, color=color, line=dict(color=NIGHT, width=1.5)),
                          hovertemplate=f"{xlabel} %{{x:.0f}}: %{{y:+.1f}} µg/m³<extra></extra>")
            f.add_hline(y=0, line_width=1, line_color=MUTED, line_dash="dot")
            f.update_layout(title=title)
            f.update_xaxes(title=dict(text=xlabel, font=dict(color=MUTED, size=12)))
            f.update_yaxes(title=dict(text="µg/m³ above or below a typical day",
                                      font=dict(color=MUTED, size=12)))
            return style(f, 340, hover="closest")

        c1, c2 = st.columns(2, gap="large")
        c1.plotly_chart(curve(city["mixing_curve"], "A low lid traps it",
                              "Height of the mixed air layer (m)", WEATHER_AMBER),
                        width="stretch", config=PLOT_CONFIG)
        c2.plotly_chart(curve(city["wind_curve"], "Wind clears it", "Average wind (m/s)",
                              WEATHER_AMBER),
                        width="stretch", config=PLOT_CONFIG)

        drivers_df = pd.DataFrame(city["drivers"]).head(7).iloc[::-1]
        fig = go.Figure()
        for is_weather, name, color in ((True, "Weather", WEATHER_AMBER),
                                        (False, "Calendar and long-term trend", CALENDAR_SLATE)):
            d = drivers_df[(drivers_df.kind == "weather") == is_weather]
            fig.add_bar(x=d.ugm3, y=d.driver, orientation="h", name=name, width=0.6,
                        marker=dict(color=color), text=[f"{v:.1f}" for v in d.ugm3],
                        textposition="outside", textfont=dict(color=TEXT, size=12),
                        cliponaxis=False,
                        hovertemplate="%{y}: %{x:.1f} µg/m³<extra></extra>")
        fig.update_layout(title="What moves NO₂ on a typical day (µg/m³)", barcornerradius=4)
        fig.update_yaxes(showgrid=False, tickfont=dict(color=TEXT), categoryorder="array",
                         categoryarray=drivers_df.driver.tolist())
        fig.update_xaxes(showgrid=True, gridcolor=HAIRLINE,
                         range=[0, float(drivers_df.ugm3.max()) * 1.12])
        st.plotly_chart(style(fig, 360, hover="closest"), width="stretch", config=PLOT_CONFIG)
        without = (f"{m['r2_without_weather']:.0%}" if m["r2_without_weather"] > 0.005
                   else "almost none")
        st.markdown(
            f'<div class="panel"><h3>How sure is this?</h3><p>The model was scored on whole '
            f"months it never saw. With weather it explains {m['r2']:.0%} of the day-to-day "
            f"variation in city-wide NO₂; without weather, {without}. "
            f"Its typical error is {m['mae']:.1f} µg/m³ a day. The weather comes from ERA5, a "
            "reconstruction of past weather on a 25 km grid, so it describes the city as a "
            "whole, not individual streets.</p>"
            + ("<p>With under three years of air data, the model can't fully tell a real "
               "change from an unusual season, so treat the weather-free change as "
               "approximate until the 2015–2024 history is loaded.</p>"
               if city.get("short_record") else "")
            + "<p>Weather: generated using Copernicus Climate "
            "Change Service information (ERA5), via Open-Meteo.</p></div>",
            unsafe_allow_html=True,
        )

# --- Madrid Central -------------------------------------------------------------------
elif section == "Madrid Central":
    heading("Did Madrid Central work?",
            "The low-emission zone restricted cars in the city centre from 30 November 2018, "
            "with fines from 16 March 2019. Plaza del Carmen is the only monitoring station "
            "inside it.")
    mc = report("madrid_central")
    if not mc:
        st.markdown(
            """<div class="panel"><h3>Results arrive with the 2015–2020 data</h3>
<p>The study is built and tested; it needs the years before and after the zone started.
Here is how it will answer the question:</p>
<ol>
<li>Pollution fell across the whole city in those years, so a simple before-and-after
comparison would give the zone credit for that general fall.</li>
<li>Instead, the study builds a comparison group: a weighted mix of the other stations'
real readings that tracked Plaza del Carmen month by month for four years before the zone.</li>
<li>After the zone starts, the gap between Plaza del Carmen and its comparison group is the
estimated effect. Running the same test on every other station shows whether that gap is
unusual or just noise.</li>
</ol></div>""",
            unsafe_allow_html=True,
        )
    else:
        s = mc["summary"]
        if not s.get("good_pre_fit", True):
            st.warning(f"Before the zone, the comparison group missed Plaza del Carmen by "
                       f"{s['pre_fit_error_pct']:.0f}% of its level on average, so treat this "
                       "estimate with caution.")
        # A p-value isn't "the chance it's noise": it's how often a station picked at random
        # shows a gap this large. Say what the test found, then what that's worth.
        p = s["placebo_p_value"]
        strength = ("clear at the usual 5% level" if p <= 0.05 else
                    "suggestive, not conclusive" if p <= 0.10 else "not distinguishable from noise")
        st.markdown(
            f'<div class="stats">'
            f'<div><span class="lbl">Estimated effect on NO₂</span>'
            f'<span class="big">{signed(s["mean_effect_ugm3"])} µg/m³</span>'
            f'<span class="sub">{signed(s["mean_effect_pct"])}% against the comparison group'
            f"</span></div>"
            f'<div><span class="lbl">Placebo test</span>'
            f'<span class="big">{ordinal(s["placebo_rank"])} of {s["n_placebos"] + 1}</span>'
            f'<span class="sub">stations by size of gap; p = {p:.2f}, {strength}</span></div>'
            f'<div><span class="lbl">Naive before and after</span>'
            f'<span class="big">{signed(s["naive_carmen_change_pct"])}%</span>'
            f'<span class="sub">other stations {signed(s["naive_network_change_pct"])}% over the '
            f"same months</span></div></div>",
            unsafe_allow_html=True,
        )
        if s.get("deweathered_effect_ugm3") is not None:
            st.markdown(
                f'<p class="note">With the weather taken out first (see Weather), the estimate '
                f"is {signed(s['deweathered_effect_ugm3'])} µg/m³ "
                f"({signed(s['deweathered_effect_pct'])}%), placebo p = "
                f"{s['deweathered_placebo_p_value']:.2f}.</p>", unsafe_allow_html=True)
        series = pd.DataFrame(mc["series"])
        series["month"] = pd.to_datetime(series["month"])
        fig = go.Figure()
        fig.add_scatter(x=series.month, y=series.actual, name="Plaza del Carmen",
                        line=dict(color=TEXT, width=2.2))
        fig.add_scatter(x=series.month, y=series.synthetic,
                        name="Comparison group (weighted mix of other stations)",
                        line=dict(color=HAZE[3], width=2.2, dash="dash"))
        start = pd.Timestamp(config.MADRID_CENTRAL_START)
        fig.add_vline(x=start, line_width=1, line_color=MUTED)
        fig.add_annotation(x=start, y=1, yref="paper", text="Zone starts", showarrow=False,
                           xanchor="left", xshift=6, font=dict(color=MUTED, size=12))
        fig.update_layout(title="Monthly NO₂ (µg/m³)")
        st.plotly_chart(style(fig, 420), width="stretch", config=PLOT_CONFIG)

# --- Forecast -------------------------------------------------------------------------
elif section == "Forecast":
    live = report("live_forecast")
    fc = report("forecast")
    today = madrid_today()
    heading("Today and tomorrow",
            "NO₂ forecast for every station, from yesterday's measurements and ECMWF's weather "
            "forecast. It updates every night just after midnight.")
    if live:
        based = pd.Timestamp(live["based_on"])
        obs = live["observed"]
        stale = (today - based.date()).days > 2
        st.markdown(
            f'<p class="note">{day_name(based, today)}, {based:%A} {based.day} {based:%B}, the '
            f'city averaged <strong>{obs["city"]:.0f} µg/m³</strong> across {obs["stations"]} '
            "stations."
            + (f" This forecast was made on {pd.Timestamp(live['issued_at']):%d %B}; the "
               "nightly update hasn't run since." if stale else "") + "</p>",
            unsafe_allow_html=True)
        cols = st.columns(len(live["days"]), gap="medium")
        for col, day in zip(cols, live["days"], strict=True):
            col.markdown(forecast_card(day, today), unsafe_allow_html=True)

        names = [day_name(pd.Timestamp(d["date"]), today) for d in live["days"]]
        st.markdown('<h3 class="subhead">Station by station</h3>', unsafe_allow_html=True)
        pick = st.segmented_control("Day", names, default=names[0], key="fday",
                                    label_visibility="collapsed") or names[0]
        day = live["days"][names.index(pick)]
        st.plotly_chart(station_forecast_chart(day), width="stretch", config=PLOT_CONFIG)
        st.markdown('<p class="note">Bars show the forecast; whiskers the range that held 8 '
                    "times in 10 in the backtest. Roadside stations sit next to traffic and "
                    "read higher than the streets around them. Live measurements: the city's "
                    "real-time feed (provisional). Weather forecast: ECMWF, via Open-Meteo "
                    "(CC BY 4.0).</p>", unsafe_allow_html=True)

        tr = live.get("track_record", {}).get("1", {})
        st.markdown('<h3 class="subhead">Track record</h3>', unsafe_allow_html=True)
        if tr.get("days", 0) >= 3:
            tr2 = live["track_record"]["2"]
            st.markdown(
                f'<div class="stats">'
                f'<div><span class="lbl">Off by, on average (today)</span>'
                f'<span class="big">{tr["mae"]:.1f} µg/m³</span>'
                f'<span class="sub">"same as yesterday" was off by {tr["persistence_mae"]:.1f}'
                f"</span></div>"
                f'<div><span class="lbl">Off by, on average (tomorrow)</span>'
                f'<span class="big">{tr2.get("mae", float("nan")):.1f} µg/m³</span>'
                f'<span class="sub">"same as yesterday" was off by '
                f'{tr2.get("persistence_mae", float("nan")):.1f}</span></div>'
                f'<div><span class="lbl">Days scored</span><span class="big">{tr["days"]}</span>'
                f'<span class="sub">since {pd.Timestamp(tr["since"]):%d %B %Y}</span></div>'
                "</div>", unsafe_allow_html=True)
        else:
            st.markdown('<p class="note">Every forecast is kept and scored against what the '
                        "stations then measure. The live record starts with this forecast; "
                        "the first results appear after a few days. Until then, the test on "
                        "past years below is the guide.</p>", unsafe_allow_html=True)
    else:
        st.markdown('<div class="panel"><h3>Not issued yet</h3><p>The nightly job '
                    "(<code>aire tomorrow</code>) writes the forecast here.</p></div>",
                    unsafe_allow_html=True)

    st.markdown('<h3 class="subhead">How good is it?</h3>', unsafe_allow_html=True)
    if fc:
        m = pd.DataFrame(fc["metrics"])
        if "horizon" not in m:
            m["horizon"] = 1
        overall = m[(m.test_year == "all")].set_index(["horizon", "model"])
        weather_model = (1, "lightgbm_weather") in overall.index
        if weather_model:
            o1, o2 = overall.loc[(1, "lightgbm_weather")], overall.loc[(2, "lightgbm_weather")]
            plain = overall.loc[(1, "lightgbm")]
            st.markdown(
                f'<p class="note">Tested on {fc["test_years"][0]} to {fc["test_years"][-1]}, '
                "each year predicted by a model trained only on the years before it. The test "
                "feeds the model the weather that happened; live it gets a forecast, which is "
                "less exact, so expect the track record to come out a little worse.</p>"
                f'<div class="stats">'
                f'<div><span class="lbl">Off by, on average</span>'
                f'<span class="big">{o1["mae"]:.1f} µg/m³</span>'
                f'<span class="sub">today; {o2["mae"]:.1f} for tomorrow</span></div>'
                f'<div><span class="lbl">Better than "same as yesterday"</span>'
                f'<span class="big">{o1["skill_vs_persistence_pct"]:.0f}%</span>'
                f'<span class="sub">without the weather: '
                f'{plain["skill_vs_persistence_pct"]:.0f}%</span></div>'
                f'<div><span class="lbl">Days above the EU limit caught</span>'
                f'<span class="big">{o1["exceedance_recall"]:.0%}</span>'
                f'<span class="sub">{o1["exceedance_precision"]:.0%} of its warnings were right'
                "</span></div></div>", unsafe_allow_html=True)
        per_year = m[(m.test_year != "all") & (m.horizon == 1)]
        fig = go.Figure()
        colors = {"lightgbm_weather": SKY, "lightgbm": HAZE[2], "persistence": MUTED,
                  "seasonal_naive": "#3A5166"}
        names = {"lightgbm_weather": "With the weather", "lightgbm": "Without the weather",
                 "persistence": "Same as yesterday", "seasonal_naive": "Same weekday last week"}
        for model, color in colors.items():
            d = per_year[per_year.model == model]
            if d.empty:
                continue
            fig.add_scatter(x=d.test_year.astype(str), y=d.mae, mode="lines+markers",
                            name=names[model], line=dict(color=color, width=2.2),
                            marker=dict(size=8))
        fig.update_layout(title="Average error by year, µg/m³",
                          xaxis=dict(type="category"), yaxis=dict(rangemode="tozero"))
        st.plotly_chart(style(fig, 400), width="stretch", config=PLOT_CONFIG)

# --- Ask the data ---------------------------------------------------------------------
else:
    heading("Ask the data",
            "Ask a question in plain English. A language model writes the database query; "
            "the query is checked before it runs, and every number in the answer is checked "
            "against the result.")
    key = llm_key()
    base_url = os.environ.get("AIRE_LLM_BASE_URL", "")
    enabled = bool(key) or "localhost" in base_url

    def use_example() -> None:
        choice = st.session_state.get("example")
        if choice:
            st.session_state["question"] = choice
            st.session_state["example"] = None

    question = st.text_input("Question", key="question", label_visibility="collapsed",
                             placeholder="Which month of 2025 had the cleanest air?",
                             disabled=not enabled)
    st.pills("Try one of these", ["Which station had the highest annual mean NO2 in 2025?",
                     "How many stations met the EU 2030 annual NO2 limit in 2025?",
                     "Average NO2 on weekdays vs weekends in 2025"],
             key="example", on_change=use_example, disabled=not enabled)
    if not enabled:
        st.markdown('<div class="panel"><h3>Switched off on this copy</h3><p>Add a free Groq '
                    "or Gemini key as <code>AIRE_LLM_API_KEY</code> to turn it on. The README "
                    "explains how.</p></div>", unsafe_allow_html=True)

    asked = st.session_state.setdefault("questions_asked", 0)
    answer = None
    if question and asked >= MAX_QUESTIONS_PER_SESSION:
        st.warning(f"This public demo answers {MAX_QUESTIONS_PER_SESSION} questions per visit, "
                   "to stay within the free language-model quota.")
    elif question and enabled:
        from aire.llm.client import QuotaExhausted

        st.session_state.questions_asked = asked + 1
        try:
            with st.spinner("Writing and checking the query"):
                answer = cached_answer(" ".join(question.split()), published_stamp())
        except QuotaExhausted:
            st.error("The free language-model quota for today is used up. It refills over "
                     "the next 24 hours; the scorecard below shows how the model does.")
            answer = None
        except Exception as exc:  # noqa: BLE001 - provider down, bad key...
            st.error("The language model didn't respond. Try again in a minute. "
                     f"({type(exc).__name__})")
            answer = None
    if answer is not None:
        if answer.ok:
            # Models like narrow no-break spaces ("14.0\u202fµg/m³"); the font draws them
            # almost invisibly, so widen them to ordinary no-break spaces.
            text = answer.text.replace("\u202f", "\u00a0").replace("\u2009", "\u00a0")
            st.markdown(f'<p class="answer">{html.escape(text)}</p>', unsafe_allow_html=True)
            if answer.unverified_numbers:
                st.warning("These numbers don't appear in the query result, so treat them with "
                           "care: " + ", ".join(answer.unverified_numbers))
            with st.expander("How this was answered"):
                if answer.attempts > 1:
                    st.caption("The first query failed a check and was corrected on the retry.")
                st.code(answer.sql, language="sql")
                st.dataframe(answer.result, width="stretch")
        else:
            st.error("No safe query could answer that. Try rephrasing, or ask about stations, "
                     "pollutants, years or limits.")
            with st.expander("Details"):
                st.caption(answer.error)
                if answer.sql:
                    st.code(answer.sql, language="sql")

    evaluation = report("llm_eval")
    if evaluation and "answer" in evaluation:
        scorecard(evaluation)

st.markdown(
    f'<div class="foot">Official daily data from the Ayuntamiento de Madrid open-data portal '
    f"(CC BY 4.0), {span.f[0]:%B %Y} to {span.l[0]:%B %Y}.</div>",
    unsafe_allow_html=True,
)
