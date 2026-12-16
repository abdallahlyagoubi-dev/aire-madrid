"""The neighbourhood map, as plain SVG and HTML (no map tiles, no JavaScript).

* Each of the 128 neighbourhoods is an SVG path filled with the haze colour of its
  estimate. Thin dark seams between them keep the shapes readable.
* Labels, station dots and tooltips are HTML laid over the SVG at percentage positions,
  so their text stays the same size on a phone and on a wide screen.
* Hovering a neighbourhood shows its tooltip through one CSS rule per neighbourhood
  (`.nmap:has(.b12:hover) .t12`), so the whole map works without scripts.
"""

from __future__ import annotations

import html

import numpy as np

from aire.geo import to_km
from aire.theme import HAIRLINE, MUTED, NIGHT, RAISED, TEXT, haze

UNITS_PER_KM = 10
PAD = 4  # SVG units around the city
# A few places to find your way: neighbourhood -> (label, offset in px from its centre).
# Offsets keep the labels clear of the station dots.
PLACES = {
    "El Pardo": ("El Pardo", 0, -10),
    "Casa de Campo": ("Casa de Campo", -6, -18),
    "Sol": ("Centro", -4, 18),
    "Aeropuerto": ("Barajas airport", 6, -18),
    "Casco Histórico de Vallecas": ("Vallecas", 0, 10),
    "San Andrés": ("Villaverde", -4, 18),
    "Valdefuentes": ("Sanchinarro", 14, -16),
}


def _project(lon, lat) -> np.ndarray:
    xy = to_km(lon, lat) * UNITS_PER_KM
    xy[:, 1] *= -1  # SVG y grows downwards
    return xy


def _path(rings: list[list[list[float]]]) -> str:
    parts = []
    for ring in rings:
        pts = _project(*np.array(ring).T)
        parts.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z")
    return "".join(parts)


def fmt(v: float) -> str:
    return f"{v:.0f}" if abs(v) >= 10 else f"{v:.1f}"


def neighbourhood_map(geo: list[dict], estimates: list[dict], stations: list[dict], *,
                      selected: str | None = None, lo: float = 10, hi: float = 30,
                      year: int | str = "",
                      point: tuple[float, float, str] | None = None) -> str:
    """HTML for the map. `geo` holds the outlines, `estimates` the analysis rows
    (name, estimate, low, high, lon, lat), `stations` the measured annual means."""
    est = {e["name"]: e for e in estimates}
    all_pts = np.vstack([_project(*np.array(r).T) for b in geo for r in b["rings"]])
    (x0, y0), (x1, y1) = all_pts.min(axis=0) - PAD, all_pts.max(axis=0) + PAD
    w, h = x1 - x0, y1 - y0

    def pct(lon, lat) -> tuple[float, float]:
        x, y = _project(lon, lat)[0]
        return (x - x0) / w * 100, (y - y0) / h * 100

    paths, tips, rules, sel_path = [], [], [], ""
    for i, b in enumerate(geo):
        e = est.get(b["name"])
        if e is None:
            continue
        d = _path(b["rings"])
        paths.append(f'<path class="b b{i}" d="{d}" fill="{haze(e["estimate"], lo, hi)}"/>')
        if b["name"] == selected:
            sel_path = f'<path class="sel" d="{d}"/>'
        px, py = pct(e["lon"], e["lat"])
        side = " l" if px < 22 else " r" if px > 78 else ""
        below = " below" if py < 14 else ""
        tips.append(
            f'<div class="tip t{i}{side}{below}" style="left:{px:.2f}%;top:{py:.2f}%">'
            f'<b>{html.escape(b["name"])}</b>'
            f'<span class="v">{fmt(e["estimate"])} µg/m³</span>'
            f'<span class="r">likely {fmt(e["low"])} to {fmt(e["high"])}</span></div>')
        rules.append(f".nmap:has(.b{i}:hover) .t{i}{{opacity:1}}")

    places = []
    for name, (label, dx, dy) in PLACES.items():
        if name in est and name != selected:
            px, py = pct(est[name]["lon"], est[name]["lat"])
            places.append(f'<span class="place" style="left:calc({px:.2f}% + {dx}px);'
                          f'top:calc({py:.2f}% + {dy}px)">{html.escape(label)}</span>')
    if point is not None:  # an address: pin the door itself, outline its neighbourhood
        px, py = pct(point[0], point[1])
        places.append(f'<span class="addr" style="left:{px:.2f}%;top:{py:.2f}%"></span>'
                      f'<span class="pin" style="left:{px:.2f}%;top:{py:.2f}%">'
                      f"{html.escape(point[2])}</span>")
    elif selected in est:
        px, py = pct(est[selected]["lon"], est[selected]["lat"])
        places.append(f'<span class="pin" style="left:{px:.2f}%;top:{py:.2f}%">'
                      f"{html.escape(selected)}</span>")

    # Stations get the same card as neighbourhoods, so the two read as one map:
    # name, the measured value, and what kind of reading it is.
    dots = []
    for j, s in enumerate(stations):
        px, py = pct(s["longitude"], s["latitude"])
        road = s["station_type"] == "urban traffic"
        side = " l" if px < 22 else " r" if px > 78 else ""
        below = " below" if py < 14 else ""
        dots.append(f'<span class="stn s{j}{" road" if road else ""}" '
                    f'style="left:{px:.2f}%;top:{py:.2f}%"></span>')
        tips.append(
            f'<div class="tip st{j}{side}{below}" style="left:{px:.2f}%;top:{py:.2f}%">'
            f'<b>{html.escape(s["station_name"])}</b>'
            f'<span class="v">{s["value"]:.1f} µg/m³</span>'
            f'<span class="r">{"Roadside station, next to traffic" if road else "Measured at this station"}'
            f"</span></div>")
        rules.append(f".nmap:has(.s{j}:hover) .st{j}{{opacity:1}}")

    # 5 km scale bar, bottom left.
    bar = 5 * UNITS_PER_KM
    bx, by = x0 + PAD + 2, y1 - PAD - 2
    scale = (f'<line class="scalebar" x1="{bx:.1f}" y1="{by:.1f}" x2="{bx + bar:.1f}" y2="{by:.1f}"/>'
             f'<line class="scalebar" x1="{bx:.1f}" y1="{by - 2:.1f}" x2="{bx:.1f}" y2="{by + 2:.1f}"/>'
             f'<line class="scalebar" x1="{bx + bar:.1f}" y1="{by - 2:.1f}" '
             f'x2="{bx + bar:.1f}" y2="{by + 2:.1f}"/>')
    scale_label = (f'<span class="scalelabel" style="left:{(bx + bar / 2 - x0) / w * 100:.2f}%;'
                   f'top:{(by - y0) / h * 100:.2f}%">5 km</span>')

    label = (f"Map of estimated {year} NO₂ in Madrid's {len(paths)} neighbourhoods, "
             f"from {min(e['estimate'] for e in estimates):.0f} to "
             f"{max(e['estimate'] for e in estimates):.0f} µg/m³.")
    return (
        f"<style>{MAP_CSS}{''.join(rules)}</style>"
        f'<div class="nmap" role="img" aria-label="{html.escape(label)}">'
        f'<svg viewBox="{x0:.1f} {y0:.1f} {w:.1f} {h:.1f}" xmlns="http://www.w3.org/2000/svg">'
        f'{"".join(paths)}{sel_path}{scale}</svg>'
        f'{"".join(places)}{scale_label}{"".join(dots)}{"".join(tips)}</div>'
    )


def legend(lo: float = 10, hi: float = 30) -> str:
    stops = ", ".join(f"{haze(lo + (hi - lo) * k / 8, lo, hi)} {k / 8 * 100:.0f}%" for k in range(9))
    mid = (lo + hi) / 2
    return (
        f'<div class="nlegend"><div class="ramp" style="background:linear-gradient(90deg,{stops})">'
        f"</div><div class=\"lticks\">"
        f'<span style="left:0%">{lo:g}<em>WHO guideline</em></span>'
        f'<span style="left:50%">{mid:g}<em>EU limit from 2030</em></span>'
        f'<span style="left:100%">{hi:g}+</span></div>'
        f'<div class="lkey"><span><i class="k"></i>Station</span>'
        f'<span><i class="k road"></i>Roadside station</span>'
        f"<span>NO₂ annual average, µg/m³</span></div></div>"
    )


MAP_CSS = f"""
.nmap {{ position: relative; margin: 0 auto; }}
.nmap svg {{ display: block; width: 100%; height: auto; }}
.nmap path.b {{ stroke: {NIGHT}; stroke-opacity: 0.9; stroke-width: 0.9; stroke-linejoin: round;
  vector-effect: non-scaling-stroke; transition: filter 140ms ease; }}
.nmap path.b:hover {{ filter: brightness(1.3) saturate(1.08); }}
.nmap path.sel {{ fill: none; stroke: {TEXT}; stroke-width: 2.2; stroke-linejoin: round;
  vector-effect: non-scaling-stroke; pointer-events: none; }}
.nmap .scalebar {{ stroke: {MUTED}; stroke-width: 1.2; vector-effect: non-scaling-stroke; }}
.nmap .scalelabel {{ position: absolute; transform: translate(-50%, -150%); color: {MUTED};
  font-size: 0.72rem; pointer-events: none; }}
.nmap .place {{ position: absolute; transform: translate(-50%, -50%); color: rgba(237,241,244,0.78);
  font-size: 0.74rem; white-space: nowrap; pointer-events: none; letter-spacing: 0.01em;
  text-shadow: 0 0 2px {NIGHT}, 0 0 6px {NIGHT}, 0 0 10px {NIGHT}; }}
.nmap .pin {{ position: absolute; transform: translate(-50%, calc(-100% - 10px)); z-index: 5;
  background: {TEXT}; color: {NIGHT}; font-size: 0.78rem; font-weight: 600; padding: 3px 8px;
  border-radius: 6px; white-space: nowrap; pointer-events: none;
  box-shadow: 0 4px 14px rgba(0,0,0,0.4); }}
.nmap .addr {{ position: absolute; z-index: 5; width: 12px; height: 12px; margin: -6px 0 0 -6px;
  border-radius: 50%; background: {TEXT}; pointer-events: none;
  box-shadow: 0 0 0 2px {NIGHT}, 0 0 0 4px {TEXT}, 0 0 18px rgba(237, 241, 244, 0.5); }}
.nmap .stn {{ position: absolute; z-index: 3; width: 9px; height: 9px; margin: -4.5px 0 0 -4.5px;
  border-radius: 50%; background: #F4F7FA; cursor: default;
  box-shadow: 0 0 0 1.5px {NIGHT}, 0 0 10px rgba(255, 200, 130, 0.45);
  transition: transform 120ms ease, box-shadow 120ms ease; }}
.nmap .stn.road {{ background: {NIGHT}; box-shadow: inset 0 0 0 2px #F4F7FA, 0 0 0 1.5px {NIGHT}; }}
/* A hit area wider than the dot, so it is easy to land on. */
.nmap .stn::before {{ content: ""; position: absolute; inset: -7px; border-radius: 50%; }}
.nmap .stn:hover {{ z-index: 7; transform: scale(1.4);
  box-shadow: 0 0 0 1.5px {NIGHT}, 0 0 0 3.5px {TEXT}, 0 0 14px rgba(255, 200, 130, 0.6); }}
.nmap .stn.road:hover {{ box-shadow: inset 0 0 0 2px #F4F7FA, 0 0 0 1.5px {NIGHT}, 0 0 0 3.5px {TEXT}; }}
.nmap .tip {{ position: absolute; z-index: 6; transform: translate(-50%, calc(-100% - 12px));
  display: flex; flex-direction: column; gap: 1px; background: {RAISED}; color: {TEXT};
  border: 1px solid {HAIRLINE}; border-radius: 10px; padding: 8px 12px; white-space: nowrap;
  font-size: 0.82rem; line-height: 1.3; pointer-events: none; opacity: 0;
  transition: opacity 110ms; box-shadow: 0 8px 22px rgba(0,0,0,0.38); }}
.nmap .tip b {{ font-weight: 600; }}
.nmap .tip .v {{ font-variant-numeric: tabular-nums; font-size: 1rem; font-weight: 600; }}
.nmap .tip .r {{ color: {MUTED}; font-variant-numeric: tabular-nums; }}
.nmap .tip.l {{ transform: translate(-14px, calc(-100% - 12px)); }}
.nmap .tip.r {{ transform: translate(calc(-100% + 14px), calc(-100% - 12px)); }}
.nmap .tip.below {{ transform: translate(-50%, 14px); }}
.nlegend {{ margin: 1.1rem 0 0; }}
.nlegend .ramp {{ height: 10px; border-radius: 5px; }}
.nlegend .lticks {{ position: relative; height: 34px; margin-top: 6px; }}
.nlegend .lticks span {{ position: absolute; transform: translateX(-50%); color: {TEXT};
  font-size: 0.8rem; font-variant-numeric: tabular-nums; display: flex; flex-direction: column;
  align-items: center; white-space: nowrap; }}
.nlegend .lticks span:first-child {{ transform: none; align-items: flex-start; }}
.nlegend .lticks span:last-child {{ transform: translateX(-100%); align-items: flex-end; }}
.nlegend .lticks em {{ font-style: normal; color: {MUTED}; font-size: 0.74rem; }}
.nlegend .lkey {{ display: flex; flex-wrap: wrap; gap: 6px 18px; color: {MUTED}; font-size: 0.8rem;
  margin-top: 4px; }}
.nlegend .lkey span {{ display: inline-flex; align-items: center; gap: 7px; }}
.nlegend .k {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%;
  background: #F4F7FA; }}
.nlegend .k.road {{ background: {NIGHT}; box-shadow: inset 0 0 0 2px #F4F7FA; }}
"""
