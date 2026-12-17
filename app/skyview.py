"""Madrid's sky, hour by hour: the first page's weather picture (custom component v2).

Forty-eight hours, today and tomorrow, drawn as the sky over the city:

* the sky's colour follows the sun (night, dawn, day, dusk), dimmed by cloud, with the sun
  drawn at its real height above the horizon;
* the shaded layer is the air that mixes (the boundary layer). Traffic fumes stay inside
  it: at night it sinks below the top of the Cuatro Torres (250 m), in the afternoon it
  rises. Its colour is that day's NO₂ forecast;
* the skyline is drawn to the same height scale (Torre de Cristal, 249 m);
* rain falls where it is forecast, and a row of bars underneath gives each hour's rain in mm;
* a bank of cloud just above the rain, as thick as the sky is covered, names each stretch
  (clear, some cloud, cloudy, overcast);
* temperature, wind arrows and the time run underneath;
* tap or hover any hour for its numbers. On a phone the picture swipes sideways like a
  weather app's hourly view, and opens at the current hour.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st
from i18n import T, lang

from aire.skyline import H as SKY_H
from aire.skyline import buildings
from aire.theme import HAIRLINE, MUTED, RAISED, TEXT

# an hour's rain as AEMET names it: under 2 mm, to 15, to 30, above (Spanish needs the feminine)
RAIN_WORDS = {"en": ["Light", "Moderate", "Heavy", "Very heavy"],
              "es": ["débil", "moderada", "fuerte", "muy fuerte"]}
TOWER_UNITS = 71.0   # Torre de Cristal in the skyline drawing...
TOWER_METRES = 249.0  # ...and in reality

CSS = f"""
:host {{ display: block; }}
.scroll {{ overflow-x: auto; overflow-y: hidden; -webkit-overflow-scrolling: touch;
  scrollbar-width: thin; scrollbar-color: {HAIRLINE} transparent; border-radius: 16px;
  border: 1px solid {HAIRLINE}; background: #0B1520; }}
.scroll::-webkit-scrollbar {{ height: 6px; }}
.scroll::-webkit-scrollbar-thumb {{ background: {HAIRLINE}; border-radius: 3px; }}
svg {{ display: block; width: 100%; height: auto; user-select: none;
  -webkit-user-select: none; touch-action: pan-x pan-y; font-family: Archivo, system-ui, sans-serif; }}
.lbl {{ fill: {MUTED}; font-size: 11.5px; }}
.lbl.day {{ fill: {TEXT}; font-size: 13px; font-weight: 600; }}
.lbl.t {{ fill: {TEXT}; font-size: 12px; font-variant-numeric: tabular-nums; }}
.lbl.w {{ font-size: 11px; font-variant-numeric: tabular-nums; }}
.lbl.hr {{ fill: {TEXT}; font-size: 12.5px; font-weight: 600; font-variant-numeric: tabular-nums; }}
.lbl.hr.dim {{ fill: {MUTED}; font-weight: 500; }}
.lbl.c {{ fill: #C3CFD9; font-size: 11px; font-style: italic; }}
.lbl.r {{ fill: #CFE6F8; font-size: 11px; font-weight: 600; font-variant-numeric: tabular-nums; }}
.lbl.lid {{ fill: {TEXT}; font-size: 11.5px; font-weight: 600; paint-order: stroke;
  stroke: rgba(11, 21, 32, 0.85); stroke-width: 3px; }}
.tip {{ position: absolute; z-index: 3; pointer-events: none; opacity: 0; transition: opacity 90ms;
  background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 12px; padding: 10px 12px;
  color: {MUTED}; font: 13px/1.45 Archivo, system-ui, sans-serif; white-space: nowrap;
  box-shadow: 0 10px 26px rgba(0, 0, 0, 0.42); }}
.tip.on {{ opacity: 1; }}
.tip b {{ color: {TEXT}; font-weight: 600; }}
.tip .big {{ color: {TEXT}; font-size: 17px; font-weight: 600; }}
.wrap {{ position: relative; }}
"""

JS = Path(__file__).with_name("skyview.js").read_text(encoding="utf-8")

_SKY = st.components.v2.component("aire_sky", css=CSS, js=JS)


def sky_view(days: list[dict], now_index: int | None, summary: str, key: str = "sky") -> None:
    """days: [{label, sub, short, color, strength, hourly: [24 records]}]."""
    payload = {
        "sig": "|".join(f"{d['label']}{d['sub']}{d['color']}" for d in days)
        + f"|{now_index}|{lang()}",
        "days": days, "now": now_index, "summary": summary, "lang": lang(), "text": text(),
        "buildings": buildings(), "sky_h": SKY_H,
        "tower_units": TOWER_UNITS, "tower_m": TOWER_METRES,
    }
    _SKY(data=payload, key=key)


def text() -> dict:
    """The words on the picture, in the page's language."""
    return {
        "compass": T("N NE E SE S SW W NW").split(),
        "rainWords": RAIN_WORDS[lang()],
        "skyWords": [T("clear"), T("some cloud"), T("cloudy"), T("overcast")],
        "now": T("Now"), "cloud": T("cloud"), "rain": T("rain"), "noRain": T("No rain"),
        "dry": T("No rain in these two days"),
        "wind": T("Wind {w} km/h from the {dir}"),
        "mixes": T("Air mixes up to <b>{m} m</b>"),
        "rainy": T("{word} rain, <b>{mm} mm</b>"),
        "cover": T(", cloud {c}%"),
    }
