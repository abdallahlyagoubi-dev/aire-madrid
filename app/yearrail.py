"""The map's year picker (custom component v2): one stop per year on a rail, each stop in the
colour of that year's air, so moving along it shows Madrid getting cleaner. Tap a year,
drag along the rail or use the arrow keys; the choice is applied before the page reruns."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import streamlit as st
from i18n import T, lang, value
from touchmap import _relay

from aire.theme import HAIRLINE, MUTED, NIGHT, RAISED, SKY, TEXT

CSS = f"""
:host {{ display: block; }}
.rail {{ position: relative; padding: 2px 14px 0; outline: none; touch-action: pan-y; cursor: pointer;
  user-select: none; -webkit-user-select: none; -webkit-tap-highlight-color: transparent;
  font: 14px/1.4 Archivo, -apple-system, BlinkMacSystemFont, sans-serif; color: {MUTED}; }}
.head {{ display: flex; justify-content: space-between; align-items: baseline; margin: 0 -14px 34px;
  font-size: 0.88rem; }}
.head span:first-child {{ color: {TEXT}; font-weight: 500; }}
.head .hint {{ font-size: 0.8rem; }}
.track {{ position: relative; height: 6px; border-radius: 3px; background: {HAIRLINE}; }}
.fill {{ position: absolute; inset: 0; border-radius: 3px; transition: clip-path 160ms ease-out; }}
.stop {{ position: absolute; top: 50%; width: 8px; height: 8px; margin: -4px 0 0 -4px; border-radius: 50%;
  background: {NIGHT}; box-shadow: 0 0 0 2px {HAIRLINE}; transition: background 160ms, box-shadow 160ms; }}
.stop.past {{ background: var(--c); box-shadow: 0 0 0 2px {NIGHT}; }}
.thumb {{ position: absolute; top: 50%; width: 22px; height: 22px; margin: -11px 0 0 -11px;
  border-radius: 50%;
  background: var(--c); border: 3px solid {TEXT}; box-sizing: border-box;
  box-shadow: 0 0 0 4px rgba(14, 26, 38, 0.9), 0 0 18px 3px var(--c);
  transition: left 160ms ease-out, transform 120ms; }}
.drag .thumb {{ transform: scale(1.12); transition: transform 120ms; }}
.pill {{ position: absolute; bottom: calc(100% + 10px); left: 50%; transform: translateX(-50%);
  display: flex; align-items: baseline; gap: 6px; white-space: nowrap; padding: 3px 10px;
  border-radius: 999px; background: {RAISED}; border: 1px solid {HAIRLINE};
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.35); pointer-events: none; }}
.pill.r {{ left: auto; right: -8px; transform: none; }}
.pill.l {{ left: -8px; transform: none; }}
.pill b {{ color: {TEXT}; font-weight: 650; font-size: 0.95rem; font-variant-numeric: tabular-nums; }}
.pill span {{ font-size: 0.78rem; font-variant-numeric: tabular-nums; }}
.labels {{ position: relative; height: 26px; margin-top: 12px; }}
.labels span {{ position: absolute; transform: translateX(-50%); font-size: 0.78rem;
  font-variant-numeric: tabular-nums; transition: color 160ms; }}
.labels span.on {{ color: {SKY}; font-weight: 600; }}
.rail:focus-visible .thumb {{ box-shadow: 0 0 0 4px rgba(14, 26, 38, 0.9), 0 0 0 6px {SKY}; }}
@media (max-width: 640px) {{
  .labels span {{ font-size: 0; }}
  .labels span::after {{ content: attr(data-short); font-size: 0.76rem; }}
  .labels span.odd:not(.on) {{ visibility: hidden; }}
}}
@media (prefers-reduced-motion: reduce) {{ .fill, .thumb {{ transition: none; }} }}
"""

JS = Path(__file__).with_name("yearrail.js").read_text(encoding="utf-8")

_RAIL = st.components.v2.component("aire_year_rail", css=CSS, js=JS)


def year_rail(years: list[str], means: list[float], colors: list[str], selected: str, *,
              key: str = "year_rail", unit: str = "µg/m³", spoken: str | None = None,
              on_pick: Callable[[str], None] | None = None) -> None:
    """years oldest first; means and colors are each year's figure and its colour. `unit`
    follows the figure on the rail; `spoken` is the unit for screen readers."""
    payload = {"years": [int(y) for y in years], 
               # days are whole; averages read as on the card beside the map
               "means": [f"{m:.0f}" if spoken else value(m) for m in means],
               "colors": colors, "selected": int(selected),
               "text": {"year": T("Year"), "average": spoken or T("µg/m³ on average"),
                        "unit": unit},
               "sig": "|".join(years) + "|".join(colors) + unit + lang()}
    _RAIL(data=payload, key=key, on_picked_change=_relay(key, on_pick))
