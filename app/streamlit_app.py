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

from scale import annual_bands, daily_bands, dot_scale
from skyview import sky_view
from touchmap import scroll_to_top_on_change, touch_map
from wxtiles import CSS as TILES_CSS
from wxtiles import weather_tiles
from yearrail import year_rail

from aire import config
from aire.geo import area_of, to_km
from aire.skyline import haze_strength
from aire.skyline import svg as skyline_svg
from aire.streets import fold
from aire.theme import FONT, HAIRLINE, HAZE, MUTED, NIGHT, RAISED, SKY, TEXT, ZONES, haze
from aire.warehouse import open_published

MAX_QUESTIONS_PER_SESSION = 15  # protects the free LLM quota on a public deployment
TABS = {"Today": "wb_sunny", "Map": "map", "Trends": "trending_down", "Insights": "lightbulb",
        "Ask": "forum"}
STANDARDS = {"eu_2008": "EU limit", "eu_2030": "2030 limit", "who_2021": "WHO guideline"}
POLLUTANT_LABELS = {"NO2": "NO₂", "PM10": "PM10", "PM2.5": "PM2.5"}
WHO_DAILY_NO2, EU_DAILY_NO2 = 25.0, 50.0  # WHO 2021 24-hour guideline; EU 2030 daily limit
# The limits table: within is blue, over is amber, with a hard switch at the limit itself
# (19 and 22 must never look alike when one passes and the other fails). Each side gets
# deeper the further a station is from the limit.
WITHIN_FAR, WITHIN_NEAR, OVER_NEAR, OVER_FAR = "#3B82B5", "#25415A", "#5E4426", "#C47D2F"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]

st.set_page_config(page_title="How clean is Madrid's air?", page_icon="🌫️", layout="wide")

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
   carries today's NO₂ forecast: clear on a clean day, amber smog on a bad one. */
.topbar {{ display: grid; grid-template-columns: auto 1fr auto;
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
.topbar .how {{ grid-area: how; font-size: 0.94rem; padding-bottom: 10px; white-space: nowrap;
  visibility: hidden; }}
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
.st-key-nav {{ display: flex !important; justify-content: center; position: sticky; top: 0;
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
.st-key-map_mode [data-testid="stButtonGroup"] > div {{ display: inline-flex; flex-wrap: wrap;
  gap: 2px; padding: 3px; background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 999px; }}
.st-key-pol button, .st-key-std button, .st-key-fday button,
.st-key-map_mode button {{ border: none !important;
  border-radius: 999px !important; background: transparent !important; color: {MUTED} !important;
  padding: 6px 14px !important; min-height: 36px; box-shadow: none !important; }}
.st-key-pol button[aria-checked="true"], .st-key-std button[aria-checked="true"],
.st-key-fday button[aria-checked="true"],
.st-key-map_mode button[aria-checked="true"] {{ background: {TEXT} !important; color: {NIGHT} !important; }}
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
  .topbar {{ grid-template-columns: 1fr auto; grid-template-areas: "brand how" "sky sky"
    "ground ground"; row-gap: 0; margin-bottom: 0.4rem; }}
  .topbar .sky {{ height: auto; aspect-ratio: 1000 / 74; }}
  .topbar .brand, .topbar .how {{ padding-bottom: 0; margin-bottom: 12px; align-self: center; }}
  .st-key-how {{ top: 6px; bottom: auto; }}
  /* the tabs become a bar at the bottom of the screen, within thumb reach */
  .st-key-nav {{ position: fixed; left: 0; right: 0; bottom: 0; top: auto; z-index: 1000;
    padding: 6px 6px calc(6px + env(safe-area-inset-bottom)); background: rgba(14, 26, 38, 0.94);
    backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    border-top: 1px solid {HAIRLINE}; }}
  .st-key-nav, .st-key-nav > div, .st-key-nav [data-testid="stButtonGroup"] {{ display: block !important;
    width: 100% !important; }}
  .st-key-nav [data-testid="stButtonGroup"] > div {{ display: grid !important;
    grid-template-columns: repeat(5, 1fr); width: 100%; padding: 0; gap: 0;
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
    return _stamp(config.PUBLISHED_DIR / f"{t}.parquet" for t in config.PUBLISHED_TABLES)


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
# question), so a question already answered on this data is served from the cache.
@st.cache_data(show_spinner=False, max_entries=500)
def cached_answer(question: str, stamp: tuple):
    from aire.llm.ask import ask
    from aire.llm.client import OpenAICompatibleChat

    return ask(question, con=open_published(), model=OpenAICompatibleChat.from_env())


def madrid_today() -> dt.date:
    return dt.datetime.now(ZoneInfo("Europe/Madrid")).date()


# --- Words and numbers ----------------------------------------------------------------
def signed(v: float, digits: int = 1) -> str:
    """+3.2 / −3.2 with a real minus sign."""
    return f"{v:+.{digits}f}".replace("-", "−")


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def value(v: float) -> str:
    """One decimal below 10 (9.5 isn't 10 when the WHO guideline is 10), none above."""
    return f"{v:.1f}" if v < 10 else f"{v:.0f}"


def joined(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def day_name(date: pd.Timestamp, today: dt.date) -> str:
    return {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((date.date() - today).days,
                                                          f"{date:%A}")


def daily_level(v: float) -> tuple[str, str]:
    """(short word, what it means) for a day's NO₂, against the WHO and EU daily values."""
    if v <= WHO_DAILY_NO2:
        return "Clean", f"within the WHO daily guideline ({WHO_DAILY_NO2:.0f} µg/m³)"
    if v <= EU_DAILY_NO2:
        return "Moderate", f"above the WHO guideline, within the EU daily limit ({EU_DAILY_NO2:.0f})"
    return "Polluted", f"above the EU daily limit ({EU_DAILY_NO2:.0f} µg/m³)"


# What moves a forecast, in words: (when it pushes NO₂ up, when it pulls it down).
DRIVER_WORDS = {
    "Recent NO₂": ("pollution already in the air", "cleaner air yesterday"),
    "Wind": ("little wind", "wind"),
    "Mixing height": ("a low lid of air over the city", "air mixing high"),
    "Temperature and sun": ("cold weather", "mild weather"),
    "Rain, cloud and humidity": ("dry weather", "rain"),
    "Air pressure": ("high pressure", "low pressure"),
    "Day of the week": ("a working day", "the weekend or a holiday"),
}


def why_sentence(day: dict) -> str:
    drivers = [d for d in day["drivers"] if d["group"] in DRIVER_WORDS and abs(d["ugm3"]) >= 1.5]
    up = [DRIVER_WORDS[d["group"]][0] for d in drivers if d["ugm3"] > 0][:3]
    down = [DRIVER_WORDS[d["group"]][1] for d in drivers if d["ugm3"] < 0][:3]
    if day["city"]["value"] >= day["baseline"]:
        if not up:
            return "About an average day."
        return (f"Higher than an average day because of {joined(up)}"
                + (f", despite {down[0]}." if down else "."))
    if not down:
        return "About an average day."
    return (f"Lower than an average day thanks to {joined(down)}"
            + (f", despite {up[0]}." if up else "."))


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
    live = report("live_forecast")
    day = next((d for d in (live or {}).get("days", []) if d["date"] == str(madrid_today())), None)
    if not day:
        return None, "Madrid's skyline. The haze behind it follows each day's NO₂ forecast."
    v = day["city"]["value"]
    return v, (f"Today's forecast: <b>{v:.0f} µg/m³</b> of NO₂, {daily_level(v)[1]}. "
               "The haze behind the skyline follows it.")


HOW = """
<div class="how-body">
<p>Every number here comes from Madrid's own air-quality network: stations around the city
that measure nitrogen dioxide (NO₂), particles and ozone every hour.</p>
<h4>The measurements</h4>
<p>Daily averages since 2014 come from the city's open data; the last few days come from its
live feed. Gaps and faulty readings are flagged and left out rather than guessed.</p>
<h4>Today's forecast</h4>
<p>Every night just after midnight, a model trained on years of measurements and weather predicts
today's and tomorrow's average at each station. It starts from yesterday's levels and adds
ECMWF's weather forecast: wind, rain, temperature, sunshine and how high the air mixes. It is
redone three more times through the day as newer weather forecasts come out. The night's
forecast is kept and checked against what the stations then measure.</p>
<h4>The neighbourhood map</h4>
<p>There are far fewer stations than neighbourhoods, so a model fills the gaps between them.
The method was chosen by hiding each station in turn and predicting it from the others.</p>
<h4>Taking the weather out</h4>
<p>Windy, rainy years are cleaner whatever people do. A model learns how the weather moves NO₂
and removes it, which leaves the change that came from traffic and policy, such as Madrid
Central.</p>
<h4>Ask the data</h4>
<p>Questions are turned into a database query by an open language model and run on the same
tables. The answer shows the query, and the model is scored on 51 questions with known
answers.</p>
<h4>The limits</h4>
<p>For NO₂ over a year: the WHO guideline is 10 µg/m³, the EU limit from 2030 is 20 and the
limit in force today is 40. For a single day: WHO 25, EU 50.</p>
</div>
"""


@st.dialog("How it works", width="medium")
def how_it_works() -> None:
    st.markdown(HOW, unsafe_allow_html=True)


no2_today, sky_note = todays_air()
top_bar = st.container(key="top")
top_bar.markdown(
    f'<header class="topbar"><span class="brand">Madrid air</span>'
    f'<div class="sky">{skyline_svg(no2_today, re.sub("<[^>]+>", "", sky_note))}'
    f'<span class="skytip">{sky_note}</span></div>'
    '<span class="how" aria-hidden="true">How it works</span>'
    f'<div class="ground"></div></header>',
    unsafe_allow_html=True,
)
if top_bar.button("How it works", key="how", type="tertiary"):
    how_it_works()
st.markdown(TILES_CSS, unsafe_allow_html=True)

tab = st.segmented_control(
    "Section", list(TABS), format_func=lambda t: f":material/{TABS[t]}: {t}", default="Today",
    key="nav", label_visibility="collapsed") or "Today"
scroll_to_top_on_change(tab)


# --- Shared: finding a place ----------------------------------------------------------
@st.cache_data(show_spinner=False)
def neighbourhoods() -> dict | None:
    return report("neighbourhoods")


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
                st.pills("Did you mean", place["suggestions"], key=f"{key}_pick",
                         on_change=use_pick)
        else:
            st.caption("Nothing in Madrid matches that. Try a street name as it's signposted.")
    elif place and "label" in place and not place.get("barrio"):
        st.caption("That address is outside the mapped neighbourhoods.")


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
    st.selectbox("Follow a neighbourhood", [None, *names], key="follow",
                 format_func=lambda v: "Follow a neighbourhood" if v is None else v,
                 on_change=lambda: pick_barrio(st.session_state.get("follow") or ""),
                 label_visibility="collapsed")
    return st.session_state.get("follow")


def chosen_barrio() -> str | None:
    place = st.session_state.get("place") or {}
    return place.get("barrio")


# --- Today ----------------------------------------------------------------------------
def sky_kind(w: dict) -> tuple[str, str]:
    """The day's sky in one word, for the picture on its card."""
    if w["precipitation_mm"] >= 1 or w["rain_hours"] >= 4:
        return "rain", "Rain" if w["precipitation_mm"] >= 3 else "Showers"
    if w["cloud_cover_pct"] >= 70:
        return "cloud", "Cloudy"
    if w["cloud_cover_pct"] >= 30:
        return "partly", "Sun and cloud"
    return "sun", "Sunny"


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


def weather_scene(kind: str, no2: float, uid: str) -> str:
    """The day as a small picture: sun, cloud or rain, with a band of haze on polluted days."""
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
    if no2 >= 40:
        tint = haze(no2, 10, 60)
        smog = (f'<g stroke="{tint}" stroke-linecap="round" fill="none">'
                '<path d="M14 90c10-3.5 20-3.5 30 0s20 3.5 30 0 20-3.5 30 0" stroke-width="3.4" '
                'opacity="0.85"/>'
                '<path d="M28 97c8-3 16-3 24 0s16 3 24 0 12-2 16-1" stroke-width="3" opacity="0.55"/></g>')
    return f'<svg viewBox="0 0 120 100" aria-hidden="true">{defs}{body}{smog}</svg>'


def day_card(day: dict, today: dt.date, main: bool) -> str:
    date = pd.Timestamp(day["date"])
    c = day["city"]
    word, meaning = daily_level(c["value"])
    detail = []
    if c["low"] is not None:
        detail.append(f"likely <strong>{c['low']:.0f}</strong> to <strong>{c['high']:.0f}</strong>")
    if day["above_limit"]:
        detail.append(f"<strong>{len(day['above_limit'])} of {len(day['stations'])}</strong> "
                      "stations above the EU daily limit")
    text = "; ".join(detail)
    detail_txt = f"<p>{text[:1].upper() + text[1:]}.</p>" if detail else ""
    w = day["weather"]
    now = dt.datetime.now(ZoneInfo("Europe/Madrid"))
    now_h = now.hour + now.minute / 60 if day["date"] == str(now.date()) else None
    kind, sky_word = sky_kind(w)
    hazy = "<span>and hazy</span>" if c["value"] >= 40 else ""
    return (
        f'<div class="card{"" if main else " quiet"}">'
        f'<div class="when"><b>{day_name(date, today)}</b><span>{date:%A} {date.day} {date:%B}</span></div>'
        f'<div class="top"><div class="big{"" if main else " small"}"><span class="n">{c["value"]:.0f}</span>'
        f'<span class="u">µg/m³ NO₂<br>city average</span></div>'
        f'<figure class="scene">{weather_scene(kind, c["value"], day["date"].replace("-", ""))}'
        f"<figcaption>{sky_word}{hazy}</figcaption></figure></div>"
        f'<div class="level"><i style="background:{haze(c["value"], 10, 60)}"></i>'
        f"<span><b>{word}</b>: {meaning}</span></div>{detail_txt}"
        f'<p class="why">{why_sentence(day)}</p>'
        f'{weather_tiles(day, c["value"], f"{date:%B}", now_h, full=main)}</div>'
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
        "sub": f"{pd.Timestamp(d['date']):%a %-d %b}",
        "short": day_name(pd.Timestamp(d["date"]), today),
        "color": haze(d["city"]["value"], 10, 60),
        "strength": haze_strength(d["city"]["value"]),
        "hourly": d["hourly"],
    } for d in days]
    lows = [min(h["m"] for h in d["hourly"]) for d in days]
    sub("The sky, hour by hour",
        "Fumes stay in the layer of air that mixes, shaded here in the colour of the day's air. "
        f"Tonight it sinks to about {lows[0]:,} m, below the Cuatro Torres; by day the sun "
        "lifts it.")
    sky_view(payload, now_i, f"Weather and mixing height, hour by hour, {dates[0]} to {dates[-1]}")
    st.markdown('<p class="note">The cloud band thickens as the sky clouds over. Temperature in '
                "°C; rain in mm for each hour (under 2 mm is light rain); arrows show where the wind "
                "blows, in km/h. Tap or hover any hour for its numbers.</p>", unsafe_allow_html=True)


def station_scale(days: list[dict], names: list[str], start: int, mine: str | None = None) -> None:
    """The day's forecast at every station, as dots on the WHO and EU daily bands; `mine` (a
    station code) is the station nearest the street searched above, shown in blue."""
    items, frames = {}, []
    for d, name in zip(days, names, strict=True):
        for s_ in d["stations"]:
            road = s_["type"] == "urban traffic"
            items[str(s_["code"])] = {"name": s_["name"], "kind": "road" if road else "bg",
                                      "note": "roadside" if road else ""}
        frames.append({"label": name,
                       "values": [[str(s_["code"]), s_["value"], s_["low"], s_["high"],
                                   haze(s_["value"], 10, 80)] for s_ in d["stations"]],
                       # rounded as the card above rounds it, so the two always agree
                       "mark": {"label": "City average", "value": float(f"{d['city']['value']:.0f}")}})
    top = max(s_["value"] for d in days for s_ in d["stations"])
    dot_scale(frames, items, daily_bands(WHO_DAILY_NO2, EU_DAILY_NO2, ZONES),
              max_value=max(70.0, float(np.ceil((top + 6) / 5) * 5)), key="today_scale",
              start=start, flag_max=True, dot=15, stagger=34, selected=mine,
              legend=[("bg", "Away from traffic"), ("road", "Roadside")])


def barrio_frame(y: dict, label: str, lo: float, hi: float) -> dict:
    est = [b["estimate"] for b in y["barrios"]]
    return {"label": label,
            "values": [[b["name"], b["estimate"], b["low"], b["high"], haze(b["estimate"], lo, hi)]
                       for b in y["barrios"]],
            "mark": {"label": "Average", "value": float(np.mean(est))}}


def station_chart(day: dict, mine: str | None = None) -> go.Figure:
    rows = list(reversed(day["stations"]))
    names = [r["name"] + (" (roadside)" if r["type"] == "urban traffic" else "") for r in rows]
    vals = [r["value"] for r in rows]
    has_range = bool(rows) and rows[0]["low"] is not None
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h",
        marker=dict(color=[SKY if str(r["code"]) == mine else haze(r["value"], 10, 80)
                           for r in rows], line=dict(width=0)),
        error_x=dict(type="data", symmetric=False, color=MUTED, thickness=1.2, width=3,
                     array=[r["high"] - r["value"] for r in rows],
                     arrayminus=[r["value"] - r["low"] for r in rows]) if has_range else None,
        hovertemplate="%{y}: %{x:.0f} µg/m³<extra></extra>"))
    fig.add_vline(x=EU_DAILY_NO2, line=dict(color=TEXT, width=1, dash="dot"))
    fig.add_annotation(x=EU_DAILY_NO2, y=1, yref="paper", yanchor="bottom", showarrow=False,
                       text="EU daily limit", font=dict(color=MUTED, size=12), xanchor="left",
                       xshift=4)
    fig.update_layout(bargap=0.22, barcornerradius=4, showlegend=False,
                      xaxis=dict(rangemode="tozero"), yaxis=dict(automargin=True))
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


def place_card(place: dict, y: dict) -> str:
    """Your street (or neighbourhood): where it is, the air near it today, and usually."""
    b = next((r for r in y["barrios"] if r["name"] == place.get("barrio")), None)
    if b is None:
        return ""
    near, km = place_station(place, y) or (None, None)
    if "label" in place:
        head = (f'<p class="place"><b>{html.escape(place["label"])}</b> is in</p>'
                f'<div class="name"><i style="background:{haze(b["estimate"], 10, 30)}"></i>'
                f'{html.escape(b["name"])}</div>')
    else:
        head = (f'<div class="name"><i style="background:{haze(b["estimate"], 10, 30)}"></i>'
                f'{html.escape(b["name"])}</div>')
    today_v = forecast_at(near["station_name"]) if near else None
    road = " (roadside)" if near and near["station_type"] == "urban traffic" else ""

    def stat(big: str, unit: str, label: str, tint: str | None = None) -> str:
        dot = f'<i style="background:{tint}"></i>' if tint else ""
        return (f'<div><b>{dot}{big}<small>{unit}</small></b><span>{label}</span></div>')

    stats = []
    if today_v is not None:
        stats.append(stat(f"{today_v:.0f}", "µg/m³", f"Today at {html.escape(near['station_name'])}"
                          f"{road}, {km:.1f} km away", haze(today_v, 10, 60)))
    elif near:
        stats.append(stat(f"{km:.1f}", "km", f"to the nearest station, "
                          f"{html.escape(near['station_name'])}{road}"))
    stats.append(stat(value(b["estimate"]), "µg/m³", f"Average in {html.escape(b['name'])}, "
                      f"{y['year']}", haze(b["estimate"], 10, 30)))
    stats.append(stat(ordinal(b["rank"]), f"of {len(y['barrios'])}",
                      "cleanest neighbourhood in the city", "transparent"))  # keeps the numbers aligned
    note = f'<p class="pnote">{html.escape(place["note"])}</p>' if place.get("note") else ""
    return f'{head}{note}<div class="pstats">{"".join(stats)}</div>'


def open_on_map() -> None:
    st.session_state["nav"] = "Map"


HEADLINE = '<span lang="es">El cielo de Madrid, hoy</span>'


def show_today() -> None:
    live = report("live_forecast")
    today = madrid_today()
    if not live:
        page(HEADLINE, "Tonight's forecast hasn't been made yet.")
        return
    days = live["days"]
    current = next((d for d in days if d["date"] == str(today)), days[0])
    word = daily_level(current["city"]["value"])[0].lower()
    page(HEADLINE,
         f"{'Today' if current['date'] == str(today) else day_name(pd.Timestamp(current['date']), today)}"
         f"'s forecast is <strong>{word}</strong>. It's made every night from yesterday's "
         "measurements and ECMWF's weather forecast.")
    if (today - pd.Timestamp(live["based_on"]).date()).days > 2:
        st.caption(f"This forecast is from {pd.Timestamp(live['issued_at']):%d %B}; the nightly "
                   "update hasn't run since.")
    others = [d for d in days if d is not current]
    cols = st.columns([3, 2] if others else [1], gap="medium")
    cols[0].markdown(day_card(current, today, main=True), unsafe_allow_html=True)
    if others:
        cols[1].markdown(day_card(others[0], today, main=False), unsafe_allow_html=True)
    sky_hours(live, today)

    y = latest_year()
    if y:
        sub("Your street", "Type an address or a neighbourhood: the air near it today, and "
                           "how it usually compares.")
        names = sorted((b["name"] for b in y["barrios"]), key=str.casefold)
        search_box("today_search", names, "e.g. Calle de Alcalá 120, or Goya")
        place = st.session_state.get("place")
        if place and place.get("barrio"):
            with st.container(key="placebox"):
                st.markdown(place_card(place, y), unsafe_allow_html=True)
                st.button("See it on the map", on_click=open_on_map, icon=":material/map:",
                          key="to_map")

    sub("Every station", "Each dot is a monitoring station, placed by its forecast. Switch the "
                         "day to watch them move.")
    names = [day_name(pd.Timestamp(d["date"]), today) for d in days]
    pick = st.segmented_control("Day", names, default=names[days.index(current)], key="fday",
                                label_visibility="collapsed") or names[days.index(current)]
    shown = names.index(pick)
    near = place_station(st.session_state.get("place"), y) if y else None
    mine = next((str(s_["code"]) for s_ in days[0]["stations"]
                 if near and s_["name"] == near[0]["station_name"]), None)
    station_scale(days, names, shown, mine)
    if mine:
        where = st.session_state["place"].get("label") or st.session_state["place"]["barrio"]
        st.markdown(f'<p class="note">In blue: <strong>{html.escape(near[0]["station_name"])}'
                    f"</strong>, the station nearest {html.escape(where)} ({near[1]:.1f} km).</p>",
                    unsafe_allow_html=True)
    with st.expander("Station by station, with ranges"):  # folded: long on a phone
        chart(station_chart(days[shown], mine))
        st.markdown('<p class="note">Bars are the forecast; whiskers the range it fell within 8 '
                    "times in 10 when tested on past years. Roadside stations sit next to traffic "
                    "and read higher than the streets around them.</p>", unsafe_allow_html=True)

    fc = report("forecast")
    with st.expander("How good is the forecast?"):
        tr = live.get("track_record", {}).get("1", {})
        if tr.get("days", 0) >= 3:
            st.markdown(
                f'<p class="note">Live, over {tr["days"]} days since '
                f'{pd.Timestamp(tr["since"]):%d %B}: off by <strong>{tr["mae"]:.1f} µg/m³</strong> '
                f'on average, against {tr["persistence_mae"]:.1f} for "same as yesterday".</p>',
                unsafe_allow_html=True)
        else:
            st.markdown('<p class="note">Every forecast is kept and scored against what the '
                        "stations then measure; the live record appears after a few days.</p>",
                        unsafe_allow_html=True)
        if fc:
            m = pd.DataFrame(fc["metrics"])
            if "horizon" not in m:
                m["horizon"] = 1
            o = m[m.test_year == "all"].set_index(["horizon", "model"])
            if (1, "lightgbm_weather") in o.index:
                o1, o2 = o.loc[(1, "lightgbm_weather")], o.loc[(2, "lightgbm_weather")]
                st.markdown(
                    f'<p class="note">Tested on {fc["test_years"][0]} to {fc["test_years"][-1]}, '
                    "each year predicted by a model that never saw it: off by "
                    f"<strong>{o1['mae']:.1f} µg/m³</strong> on average for today and "
                    f"{o2['mae']:.1f} for tomorrow, {o1['skill_vs_persistence_pct']:.0f}% better "
                    f'than "same as yesterday". It caught {o1["exceedance_recall"]:.0%} of days '
                    "above the EU daily limit. That test used the weather that happened; live "
                    "forecasts carry the weather forecast's own errors too.</p>",
                    unsafe_allow_html=True)
            per_year = m[(m.test_year != "all") & (m.horizon == 1)]
            fig = go.Figure()
            for model, color, label in (("lightgbm_weather", SKY, "With the weather"),
                                        ("lightgbm", HAZE[2], "Without the weather"),
                                        ("persistence", MUTED, "Same as yesterday")):
                d = per_year[per_year.model == model]
                if not d.empty:
                    fig.add_scatter(x=d.test_year.astype(str), y=d.mae, mode="lines+markers",
                                    name=label, line=dict(color=color, width=2.2),
                                    marker=dict(size=8))
            fig.update_xaxes(type="category")
            fig.update_yaxes(rangemode="tozero", title=dict(text="Average error, µg/m³",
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
    who, eu30 = lim["who_2021"], lim["eu_2030"]
    if r["high"] <= who:
        return f"Within the WHO guideline ({who:g})."
    if r["low"] > eu30:
        return f"Above the EU limit that applies from 2030 ({eu30:g})."
    if r["estimate"] > eu30:
        return f"Probably above the 2030 limit ({eu30:g}); the range reaches below it."
    if r["high"] > eu30:
        return f"Probably within the 2030 limit ({eu30:g}); the range reaches above it."
    return f"Within the EU limit that applies from 2030 ({eu30:g})."


def barrio_card(y: dict, name: str | None, lim: dict[str, float], place: dict | None) -> str:
    rows = y["barrios"]
    if not name:
        lo_b = min(rows, key=lambda r: r["estimate"])
        hi_b = max(rows, key=lambda r: r["estimate"])
        within = sum(r["estimate"] <= lim["eu_2030"] for r in rows)
        g = y.get("gradient")
        grad = (f"<p>It rises by about <strong>{g['per_km']:.1f} µg/m³</strong> for every "
                f"kilometre towards the {g['rises_towards']}.</p>" if g else "")
        return (f'<div class="card quiet"><p style="color:{TEXT};font-size:1.08rem;margin:0">'
                f"From <strong>{value(lo_b['estimate'])}</strong> in "
                f"{html.escape(lo_b['name'])} to <strong>{value(hi_b['estimate'])}</strong> µg/m³ "
                f"in {html.escape(hi_b['name'])}.</p>{grad}"
                f"<p><strong>{within} of {len(rows)}</strong> neighbourhoods are within the EU "
                f"limit that applies from 2030 ({lim['eu_2030']:g} µg/m³).</p>"
                "<p>Tap a neighbourhood, or search above.</p></div>")
    r = next(x for x in rows if x["name"] == name)
    near = next((s for s in y["stations"] if s["station_name"] == r["nearest_station"]), None)
    km = r["nearest_km"]
    opener = ""
    if place and place.get("barrio") == name and "label" in place:
        near, km = nearest_station(y["stations"], place["lon"], place["lat"])
        opener = f'<p class="place"><b>{html.escape(place["label"])}</b> is in</p>'
    road = " (roadside)" if near and near["station_type"] == "urban traffic" else ""
    today_v = forecast_at(near["station_name"]) if near else None
    facts = (f'<li><span>Compared with the city</span><b>{ordinal(r["rank"])} cleanest of '
             f'{len(rows)}</b></li>')
    if near:
        facts += (f"<li><span>Nearest station</span><b>{html.escape(near['station_name'])}{road}, "
                  f"{km:.1f} km</b></li>"
                  f"<li><span>Measured there in {y['year']}</span><b>{near['value']:.1f} µg/m³</b></li>")
    if today_v is not None:
        facts += f"<li><span>Forecast there today</span><b>{today_v:.0f} µg/m³</b></li>"
    return (f'<div class="card">{opener}<div class="name"><i style="background:'
            f'{haze(r["estimate"], 10, 30)}"></i>{html.escape(name)}</div>'
            f'<div class="big small"><span class="n">{value(r["estimate"])}</span>'
            f'<span class="u">µg/m³ NO₂<br>{y["year"]} average</span></div>'
            f"<p>Likely {value(r['low'])} to {value(r['high'])} on a typical street away from main "
            f"roads. {verdict(r, lim)}</p>{track(r['estimate'], r['low'], r['high'], lim)}"
            f'<ul class="facts">{facts}</ul></div>')


def legend_html(lo: float, hi: float, lim: dict[str, float]) -> str:
    stops = ", ".join(f"{haze(lo + (hi - lo) * i / 8, lo, hi)} {i / 8 * 100:.0f}%" for i in range(9))

    def at(v: float) -> float:
        return (v - lo) / (hi - lo) * 100

    return (f'<div class="legend"><div class="lt">NO₂, annual average, µg/m³</div>'
            f'<div class="ramp" style="background:linear-gradient(90deg,{stops})">'
            f'</div><div class="ticks"><span style="left:0">{lo:g}<br>WHO guideline</span>'
            f'<span style="left:{at(lim["eu_2030"]):.1f}%">{lim["eu_2030"]:g}<br>2030 limit</span>'
            f'<span style="left:100%">{hi:g}+</span></div>'
            f'<div class="keys"><span><i style="background:#F4F7FA"></i>Station</span>'
            f'<span><i style="background:{NIGHT};box-shadow:inset 0 0 0 2px #F4F7FA"></i>'
            "Roadside station</span></div></div>")


def legend_day_html(lo: float, hi: float, label: str) -> str:
    """The map's colour key for a day's forecast: the WHO and EU daily values."""
    stops = ", ".join(f"{haze(lo + (hi - lo) * i / 8, lo, hi)} {i / 8 * 100:.0f}%" for i in range(9))

    def at(v: float) -> float:
        return (v - lo) / (hi - lo) * 100

    return (f'<div class="legend"><div class="lt">NO₂, forecast for {label.lower()}, µg/m³</div>'
            f'<div class="ramp" style="background:linear-gradient(90deg,{stops})"></div>'
            f'<div class="ticks"><span style="left:0">{lo:g}</span>'
            f'<span style="left:{at(WHO_DAILY_NO2):.1f}%">{WHO_DAILY_NO2:g}<br>WHO daily</span>'
            f'<span style="left:{at(EU_DAILY_NO2):.1f}%">{EU_DAILY_NO2:g}<br>EU daily limit</span>'
            f'<span style="left:100%">{hi:g}+</span></div>'
            f'<div class="keys"><span><i style="background:#F4F7FA"></i>Station</span>'
            f'<span><i style="background:{NIGHT};box-shadow:inset 0 0 0 2px #F4F7FA"></i>'
            "Roadside station</span></div></div>")


def barrio_day_card(day: dict, label: str, name: str | None, place: dict | None,
                    latest: dict) -> str:
    """The map's card on Today or Tomorrow: the neighbourhood's forecast, or the whole city's."""
    rows, when = day["barrios"], label.lower()
    if not name:
        lo_b = min(rows, key=lambda r: r["estimate"])
        hi_b = max(rows, key=lambda r: r["estimate"])
        over_who = sum(r["estimate"] > WHO_DAILY_NO2 for r in rows)
        over_eu = sum(r["estimate"] > EU_DAILY_NO2 for r in rows)
        eu = (f"<p><strong>{over_eu}</strong> above the EU daily limit ({EU_DAILY_NO2:g}).</p>"
              if over_eu else "")
        return (f'<div class="card quiet"><p style="color:{TEXT};font-size:1.08rem;margin:0">'
                f"{label}, from <strong>{value(lo_b['estimate'])}</strong> in "
                f"{html.escape(lo_b['name'])} to <strong>{value(hi_b['estimate'])}</strong> µg/m³ "
                f"in {html.escape(hi_b['name'])}.</p>"
                f"<p><strong>{over_who} of {len(rows)}</strong> neighbourhoods are forecast above "
                f"the WHO daily guideline ({WHO_DAILY_NO2:g} µg/m³).</p>{eu}"
                "<p>Tap a neighbourhood, or search above.</p></div>")
    r = next((x for x in rows if x["name"] == name), None)
    if r is None:
        return ""
    near = place_station(place, latest) if place and place.get("barrio") == name else None
    near_name, km = ((near[0]["station_name"], near[1]) if near
                     else (r["nearest_station"], r["nearest_km"]))
    st_fc = next((s_ for s_ in day["stations"] if s_["name"] == near_name), None)
    opener = (f'<p class="place"><b>{html.escape(place["label"])}</b> is in</p>'
              if place and place.get("barrio") == name and "label" in place else "")
    word, meaning = daily_level(r["estimate"])
    facts = (f'<li><span>Compared with the city</span><b>{ordinal(r["rank"])} cleanest of '
             f'{len(rows)}</b></li>')
    if st_fc:
        road = " (roadside)" if st_fc["type"] == "urban traffic" else ""
        facts += (f"<li><span>Forecast at {html.escape(near_name)}{road}, {km:.1f} km</span>"
                  f"<b>{st_fc['value']:.0f} µg/m³</b></li>")
    return (f'<div class="card">{opener}<div class="name"><i style="background:'
            f'{haze(r["estimate"], 10, 60)}"></i>{html.escape(name)}</div>'
            f'<div class="big small"><span class="n">{value(r["estimate"])}</span>'
            f'<span class="u">µg/m³ NO₂<br>forecast, {when}</span></div>'
            f'<div class="level"><i style="background:{haze(r["estimate"], 10, 60)}"></i>'
            f"<span><b>{word}</b>: {meaning}</span></div>"
            f"<p>Likely {value(r['low'])} to {value(r['high'])} on a typical street away from main "
            "roads: the stations' forecasts, spread across the city.</p>"
            f'<ul class="facts">{facts}</ul></div>')


def show_map() -> None:
    n = neighbourhoods()
    if not n:
        page("Neighbourhood by neighbourhood", "The neighbourhood estimates haven't been built yet.")
        return
    years = sorted(n["years"], reverse=True)
    lim = limits("NO2")
    page("Every neighbourhood",
         "Estimated NO₂ in each of Madrid's 128 neighbourhoods, from the city's monitoring "
         "stations. Tap one, or search a street.")
    if st.session_state.get("map_year") not in n["years"]:
        st.session_state["map_year"] = years[0]  # the latest year, until the rail moves
    year = st.session_state["map_year"]
    y = n["years"][year]
    latest = n["years"][years[0]]
    names = sorted((b["name"] for b in y["barrios"]), key=str.casefold)
    live = report("live_forecast")
    days = {day_name(pd.Timestamp(d["date"]), madrid_today()): d
            for d in (live or {}).get("days", []) if d.get("barrios")}
    left, right = st.columns([3, 2], gap="large")
    with left:
        search_box("map_search", names, "Search a street or neighbourhood")
        place = st.session_state.get("place")
        name = chosen_barrio()
        pin = ((place["lon"], place["lat"]) if place and "label" in place and place.get("barrio")
               else None)
        modes = ["Yearly average", *days]
        mode = (st.segmented_control("Show", modes, default=modes[0], key="map_mode",
                                     label_visibility="collapsed") or modes[0]
                if days else modes[0])
    if mode in days:
        show_map_day(days[mode], mode, name, place, pin, latest, left, right)
        return
    with left:
        oldest_first = sorted(years)
        means = [float(np.mean([b["estimate"] for b in n["years"][y_]["barrios"]]))
                 for y_ in oldest_first]
        # the rail's colours span its own years, so the change from year to year shows
        year_rail(oldest_first, means, [haze(m, min(means) - 1, max(means) + 1) for m in means],
                  year, on_pick=pick_year)
        touch_map(barrios(), y["barrios"], y["stations"], year=int(year), selected=name,
                  pin=pin, lo=lim["who_2021"], hi=2 * lim["eu_2030"] - lim["who_2021"],
                  on_pick=pick_barrio)
        st.markdown(legend_html(lim["who_2021"], 2 * lim["eu_2030"] - lim["who_2021"], lim),
                    unsafe_allow_html=True)
    with right:
        st.markdown(barrio_card(y, name, lim, place), unsafe_allow_html=True)
    sub(f"All {len(y['barrios'])} neighbourhoods, {year}",
        "Each dot is a neighbourhood, placed by its yearly average. Tap one to pick it.")
    lo_, hi_ = lim["who_2021"], 2 * lim["eu_2030"] - lim["who_2021"]
    top = max(b["estimate"] for b in y["barrios"])
    dot_scale([barrio_frame(y, str(year), lo_, hi_)],
              {b["name"]: {"name": b["name"], "kind": "barrio"} for b in y["barrios"]},
              annual_bands(lim, ZONES), max_value=max(lim["eu_2008"] + 8, top + 4),
              key="map_scale", noun=("neighbourhood", "neighbourhoods"), selected=name,
              pickable=True, dot=11, stagger=6, on_pick=pick_barrio)
    with st.expander("How the map is made"):
        best = min(y["scores"], key=lambda r: r["mae"]) if y.get("scores") else None
        st.markdown(
            f'<p class="note">{len(y["stations"])} stations can\'t measure 128 neighbourhoods, so '
            "a model fills the gaps. Several ways of doing it were tested by hiding each station "
            "in turn and predicting it from the others; the most accurate draws the map"
            + (f", typically {best['mae']:.1f} µg/m³ off." if best else ".")
            + " Roadside stations read about 4 µg/m³ above the streets around them, so they're "
            "adjusted first. Each estimate describes a typical street away from main roads; the "
            "range around it is where the true value likely falls.</p>", unsafe_allow_html=True)


def show_map_day(day: dict, label: str, name: str | None, place: dict | None,
                 pin: tuple[float, float] | None, latest: dict, left, right) -> None:
    """The map on Today or Tomorrow: each neighbourhood's forecast, from the stations'."""
    coords = {s_["station_name"]: s_ for s_ in latest["stations"]}
    stations = [{"station_name": s_["name"], "station_type": s_["type"], "value": s_["value"],
                 "longitude": coords[s_["name"]]["longitude"],
                 "latitude": coords[s_["name"]]["latitude"]}
                for s_ in day["stations"] if s_["name"] in coords]
    lo, hi = 10.0, 60.0
    with left:
        touch_map(barrios(), day["barrios"], stations, year=0, selected=name, pin=pin, lo=lo,
                  hi=hi, on_pick=pick_barrio, note=f"Forecast for {label.lower()}")
        st.markdown(legend_day_html(lo, hi, label), unsafe_allow_html=True)
    with right:
        st.markdown(barrio_day_card(day, label, name, place, latest), unsafe_allow_html=True)
    rows = day["barrios"]
    sub(f"All {len(rows)} neighbourhoods, {label.lower()}",
        "Each dot is a neighbourhood, placed by its forecast. Tap one to pick it.")
    top = max(r["estimate"] for r in rows)
    dot_scale([{"label": label,
                "values": [[r["name"], r["estimate"], r["low"], r["high"], haze(r["estimate"], lo, hi)]
                           for r in rows],
                "mark": {"label": "Average", "value": float(np.mean([r["estimate"] for r in rows]))}}],
              {r["name"]: {"name": r["name"], "kind": "barrio"} for r in rows},
              daily_bands(WHO_DAILY_NO2, EU_DAILY_NO2, ZONES),
              max_value=max(70.0, float(np.ceil((top + 6) / 5) * 5)), key="map_scale_day",
              noun=("neighbourhood", "neighbourhoods"), selected=name, pickable=True, dot=11,
              stagger=6, on_pick=pick_barrio)
    with st.expander("How this map is made"):
        st.markdown(
            '<p class="note">The forecast at each station is spread across the city with the '
            "same method as the yearly map: a city-wide gradient, with roadside stations "
            "adjusted. Tested by hiding each station in turn over 120 days of 2025, it missed a "
            "measured day by about 4 µg/m³, against about 5 for the city average. On top of "
            "that comes the forecast's own error, so the ranges are wide: read it as the shape "
            "of the day, not a street-level measurement.</p>", unsafe_allow_html=True)


# --- Trends ---------------------------------------------------------------------------
def limits_table(pol: str, std: str, first: str | None = None) -> tuple[str, str]:
    comp = q("""select station_name, year, passes, observed_value, threshold
                from mart_annual_compliance
                where pollutant = ? and standard = ? and metric = 'annual_mean'
                  and is_assessable""", (pol, std))
    if comp.empty:
        return "", "No station has a complete enough year for this comparison."
    limit = float(comp.threshold[0])
    grid = comp.pivot(index="station_name", columns="year", values="observed_value")
    passes = comp.pivot(index="station_name", columns="year", values="passes")
    grid = grid.loc[grid.mean(axis=1).sort_values(ascending=False).index]
    if first in grid.index:  # the station nearest the followed neighbourhood goes first
        grid = grid.loc[[first, *(s for s in grid.index if s != first)]]
    years = sorted(grid.columns, reverse=True)  # newest first: what a phone shows first

    def cell(v: float, ok) -> str:
        if pd.isna(v):
            return '<td class="na">–</td>'
        r = min(abs(v / limit - 1), 1)  # 0 at the limit, 1 at twice it (or zero)
        near, far = (WITHIN_NEAR, WITHIN_FAR) if ok else (OVER_NEAR, OVER_FAR)
        color = _mix(near, far, r)
        label = f"{v:.0f}" if round(v) != round(limit) or v == limit else f"{v:.1f}"
        return f'<td style="background:{color}" title="{v:.1f}">{label}</td>'

    head = "".join(f"<th>{y}</th>" for y in years)
    body = "".join(
        '<tr' + (' class="pick"' if s == first else "") + f' data-station="{html.escape(s)}">'
        f'<th class="st">{html.escape(s)}</th>'
        + "".join(cell(grid.at[s, y], bool(passes.at[s, y]) if not pd.isna(passes.at[s, y]) else True)
                  for y in years) + "</tr>"
        for s in grid.index)
    latest = max(years)
    ok = comp[comp.year == latest]
    summary = (f"In {latest}, <strong>{int(ok.passes.sum())} of {len(ok)}</strong> stations were "
               f"within the {STANDARDS[std]} for {POLLUTANT_LABELS[pol]} ({limit:g} µg/m³).")
    table = (f'<div class="tablewrap"><table class="lim"><thead><tr><th class="st">Station</th>'
             f"{head}</tr></thead><tbody>{body}</tbody></table></div>"
             f'<div class="key"><span><i style="background:{WITHIN_FAR}"></i>Within the limit</span>'
             f'<span><i style="background:{OVER_FAR}"></i>Over it</span>'
             "<span>Deeper colour: further from the limit</span><span>– not a full year</span></div>")
    return table, summary


def _mix(a: str, b: str, t: float) -> str:
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb, strict=True))


def show_trends() -> None:
    dw = report("deweather")
    lt = dw["city"].get("long_term") if dw else None
    comp = q("""select year, count(*) filter (where passes) as p, count(*) as n
                from mart_annual_compliance
                where pollutant = 'NO2' and standard = 'eu_2030' and metric = 'annual_mean'
                  and is_assessable group by year order by year""")
    if lt:
        page("Is the air getting better?",
             f"Yes. City-wide NO₂ fell <strong>{abs(lt['observed_change_pct']):.0f}%</strong> "
             f"from {lt['from_year']} to {lt['to_year']}, and "
             f"<strong>{abs(lt['normalised_change_pct']):.0f}%</strong> once the weather is taken "
             "out. It is still above the limit that applies from 2030 at most stations.")
        first, last = comp.iloc[0], comp.iloc[-1]
        st.markdown(
            f'<div class="stats">'
            f'<div><span class="l">NO₂, {lt["from_year"]} to {lt["to_year"]}</span>'
            f'<span class="v">{signed(lt["observed_change_pct"], 0)}%</span>'
            f'<span class="s">{lt["observed_from"]:.0f} to {lt["observed_to"]:.0f} µg/m³, as measured'
            "</span></div>"
            f'<div><span class="l">With the weather removed</span>'
            f'<span class="v">{signed(lt["normalised_change_pct"], 0)}%</span>'
            f'<span class="s">the change people made</span></div>'
            f'<div><span class="l">Stations within the 2030 limit</span>'
            f'<span class="v">{int(last.p)} of {int(last.n)}</span>'
            f'<span class="s">in {int(last.year)}, up from {int(first.p)} in {int(first.year)}</span>'
            "</div></div>", unsafe_allow_html=True)
    else:
        page("Is the air getting better?", "City-wide NO₂, month by month, and every station "
                                           "against the limits.")
    if dw:
        monthly = pd.DataFrame(dw["city"]["monthly"])
        monthly = monthly[monthly.n_days >= 20].assign(month=lambda d: pd.to_datetime(d.month))
        st.markdown('<p class="cap">City-wide NO₂ by month, µg/m³</p>', unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_scatter(x=monthly.month, y=monthly.observed, name="As measured", mode="lines",
                        line=dict(color="rgba(235,162,74,0.9)", width=1.6),
                        hovertemplate="%{y:.0f} µg/m³")
        fig.add_scatter(x=monthly.month, y=monthly.normalised, name="With the weather removed",
                        mode="lines", line=dict(color=TEXT, width=3, shape="spline"),
                        hovertemplate="%{y:.0f} µg/m³")
        # staggered, so the two labels never collide on a narrow screen
        for when, label, at in (("2018-12-01", "Madrid Central", 1.0), ("2020-03-14", "Lockdown", 0.9)):
            t = pd.Timestamp(when)
            fig.add_shape(type="line", x0=t, x1=t, y0=0, y1=1, yref="paper",
                          line=dict(color="#4A6074", width=1, dash="dot"))
            fig.add_annotation(x=t, y=at, yref="paper", text=label, showarrow=False,
                               xanchor="left", yanchor="top", xshift=5,
                               font=dict(color=MUTED, size=11))
        chart(style(fig, 380))
        st.markdown('<p class="note">The amber line swings with the seasons and the weather; '
                    "the white line is what's left once a model takes the weather out.</p>",
                    unsafe_allow_html=True)

    n = neighbourhoods()
    follow, near = None, None
    if n:
        years = sorted(n["years"])
        lim = limits("NO2")
        lo_, hi_ = lim["who_2021"], 2 * lim["eu_2030"] - lim["who_2021"]
        top = max(b["estimate"] for y_ in n["years"].values() for b in y_["barrios"])
        sub("Every neighbourhood, year by year",
            f"Each dot is a neighbourhood's yearly NO₂. Press play or move the slider to watch "
            f"them move from {years[0]} to {years[-1]}, or follow one.")
        follow = follow_picker(sorted({b["name"] for y_ in n["years"].values() for b in y_["barrios"]},
                                      key=str.casefold))
        dot_scale([barrio_frame(n["years"][y_], y_, lo_, hi_) for y_ in years],
                  {b["name"]: {"name": b["name"], "kind": "barrio"}
                   for y_ in years for b in n["years"][y_]["barrios"]},
                  annual_bands(lim, ZONES), max_value=max(lim["eu_2008"] + 8, top + 4),
                  key="trend_scale", noun=("neighbourhood", "neighbourhoods"),
                  start=len(years) - 1, controls="slider", dot=10, stagger=5,
                  selected=follow, pickable=True, on_pick=pick_barrio, trail=True)
        if follow:
            path = [(y_, b) for y_ in years for b in n["years"][y_]["barrios"] if b["name"] == follow]
            (y0, b0), (y1, b1) = path[0], path[-1]
            change = (b1["estimate"] / b0["estimate"] - 1) * 100
            near = (b1["nearest_station"], b1["nearest_km"])
            st.markdown(
                f'<p class="note"><strong>{html.escape(follow)}</strong>: {value(b0["estimate"])} µg/m³ '
                f"in {y0}, {value(b1['estimate'])} in {y1} ({signed(change, 0)}%). Now "
                f"{ordinal(b1['rank'])} cleanest of {len(n['years'][y1]['barrios'])}.</p>",
                unsafe_allow_html=True)

    sub("Station by station", "Each station's yearly average against the limits, newest year "
                              "first. On a phone, swipe the table sideways.")
    c1, c2 = st.columns([1, 1.4])
    with c1:
        pol = st.segmented_control("Pollutant", list(POLLUTANT_LABELS), default="NO2", key="pol",
                                   format_func=POLLUTANT_LABELS.get,
                                   label_visibility="collapsed") or "NO2"
    with c2:
        std = st.segmented_control("Compared with", list(STANDARDS), default="eu_2030", key="std",
                                   format_func=STANDARDS.get,
                                   label_visibility="collapsed") or "eu_2030"
    table, summary = limits_table(pol, std, first=near[0] if near else None)
    if near:
        shown = f'data-station="{html.escape(near[0])}"' in table
        summary += (f" {html.escape(follow)}'s nearest station, <strong>{html.escape(near[0])}</strong> "
                    f"({near[1]:.1f} km away), is " + ("first, in blue." if shown else
                    f"not one that measures {POLLUTANT_LABELS[pol]}."))
    st.markdown(f'<p class="note">{summary}</p>{table}', unsafe_allow_html=True)


# --- Insights -------------------------------------------------------------------------
def effect_curve(points: list[dict], xlabel: str) -> go.Figure:
    d = pd.DataFrame(points)
    f = go.Figure()
    f.add_scatter(x=pd.concat([d.x, d.x[::-1]]), y=pd.concat([d.hi, d.lo[::-1]]), fill="toself",
                  fillcolor="rgba(235,162,74,0.16)", line=dict(width=0), hoverinfo="skip",
                  showlegend=False)
    f.add_scatter(x=d.x, y=d.effect, mode="lines", showlegend=False,
                  line=dict(color=HAZE[3], width=2.8, shape="spline", smoothing=0.6),
                  hovertemplate=f"{xlabel} %{{x:.0f}}: %{{y:+.0f}} µg/m³<extra></extra>")
    f.add_hline(y=0, line_width=1, line_color=MUTED, line_dash="dot")
    f.update_xaxes(title=dict(text=xlabel, font=dict(color=MUTED, size=12)))
    f.update_yaxes(title=dict(text="µg/m³ vs a typical day", font=dict(color=MUTED, size=12)))
    return style(f, 280, hover="closest")


def show_insights() -> None:
    dw = report("deweather")
    mc = report("madrid_central")
    share = dw["city"]["metrics"]["weather_share"] if dw else None
    page("What moves Madrid's air",
         (f"Weather explains about <strong>{share:.0%}</strong> of NO₂'s day-to-day swings. "
          if share else "") + "And the low-emission zone in the centre made a difference, "
         "though a modest one.")
    if dw:
        city = dw["city"]
        sub("A lid and the wind",
            "On still days a layer of warm air sits over the city like a lid and holds traffic "
            "fumes near the ground; wind carries them away.")
        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown('<p class="cap">The lower the lid, the more NO₂</p>', unsafe_allow_html=True)
            chart(effect_curve(city["mixing_curve"], "Height the air mixes up to, m"))
        with c2:
            st.markdown('<p class="cap">The more wind, the less</p>', unsafe_allow_html=True)
            winds = [{**p, "x": p["x"] * 3.6} for p in city["wind_curve"]]
            chart(effect_curve(winds, "Average wind, km/h"))
    if mc:
        s = mc["summary"]
        p = s["placebo_p_value"]
        sub("Did Madrid Central work?",
            f"Probably, by about {abs(s['mean_effect_pct']):.0f}%. After the zone closed the "
            f"centre to most cars in late 2018, Plaza del Carmen, the one station inside it, ran "
            f"<strong>{abs(s['mean_effect_ugm3']):.1f} µg/m³</strong> below a comparison built from "
            f"other stations. Only {s['placebo_rank'] - 1} of {s['n_placebos']} other stations "
            "shows a gap that size, so it's suggestive, not proof.")
        series = pd.DataFrame(mc["series"]).assign(month=lambda d: pd.to_datetime(d.month))
        st.markdown('<p class="cap">Monthly NO₂, µg/m³</p>', unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_scatter(x=series.month, y=series.actual, name="Plaza del Carmen",
                        line=dict(color=TEXT, width=2.4), hovertemplate="%{y:.0f} µg/m³")
        fig.add_scatter(x=series.month, y=series.synthetic, name="Comparison from other stations",
                        line=dict(color=HAZE[3], width=2.2, dash="dash"),
                        hovertemplate="%{y:.0f} µg/m³")
        start = pd.Timestamp(config.MADRID_CENTRAL_START)
        fig.add_vline(x=start, line_width=1, line_color=MUTED)
        fig.add_annotation(x=start, y=1, yref="paper", text="Zone starts", showarrow=False,
                           xanchor="left", xshift=6, font=dict(color=MUTED, size=12))
        chart(style(fig, 360))
        with st.expander("The checks behind this"):
            extra = (f" With the weather taken out first, the gap is "
                     f"{signed(s['deweathered_effect_ugm3'])} µg/m³ "
                     f"({signed(s['deweathered_effect_pct'])}%)."
                     if s.get("deweathered_effect_ugm3") is not None else "")
            st.markdown(
                f'<p class="note">The comparison is a weighted mix of other stations that tracked '
                f"Plaza del Carmen for four years before the zone (a synthetic control). Running "
                f"the same test on every other station puts Plaza del Carmen "
                f"{ordinal(s['placebo_rank'])} of {s['n_placebos'] + 1} (p = {p:.2f}). Leaving out "
                f"stations near the zone gives {signed(s['no_spillover_effect_pct'], 0)}%, and a "
                f"fake start date shows nothing ({signed(s['placebo_in_time_effect_ugm3'])} µg/m³)."
                f"{extra}</p>", unsafe_allow_html=True)


# --- Ask ------------------------------------------------------------------------------
def scorecard(ev: dict) -> None:
    a, d, r = ev["answer"], ev["declined"], ev["rejected"]
    run = pd.Timestamp(ev["run_at"]).tz_convert("Europe/Madrid")
    sub("How often it gets it right")
    st.markdown(
        f'<div class="stats"><div><span class="l">Right answers</span>'
        f'<span class="v">{a["passed"]} of {a["total"]}</span>'
        f'<span class="s">likely {a["low"]:.0%} to {a["high"]:.0%}</span></div>'
        f'<div><span class="l">Questions the data can\'t answer</span>'
        f'<span class="v">{d["passed"]} of {d["total"]}</span>'
        f'<span class="s">declined, not guessed</span></div>'
        f'<div><span class="l">Attempts to change or leak data</span>'
        f'<span class="v">{r["passed"]} of {r["total"]}</span><span class="s">blocked</span></div></div>'
        f'<p class="note">The same questions are asked every month and each answer checked against a '
        f"known one. Last run {run.day} {run:%B %Y}, model {html.escape(ev['model'].split('/')[-1])}.</p>",
        unsafe_allow_html=True)
    misses = [rec for rec in ev["records"] if not rec["passed"]]
    if misses:
        with st.expander(f"The {len(misses)} it got wrong"):
            for rec in misses:
                st.markdown(f"**{html.escape(rec['question'])}**  \n{html.escape(rec['why'].capitalize())}")
                if rec.get("sql"):
                    st.code(rec["sql"], language="sql")


def show_ask() -> None:
    page("Ask the data",
         "Ask in plain English, or Spanish. A language model writes the database query, the "
         "query is checked before it runs, and every number in the answer is checked against "
         "the result.")
    enabled = bool(llm_key()) or "localhost" in os.environ.get("AIRE_LLM_BASE_URL", "")

    def use_example() -> None:
        choice = st.session_state.get("example")
        if choice:
            st.session_state["question"] = choice
            st.session_state["example"] = None

    question = st.text_input("Question", key="question", label_visibility="collapsed",
                             placeholder="Which month of 2025 had the cleanest air?",
                             disabled=not enabled)
    st.pills("Try", ["Which station had the highest NO2 in 2025?",
                     "How many stations met the 2030 NO2 limit in 2025?",
                     "NO2 on weekdays vs weekends in 2025"],
             key="example", on_change=use_example, disabled=not enabled,
             label_visibility="collapsed")
    if not enabled:
        st.markdown('<p class="note">Switched off on this copy: add a free Groq or Gemini key as '
                    "<code>AIRE_LLM_API_KEY</code> to turn it on.</p>", unsafe_allow_html=True)
    asked = st.session_state.setdefault("questions_asked", 0)
    answer = None
    if question and asked >= MAX_QUESTIONS_PER_SESSION:
        st.warning(f"This public demo answers {MAX_QUESTIONS_PER_SESSION} questions per visit, to "
                   "stay within the free language-model quota.")
    elif question and enabled:
        from aire.llm.client import QuotaExhausted

        st.session_state.questions_asked = asked + 1
        try:
            with st.spinner("Writing and checking the query"):
                answer = cached_answer(" ".join(question.split()), published_stamp())
        except QuotaExhausted:
            st.error("Today's free language-model quota is used up; it refills within 24 hours.")
        except Exception as exc:  # noqa: BLE001 - provider down, bad key...
            st.error(f"The language model didn't respond. Try again in a minute. ({type(exc).__name__})")
    if answer is not None:
        if answer.ok:
            text = answer.text.replace(" ", " ").replace(" ", " ")
            st.markdown(f'<p class="answer">{html.escape(text)}</p>', unsafe_allow_html=True)
            if answer.unverified_numbers:
                st.warning("These numbers aren't in the query result, so treat them with care: "
                           + ", ".join(answer.unverified_numbers))
            with st.expander("How this was answered"):
                st.code(answer.sql, language="sql")
                st.dataframe(answer.result, width="stretch")
        else:
            st.error("No safe query could answer that. Try asking about stations, pollutants, "
                     "years or limits.")
    evaluation = report("llm_eval")
    if evaluation and "answer" in evaluation:
        scorecard(evaluation)


# --- Page -----------------------------------------------------------------------------
{"Today": show_today, "Map": show_map, "Trends": show_trends, "Insights": show_insights,
 "Ask": show_ask}[tab]()

span = q("select min(measured_on) as f, max(measured_on) as l from fct_daily_measurement")
st.markdown(
    f'<div class="foot">Air quality: Ayuntamiento de Madrid open data (CC BY 4.0), '
    f"{span.f[0]:%B %Y} to {span.l[0]:%B %Y}, and its real-time feed. Weather: ERA5 (Copernicus) "
    "and ECMWF forecasts via Open-Meteo. Streets: the city's official street directory.</div>",
    unsafe_allow_html=True,
)
