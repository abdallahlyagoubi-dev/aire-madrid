"""Madrid air quality: the public site.

Runs entirely from data/published/*.parquet, reports/*.json and app/assets/, so it can be
deployed (e.g. Streamlit Community Cloud) without the raw data or dbt.

    streamlit run app/streamlit_app.py

Design notes
------------
* Five places, each opening with a one-line answer: Today (the forecast and your street),
  Map (every neighbourhood), Trends (is it getting better?), Insights (weather and Madrid
  Central) and Ask. Methods live in "how" sections you open, and in the README.
* Touch first. On a phone the tabs are a bar at the bottom of the screen, within thumb
  reach; the map is selected by tapping (it zooms in around your choice, so the small
  central neighbourhoods are easy to hit); nothing depends on hovering.
* The page is the night sky over Madrid. Colour means concentration only (clear blue to
  amber haze); anything you can tap is clear-sky blue; everything else is quiet.
* One typeface (Archivo) on one scale, tabular figures for numbers.
"""

from __future__ import annotations

import datetime as dt
import difflib
import html
import json
import os
import re
import sys
import time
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


# The app's own helper modules (touchmap.py) are held the same way.
_APP_MODULES = {p.stem for p in APP_DIR.glob("*.py") if p.name != Path(__file__).name}


def _source_fingerprint() -> tuple:
    files = [*(SRC_DIR / "aire").rglob("*.py"), *(APP_DIR / f"{m}.py" for m in _APP_MODULES),
             *APP_DIR.glob("*.js")]  # a component's script is read when its module loads
    return tuple(sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files))


_seen = _loaded_source()
if _seen["fingerprint"] != (_fingerprint := _source_fingerprint()):
    for _name in [m for m in sys.modules
                  if m == "aire" or m.startswith("aire.") or m in _APP_MODULES]:
        del sys.modules[_name]
    _seen["fingerprint"] = _fingerprint

import airmap
import today as today_page
from airmap import CSS as AIRMAP_CSS
from i18n import (
    LANGS,
    PERCENT,
    T,
    compass,
    date_long,
    date_short,
    day_in_text,
    day_month,
    day_name,
    es,
    init_language,
    joined,
    lang,
    month_name,
    month_year,
    num,
    ordinal,
    pct,
    set_language,
    signed,
    value,
)
from langswitch import language_switch
from scale import (
    annual_bands,
    dot_scale,
    good_day_bands,
    index_bands,
    overall_bands,
    ozone_bands,
)
from skyview import sky_view
from touchmap import scroll_to_top_on_change, touch_map
from wxtiles import CSS as TILES_CSS
from wxtiles import weather_tiles
from yearrail import year_rail

from aire import airindex, config
from aire.geo import area_of, to_km
from aire.moments import by_area, forecast_days, rated
from aire.skyline import haze_strength
from aire.skyline import svg as skyline_svg
from aire.streets import fold
from aire.theme import (
    FONT,
    HAIRLINE,
    HAZE,
    INDEX,
    MUTED,
    NIGHT,
    RAISED,
    SKY,
    TEXT,
    ZONES,
    dim,
    haze,
    index_color,
)
from aire.warehouse import open_published

MAX_QUESTIONS_PER_SESSION = 15  # protects the free LLM quota on a public deployment
TABS = {"Today": "wb_sunny", "Map": "map", "Trends": "trending_down", "Insights": "lightbulb",
        "Ask": "forum"}
STANDARDS = {"eu_2008": "EU limit", "eu_2030": "2030 limit", "who_2021": "WHO guideline"}
# the same, inside a sentence ("within the 2030 limit"): Spanish needs the article's gender
STANDARDS_IN_TEXT = {"eu_2008": "the EU limit", "eu_2030": "the 2030 limit",
                     "who_2021": "the WHO guideline"}
# Ozone's limits count days: (µg/m³ over 8 hours, days a year allowed above it). The WHO's is
# the 99th percentile of the year's days, which is three to four of them.
OZONE_RULES = {"eu_2008": (120, 25), "eu_2030": (120, 18), "who_2021": (100, 3)}
# Published as valid, but the sensor read 25 to 45 µg/m³ under every other station for months
# (Arturo Soria from February to November, Ensanche de Vallecas over the summer).
DOUBTFUL_OZONE = {("Arturo Soria", 2019), ("Ensanche de Vallecas", 2021)}
TREND_DOTS = (airmap.ALL, "NO2", "O3")  # what the neighbourhoods' dots can show on Trends
MIN_OZONE_DAYS = 300  # days with a valid figure for a station's year to count
# The limits table: within is blue, over is amber, with a hard switch at the limit itself
# (19 and 22 must never look alike when one passes and the other fails). Each side gets
# deeper the further a station is from the limit.
WITHIN_FAR, WITHIN_NEAR, OVER_NEAR, OVER_FAR = "#3B82B5", "#25415A", "#5E4426", "#C47D2F"
init_language()
st.set_page_config(page_title=T("How clean is Madrid's air?"), page_icon="🌫️", layout="wide")

st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,100..900&display=swap');
html, body, .stApp, button, input, textarea, label, p, li, td, th, h1, h2, h3 {{ font-family: {FONT}; }}
[data-testid="stMarkdownContainer"] *, [data-testid="stWidgetLabel"] *, .stButton button,
.stSelectbox *, .stTextInput input, [data-testid="stExpander"] summary p {{
  font-family: {FONT} !important; }}
.stApp {{ background: {NIGHT}; }}
.block-container {{ max-width: 1080px; padding-top: 1.1rem; padding-bottom: 4rem; }}
header[data-testid="stHeader"], .stAppHeader, [data-testid="stDecoration"],
[data-testid="stStatusWidget"], [data-testid="stToolbar"], footer {{ display: none !important; }}
:focus-visible {{ outline-color: {SKY} !important; }}

/* Top bar: the name, Madrid's skyline as the divider, one link. The sky behind the towers
   carries today's rating: clear on a clean day, amber smog on a bad one. */
.topbar {{ display: grid; grid-template-columns: 7.8rem 1fr 7.8rem;
  grid-template-areas: "brand sky how" "ground ground ground"; align-items: end;
  column-gap: 32px; padding-top: 4px; margin-bottom: 1.4rem; }}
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
/* brand and link get columns of the same width, so the skyline sits in the middle */
.topbar .how {{ grid-area: how; font-size: 0.94rem; padding-bottom: 10px; white-space: nowrap;
  visibility: hidden; justify-self: end; }}
.st-key-top {{ position: relative; gap: 0 !important; }}
.st-key-how {{ position: absolute; right: 0; bottom: calc(1.4rem - 3px); width: auto !important;
  z-index: 5; }}
.st-key-how button {{ min-height: 0 !important; padding: 0 !important; border: none !important;
  background: none !important; color: {MUTED} !important; transition: color 120ms; }}
.st-key-how button:hover {{ color: {TEXT} !important; }}
.st-key-how button p {{ font-size: 0.94rem !important; }}
.how-body {{ color: {MUTED}; line-height: 1.6; max-width: 62ch; }}
.how-body h4 {{ color: {TEXT}; font-size: 1rem; font-weight: 600; margin: 1.1rem 0 0.2rem; padding: 0; }}
.how-body p {{ margin: 0 0 0.4rem; }}
.topbar .ground {{ grid-area: ground; height: 1px;
  background: linear-gradient(90deg, rgba(154, 172, 187, 0) 0%, rgba(154, 172, 187, 0.5) 10%,
    rgba(154, 172, 187, 0.5) 90%, rgba(154, 172, 187, 0) 100%); }}

/* Navigation: a pill row under the skyline on wide screens, a tab bar at the bottom of
   the screen on phones. */
.st-key-nav {{ display: flex !important; width: 100% !important; justify-content: center;
  position: sticky; top: 0;
  z-index: 60; padding: 10px 0; background: linear-gradient({NIGHT} 70%, rgba(14, 26, 38, 0)); }}
.st-key-nav [data-testid="stButtonGroup"] {{ width: auto; }}
.st-key-nav [data-testid="stButtonGroup"] > div {{ display: inline-flex; flex-wrap: nowrap;
  gap: 2px; padding: 4px; background: {RAISED}; border: 1px solid {HAIRLINE};
  border-radius: 999px; }}
.st-key-nav button {{ border: none !important; border-radius: 999px !important;
  background: transparent !important; color: {MUTED} !important; padding: 8px 18px !important;
  min-height: 40px; box-shadow: none !important; transition: background 160ms, color 160ms; }}
.st-key-nav button p {{ font-weight: 500 !important; font-size: 0.95rem !important; }}
.st-key-nav button:hover {{ color: {TEXT} !important; }}
.st-key-nav button[aria-checked="true"] {{ background: {TEXT} !important; color: {NIGHT} !important; }}
.st-key-nav button [data-testid="stIconMaterial"] {{ font-size: 1.15rem; }}

/* Pills used as switches inside a page (pollutant, standard, day, examples) */
.st-key-pol [data-testid="stButtonGroup"] > div, .st-key-std [data-testid="stButtonGroup"] > div,
.st-key-fday [data-testid="stButtonGroup"] > div,
.st-key-map_mode [data-testid="stButtonGroup"] > div,
.st-key-map_pollutant [data-testid="stButtonGroup"] > div,
.st-key-st_pollutant [data-testid="stButtonGroup"] > div,
.st-key-trend_pollutant [data-testid="stButtonGroup"] > div {{ display: inline-flex; flex-wrap: wrap;
  gap: 2px; padding: 3px; background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 999px; }}
.st-key-pol button, .st-key-std button, .st-key-fday button,
.st-key-map_mode button, .st-key-map_pollutant button, .st-key-st_pollutant button,
.st-key-trend_pollutant button {{ border: none !important;
  border-radius: 999px !important; background: transparent !important; color: {MUTED} !important;
  padding: 6px 14px !important; min-height: 36px; box-shadow: none !important; }}
.st-key-pol button[aria-checked="true"], .st-key-std button[aria-checked="true"],
.st-key-fday button[aria-checked="true"],
.st-key-map_mode button[aria-checked="true"],
.st-key-map_pollutant button[aria-checked="true"],
.st-key-st_pollutant button[aria-checked="true"],
.st-key-trend_pollutant button[aria-checked="true"] {{ background: {TEXT} !important;
  color: {NIGHT} !important; }}
.st-key-example button, .st-key-pick button {{ border-radius: 999px !important;
  border-color: {HAIRLINE} !important; background: {RAISED} !important; color: {TEXT} !important;
  min-height: 40px; }}
.st-key-example button:hover, .st-key-pick button:hover {{ border-color: {SKY} !important; }}

/* Inputs */
.stTextInput input {{ font-size: 1.05rem; min-height: 50px; padding: 12px 16px; border-radius: 12px; }}
.stSelectbox [data-baseweb="select"] > div {{ min-height: 50px; border-radius: 12px; }}
.stButton button {{ min-height: 44px; border-radius: 999px; border-color: {HAIRLINE};
  background: {RAISED}; color: {TEXT}; }}
.stButton button:hover {{ border-color: {SKY}; color: {SKY}; }}
[data-testid="stExpander"] details {{ border: 1px solid {HAIRLINE}; border-radius: 14px;
  background: transparent; }}
[data-testid="stExpander"] summary {{ min-height: 52px; }}
[data-testid="stExpander"] summary p {{ color: {TEXT}; font-weight: 500; }}

/* Type */
h1.page {{ color: {TEXT}; font-size: clamp(1.95rem, 4.4vw, 2.9rem); font-weight: 650;
  letter-spacing: -0.028em; line-height: 1.08; margin: 1.6rem 0 0.6rem; padding: 0;
  text-wrap: balance; }}
p.lede {{ color: {MUTED}; font-size: clamp(1.02rem, 1.6vw, 1.16rem); line-height: 1.55;
  max-width: 62ch; margin: 0 0 1.8rem; text-wrap: pretty; }}
p.lede strong {{ color: {TEXT}; font-weight: 600; }}
h2.sub {{ color: {TEXT}; font-size: 1.3rem; font-weight: 600; letter-spacing: -0.012em;
  margin: 3rem 0 0.35rem; padding: 0; }}
p.note {{ color: {MUTED}; font-size: 0.92rem; line-height: 1.55; max-width: 66ch; margin: 0.4rem 0 1rem; }}
p.note strong {{ color: {TEXT}; font-weight: 600; }}
p.cap {{ color: {TEXT}; font-size: 0.98rem; font-weight: 600; margin: 1.6rem 0 0.1rem; }}
.foot {{ color: {MUTED}; font-size: 0.84rem; line-height: 1.6; border-top: 1px solid {HAIRLINE};
  padding-top: 1.3rem; margin-top: 4.5rem; }}
.foot a {{ color: {SKY}; text-decoration: none; }}
/* the footer with the language switch: the credits on the left, the switch on the right */
.st-key-footrow {{ border-top: 1px solid {HAIRLINE}; padding-top: 1.3rem; margin-top: 4.5rem;
  gap: 2.5rem !important; flex-wrap: nowrap !important; }}
.st-key-footrow .foot {{ border: none; padding: 0; margin: 0; max-width: 72ch; }}
.st-key-footrow > div:has(.foot) {{ flex: 1 1 auto !important; }}
.st-key-footrow .st-key-lang_switch {{ order: 2; width: auto !important; flex: 0 0 auto !important; }}

/* Surfaces */
.card {{ background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 18px;
  padding: 24px 26px; }}
.card.quiet {{ background: transparent; }}
.when {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px;
  color: {MUTED}; font-size: 0.95rem; }}
.when b {{ color: {TEXT}; font-size: 1.2rem; font-weight: 650; letter-spacing: -0.01em; }}
.top {{ display: flex; align-items: center; justify-content: space-between; gap: 14px; }}
.scene {{ margin: 0.4rem -6px 0 0; width: 128px; flex: 0 0 auto; text-align: center; }}
.scene svg {{ display: block; width: 100%; height: auto; overflow: visible; }}
.scene figcaption {{ color: {TEXT}; font-size: 0.86rem; font-weight: 500; margin-top: -2px; }}
.scene figcaption span {{ display: block; color: {MUTED}; font-weight: 400; font-size: 0.8rem; }}
.card.quiet .scene {{ width: 96px; }}
.big {{ display: flex; align-items: baseline; gap: 10px; margin: 0.7rem 0 0.2rem; }}
.big .n {{ color: {TEXT}; font-size: clamp(3.4rem, 8vw, 5rem); font-weight: 650;
  letter-spacing: -0.045em; line-height: 0.9; font-variant-numeric: tabular-nums; }}
.big.small .n {{ font-size: clamp(2.6rem, 5vw, 3.2rem); }}
.big .u {{ color: {MUTED}; font-size: 0.95rem; }}
.level {{ display: flex; align-items: baseline; gap: 9px; color: {MUTED}; margin: 0.6rem 0 0;
  line-height: 1.45; }}
.level b {{ color: {TEXT}; font-weight: 600; }}
.level i {{ width: 10px; height: 10px; border-radius: 50%; flex: 0 0 auto; transform: translateY(1px); }}
.card.quiet .wx {{ grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 14px; }}
.card p {{ color: {MUTED}; line-height: 1.5; margin: 0.4rem 0 0; }}
.card p strong {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; }}
.why {{ color: {TEXT} !important; margin-top: 0.9rem !important; }}
.wx {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 18px 12px;
  margin: 1.2rem 0 0; padding-top: 1.1rem; border-top: 1px solid {HAIRLINE}; }}
.wx div {{ display: flex; flex-direction: column; gap: 2px; min-width: 0; }}
.wx svg {{ width: 18px; height: 18px; color: {MUTED}; margin-bottom: 4px; }}
.wx b {{ color: {TEXT}; font-weight: 500; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.wx span {{ color: {MUTED}; font-size: 0.8rem; line-height: 1.35; }}
.facts {{ list-style: none; padding: 0; margin: 1.1rem 0 0; border-top: 1px solid {HAIRLINE}; }}
.facts li {{ display: flex; justify-content: space-between; gap: 16px; padding: 11px 0;
  border-bottom: 1px solid {HAIRLINE}; color: {MUTED}; font-size: 0.92rem; margin: 0; }}
.facts li b {{ color: {TEXT}; font-weight: 500; text-align: right; font-variant-numeric: tabular-nums; }}
.place {{ color: {MUTED}; font-size: 0.95rem; margin: 0 0 0.2rem; }}
.st-key-placebox {{ background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 18px;
  padding: 24px 26px 20px; gap: 0.9rem; }}
.pnote {{ color: {MUTED}; font-size: 0.88rem; margin: 0.4rem 0 0; }}
.pstats {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px;
  margin: 1.2rem 0 0.2rem; padding-top: 1.2rem; border-top: 1px solid {HAIRLINE}; }}
.pstats > div {{ display: flex; flex-direction: column; gap: 4px; min-width: 0; }}
.pstats b {{ display: flex; align-items: baseline; gap: 6px; color: {TEXT}; font-size: 2rem;
  font-weight: 600; letter-spacing: -0.03em; line-height: 1.1; font-variant-numeric: tabular-nums; }}
.pstats b i {{ align-self: center; flex: 0 0 auto; width: 11px; height: 11px; border-radius: 3px; }}
.pstats b small {{ color: {MUTED}; font-size: 0.85rem; font-weight: 500; letter-spacing: 0; }}
.pstats span {{ color: {MUTED}; font-size: 0.86rem; line-height: 1.4; }}
.place b {{ color: {TEXT}; font-weight: 600; }}
.name {{ display: flex; align-items: center; gap: 10px; color: {TEXT}; font-size: 1.45rem;
  font-weight: 650; letter-spacing: -0.015em; line-height: 1.2; }}
.name i {{ flex: 0 0 auto; width: 14px; height: 14px; border-radius: 4px; }}

/* The limits track: WHO guideline, 2030 limit, today's limit, with the value and range */
.track {{ position: relative; height: 44px; margin: 1.2rem 0 0.1rem; }}
.track .rail {{ position: absolute; left: 0; right: 0; top: 9px; height: 4px; border-radius: 2px;
  background: {HAIRLINE}; }}
.track .range {{ position: absolute; top: 6px; height: 10px; border-radius: 5px;
  background: rgba(237, 241, 244, 0.22); }}
.track .mark {{ position: absolute; top: 3px; width: 16px; height: 16px; margin-left: -8px;
  border-radius: 50%; border: 2px solid {NIGHT}; box-shadow: 0 0 0 1.5px {TEXT}; }}
.track .tk {{ position: absolute; top: 24px; transform: translateX(-50%); color: {MUTED};
  font-size: 0.74rem; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.track .tk::before {{ content: ""; position: absolute; left: 50%; top: -14px; width: 1px;
  height: 8px; background: {MUTED}; }}

/* Stat row */
.stats {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  border-top: 1px solid {HAIRLINE}; border-bottom: 1px solid {HAIRLINE}; margin: 0.2rem 0 1rem; }}
.stats > div {{ padding: 18px 20px 18px 0; }}
.stats > div + div {{ padding-left: 20px; border-left: 1px solid {HAIRLINE}; }}
.stats .l {{ display: block; color: {MUTED}; font-size: 0.88rem; }}
.stats .v {{ display: block; color: {TEXT}; font-size: clamp(1.9rem, 4vw, 2.6rem); font-weight: 650;
  letter-spacing: -0.03em; font-variant-numeric: tabular-nums; line-height: 1.15; margin-top: 4px; }}
.stats .s {{ display: block; color: {MUTED}; font-size: 0.84rem; margin-top: 2px; }}

/* Map legend */
.legend {{ margin: 12px 2px 14px; }}
.legend .lt {{ color: {MUTED}; font-size: 0.8rem; margin-bottom: 6px; }}
.legend .ramp {{ height: 8px; border-radius: 4px; }}
.legend .ticks {{ position: relative; height: 34px; color: {MUTED}; font-size: 0.76rem; }}
.legend .ticks span {{ position: absolute; top: 6px; transform: translateX(-50%); white-space: nowrap;
  text-align: center; line-height: 1.3; }}
.legend .ticks span:first-child {{ transform: none; text-align: left; }}
.legend .ticks span:last-child {{ transform: translateX(-100%); text-align: right; }}
.legend .keys {{ display: flex; flex-wrap: wrap; gap: 4px 16px; color: {MUTED}; font-size: 0.8rem; }}
.legend .keys i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%;
  margin-right: 6px; vertical-align: -1px; }}

/* Limits table: swipe sideways on a phone, station names stay put */
.tablewrap {{ overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 0.6rem 0 0;
  border-radius: 12px; }}
table.lim {{ border-collapse: separate; border-spacing: 3px; font-size: 0.84rem; width: 100%;
  border: none !important; margin: 0; }}
table.lim th, table.lim td, table.lim tr {{ border: none !important; }}
table.lim th {{ color: {MUTED}; font-weight: 500; text-align: center; padding: 4px 2px;
  font-variant-numeric: tabular-nums; }}
table.lim th.st {{ position: sticky; left: 0; z-index: 1; background: {NIGHT}; color: {TEXT};
  text-align: left; white-space: nowrap; padding-right: 10px; font-weight: 400; }}
table.lim td {{ min-width: 42px; height: 30px; text-align: center; color: {TEXT}; border-radius: 6px;
  font-variant-numeric: tabular-nums; }}
table.lim tr.pick th.st {{ color: {SKY}; font-weight: 600; }}
table.lim tr.pick td {{ box-shadow: inset 0 0 0 1.5px rgba(124, 196, 240, 0.75); }}
table.lim td.na {{ color: {MUTED}; background: #152435; }}
.key {{ display: flex; flex-wrap: wrap; gap: 4px 18px; color: {MUTED}; font-size: 0.84rem;
  margin: 0.4rem 0 0; }}
.key i {{ display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 6px;
  vertical-align: -1px; }}

.answer {{ font-size: 1.3rem; line-height: 1.45; color: {TEXT}; margin: 0.6rem 0 1rem; }}

@media (max-width: 640px) {{
  .block-container {{ padding: 0.6rem 1rem 7.5rem; }}
  /* a switch that wraps keeps one button's rounding, so its corners don't cut the second row */
  .st-key-pol [data-testid="stButtonGroup"] > div, .st-key-std [data-testid="stButtonGroup"] > div,
  .st-key-fday [data-testid="stButtonGroup"] > div,
  .st-key-map_mode [data-testid="stButtonGroup"] > div,
  .st-key-map_pollutant [data-testid="stButtonGroup"] > div,
  .st-key-st_pollutant [data-testid="stButtonGroup"] > div,
  .st-key-trend_pollutant [data-testid="stButtonGroup"] > div {{ border-radius: 22px; }}
  /* the rating and five pollutants on one row */
  .st-key-map_pollutant [data-testid="stButtonGroup"] > div,
  .st-key-st_pollutant [data-testid="stButtonGroup"] > div {{ gap: 0; }}
  .st-key-map_pollutant button, .st-key-st_pollutant button {{
    padding: 6px clamp(5px, 2.5vw, 12px) !important; min-width: 0; }}
  .st-key-map_pollutant button p, .st-key-st_pollutant button p {{
    font-size: clamp(0.76rem, 3.6vw, 0.88rem) !important; }}
  .topbar {{ grid-template-columns: 1fr auto; grid-template-areas: "brand how" "sky sky"
    "ground ground"; row-gap: 0; margin-bottom: 0.4rem; }}
  .topbar .sky {{ height: auto; aspect-ratio: 1000 / 74; }}
  .topbar .brand, .topbar .how {{ padding-bottom: 0; margin-bottom: 12px; align-self: center; }}
  .st-key-how {{ top: 6px; bottom: auto; }}
  /* the language switch stays up here, small, under the skyline at the right */
  .st-key-footrow {{ flex-direction: column !important; gap: 1rem !important; margin-top: 3rem; }}
  .st-key-footrow .st-key-lang_switch {{ order: 0; }}
  /* the tabs become a bar at the bottom of the screen, within thumb reach */
  .st-key-nav {{ position: fixed; left: 0; right: 0; bottom: 0; top: auto; z-index: 1000;
    padding: 6px 6px calc(6px + env(safe-area-inset-bottom)); background: rgba(14, 26, 38, 0.94);
    backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    border-top: 1px solid {HAIRLINE}; }}
  .st-key-nav, .st-key-nav > div, .st-key-nav [data-testid="stButtonGroup"] {{ display: block !important;
    width: 100% !important; }}
  .st-key-nav [data-testid="stButtonGroup"] > div {{ display: grid !important;
    grid-template-columns: repeat(5, 1fr); width: 100% !important; max-width: none !important;
    padding: 0; gap: 0;
    background: transparent; border: none; border-radius: 0; }}
  .st-key-nav button {{ min-height: 56px; padding: 6px 2px !important; border-radius: 14px !important; }}
  .st-key-nav button span[data-has-shortcut] {{ flex-direction: column; gap: 3px; }}
  .st-key-nav button p {{ font-size: 0.72rem !important; overflow: visible !important;
    white-space: nowrap; text-overflow: clip !important; }}
  .st-key-nav button[aria-checked="true"] {{ background: rgba(237, 241, 244, 0.1) !important;
    color: {TEXT} !important; }}
  .st-key-nav button[aria-checked="true"] [data-testid="stIconMaterial"] {{ color: {SKY}; }}
  h1.page {{ margin-top: 1.2rem; }}
  .card {{ padding: 20px 18px; border-radius: 16px; }}
  .st-key-placebox {{ padding: 20px 18px 16px; border-radius: 16px; }}
  .pstats {{ grid-template-columns: 1fr; gap: 14px; }}
  .pstats > div {{ flex-direction: row; align-items: baseline; gap: 12px; }}
  .pstats b {{ flex: 0 0 7.2rem; font-size: 1.6rem; }}
  .scene {{ width: 104px; }}
  .card.quiet .scene {{ width: 88px; }}
  .wx {{ grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 14px; }}
  .stats {{ grid-template-columns: 1fr; }}
  .stats > div {{ padding: 14px 0; }}
  .stats > div + div {{ padding-left: 0; border-left: none; border-top: 1px solid {HAIRLINE}; }}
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
# serving the old data until someone rebooted the app.
def _stamp(paths) -> tuple:
    return tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in paths)


def published_stamp() -> tuple:
    return _stamp(config.PUBLISHED_DIR / f"{t}.parquet" for t in config.QUERY_TABLES)


@st.cache_resource
def _db(stamp: tuple):  # no leading underscore: Streamlit leaves those out of the cache key
    return open_published()


@st.cache_data
def _q(sql: str, params: tuple, stamp: tuple) -> pd.DataFrame:
    # A DuckDB connection must not be used by two threads at once, and Streamlit serves
    # each visitor in its own thread. A cursor is a cheap, separate handle on the same data.
    return _db(stamp).cursor().execute(sql, list(params)).df()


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


def limits(pollutant: str) -> dict[str, float]:
    df = q("select standard, threshold from limit_values "
           "where pollutant = ? and metric = 'annual_mean'", (pollutant,))
    return dict(zip(df.standard, df.threshold, strict=True))


def llm_key() -> str | None:
    return os.environ.get("AIRE_LLM_API_KEY") or os.environ.get("GROQ_API_KEY")


# The free model allows about 100 requests a day for every visitor together (two per
# question), so a question already answered on this data, by this code, is served from memory.
@st.cache_resource(max_entries=2)
def _answers(stamp: tuple) -> dict:
    return {}


def answer_to(question: str):
    """The answer, from memory when it still holds: one about the past until the data is
    refreshed, one about now, today or tomorrow until the next reading or forecast."""
    from aire.llm.ask import ask
    from aire.llm.client import OpenAICompatibleChat
    from aire.llm.live_table import build

    live = build(live_hour(), report("live_forecast"), madrid_today())
    known = _answers((published_stamp(), _fingerprint, live.today.strftime("%Y-%m")))
    stamp, answer = known.get(question, (None, None))
    if answer is None or stamp not in (None, live.stamp):
        with st.spinner(T("Writing and checking the query")):
            answer = ask(question, con=open_published(), model=OpenAICompatibleChat.from_env(),
                         live=live)
        # A question it had to turn down may have an answer once the live data is back.
        known[question] = (live.stamp if answer.live or answer.declined else None, answer)
        if len(known) > 500:
            known.pop(next(iter(known)))
    return answer, live


def madrid_today() -> dt.date:
    return dt.datetime.now(ZoneInfo("Europe/Madrid")).date()


# --- Page parts -----------------------------------------------------------------------
def page(title: str, lede: str) -> None:
    st.markdown(f'<h1 class="page">{title}</h1><p class="lede">{lede}</p>',
                unsafe_allow_html=True)


def sub(title: str, note: str = "") -> None:
    st.markdown(f'<h2 class="sub">{title}</h2>' + (f'<p class="note">{note}</p>' if note else ""),
                unsafe_allow_html=True)


# --- Charts ---------------------------------------------------------------------------
PLOT_CONFIG = {"displayModeBar": False, "scrollZoom": False, "doubleClick": False}


def style(fig: go.Figure, height: int = 360, hover: str = "x unified") -> go.Figure:
    """One look for every chart. No dragging: on a phone a drag must scroll the page."""
    fig.update_layout(
        height=height, margin=dict(l=4, r=8, t=12, b=40),
        font=dict(family=FONT, color=TEXT, size=13), dragmode=False,
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.12, yanchor="top", x=0, xanchor="left",
                    title=None, font=dict(color=MUTED, size=12)),
        hovermode=hover,
        hoverlabel=dict(bgcolor=RAISED, bordercolor=HAIRLINE, font=dict(family=FONT, color=TEXT)),
        separators=",." if es() else ".,",
    )
    fig.update_xaxes(showgrid=False, linecolor=HAIRLINE, tickfont=dict(color=MUTED),
                     zeroline=False, fixedrange=True)
    fig.update_yaxes(gridcolor=HAIRLINE, zeroline=False, tickfont=dict(color=MUTED),
                     fixedrange=True)
    return fig


def chart(fig: go.Figure) -> None:
    st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG)


# --- Top bar --------------------------------------------------------------------------
def todays_air() -> tuple[float | None, str]:
    """(today's place on the index, the skyline's note)."""
    blocks = forecast_days(report("live_forecast")).get(str(madrid_today()))
    if not blocks:
        return None, T("Madrid's skyline. The haze behind it follows each day's air.")
    r = today_page.rate(blocks)
    return r["position"], T("Today's forecast: <b>{word}</b>, {cause}. The haze behind the skyline "
                            "follows it.", word=airmap.level_name(r["level"]).lower(),
                            cause=today_page.because(r))


HOW_EN = """
<div class="how-body">
<p>Every number here comes from Madrid's own air-quality network: stations around the city
that measure nitrogen dioxide (NO₂), ozone, particles (PM10 and PM2.5) and sulphur dioxide (SO₂)
every hour.</p>
<h4>The measurements</h4>
<p>Daily averages since 2014 come from the city's open data; the last few days come from its
live feed. Gaps and faulty readings are flagged and left out rather than guessed.</p>
<h4>Today's forecast</h4>
<p>Every night just after midnight, a model trained on years of measurements and weather predicts
today's and tomorrow's average at each station. It starts from yesterday's levels and adds
ECMWF's weather forecast: wind, rain, temperature, sunshine and how high the air mixes. It is
redone three more times through the day as newer weather forecasts come out. The night's
forecast is kept and checked against what the stations then measure.</p>
<p>Each pollutant has its own model. SO₂'s works differently: there is so little of it, and it
changes so slowly, that the model reads how yesterday went hour by hour and learns only from the
last five years.</p>
<h4>The neighbourhood map</h4>
<p>There are far fewer stations than neighbourhoods, so a model fills the gaps between them.
Each pollutant's method was chosen by hiding each station in turn and predicting it from the
others: NO₂ follows the traffic, ozone is worked out from NO₂, and particles get one value for
the city. So does SO₂, which only two or three stations still measure.</p>
<h4>The overall rating</h4>
<p>It is the European Air Quality Index. Each pollutant is rated against its own thresholds,
from good to extremely poor, and the worst one counts. The city gets the rating that most of its
neighbourhoods have. The pollutant behind it changes with the season: usually NO₂ in winter and
ozone in summer. SO₂ has never set it: the city's average has been "good" every day since 2014.</p>
<h4>Taking the weather out</h4>
<p>Windy, rainy years are cleaner whatever people do. A model learns how the weather moves NO₂
and removes it, which leaves the change that came from traffic and policy, such as Madrid
Central.</p>
<h4>Ask the data</h4>
<p>Questions are turned into a database query by an open language model and run on the same
tables. The answer shows the query, and the model is scored on 64 questions with known
answers.</p>
<h4>The limits</h4>
<p>For a single day, "fair" ends where the WHO's guidelines do: 25 µg/m³ of NO₂, 45 of PM10, 15 of
PM2.5, 40 of SO₂ and, for ozone, 100 over 8 hours.</p>
<p>For a whole year, in the order WHO guideline, EU limit from 2030, EU limit today: NO₂ 10, 20 and
40; PM10 15, 20 and 40; PM2.5 5, 10 and 25. Ozone is counted in days above 120 µg/m³: the EU allows
25 a year today and 18 from 2030. SO₂ has no yearly WHO guideline or EU health limit today; from
2030 the EU's will be 20.</p>
</div>
"""

HOW_ES = """
<div class="how-body">
<p>Cada número de esta web sale de la red de calidad del aire del propio Ayuntamiento: estaciones
repartidas por la ciudad que miden cada hora el dióxido de nitrógeno (NO₂), el ozono, las
partículas (PM10 y PM2.5) y el dióxido de azufre (SO₂).</p>
<h4>Las mediciones</h4>
<p>Las medias diarias desde 2014 vienen de los datos abiertos del Ayuntamiento; los últimos días,
de su servicio en tiempo real. Los huecos y las lecturas erróneas se marcan y se dejan fuera, no
se inventan.</p>
<h4>La previsión de hoy</h4>
<p>Cada noche, pasada la medianoche, un modelo entrenado con años de mediciones y de tiempo
predice la media de hoy y de mañana en cada estación. Parte de los niveles de ayer y añade la
previsión meteorológica del ECMWF: viento, lluvia, temperatura, sol y hasta qué altura se mezcla
el aire. Se rehace tres veces más a lo largo del día, cuando salen previsiones del tiempo más
recientes. La previsión de la noche se guarda y se compara con lo que luego miden las
estaciones.</p>
<p>Cada contaminante tiene su propio modelo. El del SO₂ funciona de otra manera: hay tan poco, y
cambia tan despacio, que el modelo lee cómo fue el día de ayer hora a hora y aprende solo de los
últimos cinco años.</p>
<h4>El mapa de barrios</h4>
<p>Hay muchas menos estaciones que barrios, así que un modelo rellena los huecos entre ellas. El
método de cada contaminante se eligió ocultando cada estación por turnos y prediciéndola a partir
de las demás: el NO₂ sigue al tráfico, el ozono se calcula a partir del NO₂ y las partículas
llevan un solo valor para toda la ciudad. También el SO₂, que ya solo miden dos o tres
estaciones.</p>
<h4>La calificación general</h4>
<p>Es el Índice Europeo de Calidad del Aire. Cada contaminante se compara con sus propios
umbrales, de buena a extremadamente desfavorable, y cuenta el peor. La ciudad lleva la calificación
que tienen la mayoría de sus barrios. El contaminante que la marca cambia con la época del año:
normalmente el NO₂ en invierno y el ozono en verano. El SO₂ no la ha marcado nunca: la media de la
ciudad ha sido «buena» todos los días desde 2014.</p>
<h4>Quitar el efecto del tiempo</h4>
<p>Los años con viento y lluvia salen más limpios hagamos lo que hagamos. Un modelo aprende cómo
mueve el tiempo el NO₂ y lo descuenta; lo que queda es el cambio que trajeron el tráfico y las
políticas, como Madrid Central.</p>
<h4>Pregunta a los datos</h4>
<p>Un modelo de lenguaje abierto convierte cada pregunta en una consulta a la base de datos, que
se ejecuta sobre las mismas tablas. La respuesta enseña la consulta, y el modelo se evalúa con 64
preguntas de respuesta conocida.</p>
<h4>Los límites</h4>
<p>Para un solo día, «razonablemente buena» termina donde acaban las guías de la OMS: 25 µg/m³ de
NO₂, 45 de PM10, 15 de PM2.5, 40 de SO₂ y, en el ozono, 100 durante 8 horas.</p>
<p>Para un año entero, por este orden (guía de la OMS, límite de la UE desde 2030, límite de la UE
hoy): NO₂ 10, 20 y 40; PM10 15, 20 y 40; PM2.5 5, 10 y 25. El ozono se cuenta en días por encima de
120 µg/m³: la UE permite 25 al año hoy y 18 a partir de 2030. Hoy el SO₂ no tiene guía
anual de la OMS ni límite anual de la UE para la salud; desde 2030 el de la UE será de 20.</p>
</div>
"""


@st.dialog(T("How it works"), width="medium")
def how_it_works() -> None:
    st.markdown(HOW_ES if es() else HOW_EN, unsafe_allow_html=True)


air_today, sky_note = todays_air()
top_bar = st.container(key="top")
top_bar.markdown(
    f'<header class="topbar"><span class="brand">{T("Madrid air")}</span>'
    f'<div class="sky">{skyline_svg(air_today, re.sub("<[^>]+>", "", sky_note))}'
    f'<span class="skytip">{sky_note}</span></div>'
    f'<span class="how" aria-hidden="true">{T("How it works")}</span>'
    f'<div class="ground"></div></header>',
    unsafe_allow_html=True,
)
# The language switch and "How it works", side by side at the right of the bar.
if top_bar.button(T("How it works"), key="how", type="tertiary"):
    how_it_works()
st.markdown(TILES_CSS + f"<style>{AIRMAP_CSS}{today_page.CSS}</style>", unsafe_allow_html=True)

tab = st.segmented_control(
    "Section", list(TABS), format_func=lambda t: f":material/{TABS[t]}: {T(t)}", default="Today",
    key="nav", required=True, label_visibility="collapsed") or "Today"
scroll_to_top_on_change(tab)


# --- Shared: finding a place ----------------------------------------------------------
def neighbourhoods() -> dict | None:
    return report("neighbourhoods")  # cached there, by the file's date


def latest_year() -> dict | None:
    n = neighbourhoods()
    return n["years"][max(n["years"])] if n else None


def nearest_station(stations: list[dict], lon: float, lat: float) -> tuple[dict, float]:
    xy = to_km([s["longitude"] for s in stations], [s["latitude"] for s in stations])
    d = np.hypot(*(xy - to_km(lon, lat)).T)
    i = int(np.argmin(d))
    return stations[i], float(d[i])


def forecast_at(station_name: str, day: int = 0) -> float | None:
    live = report("live_forecast")
    target = str(madrid_today() + dt.timedelta(days=day))
    d = next((x for x in (live or {}).get("days", []) if x["date"] == target), None)
    hit = next((s for s in d["stations"] if s["name"] == station_name), None) if d else None
    return hit["value"] if hit else None


@st.cache_data(show_spinner=False, max_entries=2000)
def resolve(text: str, names: tuple[str, ...]) -> dict | None:
    """What someone typed -> a neighbourhood, or an address and its neighbourhood, or
    suggestions. Runs on the city's street directory shipped with the app: nothing typed
    is sent anywhere."""
    from aire.streets import find

    text = " ".join(text.split())
    if not text:
        return None
    folded = {fold(n): n for n in names}
    if not re.search(r"\d", text):
        hit = folded.get(fold(text)) or next(
            iter(difflib.get_close_matches(fold(text), list(folded), n=1, cutoff=0.86)), None)
        if hit:
            return {"barrio": folded.get(hit, hit) if hit in folded else hit}
    f = find(text)
    if not f.ok:
        close = difflib.get_close_matches(fold(text), list(folded), n=2, cutoff=0.6)
        return {"suggestions": [folded[c] for c in close] + f.suggestions[:3], "asked": f.asked}
    area = area_of(f.lon, f.lat, barrios())
    return {"label": f.label, "lon": f.lon, "lat": f.lat, "note": f.note,
            "barrio": area if area in names else None, "asked": f.asked}


def search_box(key: str, names: list[str], placeholder: str) -> None:
    """A street or neighbourhood search that sets st.session_state['place']."""
    def go_search() -> None:
        st.session_state["place"] = resolve(st.session_state.get(key, ""), tuple(names))

    def use_pick() -> None:
        pick = st.session_state.get(f"{key}_pick")
        if pick:
            asked = (st.session_state.get("place") or {}).get("asked")
            st.session_state[key] = f"{pick} {asked}" if asked and pick not in names else pick
            go_search()

    st.text_input("Search", key=key, on_change=go_search, placeholder=placeholder,
                  label_visibility="collapsed")
    place = st.session_state.get("place")
    if place and place.get("suggestions") is not None:
        if place["suggestions"]:
            with st.container(key="pick"):
                st.pills(T("Did you mean"), place["suggestions"], key=f"{key}_pick",
                         on_change=use_pick)
        else:
            st.caption(T("Nothing in Madrid matches that. Try a street name as it's signposted."))
    elif place and "label" in place and not place.get("barrio"):
        st.caption(T("That address is outside the mapped neighbourhoods."))


def pick_barrio(name: str) -> None:
    """A tap on the map or on the dots: '' clears the choice. Runs before the page reruns,
    so everything on it, the map included, is drawn with the new choice."""
    st.session_state["place"] = {"barrio": name} if name else None


def pick_year(year: str) -> None:
    """The map's year rail; runs before the page reruns, so the whole page shows that year."""
    st.session_state["map_year"] = year


def follow_picker(names: list[str]) -> str | None:
    """Pick one neighbourhood to follow on Trends; it is the same choice as on the map."""
    chosen = chosen_barrio()
    if st.session_state.get("follow") != (chosen if chosen in names else None):
        st.session_state["follow"] = chosen if chosen in names else None
    st.selectbox(T("Follow a neighbourhood"), [None, *names], key="follow",
                 format_func=lambda v: T("Follow a neighbourhood") if v is None else v,
                 on_change=lambda: pick_barrio(st.session_state.get("follow") or ""),
                 label_visibility="collapsed")
    return st.session_state.get("follow")


def street_note(note: str) -> str:
    """The street matcher's notes, which it writes in English."""
    if not es() or not note:
        return note
    if note.startswith("No number given"):
        return "Sin número: es un punto a mitad de la calle."
    m = re.match(r"There's no number (\S+) on that street; the nearest is (\S+)\.", note)
    if m:
        return f"No hay número {m[1]} en esa calle; el más cercano es el {m[2]}."
    return note


def chosen_barrio() -> str | None:
    place = st.session_state.get("place") or {}
    return place.get("barrio")


# --- Today ----------------------------------------------------------------------------
HAZY = 2.4  # well into Moderate: 39 µg/m³ of NO₂, 108 of ozone


def sky_kind(w: dict) -> tuple[str, str]:
    """The day's sky in one word, for the picture on its card."""
    if w["precipitation_mm"] >= 1 or w["rain_hours"] >= 4:
        return "rain", T("Rain") if w["precipitation_mm"] >= 3 else T("Showers")
    if w["cloud_cover_pct"] >= 70:
        return "cloud", T("Cloudy")
    if w["cloud_cover_pct"] >= 30:
        return "partly", T("Sun and cloud")
    return "sun", T("Sunny")


def _cloud(x: float, y: float, k: float, fill: str) -> str:
    """A cloud drawn in a 56 × 35 box, one fill so the shapes read as one."""
    return (f'<g transform="translate({x} {y}) scale({k})" fill="{fill}">'
            '<circle cx="12" cy="23" r="11"/><circle cx="28" cy="15" r="14.5"/>'
            '<circle cx="44" cy="23.5" r="10.5"/><rect x="1" y="21" width="54" height="14" rx="7"/></g>')


def _sun(cx: float, cy: float, r: float, uid: str) -> str:
    rays = "".join(
        f'<line x1="{cx + (r + 6) * c:.1f}" y1="{cy + (r + 6) * s_:.1f}" '
        f'x2="{cx + (r + 12) * c:.1f}" y2="{cy + (r + 12) * s_:.1f}"/>'
        for c, s_ in ((np.cos(a), np.sin(a)) for a in np.radians(np.arange(0, 360, 45))))
    return (f'<circle cx="{cx}" cy="{cy}" r="{r * 2.4:.0f}" fill="url(#glow{uid})"/>'
            f'<g stroke="#F6C878" stroke-width="3" stroke-linecap="round">{rays}</g>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#sun{uid})"/>')


def weather_scene(kind: str, air: float, uid: str) -> str:
    """The day as a small picture: sun, cloud or rain, with a band of haze on polluted days
    (`air` is the day's place on the index)."""
    defs = (f'<defs><radialGradient id="sun{uid}" cx="40%" cy="35%" r="70%">'
            '<stop offset="0" stop-color="#FFF3D2"/><stop offset="1" stop-color="#F4B256"/></radialGradient>'
            f'<radialGradient id="glow{uid}"><stop offset="0" stop-color="#FFD58A" stop-opacity="0.42"/>'
            '<stop offset="1" stop-color="#FFD58A" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="cl{uid}" x1="0" x2="0" y1="0" y2="35" gradientUnits="userSpaceOnUse">'
            '<stop offset="0" stop-color="#F3F6F9"/><stop offset="1" stop-color="#AEBDCA"/></linearGradient>'
            f'<linearGradient id="cd{uid}" x1="0" x2="0" y1="0" y2="35" gradientUnits="userSpaceOnUse">'
            '<stop offset="0" stop-color="#8FA3B4"/><stop offset="1" stop-color="#55697B"/></linearGradient>'
            '</defs>')
    if kind == "sun":
        body = _sun(60, 44, 18, uid)
    elif kind == "partly":
        body = _sun(44, 36, 14, uid) + _cloud(46, 44, 1.08, f"url(#cl{uid})")
    elif kind == "cloud":
        body = _cloud(14, 24, 0.95, f"url(#cd{uid})") + _cloud(38, 40, 1.12, f"url(#cl{uid})")
    else:
        drops = "".join(f'<line x1="{x}" y1="74" x2="{x - 4}" y2="84"/>' for x in (42, 56, 70, 84))
        body = (_cloud(18, 16, 0.85, f"url(#cd{uid})") + _cloud(30, 26, 1.12, f"url(#cl{uid})")
                + f'<g stroke="#9CC3E0" stroke-width="2.8" stroke-linecap="round">{drops}</g>')
    smog = ""
    if air >= HAZY:
        tint = haze(air, 1, 3.2)
        smog = (f'<g stroke="{tint}" stroke-linecap="round" fill="none">'
                '<path d="M14 90c10-3.5 20-3.5 30 0s20 3.5 30 0 20-3.5 30 0" stroke-width="3.4" '
                'opacity="0.85"/>'
                '<path d="M28 97c8-3 16-3 24 0s16 3 24 0 12-2 16-1" stroke-width="3" opacity="0.55"/></g>')
    return f'<svg viewBox="0 0 120 100" aria-hidden="true">{defs}{body}{smog}</svg>'


def day_card(day: dict, blocks: dict[str, dict], today: dt.date, main: bool) -> str:
    date = pd.Timestamp(day["date"])
    r = today_page.rate(blocks)
    parts = today_page.day_body(day, blocks, r, main=main)
    now = dt.datetime.now(ZoneInfo("Europe/Madrid"))
    now_h = now.hour + now.minute / 60 if day["date"] == str(now.date()) else None
    kind, sky_word = sky_kind(day["weather"])
    hazy = f"<span>{T('and hazy')}</span>" if r["position"] >= HAZY else ""
    return (
        f'<div class="card{"" if main else " quiet"}">'
        f'<div class="when"><b>{day_name(date, today)}</b><span>{date_long(date)}</span></div>'
        f'<div class="top">{parts["head"]}'
        f'<figure class="scene">{weather_scene(kind, r["position"], day["date"].replace("-", ""))}'
        f"<figcaption>{sky_word}{hazy}</figcaption></figure></div>{parts['body']}"
        f'{weather_tiles(day, day["city"]["value"], month_name(date.month), now_h, full=main)}</div>'
    )


def sky_hours(live: dict, today: dt.date) -> None:
    """Today and tomorrow hour by hour: the sky, the layer the fumes stay in, and the weather."""
    days = live["days"][:2]
    if not all(d.get("hourly") and len(d["hourly"]) == 24 for d in days):
        return
    now = dt.datetime.now(ZoneInfo("Europe/Madrid"))
    dates = [d["date"] for d in days]
    now_i = (dates.index(str(now.date())) * 24 + now.hour) if str(now.date()) in dates else None
    payload = [{
        "label": day_name(pd.Timestamp(d["date"]), today),
        "sub": date_short(d["date"]),
        "short": day_name(pd.Timestamp(d["date"]), today),
        "color": haze(d["city"]["value"], 10, 60),
        "strength": haze_strength(airindex.position("NO2", d["city"]["value"])),
        "hourly": d["hourly"],
    } for d in days]
    lows = [min(h["m"] for h in d["hourly"]) for d in days]
    sub(T("The sky, hour by hour"),
        T("Fumes stay in the layer of air that mixes; the warmer its colour here, the more NO₂ is "
          "forecast. Tonight it sinks to about {m} m, below the Cuatro Torres; by day the sun lifts it.",
          m=num(lows[0])))
    sky_view(payload, now_i, T("Weather and mixing height, hour by hour, {start} to {end}",
                               start=dates[0], end=dates[-1]))
    st.markdown('<p class="note">' + T(
        "The cloud band thickens as the sky clouds over. Temperature in °C; rain in mm for each "
        "hour (under 2 mm is light rain); arrows show where the wind blows, in km/h. Tap or hover "
        "any hour for its numbers.") + "</p>", unsafe_allow_html=True)


def station_scale(days: list[dict[str, dict]], names: list[str], start: int, pollutant: str,
                  mine: str | None = None) -> None:
    """The day's forecast at every station, as dots: on the index for Overall, on its own
    thresholds for one pollutant. `mine` (a station code) is the one nearest the street
    searched above, shown in blue."""
    items: dict[str, dict] = {}
    for d in days:
        for name, s_ in today_page.by_station(d).items():
            road = s_["type"] == "urban traffic"
            items[s_["code"]] = {"name": name, "kind": "road" if road else "bg",
                                 "note": T("roadside") if road else ""}
    levels = [airmap.level_name(i) for i in range(6)]
    if pollutant == airmap.ALL:
        frames = [today_page.station_frame(d, n) for d, n in zip(days, names, strict=True)]
        upto = min(max(int(v[1]) for f in frames for v in f["values"]) + 1, 5)
        bands, top = overall_bands(levels, [dim(c) for c in INDEX], max(upto, 2)), max(upto, 2) + 1.0
    else:
        frames = []
        for d, n in zip(days, names, strict=True):
            b = d.get(pollutant, {"stations": [], "city": {"value": 0.0}})
            frames.append({"label": n, "values": [
                [str(s_["code"]), s_["value"], s_["low"], s_["high"],
                 index_color(airindex.position(pollutant, s_["value"]))] for s_ in b["stations"]],
                "mark": {"label": T("City average"), "value": b["city"]["value"]}})
        high = max((v[1] for f in frames for v in f["values"]), default=0.0)
        edges = airindex.BANDS[pollutant]
        upto = min(airindex.level(pollutant, high) + 1, 5)
        bands = index_bands(pollutant, levels, [dim(c) for c in INDEX], upto)
        top = float(max(high * 1.12, min(edges[min(upto, 4)], edges[upto - 1] * 1.35)))
    dot_scale(frames, items, bands, max_value=top, key="today_scale", start=start, flag_max=True,
              dot=15, stagger=34, selected=mine, ticks=pollutant != airmap.ALL,
              legend=[("bg", T("Away from traffic")), ("road", T("Roadside"))],
              noun=(T("station"), T("stations")))


def barrio_frame(y: dict, label: str, lo: float, hi: float) -> dict:
    est = [b["estimate"] for b in y["barrios"]]
    return {"label": label,
            "values": [[b["name"], b["estimate"], b["low"], b["high"], haze(b["estimate"], lo, hi)]
                       for b in y["barrios"]],
            "mark": {"label": T("Average"), "value": float(np.mean(est))}}


def station_chart(rows: list[dict], pollutant: str, mine: str | None = None) -> go.Figure:
    """One pollutant's forecast at every station that measures it, with its range."""
    rows = list(reversed(rows))
    names = [r["name"] + (f" ({T('roadside')})" if r["type"] == "urban traffic" else "") for r in rows]
    vals = [r["value"] for r in rows]
    has_range = bool(rows) and rows[0]["low"] is not None
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h",
        marker=dict(color=[SKY if str(r["code"]) == mine
                           else index_color(airindex.position(pollutant, r["value"])) for r in rows],
                    line=dict(width=0)),
        error_x=dict(type="data", symmetric=False, color=MUTED, thickness=1.2, width=3,
                     array=[r["high"] - r["value"] for r in rows],
                     arrayminus=[r["value"] - r["low"] for r in rows]) if has_range else None,
        hovertemplate="%{y}: %{x:.0f} µg/m³<extra></extra>"))
    who = airindex.BANDS[pollutant][1]
    fig.add_vline(x=who, line=dict(color=TEXT, width=1, dash="dot"))
    # the label ends at the line, above the bars: to its right it would stretch the axis to
    # fit on a phone, and more so in Spanish
    fig.add_annotation(x=who, y=1, yref="paper", yanchor="bottom", showarrow=False,
                       text=T("WHO guideline"), font=dict(color=MUTED, size=12), xanchor="right",
                       xshift=-4)
    top = max([r["high"] if has_range else r["value"] for r in rows] + [who])
    fig.update_layout(bargap=0.22, barcornerradius=4, showlegend=False,
                      xaxis=dict(range=[0, top * 1.1]), yaxis=dict(automargin=True))
    fig = style(fig, 26 * len(rows) + 60, hover="closest")
    fig.update_layout(margin=dict(l=4, r=8, t=22, b=24))
    return fig


def place_station(place: dict | None, y: dict) -> tuple[dict, float] | None:
    """The monitoring station nearest a searched address (from the door) or neighbourhood."""
    if not place or not place.get("barrio"):
        return None
    if "label" in place:
        return nearest_station(y["stations"], place["lon"], place["lat"])
    b = next((r for r in y["barrios"] if r["name"] == place["barrio"]), None)
    near = b and next((s for s in y["stations"] if s["station_name"] == b["nearest_station"]), None)
    return (near, b["nearest_km"]) if near else None


def place_card(place: dict, now: dict | None, blocks: dict | None) -> str:
    """Your street (or neighbourhood): where it is, its air now, today and usually."""
    name = place["barrio"]
    years = (report("pollutants") or {}).get("years", {})
    last = max((y for y in years if "overall" in years[y]), default="")
    head = (f'<p class="place">{T("<b>{label}</b> is in", label=html.escape(place["label"]))}</p>'
            if "label" in place else "") + f'<div class="name">{html.escape(name)}</div>'
    note = (f'<p class="pnote">{html.escape(street_note(place["note"]))}</p>'
            if place.get("note") else "")
    return head + note + today_page.street_stats(name, now, blocks, years.get(last), last)


def open_on_map() -> None:
    st.session_state["nav"] = "Map"


def headline() -> str:
    return "El cielo de Madrid, hoy" if es() else '<span lang="es">El cielo de Madrid, hoy</span>'


def show_today() -> None:
    live = report("live_forecast")
    today = madrid_today()
    moments = forecast_days(live)
    if not moments:
        page(headline(), T("Tonight's forecast hasn't been made yet."))
        return
    days = [d for d in live["days"] if d["date"] in moments]
    current = next((d for d in days if d["date"] == str(today)), days[0])
    others = [d for d in days if d["date"] > current["date"]]
    names = {d["date"]: day_name(pd.Timestamp(d["date"]), today) for d in days}
    page(headline(), today_page.lede(
        [(day_in_text(pd.Timestamp(d["date"]), today), today_page.rate(moments[d["date"]]))
         for d in (current, *others[:1])], stale=current["date"] != str(today)))
    if (today - pd.Timestamp(live["based_on"]).date()).days > 2:
        st.caption(T("This forecast is from {date}; the nightly update hasn't run since.",
                     date=day_month(live["issued_at"][:10])))
    # The live reading comes from the city's own service, which can take seconds: its place is
    # kept, the page is drawn, and it is filled in at the end (at once if asked for recently).
    strip = st.empty()
    fresh = st.session_state.get("hour_until", 0) > time.time()
    hour = live_hour() if fresh else None
    strip.markdown(today_page.now_strip(hour, waiting=not fresh), unsafe_allow_html=True)

    cols = st.columns([3, 2] if others else [1], gap="medium")
    cols[0].markdown(day_card(current, moments[current["date"]], today, main=True),
                     unsafe_allow_html=True)
    if others:
        cols[1].markdown(day_card(others[0], moments[others[0]["date"]], today, main=False),
                         unsafe_allow_html=True)
    sky_hours(live, today)

    y = latest_year()
    card = None
    if y:
        sub(T("Your street"), T("Type an address or a neighbourhood: its air now, today, and how it "
                                "usually compares."))
        search_box("today_search", sorted((b["name"] for b in y["barrios"]), key=str.casefold),
                   T("e.g. Calle de Alcalá 120, or Goya"))
        place = st.session_state.get("place")
        if place and place.get("barrio"):
            with st.container(key="placebox"):
                card = st.empty()
                card.markdown(place_card(place, hour and hour["pollutants"], moments[current["date"]]),
                              unsafe_allow_html=True)
                st.button(T("See it on the map"), on_click=open_on_map, icon=":material/map:",
                          key="to_map")

    show_stations(days, moments, names, current["date"], y)
    show_skill(live)

    if not fresh:
        hour = live_hour()
        st.session_state["hour_until"] = time.time() + (540 if hour else 60)
        strip.markdown(today_page.now_strip(hour), unsafe_allow_html=True)
        if card is not None and hour:
            card.markdown(place_card(st.session_state["place"], hour["pollutants"],
                                     moments[current["date"]]), unsafe_allow_html=True)


def show_stations(days: list[dict], moments: dict[str, dict], names: dict[str, str], today: str,
                  y: dict | None) -> None:
    """Every station's forecast: all pollutants together, or one of them."""
    sub(T("Every station"), T("Each dot is a monitoring station. It is rated on the pollutants it "
                              "measures, so one without ozone can look better than its streets on "
                              "an ozone day."))
    dates = [d["date"] for d in days]
    with st.container(key="strow", horizontal=True, vertical_alignment="center"):
        pollutant = st.segmented_control(
            "Pollutant", list(airmap.PICKER), default=airmap.ALL, key="st_pollutant", required=True,
            label_visibility="collapsed", format_func=airmap.name_of) or airmap.ALL
        pick = st.segmented_control("Day", dates, default=today, key="fday", required=True,
                                    format_func=names.get, label_visibility="collapsed") or today
    shown = dates.index(pick if pick in dates else today)
    blocks = moments[dates[shown]]
    near = place_station(st.session_state.get("place"), y) if y else None
    station = near[0]["station_name"] if near else None
    mine = today_page.by_station(blocks).get(station, {}).get("code")
    station_scale([moments[d] for d in dates], [names[d] for d in dates], shown, pollutant, mine)
    if mine:
        where = st.session_state["place"].get("label") or st.session_state["place"]["barrio"]
        measures = pollutant == airmap.ALL or any(
            s_["name"] == station for s_ in blocks.get(pollutant, {}).get("stations", []))
        st.markdown('<p class="note">' + (
            T("In blue: <strong>{station}</strong>, the station nearest {where} ({km} km).",
              station=html.escape(station), where=html.escape(where), km=num(near[1], 1))
            if measures else
            T("The station nearest {where}, <strong>{station}</strong>, doesn't measure {pollutant}.",
              station=html.escape(station), where=html.escape(where),
              pollutant=airmap.in_text(pollutant))) + "</p>", unsafe_allow_html=True)
    with st.expander(T("Station by station")):  # folded: long on a phone
        if pollutant == airmap.ALL:
            st.markdown(today_page.station_table(blocks, station if mine else None)
                        + '<p class="note">' + T("Forecast in µg/m³, coloured by each pollutant's "
                                                 "rating. A dash means the station doesn't measure "
                                                 "it.") + "</p>", unsafe_allow_html=True)
        elif pollutant in blocks:
            chart(station_chart(blocks[pollutant]["stations"], pollutant, mine))
            st.markdown('<p class="note">' + T(
                "Bars are the forecast; whiskers the range it fell within 8 times in 10 when tested "
                "on past years. Roadside stations sit next to traffic and read higher than the "
                "streets around them.") + "</p>", unsafe_allow_html=True)


def show_skill(live: dict) -> None:
    fc, others = report("forecast"), report("forecast_all")
    with st.expander(T("How good is the forecast?")):
        table = today_page.skill_table(fc, others, live)
        if table:
            st.markdown(f'<p class="cap">{T("Typical error, µg/m³")}</p>{table}<p class="note">' + T(
                "Tested on past years, each predicted by a model that never saw it, with the weather "
                "that happened; live forecasts carry the weather forecast's own errors too. Every "
                "night's forecast is kept and scored against what the stations then measure.")
                + " " + T("Saharan dust is a blind spot: the model only sees it once it has arrived.")
                + "</p>", unsafe_allow_html=True)
        if not fc:
            return
        m = pd.DataFrame(fc["metrics"])
        o = m[(m.test_year == "all") & (m.horizon == 1) & (m.model == "lightgbm_weather")]
        if len(o):
            st.markdown('<p class="note">' + T(
                "For NO₂, it caught {recall} of the days above the EU daily limit.",
                recall=pct(o.exceedance_recall.iloc[0])) + "</p>", unsafe_allow_html=True)
        per_year = m[(m.test_year != "all") & (m.horizon == 1)]
        st.markdown(f'<p class="cap">{T("NO₂, year by year")}</p>', unsafe_allow_html=True)
        fig = go.Figure()
        for model, color, label in (("lightgbm_weather", SKY, T("With the weather")),
                                    ("lightgbm", HAZE[2], T("Without the weather")),
                                    ("persistence", MUTED, T("Same as yesterday"))):
            d = per_year[per_year.model == model]
            if not d.empty:
                fig.add_scatter(x=d.test_year.astype(str), y=d.mae, mode="lines+markers",
                                name=label, line=dict(color=color, width=2.2), marker=dict(size=8))
        fig.update_xaxes(type="category")
        fig.update_yaxes(rangemode="tozero", title=dict(text=T("Average error, µg/m³"),
                                                        font=dict(color=MUTED, size=12)))
        chart(style(fig, 300))


# --- Map ------------------------------------------------------------------------------
def track(est: float, low: float, high: float, lim: dict[str, float]) -> str:
    top = max(lim["eu_2008"], high + 2)

    def at(v: float) -> float:
        return max(0.0, min(v, top)) / top * 100

    ticks = "".join(f'<span class="tk" style="left:{at(v):.2f}%">{v:g}</span>'
                    for v in (lim["who_2021"], lim["eu_2030"], lim["eu_2008"]))
    return (f'<div class="track" aria-hidden="true"><div class="rail"></div>'
            f'<div class="range" style="left:{at(low):.2f}%;width:{at(high) - at(low):.2f}%"></div>'
            f'<div class="mark" style="left:{at(est):.2f}%;background:{haze(est, 10, 30)}"></div>'
            f"{ticks}</div>")


def verdict(r: dict, lim: dict[str, float]) -> str:
    who, eu30 = f'{lim["who_2021"]:g}', f'{lim["eu_2030"]:g}'
    if r["high"] <= lim["who_2021"]:
        return T("Within the WHO guideline ({who}).", who=who)
    if r["low"] > lim["eu_2030"]:
        return T("Above the EU limit that applies from 2030 ({eu}).", eu=eu30)
    if r["estimate"] > lim["eu_2030"]:
        return T("Probably above the 2030 limit ({eu}); the range reaches below it.", eu=eu30)
    if r["high"] > lim["eu_2030"]:
        return T("Probably within the 2030 limit ({eu}); the range reaches above it.", eu=eu30)
    return T("Within the EU limit that applies from 2030 ({eu}).", eu=eu30)


def barrio_card(y: dict, name: str | None, lim: dict[str, float], place: dict | None) -> str:
    rows = y["barrios"]
    if not name:
        lo_b = min(rows, key=lambda r: r["estimate"])
        hi_b = max(rows, key=lambda r: r["estimate"])
        within = sum(r["estimate"] <= lim["eu_2030"] for r in rows)
        g = y.get("gradient")
        grad = ("<p>" + T("Traffic aside, it rises by about <strong>{per_km} µg/m³</strong> for every "
                          "kilometre towards the {towards}.", per_km=num(g["per_km"], 1),
                          towards=compass(g["rises_towards"])) + "</p>" if g else "")
        return (f'<div class="card quiet"><p style="color:{TEXT};font-size:1.08rem;margin:0">'
                + T("From <strong>{lo}</strong> in {lo_name} to <strong>{hi}</strong> µg/m³ in "
                    "{hi_name}.", lo=value(lo_b["estimate"]), lo_name=html.escape(lo_b["name"]),
                    hi=value(hi_b["estimate"]), hi_name=html.escape(hi_b["name"]))
                + f"</p>{grad}<p>"
                + T("<strong>{n} of {total}</strong> neighbourhoods are within the EU limit that "
                    "applies from 2030 ({eu} µg/m³).", n=within, total=len(rows),
                    eu=f"{lim['eu_2030']:g}")
                + "</p><p>" + T("Tap a neighbourhood, or search above.") + "</p></div>")
    r = next(x for x in rows if x["name"] == name)
    near = next((s for s in y["stations"] if s["station_name"] == r["nearest_station"]), None)
    km = r["nearest_km"]
    opener = ""
    if place and place.get("barrio") == name and "label" in place:
        near, km = nearest_station(y["stations"], place["lon"], place["lat"])
        opener = f'<p class="place">{T("<b>{label}</b> is in", label=html.escape(place["label"]))}</p>'
    road = f" ({T('roadside')})" if near and near["station_type"] == "urban traffic" else ""
    today_v = forecast_at(near["station_name"]) if near else None
    facts = (f'<li><span>{T("Compared with the city")}</span><b>'
             + T("{rank} lowest of {total}", rank=ordinal(r["rank"]), total=len(rows))
             + "</b></li>")
    if near:
        facts += (f"<li><span>{T('Nearest station')}</span><b>{html.escape(near['station_name'])}"
                  f"{road}, {num(km, 1)} km</b></li>"
                  f"<li><span>{T('Measured there in {year}', year=y['year'])}</span>"
                  f"<b>{num(near['value'], 1)} µg/m³</b></li>")
    if today_v is not None:
        facts += f"<li><span>{T('Forecast there today')}</span><b>{today_v:.0f} µg/m³</b></li>"
    return (f'<div class="card">{opener}<div class="name"><i style="background:'
            f'{haze(r["estimate"], 10, 30)}"></i>{html.escape(name)}</div>'
            f'<div class="big small"><span class="n">{value(r["estimate"])}</span>'
            f'<span class="u">µg/m³ NO₂<br>{T("{year} average", year=y["year"])}</span></div>'
            "<p>" + T("Likely {lo} to {hi} at a typical spot, busy streets included.",
                      lo=value(r["low"]), hi=value(r["high"]))
            + f" {verdict(r, lim)}</p>{track(r['estimate'], r['low'], r['high'], lim)}"
            f'<ul class="facts">{facts}</ul></div>')


@st.cache_data(ttl=600, show_spinner=False)
def _live_hour() -> dict | None:
    """The city's latest hour, spread over the neighbourhoods; asked for at most every ten
    minutes, whoever is looking. Raises when the feed fails, so a failure isn't cached."""
    from aire import now

    stations = q("select station_code, station_name, station_type, longitude, latitude "
                 "from dim_station").set_index("station_code")
    return now.snapshot(now.fetch(), stations, dt.datetime.now(ZoneInfo("Europe/Madrid")))


def live_hour() -> dict | None:
    try:
        with st.spinner(T("Reading the city's stations…")):
            return _live_hour()
    except Exception:  # noqa: BLE001 - the city's service is down or slow: the page goes on without
        return None


def show_map() -> None:
    n, more = neighbourhoods(), report("pollutants")
    if not n:
        page(T("Every neighbourhood"), T("The neighbourhood estimates haven't been built yet."))
        return
    latest = latest_year()
    names = sorted((b["name"] for b in latest["barrios"]), key=str.casefold)
    page(T("Every neighbourhood"),
         T("The air in each of Madrid's 128 neighbourhoods: now, today, tomorrow and since 2014. "
           "Tap one, or search a street."))
    today = madrid_today()
    days = {d: b for d, b in forecast_days(report("live_forecast")).items() if d >= str(today)}
    left, right = st.columns([3, 2], gap="large")
    with left:
        search_box("map_search", names, T("Search a street or neighbourhood"))
        place = st.session_state.get("place")
        name = chosen_barrio()
        pin = ((place["lon"], place["lat"]) if place and "label" in place and place.get("barrio")
               else None)
        pollutant = st.segmented_control(
            "Pollutant", list(airmap.PICKER), default=airmap.ALL, key="map_pollutant", required=True,
            label_visibility="collapsed", format_func=airmap.name_of) or airmap.ALL
        with st.container(key="maprow", horizontal=True, vertical_alignment="center"):
            modes = ["now", *days, "year"]
            mode = st.segmented_control(
                "Show", modes, default=next(iter(days), "now"), key="map_mode", required=True,
                label_visibility="collapsed",
                format_func=lambda m: {"now": T("Now"), "year": T("Past years")}.get(m)
                or day_name(pd.Timestamp(m), today)) or "now"
            has_dots = not (mode == "year" and pollutant == airmap.ALL)
            dots = st.toggle(T("Stations"), key="map_dots", disabled=not has_dots) and has_dots
    ctx = {"name": name, "place": place, "pin": pin, "latest": latest, "left": left, "right": right,
           "dots": dots}
    if mode == "year":
        show_map_year(pollutant, n, more, **ctx)
        return
    if mode == "now":
        with left:
            hour = live_hour()
        if hour is None:
            with left:
                st.caption(T("The city's live service isn't answering, so this is today's forecast."))
            mode = next(iter(days), None)
            if mode is None:
                return
        else:
            at = pd.Timestamp(hour["ends_at"])
            show_map_moment(pollutant, hour["pollutants"], T("at {hour}", hour=f"{at:%H:%M}"),
                            measured=True, **ctx)
            return
    show_map_moment(pollutant, days[mode], day_name(pd.Timestamp(mode), today).lower()
                    if mode in days else "", measured=False, **ctx)


def map_opener(place: dict | None, name: str | None) -> str:
    if name and place and place.get("barrio") == name and "label" in place:
        return f'<p class="place">{T("<b>{label}</b> is in", label=html.escape(place["label"]))}</p>'
    return ""


def show_map_moment(pollutant: str, blocks: dict[str, dict], when: str, *, measured: bool,
                    name: str | None, place: dict | None, pin: tuple[float, float] | None,
                    latest: dict, left, right, dots: bool) -> None:
    """The map now, today or tomorrow, for one pollutant or for all of them together."""
    areas = by_area(blocks)
    ratings = rated(areas)
    where = {r.station_name: {"longitude": r.longitude, "latitude": r.latitude,
                              "station_type": r.station_type}
             for r in q("select station_name, station_type, longitude, latitude from dim_station")
             .itertuples()}
    note = (T("Measured {when}", when=when) if measured else T("Forecast for {when}", when=when))
    centres = {b["name"]: (b["lon"], b["lat"]) for b in latest["barrios"]}
    with left:
        touch_map(barrios(), airmap.map_areas(pollutant, areas, ratings),
                  airmap.map_stations(pollutant, blocks, where, note) if dots else [],
                  centres=centres, selected=name, pin=pin, on_pick=pick_barrio)
        st.markdown(airmap.legend_overall(dots) if pollutant == airmap.ALL
                    else airmap.legend_pollutant(pollutant, when, dots), unsafe_allow_html=True)
    near = None
    if name and pollutant != airmap.ALL and pollutant in blocks:
        rows = [{"station_name": s["name"], **where[s["name"]]}
                for s in blocks[pollutant]["stations"] if s["name"] in where]
        lon, lat = pin or centres[name]
        if rows:
            s_, km = nearest_station(rows, lon, lat)
            near = (s_["station_name"], km)
    with right:
        st.markdown(airmap.area_card(pollutant, name, blocks, areas, ratings, when,
                                     opener=map_opener(place, name), near=near, measured=measured)
                    if name in areas else
                    airmap.city_card(pollutant, blocks, areas, ratings, when),
                    unsafe_allow_html=True)
    if pollutant == airmap.ALL:
        year_history(name)
    elif pollutant in blocks:
        index_dots(pollutant, blocks[pollutant], when, name, measured)
    how_map_is_made(pollutant, None if measured else report("forecast_all"))


def index_dots(pollutant: str, block: dict, when: str, name: str | None, measured: bool) -> None:
    """Every neighbourhood on the index's bands, or every station for the particles and SO₂,
    which have one value for the city."""
    rows = block.get("barrios")
    if rows:
        values = [[r["name"], r["estimate"], r["low"], r["high"]] for r in rows]
        items = {r["name"]: {"name": r["name"], "kind": "barrio"} for r in rows}
        sub(T("All {n} neighbourhoods, {year}", n=len(rows), year=when),
            T("Each dot is a neighbourhood. Tap one to pick it."))
    else:
        values = [[s_["name"], s_["value"], s_["low"], s_["high"]] for s_ in block["stations"]]
        items = {s_["name"]: {"name": s_["name"], "kind": "bg",
                              "note": T("roadside") if s_["type"] == "urban traffic" else ""}
                 for s_ in block["stations"]}
        sub(T("Every station, {when}", when=when),
            T("Each dot is a station that measures {pollutant}.", pollutant=airmap.in_text(pollutant)))
    top = max(v[1] for v in values)
    upto = min(airindex.level(pollutant, top) + 1, 5)
    edge = airindex.BANDS[pollutant][min(upto, 4)]
    dot_scale([{"label": when, "values": [[*v, index_color(airindex.position(pollutant, v[1]))]
                                          for v in values],
                "mark": {"label": T("City average"), "value": block["city"]["value"]}}],
              items, index_bands(pollutant, [airmap.level_name(i) for i in range(6)],
                                 [dim(c) for c in INDEX], upto),
              max_value=float(max(top * 1.12, min(edge, airindex.BANDS[pollutant][upto - 1] * 1.35))),
              key=f"map_dots_{pollutant}", selected=name if rows else None, pickable=bool(rows),
              noun=((T("neighbourhood"), T("neighbourhoods")) if rows
                    else (T("station"), T("stations"))),
              dot=11 if rows else 15, stagger=6 if rows else 34, on_pick=pick_barrio if rows else None)


def year_history(name: str | None) -> None:
    """Under the Overall map: every year since 2014, by how its days were rated."""
    years = (report("pollutants") or {}).get("years", {})
    shown = [y for y in sorted(years) if "overall" in years[y]]
    if len(shown) < 2:
        return
    first, last = years[shown[0]], years[shown[-1]]
    if name:
        a, b = (airmap.good_days(y["overall"]["barrios"][name]["levels"]) for y in (first, last))
        sub(T("{name} since {year}", name=html.escape(name), year=shown[0]),
            T("The share of each year's days at each rating."))
    else:
        a, b = airmap.typical(first), airmap.typical(last)
        sub(T("Madrid since {year}", year=shown[0]),
            T("The share of each year's days at each rating, averaged over the neighbourhoods."))
    st.markdown(airmap.level_key(), unsafe_allow_html=True)
    chart(style(airmap.year_bars(years, name), 340))
    first_c, last_c = (np.sum([b_["causes"] for b_ in y["overall"]["barrios"].values()], axis=0)
                       for y in (first, last))
    no2, o3 = airindex.POLLUTANTS.index("NO2"), airindex.POLLUTANTS.index("O3")
    text = T("Days with fair air or better went from <strong>{a}</strong> in {first} to "
             "<strong>{b}</strong> in {last}.", a=a, b=b, first=shown[0], last=shown[-1])
    if not name:
        text += " " + T("What spoils the rest is changing: NO₂ set the rating on {n1} of them in "
                        "{first} and {n2} in {last}, while ozone went from {o1} to {o2}.",
                        n1=pct(first_c[no2] / first_c.sum()), n2=pct(last_c[no2] / last_c.sum()),
                        o1=pct(first_c[o3] / first_c.sum()), o2=pct(last_c[o3] / last_c.sum()),
                        first=shown[0], last=shown[-1])
    st.markdown(f'<p class="note">{text}</p>', unsafe_allow_html=True)


def show_map_year(pollutant: str, n: dict, more: dict | None, *, name: str | None,
                  place: dict | None, pin: tuple[float, float] | None, latest: dict, left, right,
                  dots: bool) -> None:
    """The map in a past year: NO₂, the particles and SO₂ as yearly averages, ozone as days above
    its target, Overall as days rated fair or better."""
    others = (more or {}).get("years", {})
    centres = {b["name"]: (b["lon"], b["lat"]) for b in latest["barrios"]}
    opener = map_opener(place, name)
    if pollutant == "NO2":
        years = sorted(n["years"])
        figures = [float(np.mean([b["estimate"] for b in n["years"][y]["barrios"]])) for y in years]
    elif pollutant == airmap.ALL:
        years = [y for y in sorted(others) if "overall" in others[y]]
        figures = [airmap.typical(others[y]) for y in years]
    elif pollutant == "O3":
        years = [y for y in sorted(others) if "O3" in others[y]]
        figures = [float(np.mean([b["estimate"] for b in others[y]["O3"]["barrios"]])) for y in years]
    else:
        years = [y for y in sorted(others) if pollutant in others[y]]
        figures = [others[y][pollutant]["city"] for y in years]
    if not years:
        with right:
            st.markdown(airmap.missing_card(pollutant), unsafe_allow_html=True)
        return
    year = st.session_state.get("map_year")
    if year not in years:  # not every pollutant has every year: the latest, until the rail moves
        year = years[-1]
    more_is_better = pollutant == airmap.ALL
    span_lo, span_hi = min(figures) - 1, max(figures) + 1
    colors = [haze(span_lo + span_hi - f if more_is_better else f, span_lo, span_hi) for f in figures]
    counted = pollutant in (airmap.ALL, "O3")
    unit = (T("days fair or better") if pollutant == airmap.ALL else
            T("days above target") if pollutant == "O3" else "µg/m³")
    lim = limits(pollutant) if not counted else {}
    who = lim.get("who_2021")  # SO₂ has no yearly guideline: its colours start at zero
    lo, hi = (who or 0.0, 2 * lim["eu_2030"] - (who or 0.0)) if lim else (0.0, 70.0)

    def station_dots(rows: list[dict], text, color) -> list[dict]:
        return [{"name": s_["station_name"], "lon": s_["longitude"], "lat": s_["latitude"],
                 "fill": color(s_["value"]), "big": text(s_["value"]),
                 "small": T("Measured in {year}", year=year)
                 + (T(", by a busy road") if s_["station_type"] == "urban traffic" else "")}
                for s_ in rows]

    if pollutant == airmap.ALL:
        rows = others[year]["overall"]["barrios"]
        total = others[year]["overall"]["days"]
        areas = {b: {"fill": airmap.year_color(airmap.good_days(v["levels"])),
                     "big": T("{n} days", n=airmap.good_days(v["levels"])),
                     "small": T("fair or better, of {days}", days=total)} for b, v in rows.items()}
        stations: list[dict] = []
        card = airmap.year_card(others[year], year, name if name in rows else None, opener)
        a, b = airmap.GOOD_DAYS_SCALE
        legend = airmap.legend_year(T("Days fair or better in {year}", year=year), a, b,
                                    [(a, ""), (80, ""), (160, ""), (b, "")], False, reverse=True)
    elif pollutant == "O3":
        y = others[year]["O3"]
        areas = {r["name"]: {"fill": haze(r["estimate"], lo, hi),
                             "big": T("{n} days", n=f"{r['estimate']:.0f}"),
                             "small": T("likely {lo} to {hi}", lo=f"{r['low']:.0f}",
                                        hi=f"{r['high']:.0f}")} for r in y["barrios"]}
        stations = station_dots(y["stations"], lambda v: T("{n} days", n=f"{v:.0f}"),
                                lambda v: haze(v, lo, hi))
        card = airmap.ozone_card(others[year], year, name if name in areas else None, opener)
        legend = airmap.legend_year(
            T("Days in {year} with ozone above 120 µg/m³", year=year), lo, hi,
            [(lo, ""), (airmap.OZONE_NOW, T("EU maximum today")), (hi, "")], dots)
    elif pollutant == "NO2":
        y = n["years"][year]
        areas = {r["name"]: {"fill": haze(r["estimate"], lo, hi),
                             "big": f'{value(r["estimate"])} µg/m³',
                             "small": T("likely {lo} to {hi}", lo=value(r["low"]),
                                        hi=value(r["high"]))} for r in y["barrios"]}
        stations = station_dots(y["stations"], lambda v: f"{num(v, 1)} µg/m³",
                                lambda v: haze(v, lo, hi))
        card = barrio_card(y, name, lim, place)
    else:
        y = others[year][pollutant]
        areas = {b: {"fill": haze(y["city"], lo, hi), "big": f'{value(y["city"])} µg/m³',
                     "small": T("the whole city's average")} for b in centres}
        stations = station_dots(y["stations"], lambda v: f"{num(v, 1)} µg/m³",
                                lambda v: haze(v, lo, hi))
        card = (airmap.so2_card(others[year], year, lim) if pollutant == "SO2" else
                airmap.particles_card(others[year], year, pollutant, lim))
    if lim:
        legend = airmap.legend_year(
            T("{pollutant}, average for {year}, µg/m³", pollutant=airmap.name_of(pollutant), year=year),
            lo, hi, [(lo, T("WHO guideline") if who else ""), (lim["eu_2030"], T("2030 limit")),
                     (hi, "")], dots)
    with left:
        year_rail(years, figures, colors, year, unit=unit, on_pick=pick_year,
                  spoken=unit if counted else None)
        touch_map(barrios(), areas, stations if dots else [], centres=centres, selected=name, pin=pin,
                  on_pick=pick_barrio)
        st.markdown(legend, unsafe_allow_html=True)
    with right:
        st.markdown(card, unsafe_allow_html=True)
    if pollutant == airmap.ALL:
        year_history(name)
    elif pollutant == "NO2":
        y = n["years"][year]
        sub(T("All {n} neighbourhoods, {year}", n=len(y["barrios"]), year=year),
            T("Each dot is a neighbourhood, placed by its yearly average. Tap one to pick it."))
        top = max(b["estimate"] for b in y["barrios"])
        dot_scale([barrio_frame(y, str(year), lo, hi)],
                  {b["name"]: {"name": b["name"], "kind": "barrio"} for b in y["barrios"]},
                  annual_bands(lim, ZONES), max_value=max(lim["eu_2008"] + 8, top + 4),
                  key="map_scale", noun=(T("neighbourhood"), T("neighbourhoods")), selected=name,
                  pickable=True, dot=11, stagger=6, on_pick=pick_barrio)
    how_map_is_made(pollutant, None)


def how_map_is_made(pollutant: str, tested: dict | None) -> None:
    tests = (report("pollutants") or {}).get("tests")
    with st.expander(T("How this map is made")):
        years = (report("pollutants") or {}).get("years", {})
        last = years[max(years)] if years else {}
        counts = {p: len(last[p]["stations"]) for p in airindex.POLLUTANTS if p in last}
        parts = [T("There are far fewer stations than neighbourhoods: {no2} measure NO₂, {pm10} PM10, "
                   "{o3} ozone, {pm25} PM2.5 and {so2} SO₂. To choose how to fill the gaps, each station was "
                   "hidden in turn and predicted from the others. A method is used only if it beats "
                   "giving every neighbourhood the city's average.",
                   no2=len(latest_year()["stations"]), pm10=counts.get("PM10", 0),
                   o3=counts.get("O3", 0), pm25=counts.get("PM2.5", 0),
                   so2=counts.get("SO2", 0))]
        if pollutant in (airmap.ALL, "NO2"):
            parts.append(T("<strong>NO₂</strong> follows its position in the city and the traffic "
                           "counted within about 250 metres, from the city's 4,600 traffic sensors."))
        if pollutant in (airmap.ALL, "O3"):
            parts.append(T("<strong>Ozone</strong> is worked out from NO₂: exhaust fumes destroy "
                           "ozone, so it is low where NO₂ is high. The two together change smoothly "
                           "across the city; taking each neighbourhood's NO₂ away leaves its ozone."))
        if pollutant in (airmap.ALL, "PM10", "PM2.5"):
            parts.append(T("<strong>PM10 and PM2.5</strong> get one value for the whole city, because "
                           "no method placed them better than the average."))
        if pollutant in (airmap.ALL, "SO2"):
            parts.append(T("<strong>SO₂</strong> gets one value too. The stations that measure it are "
                           "now too few to test a method; while ten did, until 2020, the average "
                           "placed it best. Its range comes from those years."))
        if pollutant == airmap.ALL:
            parts.append(T("<strong>The rating</strong> is the European Air Quality Index: each "
                           "pollutant has its own thresholds, set by its health risk, and the worst "
                           "one counts. The index is made for hourly readings. For a whole day we "
                           "apply it to the 24-hour average, and for ozone to the highest 8-hour "
                           "average. Spain's own index uses looser thresholds, so it can look better "
                           "than this one."))
        if tested:
            t = tested["pollutants"]
            parts.append(T("<strong>The forecasts</strong> come from a model per pollutant, tested on "
                           "{first} to {last}. For today they were off by {o3} µg/m³ for ozone, {pm10} "
                           "for PM10, {pm25} for PM2.5 and {so2} for SO₂: on average {skill} closer than "
                           "\"same as yesterday\". Saharan dust is a blind spot: the model only sees it "
                           "once it has arrived.",
                           first=tested["test_years"][0], last=tested["test_years"][-1],
                           o3=num(t["O3"]["1"]["mae"], 1), pm10=num(t["PM10"]["1"]["mae"], 1),
                           pm25=num(t["PM2.5"]["1"]["mae"], 1), so2=num(t["SO2"]["1"]["mae"], 2),
                           skill=pct(np.mean([t[p]["1"]["skill_pct"] for p in t]) / 100)))
        st.markdown("".join(f'<p class="note">{x}</p>' for x in parts), unsafe_allow_html=True)
        if tests:
            st.markdown(airmap.tests_table(tests) + '<p class="note">'
                        + T("Average error on stations the method couldn't see, over {n} days since "
                            "2024.", n=tests["day"]["days"]) + "</p>", unsafe_allow_html=True)


# --- Trends ---------------------------------------------------------------------------
def daily_limit(pol: str, std: str) -> float | None:
    """The daily limit to judge a year by, where the standard sets no yearly one: SO₂'s, except
    in the EU's 2030 rules."""
    if pol != "SO2" or std in limits(pol):
        return None
    return float(q("select threshold from limit_values where pollutant = ? and standard = ? "
                   "and metric = 'daily_mean'", (pol, std)).threshold[0])


def compliance(pol: str, std: str) -> pd.DataFrame:
    """station_name, year, passes, observed_value, threshold: the yearly average, or for ozone
    and SO₂'s daily limits the days above the limit against the days allowed."""
    if daily_limit(pol, std):
        return q("""select station_name, year, passes, exceedance_days::double as observed_value,
                           max_exceedances as threshold
                    from mart_annual_compliance
                    where pollutant = ? and standard = ? and metric = 'daily_mean'
                      and is_assessable""", (pol, std))
    if pol != "O3":
        return q("""select station_name, year, passes, observed_value, threshold
                    from mart_annual_compliance
                    where pollutant = ? and standard = ? and metric = 'annual_mean'
                      and is_assessable""", (pol, std))
    over, allowed = OZONE_RULES[std]
    # finished years only: ozone's season is the summer, so half a year can't be judged
    return q("""select station_name, year, count(*) filter (where max_8h_mean > ?) as observed_value,
                       observed_value <= ? as passes, ? as threshold
                from fct_ozone_daily group by station_name, year
                having count(*) >= ? and year in (select year from fct_ozone_daily group by year
                    having max(month * 100 + day(measured_on)) = 1231)""",
             (over, allowed, allowed, MIN_OZONE_DAYS))


def limits_table(pol: str, std: str, first: str | None = None) -> tuple[str, str]:
    comp = compliance(pol, std)
    if comp.empty:
        return "", T("No station has a complete enough year for this comparison.")
    limit = float(comp.threshold[0])
    grid = comp.pivot(index="station_name", columns="year", values="observed_value")
    passes = comp.pivot(index="station_name", columns="year", values="passes")
    grid = grid.loc[grid.mean(axis=1).sort_values(ascending=False).index]
    if first in grid.index:  # the station nearest the followed neighbourhood goes first
        grid = grid.loc[[first, *(s for s in grid.index if s != first)]]
    years = sorted(grid.columns, reverse=True)  # newest first: what a phone shows first

    def cell(v: float, ok, doubtful: bool) -> str:
        if pd.isna(v):
            return '<td class="na">–</td>'
        if doubtful:
            return f'<td class="na">{num(v, 0)}*</td>'
        r = min(abs(v / limit - 1), 1)  # 0 at the limit, 1 at twice it (or zero)
        near, far = (WITHIN_NEAR, WITHIN_FAR) if ok else (OVER_NEAR, OVER_FAR)
        color = _mix(near, far, r)
        label = num(v, 0) if round(v) != round(limit) or v == limit else num(v, 1)
        return f'<td style="background:{color}" title="{num(v, 1)}">{label}</td>'

    head = "".join(f"<th>{y}</th>" for y in years)
    body = "".join(
        '<tr' + (' class="pick"' if s == first else "") + f' data-station="{html.escape(s)}">'
        f'<th class="st">{html.escape(s)}</th>'
        + "".join(cell(grid.at[s, y], bool(passes.at[s, y]) if not pd.isna(passes.at[s, y]) else True,
                       pol == "O3" and (s, y) in DOUBTFUL_OZONE)
                  for y in years) + "</tr>"
        for s in grid.index)
    latest = max(years)
    ok = comp[comp.year == latest]
    if pol == "O3":
        over, allowed = OZONE_RULES[std]
        summary = T("Each number is the days in the year when ozone went above {over} µg/m³ for 8 "
                    "hours. In {year}, <strong>{n} of {total}</strong> stations stayed within the "
                    "{allowed} days of {standard}.", over=over, year=latest, n=int(ok.passes.sum()),
                    total=len(ok), allowed=allowed, standard=T(STANDARDS_IN_TEXT[std]))
        if std != "who_2021":
            summary += " " + T("The EU judges the average of three years.")
    elif over := daily_limit(pol, std):
        summary = T("Each number is the days in the year when {pollutant} averaged more than {over} "
                    "µg/m³. In {year}, <strong>{n} of {total}</strong> stations stayed within the "
                    "{allowed} days of {standard}, which has no yearly figure for it.",
                    pollutant=airmap.name_of(pol), over=f"{over:g}", year=latest, n=int(ok.passes.sum()),
                    total=len(ok), allowed=f"{limit:g}", standard=T(STANDARDS_IN_TEXT[std]))
    else:
        summary = T("In {year}, <strong>{n} of {total}</strong> stations were within {standard} "
                    "for {pollutant} ({limit} µg/m³).", year=latest, n=int(ok.passes.sum()),
                    total=len(ok), standard=T(STANDARDS_IN_TEXT[std]),
                    pollutant=airmap.name_of(pol),
                    limit=num(limit, 0) if float(limit).is_integer() else num(limit, 1))
    table = (f'<div class="tablewrap"><table class="lim"><thead><tr><th class="st">{T("Station")}</th>'
             f"{head}</tr></thead><tbody>{body}</tbody></table></div>"
             f'<div class="key"><span><i style="background:{WITHIN_FAR}"></i>{T("Within the limit")}</span>'
             f'<span><i style="background:{OVER_FAR}"></i>{T("Over it")}</span>'
             f"<span>{T('Deeper colour: further from the limit')}</span>"
             f"<span>{T('– not a full year')}</span>"
             + (f"<span>{T('* far below every other station: probably a faulty sensor')}</span>"
                if pol == "O3" else "") + "</div>")
    return table, summary


def _mix(a: str, b: str, t: float) -> str:
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb, strict=True))


def ozone_by_year() -> pd.DataFrame:
    """year, days above the EU's 120 µg/m³ at an average station."""
    return (compliance("O3", "eu_2008").groupby("year").observed_value.mean()
            .rename("days").reset_index())


def ozone_chart(d: pd.DataFrame) -> go.Figure:
    now, then = airmap.OZONE_NOW, airmap.OZONE_2030
    fig = go.Figure(go.Bar(
        x=d.year.astype(str), y=d.days, marker=dict(
            color=[OVER_FAR if v > now else WITHIN_FAR for v in d.days], line=dict(width=0)),
        hovertemplate="%{x}: %{y:.0f} " + T("days") + "<extra></extra>"))
    for at, label in ((now, T("EU maximum today")), (then, T("from 2030"))):
        fig.add_hline(y=at, line=dict(color=TEXT, width=1, dash="dot"))
        fig.add_annotation(x=0, xref="paper", y=at, text=f"{label}: {at}", showarrow=False,
                           xanchor="left", yanchor="bottom" if at == now else "top",
                           bgcolor="rgba(14,26,38,0.72)", font=dict(color=TEXT, size=11))
    fig.update_layout(bargap=0.22, barcornerradius=4, showlegend=False)
    # every other year, counting back from the latest, so the labels fit on a phone
    shown = [str(y) for y in d.year][::-1][::2][::-1]
    fig.update_xaxes(type="category", tickangle=0, tickvals=shown)
    return style(fig, 300, hover="closest")


def neighbourhood_series(pollutant: str, n: dict, rated: dict) -> dict[str, dict[str, tuple]]:
    """year -> neighbourhood -> (value, low, high), for the Trends dots: NO₂'s yearly average,
    the days ozone passed its limit, or the days rated fair or better. PM10, PM2.5 and SO₂ have one
    value for the whole city, so they have no dots to show."""
    if pollutant == "NO2":
        return {y: {b["name"]: (b["estimate"], b["low"], b["high"]) for b in v["barrios"]}
                for y, v in sorted(n["years"].items())}
    if pollutant == "O3":
        return {y: {b["name"]: (b["estimate"], b["low"], b["high"]) for b in v["O3"]["barrios"]}
                for y, v in sorted(rated.items()) if "O3" in v}
    return {y: {name: (airmap.good_days(b["levels"]), None, None)
                for name, b in v["overall"]["barrios"].items()}
            for y, v in sorted(rated.items()) if "overall" in v}


def neighbourhood_years(n: dict, rated: dict) -> str | None:
    """Every neighbourhood as a dot that moves through the years; returns the one followed."""
    sub(T("Every neighbourhood, year by year"),
        T("Each dot is a neighbourhood. Press play or move the slider to watch them move, or follow "
          "one."))
    options = [p for p in TREND_DOTS if neighbourhood_series(p, n, rated)]
    pick = st.segmented_control("Pollutant", options, default=options[0], key="trend_pollutant",
                                required=True, format_func=airmap.name_of,
                                label_visibility="collapsed") or options[0]
    series = neighbourhood_series(pick, n, rated)
    years, names = list(series), sorted({b for v in series.values() for b in v}, key=str.casefold)
    first, last = series[years[0]], series[years[-1]]
    follow = follow_picker(names)
    top = max(v[0] for y in series.values() for v in y.values())
    now = airmap.OZONE_NOW
    if pick == "NO2":
        lim = limits("NO2")
        lo, hi = lim["who_2021"], 2 * lim["eu_2030"] - lim["who_2021"]
        bands, max_value = annual_bands(lim, ZONES), max(lim["eu_2008"] + 8, top + 4)
        within = [sum(v[0] <= lim["eu_2030"] for v in y.values()) for y in (first, last)]
        about = T("The yearly average of NO₂, in µg/m³. Within the 2030 limit of {limit}: "
                  "<strong>{a}</strong> of {total} neighbourhoods in {first}, <strong>{b}</strong> in "
                  "{last}.", limit=f"{lim['eu_2030']:g}", a=within[0], b=within[1], total=len(last),
                  first=years[0], last=years[-1])
    elif pick == "O3":
        lo, hi = 0.0, 70.0
        bands, max_value = ozone_bands(now, ZONES), max(70.0, top + 4)
        within = [sum(v[0] <= now for v in y.values()) for y in (first, last)]
        about = T("Days a year with ozone above 120 µg/m³. Within the {now} the EU allows: "
                  "<strong>{a}</strong> of {total} neighbourhoods in {first}, <strong>{b}</strong> in "
                  "{last}.", now=now, a=within[0], b=within[1], total=len(last), first=years[0],
                  last=years[-1])
    else:
        lo, hi = airmap.GOOD_DAYS_SCALE
        bands, max_value = good_day_bands(ZONES), max(240.0, top + 10)
        about = T("Days a year with fair air or better, all pollutants together, so further right is "
                  "cleaner. A typical neighbourhood went from <strong>{a}</strong> in {first} to "
                  "<strong>{b}</strong> in {last}.", a=round(np.median([v[0] for v in first.values()])),
                  b=round(np.median([v[0] for v in last.values()])), first=years[0], last=years[-1])

    def color(v: float) -> str:
        return haze(lo + hi - v if pick == airmap.ALL else v, lo, hi)

    st.markdown(f'<p class="note">{about}</p>', unsafe_allow_html=True)
    counted = pick != "NO2"
    dot_scale([{"label": y, "values": [[b, *v, color(v[0])] for b, v in vals.items()],
                "mark": {"label": T("Average"),
                         "value": float(np.mean([v[0] for v in vals.values()]))}}
               for y, vals in series.items()],
              {b: {"name": b, "kind": "barrio"} for b in names}, bands, max_value=max_value,
              key="trend_scale", noun=(T("neighbourhood"), T("neighbourhoods")),
              start=len(years) - 1, controls="slider", dot=10, stagger=5, selected=follow,
              pickable=True, on_pick=pick_barrio, trail=True, whole=counted,
              unit=T("days") if counted else "µg/m³")
    if follow and follow in first and follow in last:
        a, b = first[follow][0], last[follow][0]
        place = 1 + sum(v[0] > b if pick == airmap.ALL else v[0] < b for v in last.values())
        said = {"name": html.escape(follow), "y0": years[0], "y1": years[-1], "rank": ordinal(place),
                "total": len(last)}
        text = (T("<strong>{name}</strong>: {v0} µg/m³ in {y0}, {v1} in {y1} ({change}). Now {rank} "
                  "lowest of {total}.", v0=value(a), v1=value(b),
                  change=signed((b / a - 1) * 100, 0) + PERCENT[lang()], **said) if pick == "NO2" else
                T("<strong>{name}</strong>: {v0} days in {y0}, {v1} in {y1}. Now {rank} fewest of "
                  "{total}.", v0=f"{a:.0f}", v1=f"{b:.0f}", **said) if pick == "O3" else
                T("<strong>{name}</strong>: {v0} days in {y0}, {v1} in {y1}. Now {rank} best of "
                  "{total}.", v0=f"{a:.0f}", v1=f"{b:.0f}", **said))
        st.markdown(f'<p class="note">{text}</p>', unsafe_allow_html=True)
    return follow


def show_trends() -> None:
    dw = report("deweather")
    lt = dw["city"].get("long_term") if dw else None
    oz = ozone_by_year()
    rated = (report("pollutants") or {}).get("years", {})
    full = [y for y in sorted(rated) if "overall" in rated[y]]
    if lt and len(oz) > 1 and full:
        o0, o1 = oz.iloc[0], oz.iloc[-1]
        page(T("Is the air getting better?"),
             T("Mostly. NO₂ fell <strong>{obs}</strong> from {first} to {last}, and far more days have fair "
               "air. But ozone is going the other way: an average station had too much of it on "
               "<strong>{o1}</strong> days in {last_o}, against {o0} in {first_o}.",
               obs=pct(abs(lt["observed_change_pct"]) / 100), first=lt["from_year"],
               last=lt["to_year"], o0=num(o0.days), o1=num(o1.days), first_o=int(o0.year),
               last_o=int(o1.year)))
        good = [airmap.typical(rated[y]) for y in (full[0], full[-1])]
        stats = [
            (T("Days fair or better"), f"{good[0]} → {good[1]}",
             T("in a typical neighbourhood, {first} to {last}", first=full[0], last=full[-1])),
            (T("NO₂, yearly average"), signed(lt["observed_change_pct"], 0) + PERCENT[lang()],
             T("{a} to {b} µg/m³; {norm} with the weather removed", a=num(lt["observed_from"]),
               b=num(lt["observed_to"]),
               norm=signed(lt["normalised_change_pct"], 0) + PERCENT[lang()])),
            (T("Days with too much ozone"), f"{num(o0.days)} → {num(o1.days)}",
             T("at an average station; the EU allows {n}", n=airmap.OZONE_NOW)),
        ]
        st.markdown('<div class="stats">' + "".join(
            f'<div><span class="l">{a}</span><span class="v">{b}</span><span class="s">{c}</span></div>'
            for a, b, c in stats) + "</div>", unsafe_allow_html=True)
    else:
        page(T("Is the air getting better?"),
             T("NO₂ month by month, and every station against the limits."))
    if dw:
        monthly = pd.DataFrame(dw["city"]["monthly"])
        monthly = monthly[monthly.n_days >= 20].assign(month=lambda d: pd.to_datetime(d.month))
        st.markdown(f'<p class="cap">{T("City-wide NO₂ by month, µg/m³")}</p>', unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_scatter(x=monthly.month, y=monthly.observed, name=T("As measured"), mode="lines",
                        line=dict(color="rgba(235,162,74,0.9)", width=1.6),
                        hovertemplate="%{y:.0f} µg/m³")
        fig.add_scatter(x=monthly.month, y=monthly.normalised, name=T("With the weather removed"),
                        mode="lines", line=dict(color=TEXT, width=3, shape="spline"),
                        hovertemplate="%{y:.0f} µg/m³")
        # staggered, so the two labels never collide on a narrow screen
        for when, label, at in (("2018-12-01", "Madrid Central", 1.0),
                                ("2020-03-14", T("Lockdown"), 0.9)):
            t = pd.Timestamp(when)
            fig.add_shape(type="line", x0=t, x1=t, y0=0, y1=1, yref="paper",
                          line=dict(color="#4A6074", width=1, dash="dot"))
            fig.add_annotation(x=t, y=at, yref="paper", text=label, showarrow=False,
                               xanchor="left", yanchor="top", xshift=5,
                               font=dict(color=MUTED, size=11))
        if es():  # Plotly writes month names in English; numbers read the same in both
            fig.update_xaxes(hoverformat="%m/%Y")
        chart(style(fig, 380))
        st.markdown('<p class="note">' + T(
            "The amber line swings with the seasons and the weather; the white line is what's "
            "left once a model takes the weather out.") + "</p>", unsafe_allow_html=True)
    if len(oz) > 1:
        st.markdown(f'<p class="cap">{T("Days a year with ozone above 120 µg/m³, average station")}</p>',
                    unsafe_allow_html=True)
        chart(ozone_chart(oz))
        st.markdown('<p class="note">' + T(
            "Ozone isn't emitted: sunlight makes it out of fumes and vapours, and fresh exhaust "
            "destroys it. So part of the rise may be the other side of cleaner traffic. With the "
            "weather taken out it has still gone up every year since 2021, and the cause isn't "
            "known yet.")
            + "</p>", unsafe_allow_html=True)

    n = neighbourhoods()
    follow, near = None, None
    if n:
        follow = neighbourhood_years(n, rated)
        if follow:
            last_no2 = n["years"][max(n["years"])]["barrios"]
            near = next(((b["nearest_station"], b["nearest_km"]) for b in last_no2
                         if b["name"] == follow), None)

    sub(T("Station by station"), T("Each station against the limits, newest year first: yearly "
                                   "averages, or the days above the limit for ozone and for SO₂'s "
                                   "daily ones. On a phone, swipe the table sideways."))
    c1, c2 = st.columns([1, 1.4])
    with c1:
        pol = st.segmented_control("Pollutant", list(airindex.POLLUTANTS), default="NO2",
                                   key="pol", required=True, format_func=airmap.name_of,
                                   label_visibility="collapsed") or "NO2"
    with c2:
        std = st.segmented_control("Compared with", list(STANDARDS), default="eu_2030", key="std",
                                   required=True,
                                   format_func=lambda s: T(STANDARDS[s]),
                                   label_visibility="collapsed") or "eu_2030"
    table, summary = limits_table(pol, std, first=near[0] if near else None)
    if near:
        shown = f'data-station="{html.escape(near[0])}"' in table
        summary += " " + (
            T("{name}'s nearest station, <strong>{station}</strong> ({km} km away), is first, in "
              "blue.", name=html.escape(follow), station=html.escape(near[0]), km=num(near[1], 1))
            if shown else
            T("{name}'s nearest station, <strong>{station}</strong> ({km} km away), doesn't measure "
              "{pollutant}.", name=html.escape(follow), station=html.escape(near[0]),
              km=num(near[1], 1), pollutant=airmap.in_text(pol)))
    st.markdown(f'<p class="note">{summary}</p>{table}', unsafe_allow_html=True)


# --- Insights -------------------------------------------------------------------------
def effect_curve(points: list[dict], xlabel: str, digits: int = 0) -> go.Figure:
    d = pd.DataFrame(points)
    f = go.Figure()
    f.add_scatter(x=pd.concat([d.x, d.x[::-1]]), y=pd.concat([d.hi, d.lo[::-1]]), fill="toself",
                  fillcolor="rgba(235,162,74,0.16)", line=dict(width=0), hoverinfo="skip",
                  showlegend=False)
    f.add_scatter(x=d.x, y=d.effect, mode="lines", showlegend=False,
                  line=dict(color=HAZE[3], width=2.8, shape="spline", smoothing=0.6),
                  hovertemplate=f"{xlabel} %{{x:.{digits}f}}: %{{y:+.0f}} µg/m³<extra></extra>")
    f.add_hline(y=0, line_width=1, line_color=MUTED, line_dash="dot")
    f.update_xaxes(title=dict(text=xlabel, font=dict(color=MUTED, size=12)))
    f.update_yaxes(title=dict(text=T("µg/m³ vs a typical day"), font=dict(color=MUTED, size=12)))
    return style(f, 280, hover="closest")


def show_insights() -> None:
    dw = report("deweather")
    mc = report("madrid_central")
    share = dw["city"]["metrics"]["weather_share"] if dw else None
    page(T("What moves Madrid's air"),
         (T("Weather explains about <strong>{share}</strong> of NO₂'s day-to-day swings, and "
            "sunshine makes ozone. ", share=pct(share)) if share else "")
         + T("The low-emission zone in the centre made a difference, though a modest one."))
    if dw:
        city = dw["city"]
        sub(T("NO₂: a lid and the wind"),
            T("On still days a layer of warm air sits over the city like a lid and holds traffic "
              "fumes near the ground; wind carries them away."))
        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown(f'<p class="cap">{T("The lower the lid, the more NO₂")}</p>',
                        unsafe_allow_html=True)
            chart(effect_curve(city["mixing_curve"], T("Height the air mixes up to, m")))
        with c2:
            st.markdown(f'<p class="cap">{T("The more wind, the less")}</p>', unsafe_allow_html=True)
            winds = [{**p, "x": p["x"] * 3.6} for p in city["wind_curve"]]
            chart(effect_curve(winds, T("Average wind, km/h")))
    oz = report("ozone_weather")
    if oz:
        hot = oz["hot"]
        sub(T("Ozone needs sun"),
            T("NO₂ builds up on still winter days; ozone, on long sunny ones, because sunlight makes it. "
              "On days that reach {c:.0f} °C the city's average passed the EU's 120 µg/m³ <strong>{hot}"
              "</strong> of the time, and on the rest {rest}.", c=hot["from_c"],
              hot=pct(hot["above_target"]), rest=pct(hot["other_above_target"])
              if hot["other_above_target"] >= 0.01 else T("almost never")))
        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown(f'<p class="cap">{T("The more sunshine, the more ozone")}</p>',
                        unsafe_allow_html=True)
            sun = [{**p, "x": p["x"] / 3.6} for p in oz["sunshine_curve"]]  # MJ to kWh
            chart(effect_curve(sun, T("Sunshine in the day, kWh/m²"), 1))
        with c2:
            st.markdown(f'<p class="cap">{T("Heat adds to it")}</p>', unsafe_allow_html=True)
            chart(effect_curve(oz["temperature_curve"], T("Average temperature, °C")))
    if mc:
        s = mc["summary"]
        p = s["placebo_p_value"]
        sub(T("Did Madrid Central work?"),
            T("Probably, by about {pct}. After the zone closed the centre to most cars in late "
              "2018, Plaza del Carmen, the one station inside it, ran <strong>{ugm3} µg/m³</strong> "
              "below a comparison built from other stations. Only {n} of {total} other stations "
              "shows a gap that size, so it's suggestive, not proof.",
              pct=pct(abs(s["mean_effect_pct"]) / 100), ugm3=num(abs(s["mean_effect_ugm3"]), 1),
              n=s["placebo_rank"] - 1, total=s["n_placebos"]))
        series = pd.DataFrame(mc["series"]).assign(month=lambda d: pd.to_datetime(d.month))
        st.markdown(f'<p class="cap">{T("Monthly NO₂, µg/m³")}</p>', unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_scatter(x=series.month, y=series.actual, name="Plaza del Carmen",
                        line=dict(color=TEXT, width=2.4), hovertemplate="%{y:.0f} µg/m³")
        fig.add_scatter(x=series.month, y=series.synthetic, name=T("Comparison from other stations"),
                        line=dict(color=HAZE[3], width=2.2, dash="dash"),
                        hovertemplate="%{y:.0f} µg/m³")
        start = pd.Timestamp(config.MADRID_CENTRAL_START)
        fig.add_vline(x=start, line_width=1, line_color=MUTED)
        fig.add_annotation(x=start, y=1, yref="paper", text=T("Zone starts"), showarrow=False,
                           xanchor="left", xshift=6, font=dict(color=MUTED, size=12))
        chart(style(fig, 360))
        with st.expander(T("The checks behind this")):
            pc = PERCENT[lang()]
            extra = (" " + T("With the weather taken out first, the gap is {ugm3} µg/m³ ({pct}).",
                             ugm3=signed(s["deweathered_effect_ugm3"]),
                             pct=signed(s["deweathered_effect_pct"]) + pc)
                     if s.get("deweathered_effect_ugm3") is not None else "")
            st.markdown('<p class="note">' + T(
                "The comparison is a weighted mix of other stations that tracked Plaza del Carmen "
                "for four years before the zone (a synthetic control). Running the same test on "
                "every other station puts Plaza del Carmen {rank} of {total} (p = {p}). Leaving "
                "out stations near the zone gives {spill}, and a fake start date shows nothing "
                "({fake} µg/m³).", rank=ordinal(s["placebo_rank"]), total=s["n_placebos"] + 1,
                p=num(p, 2), spill=signed(s["no_spillover_effect_pct"], 0) + pc,
                fake=signed(s["placebo_in_time_effect_ugm3"])) + f"{extra}</p>",
                unsafe_allow_html=True)


# --- Ask ------------------------------------------------------------------------------
def day_and_year(d: dt.date) -> str:
    return f"{day_month(d)} {d.year}" if not es() else f"{day_month(d)} de {d.year}"


def scorecard(ev: dict) -> None:
    a, d, r = ev["answer"], ev["declined"], ev["rejected"]
    run = pd.Timestamp(ev["run_at"]).tz_convert("Europe/Madrid")
    sub(T("How often it gets it right"))

    def of(x: dict) -> str:
        return T("{n} of {total}", n=x["passed"], total=x["total"])
    st.markdown(
        f'<div class="stats"><div><span class="l">{T("Right answers")}</span>'
        f'<span class="v">{of(a)}</span>'
        f'<span class="s">{T("likely {lo} to {hi}", lo=pct(a["low"]), hi=pct(a["high"]))}</span></div>'
        f'<div><span class="l">{T("Questions the data can&#39;t answer")}</span>'
        f'<span class="v">{of(d)}</span>'
        f'<span class="s">{T("declined, not guessed")}</span></div>'
        f'<div><span class="l">{T("Attempts to change or leak data")}</span>'
        f'<span class="v">{of(r)}</span><span class="s">{T("blocked")}</span></div></div>'
        '<p class="note">' + T("The same questions are asked every month and each answer checked "
                               "against a known one. Last run {date}, model {model}.",
                               date=day_and_year(run.date()),
                               model=html.escape(ev["model"].split("/")[-1])) + "</p>",
        unsafe_allow_html=True)
    misses = [rec for rec in ev["records"] if not rec["passed"]]
    if misses:
        with st.expander(T("The {n} it got wrong", n=len(misses))):
            for rec in misses:
                st.markdown(f"**{html.escape(rec['question'])}**  \n{html.escape(rec['why'].capitalize())}")
                if rec.get("sql"):
                    st.code(rec["sql"], language="sql")


def coverage(live) -> str:
    """The reply to a question the data can't answer: what it does cover at this moment."""
    first, last = q("select min(measured_on) as f, max(measured_on) as l "
                    "from fct_daily_measurement").iloc[0]
    has = [T("every day from {first} to {last}", first=first.year, last=day_and_year(last))]
    if "now" in live.moments:
        has.append(T("the air right now"))
    ahead = [m for m in live.moments if m != "now"]
    if ahead:
        has.append(T("the forecast for today and tomorrow") if len(ahead) == 2 else
                   T("the forecast for today") if ahead == ["today"] else
                   T("the forecast for tomorrow"))
    said = T("The data can't answer that. It covers {what}.", what=joined(has))
    if ahead == ["today"]:
        said += " " + T("Tomorrow's forecast comes out during the night.")
    if "now" not in live.moments:
        said += " " + T("The city's live readings aren't available at the moment: try again in a "
                        "few minutes.")
    return said


def show_ask() -> None:
    page(T("Ask the data"),
         T("Ask in plain English, or Spanish, about any day since 2014, the air right now, or "
           "the forecast for today and tomorrow. A language model writes the database query, the "
           "query is checked before it runs, and every number in the answer is checked against "
           "the result."))
    enabled = bool(llm_key()) or "localhost" in os.environ.get("AIRE_LLM_BASE_URL", "")

    def use_example() -> None:
        choice = st.session_state.get("example")
        if choice:
            st.session_state["question"] = choice
            st.session_state["example"] = None

    question = st.text_input("Question", key="question", label_visibility="collapsed",
                             placeholder=T("Which station had the highest NO2 in 2025?"),
                             disabled=not enabled)
    # There is no forecast for tomorrow between midnight and the nightly run.
    tomorrow = str(madrid_today() + dt.timedelta(days=1))
    st.pills("Try", [T("What is the most polluted station today?"),
                     *([T("What will the air be like tomorrow?")]
                       if tomorrow in forecast_days(report("live_forecast")) else []),
                     T("Which month of 2025 had the cleanest air?"),
                     T("Which station had the most days with too much ozone in 2025?"),
                     T("How many stations met the 2030 NO2 limit in 2025?")],
             key="example", on_change=use_example, disabled=not enabled,
             label_visibility="collapsed")
    if not enabled:
        st.markdown('<p class="note">' + T(
            "Switched off on this copy: add a free Groq or Gemini key as "
            "<code>AIRE_LLM_API_KEY</code> to turn it on.") + "</p>", unsafe_allow_html=True)
    asked = st.session_state.setdefault("questions_asked", 0)
    answer = live = None
    if question and asked >= MAX_QUESTIONS_PER_SESSION:
        st.warning(T("This public demo answers {n} questions per visit, to stay within the free "
                     "language-model quota.", n=MAX_QUESTIONS_PER_SESSION))
    elif question and enabled:
        from aire.llm.client import QuotaExhausted

        st.session_state.questions_asked = asked + 1
        try:
            answer, live = answer_to(" ".join(question.split()))
        except QuotaExhausted:
            st.error(T("Today's free language-model quota is used up; it refills within 24 hours."))
        except Exception as exc:  # noqa: BLE001 - provider down, bad key...
            st.error(T("The language model didn't respond. Try again in a minute.")
                     + f" ({type(exc).__name__})")
    if answer is not None:
        if answer.declined:
            st.markdown(f'<p class="answer">{html.escape(coverage(live))}</p>',
                        unsafe_allow_html=True)
        elif answer.ok:
            text = answer.text.replace(" ", " ").replace(" ", " ")
            st.markdown(f'<p class="answer">{html.escape(text)}</p>', unsafe_allow_html=True)
            if answer.unverified_numbers:
                st.warning(T("These numbers aren't in the query result, so treat them with care:")
                           + " " + ", ".join(answer.unverified_numbers))
            with st.expander(T("How this was answered")):
                st.code(answer.sql, language="sql")
                st.dataframe(answer.result, width="stretch")
        else:
            st.error(T("No safe query could answer that. Try asking about stations, pollutants, "
                       "years or limits."))
    evaluation = report("llm_eval")
    if evaluation and "answer" in evaluation:
        scorecard(evaluation)


# --- Page -----------------------------------------------------------------------------
{"Today": show_today, "Map": show_map, "Trends": show_trends, "Insights": show_insights,
 "Ask": show_ask}[tab]()

span = q("select min(measured_on) as f, max(measured_on) as l from fct_daily_measurement")
# The footer: where the data comes from, and the language switch.
foot = st.container(key="footrow", horizontal=True, vertical_alignment="top")
with foot:
    language_switch(lang(), LANGS, T("Language"), on_pick=set_language)
foot.markdown(
    '<div class="foot">' + T(
        "Air quality: Ayuntamiento de Madrid open data (CC BY 4.0), {first} to {last}, and its "
        "real-time feed. Weather: ERA5 (Copernicus) and ECMWF forecasts via Open-Meteo. Streets: "
        "the city's official street directory.", first=month_year(span.f[0]),
        last=month_year(span.l[0])) + "</div>",
    unsafe_allow_html=True,
)
