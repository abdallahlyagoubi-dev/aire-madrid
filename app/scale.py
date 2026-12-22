"""Dots on the pollution bands (custom component v2).

Each dot is a station or a neighbourhood, placed by its NO₂ on bands that run from "meets
the WHO guideline" to "over the legal limit". The dots settle in when the picture scrolls
into view and glide to their new places when the day or the year changes, so a change in
the air reads as movement. Tap or hover a dot for its numbers; on the map's version a tap
also picks that neighbourhood.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import streamlit as st
from i18n import T, lang
from touchmap import _relay

from aire.airindex import BANDS
from aire.theme import HAIRLINE, MUTED, NIGHT, RAISED, SKY, TEXT

DOT = "#F4F7FA"

CSS = f"""
:host {{ display: block; }}
.scale {{ position: relative; font: 14px/1.4 Archivo, -apple-system, BlinkMacSystemFont, sans-serif;
  color: {MUTED}; padding-top: 2px; }}
.ctrl {{ display: flex; align-items: center; gap: 14px 18px; flex-wrap: wrap; margin: 0 0 14px; }}
.cap {{ font-size: 0.88rem; }}
.tabs {{ display: inline-flex; gap: 4px; padding: 4px; border-radius: 999px; background: {RAISED};
  border: 1px solid {HAIRLINE}; }}
.tabs button {{ all: unset; cursor: pointer; padding: 7px 18px; border-radius: 999px; color: {MUTED};
  font-size: 0.92rem; font-weight: 500; transition: background 200ms, color 200ms; }}
.tabs button:hover {{ color: {TEXT}; }}
.tabs button[aria-pressed="true"] {{ background: {TEXT}; color: {NIGHT}; }}
.ctrl.slide {{ flex-wrap: nowrap; }}
.play {{ all: unset; cursor: pointer; flex: 0 0 auto; width: 42px; height: 42px; border-radius: 50%;
  display: grid; place-items: center; background: {TEXT}; color: {NIGHT};
  transition: transform 160ms; }}
.play:active {{ transform: scale(0.94); }}
.yr {{ color: {TEXT}; font-size: 1.85rem; font-weight: 650; letter-spacing: -0.03em; line-height: 1;
  font-variant-numeric: tabular-nums; min-width: 4.1ch; }}
input[type=range] {{ -webkit-appearance: none; appearance: none; flex: 1; min-width: 0; height: 32px;
  background: transparent; cursor: pointer; margin: 0; }}
input[type=range]::-webkit-slider-runnable-track {{ height: 4px; border-radius: 2px;
  background: {HAIRLINE}; }}
input[type=range]::-moz-range-track {{ height: 4px; border-radius: 2px; background: {HAIRLINE}; }}
input[type=range]::-webkit-slider-thumb {{ -webkit-appearance: none; width: 20px; height: 20px;
  margin-top: -8px; border-radius: 50%; background: {SKY}; border: 3px solid {NIGHT};
  box-shadow: 0 0 0 1px {SKY}; }}
input[type=range]::-moz-range-thumb {{ width: 16px; height: 16px; border-radius: 50%; background: {SKY};
  border: 3px solid {NIGHT}; }}
.tabs button:focus-visible, .play:focus-visible, input[type=range]:focus-visible,
.dot:focus-visible {{ outline: 2px solid {SKY}; outline-offset: 3px; }}

.field {{ position: relative; height: 212px; }}
.bands {{ position: absolute; inset: 0; display: flex; border-radius: 16px; overflow: hidden; }}
.band {{ position: relative; min-width: 0; box-sizing: border-box; padding: 11px 12px;
  display: flex; flex-direction: column; }}
.band + .band {{ box-shadow: inset 1px 0 rgba(255, 255, 255, 0.07); }}
.band .name {{ color: {TEXT}; font-size: 0.85rem; font-weight: 500; line-height: 1.25;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.band .short {{ display: none; }}
.band .count {{ font-size: 0.8rem; margin-top: 2px; white-space: nowrap; }}
.band .count b {{ color: {MUTED}; font-weight: 500; font-variant-numeric: tabular-nums; }}
.layer {{ position: absolute; inset: 0; }}

.dot {{ all: unset; box-sizing: border-box; position: absolute; left: 0; top: 0; z-index: 1;
  width: var(--s); height: var(--s); margin: calc(var(--s) / -2) 0 0 calc(var(--s) / -2);
  border-radius: 50%; background: {DOT}; cursor: pointer; opacity: 0;
  box-shadow: 0 0 0 2px rgba(14, 26, 38, 0.85), 0 0 14px 1px var(--g, transparent);
  transition: transform 1050ms cubic-bezier(0.22, 0.85, 0.28, 1.04), opacity 500ms,
    box-shadow 260ms, background 260ms, width 260ms, height 260ms, margin 260ms; }}
.dot.on {{ opacity: 1; }}
.dot.road {{ background: rgba(14, 26, 38, 0.55);
  box-shadow: inset 0 0 0 2.4px {DOT}, 0 0 0 1.5px rgba(14, 26, 38, 0.85),
    0 0 14px 1px var(--g, transparent); }}
.dot.hot, .dot:hover {{ z-index: 5;
  box-shadow: 0 0 0 2px {NIGHT}, 0 0 0 4px {TEXT}, 0 0 20px 2px var(--g, transparent); }}
.dot.sel {{ z-index: 6; --s: 19px !important; background: {SKY};
  box-shadow: 0 0 0 3px {NIGHT}, 0 0 0 5px rgba(124, 196, 240, 0.55),
    0 0 24px 4px rgba(124, 196, 240, 0.5); }}
.flag {{ position: absolute; bottom: calc(100% + 9px); left: 50%; transform: translateX(-50%);
  white-space: nowrap; pointer-events: none; padding: 3px 10px; border-radius: 999px;
  background: {RAISED}; border: 1px solid {HAIRLINE}; color: {TEXT}; font-size: 0.8rem;
  font-weight: 500; font-variant-numeric: tabular-nums; opacity: 0; transition: opacity 300ms; }}
.flag.l {{ left: auto; right: -4px; transform: none; }}
.flag.r {{ left: -4px; transform: none; }}
.dot.flagged {{ z-index: 4; }}
.dot.flagged .flag {{ opacity: 1; }}
.dot.sel .flag {{ border-color: rgba(124, 196, 240, 0.6); }}

.mark {{ position: absolute; left: 0; top: 46px; bottom: 0; width: 0; z-index: 2; pointer-events: none;
  border-left: 1.5px dashed rgba(237, 241, 244, 0.6);
  transition: transform 1050ms cubic-bezier(0.22, 0.85, 0.28, 1.04); }}
.mark span {{ position: absolute; bottom: 7px; left: 7px; white-space: nowrap; color: {TEXT};
  font-size: 0.78rem; font-variant-numeric: tabular-nums; padding: 2px 8px; border-radius: 999px;
  background: rgba(14, 26, 38, 0.78); }}
.mark.flip span {{ left: auto; right: 7px; }}

.ticks {{ position: relative; height: 22px; margin-top: 6px; }}
.ticks span {{ position: absolute; transform: translateX(-50%); font-size: 0.78rem;
  font-variant-numeric: tabular-nums; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 0.82rem; margin-top: 2px; }}
.legend i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 7px;
  vertical-align: -1px; background: {DOT}; }}
.legend i.road {{ background: transparent; box-shadow: inset 0 0 0 2px {DOT}; }}
.legend i.sel {{ background: {SKY}; }}

.tip {{ position: absolute; left: 0; top: 0; z-index: 10; pointer-events: none; opacity: 0;
  transition: opacity 120ms; background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 10px;
  padding: 7px 11px; color: {MUTED}; font-size: 0.84rem; line-height: 1.45; white-space: nowrap;
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.42); }}
.tip.on {{ opacity: 1; }}
.tip b {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; }}
.trail {{ position: absolute; inset: 0; z-index: 3; width: 100%; height: 100%; pointer-events: none;
  overflow: visible; }}
.trail .tline {{ fill: none; stroke: {SKY}; stroke-width: 1.8; stroke-dasharray: 3 4; opacity: 0.85; }}
.trail .tdot {{ fill: {SKY}; }}
.trail .tlabel {{ fill: {SKY}; font-size: 11px; font-weight: 500; font-variant-numeric: tabular-nums; }}
/* following one dot: the others step back so it and its trail stand out */
.following .dot.on:not(.sel):not(.hot):not(:hover) {{ opacity: 0.28; }}
.still .dot, .still .mark {{ transition: none !important; }}

@media (max-width: 640px) {{
  .field {{ height: 196px; }}
  .band {{ padding: 9px 7px; }}
  .band .long, .band .noun {{ display: none; }}
  .band .short {{ display: inline; }}
  .band .name {{ font-size: 0.76rem; }}
  .yr {{ font-size: 1.5rem; }}
  .tabs button {{ padding: 7px 15px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  .dot, .mark {{ transition: opacity 200ms !important; }}
}}
"""

JS = Path(__file__).with_name("scale.js").read_text(encoding="utf-8")

_SCALE = st.components.v2.component("aire_scale", css=CSS, js=JS)


def overall_bands(names: list[str], colors: list[str], upto: int) -> list[dict]:
    """The index itself (aire.airindex.position), where every pollutant fits: one equal step
    per rating, up to the rating `upto`."""
    return [{"to": 10_000 if i == upto else i + 0.9995, "label": names[i], "short": names[i],
             "color": colors[i]} for i in range(upto + 1)]


def annual_bands(lim: dict[str, float], colors: list[str]) -> list[dict]:
    """A year's average: WHO guideline, the 2030 limit, today's limit."""
    who, eu30, eu08 = lim["who_2021"], lim["eu_2030"], lim["eu_2008"]
    return [
        {"to": who, "label": T("WHO guideline met"), "short": f"≤{who:g}", "color": colors[0]},
        {"to": eu30, "label": T("2030 limit met"), "short": f"{who:g}–{eu30:g}",
         "color": colors[1]},
        {"to": eu08, "label": T("Today's limit met"), "short": f"{eu30:g}–{eu08:g}",
         "color": colors[2]},
        {"to": 10_000, "label": T("Above the limit"), "short": f">{eu08:g}", "color": colors[3]},
    ]


def ozone_bands(now: int, colors: list[str]) -> list[dict]:
    """Days a year above ozone's 120 µg/m³, against what the EU allows today. The 18 of 2030
    would leave a zone too narrow to name; the station table has it."""
    return [
        {"to": now + 0.49, "label": T("Within the EU's {n} days", n=now), "short": f"≤{now}",
         "color": colors[0]},
        {"to": 10_000, "label": T("Above it"), "short": f">{now}", "color": colors[3]},
    ]


def good_day_bands(colors: list[str]) -> list[dict]:
    """Days a year with fair air or better: here more is better, so the clean colour is on the
    right."""
    return [
        {"to": 91.49, "label": T("Under a quarter of the year"), "short": "≤91", "color": colors[3]},
        {"to": 182.49, "label": T("Up to half of it"), "short": "92–182", "color": colors[2]},
        {"to": 10_000, "label": T("More than half"), "short": ">182", "color": colors[0]},
    ]


def index_bands(pollutant: str, names: list[str], colors: list[str], upto: int) -> list[dict]:
    """One pollutant on the European index, from Good up to the rating `upto`."""
    edges = BANDS[pollutant]
    out = []
    for i in range(upto + 1):
        last = i == upto
        short = f"≤{edges[0]}" if i == 0 else (f">{edges[i - 1]}" if last
                                               else f"{edges[i - 1] + 1}–{edges[i]}")
        out.append({"to": 10_000 if last else edges[i] + 0.499, "label": names[i], "short": short,
                    "color": colors[i]})
    return out


def dot_scale(frames: list[dict], items: dict[str, dict], bands: list[dict], *, max_value: float,
              key: str, noun: tuple[str, str] = ("station", "stations"), start: int = 0,
              controls: str | None = None, autoplay: bool = False, selected: str | None = None,
              pickable: bool = False, dot: int = 14, stagger: int = 32, flag_max: bool = False,
              legend: list[tuple[str, str]] | None = None, caption: str = "",
              on_pick: Callable[[str], None] | None = None, trail: bool = False,
              unit: str = "µg/m³", ticks: bool = True, whole: bool = False) -> str | None:
    """frames: [{label, values: [[id, value, low, high, glow colour]], mark: {label, value}}].
    A value row may end with its own tooltip (HTML) and flag text, for a scale whose numbers
    mean nothing to a reader; a mark may carry its `text` for the same reason. `whole` is for
    counts, which never take a decimal.
    Returns the picked id when a dot was tapped on a pickable scale ('' to clear), else None."""
    payload = {
        "frames": frames, "items": items, "bands": bands, "max": max_value, "noun": list(noun),
        "start": start, "controls": controls, "autoplay": autoplay, "pickable": pickable,
        "dot": dot, "stagger": stagger, "flag_max": flag_max, "legend": legend or [],
        "caption": caption, "unit": unit, "selected": selected, "trail": trail,
        "ticks": ticks, "whole": whole,
        "lang": lang(), "text": {"likely": T("likely {lo} to {hi}"), "play": T("Play"),
                                 "pause": T("Pause"), "year": T("Year")},
    }
    # a new selection or a new day moves the dots; anything else redraws the picture
    shown = json.dumps([frames, items, bands, max_value, controls, unit, lang()], sort_keys=True,
                       default=str)
    payload["base"] = f"{key}:{hashlib.sha1(shown.encode()).hexdigest()}"
    result = _SCALE(data=payload, key=key, on_picked_change=_relay(key, on_pick))
    return getattr(result, "picked", None) if result is not None else None
