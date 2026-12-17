"""The neighbourhood map as a touch-first component (Streamlit custom components v2).

Why a component: a plain HTML map can only react to hover, which phones don't have, and
can't tell the page which neighbourhood was chosen. This one:

* tap or click a neighbourhood: it is selected (sent back to Python as a one-shot
  trigger, so search and map never fight over the selection) and the map zooms in around
  it, which makes the small central neighbourhoods big enough for a finger;
* "Whole city" zooms back out and clears the selection;
* with a mouse, hovering shows the name and estimate; tapping a station shows what it
  measured;
* stroke widths, dots and labels keep their size while zoomed.

The geometry is projected in Python (aire.webmap's projection), so the browser only
draws paths.
"""

from __future__ import annotations

import html
from collections.abc import Callable

import numpy as np
import streamlit as st
from i18n import T, lang, num, value

from aire.theme import HAIRLINE, MUTED, NIGHT, RAISED, SKY, TEXT, haze
from aire.webmap import PAD, PLACES, _project

CSS = f"""
:host {{ display: block; }}
.wrap {{ position: relative; width: 100%; user-select: none; -webkit-user-select: none;
  touch-action: manipulation; -webkit-tap-highlight-color: transparent; }}
svg {{ display: block; width: 100%; height: auto; overflow: hidden; border-radius: 14px; }}
.area {{ stroke: {NIGHT}; stroke-width: 0.7; vector-effect: non-scaling-stroke; cursor: pointer;
  transition: filter 120ms; }}
.area:hover {{ filter: brightness(1.14); }}
.sel {{ fill: none; stroke: {TEXT}; stroke-width: 2.4; vector-effect: non-scaling-stroke;
  pointer-events: none; }}
.stn {{ fill: #F4F7FA; stroke: {NIGHT}; vector-effect: non-scaling-stroke; cursor: pointer; }}
.stn.road {{ fill: {NIGHT}; stroke: #F4F7FA; }}
.lbl {{ fill: {TEXT}; opacity: 0.82; pointer-events: none; paint-order: stroke; transition: opacity 200ms;
  stroke: {NIGHT}; stroke-opacity: 0.55; font-family: Archivo, system-ui, sans-serif;
  font-weight: 500; }}
.pin {{ fill: {TEXT}; stroke: {NIGHT}; vector-effect: non-scaling-stroke; pointer-events: none; }}
.tip {{ position: absolute; z-index: 3; pointer-events: none; opacity: 0; transition: opacity 100ms;
  background: {RAISED}; border: 1px solid {HAIRLINE}; border-radius: 10px; padding: 8px 11px;
  color: {MUTED}; font: 13px/1.35 Archivo, system-ui, sans-serif; white-space: nowrap;
  box-shadow: 0 8px 22px rgba(0, 0, 0, 0.38); transform: translate(-50%, calc(-100% - 12px)); }}
.tip.on {{ opacity: 1; }}
.tip b {{ display: block; color: {TEXT}; font-weight: 600; }}
.tip .v {{ display: block; color: {TEXT}; font-size: 16px; font-weight: 600;
  font-variant-numeric: tabular-nums; }}
.reset {{ position: absolute; top: 10px; right: 10px; z-index: 2; display: none;
  align-items: center; gap: 6px; min-height: 40px; padding: 0 14px; border-radius: 999px;
  border: 1px solid {HAIRLINE}; background: rgba(19, 36, 51, 0.92); color: {TEXT};
  font: 500 14px Archivo, system-ui, sans-serif; cursor: pointer; backdrop-filter: blur(6px); }}
.reset.on {{ display: inline-flex; }}
.reset:hover, .reset:focus-visible {{ border-color: {SKY}; color: {SKY}; outline: none; }}
.selbar {{ position: absolute; left: 10px; right: 10px; bottom: 10px; z-index: 2; display: none;
  align-items: baseline; gap: 10px; padding: 10px 14px; border-radius: 12px;
  background: rgba(19, 36, 51, 0.94); border: 1px solid {HAIRLINE}; backdrop-filter: blur(6px);
  font: 14px/1.3 Archivo, system-ui, sans-serif; color: {MUTED}; pointer-events: none; }}
.selbar.on {{ display: flex; }}
.selbar b {{ color: {TEXT}; font-weight: 600; font-size: 16px; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; }}
.selbar .v {{ color: {TEXT}; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.selbar .r {{ margin-left: auto; white-space: nowrap; font-size: 13px; }}
.hint {{ position: absolute; left: 12px; bottom: 10px; z-index: 2; color: {MUTED};
  font: 12px Archivo, system-ui, sans-serif; pointer-events: none; opacity: 0.9; }}
"""

JS = """
const NS = 'http://www.w3.org/2000/svg';
const ease = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

function el(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  if (!data) return;
  let s = parentElement.__map;
  if (!s || s.sig !== data.sig) {
    // Replace only our own element: the root also holds the stylesheet Streamlit injected.
    if (s && s.wrap) s.wrap.remove();
    s = parentElement.__map = { sig: data.sig, view: [0, 0, data.w, data.h], selected: null };
    const wrap = document.createElement('div');
    wrap.className = 'wrap';
    parentElement.appendChild(wrap);
    const svg = el('svg', { viewBox: `0 0 ${data.w} ${data.h}`, role: 'img',
                            'aria-label': data.text.map }, wrap);
    s.svg = svg; s.wrap = wrap;
    s.gAreas = el('g', {}, svg);
    s.paths = {};
    data.areas.forEach((a, i) => {
      const p = el('path', { d: a.d, fill: a.f, class: 'area' }, s.gAreas);
      p.__a = a; s.paths[a.n] = p;
    });
    s.selPath = el('path', { class: 'sel', d: '' }, svg);
    s.gLabels = el('g', {}, svg);
    s.labels = data.labels.map(l => {
      const t = el('text', { class: 'lbl', x: l.x, y: l.y, 'text-anchor': 'middle' }, s.gLabels);
      t.textContent = l.t; t.__l = l; return t;
    });
    s.gStations = el('g', {}, svg);
    s.stations = data.stations.map(st => {
      const c = el('circle', { cx: st.x, cy: st.y, class: 'stn' + (st.road ? ' road' : '') },
                   s.gStations);
      c.__s = st; return c;
    });
    s.pin = el('circle', { class: 'pin', r: 0, cx: -99, cy: -99 }, svg);
    s.tip = document.createElement('div'); s.tip.className = 'tip'; wrap.appendChild(s.tip);
    s.reset = document.createElement('button');
    s.reset.className = 'reset'; s.reset.type = 'button'; s.reset.textContent = data.text.whole;
    wrap.appendChild(s.reset);
    s.selbar = document.createElement('div'); s.selbar.className = 'selbar'; wrap.appendChild(s.selbar);
    s.hint = document.createElement('div'); s.hint.className = 'hint';
    const mouse = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
    s.hint.textContent = mouse ? data.text.click : data.text.tap; wrap.appendChild(s.hint);

    const toClient = (x, y) => {
      const r = svg.getBoundingClientRect(), [vx, vy, vw, vh] = s.view;
      const w = wrap.getBoundingClientRect();
      return [r.left - w.left + (x - vx) / vw * r.width, r.top - w.top + (y - vy) / vh * r.height];
    };
    const showTip = (htmlText, x, y) => {
      s.tip.innerHTML = htmlText;
      const [cx, cy] = toClient(x, y), ww = wrap.clientWidth;
      s.tip.style.left = Math.min(Math.max(cx, 90), ww - 90) + 'px';
      s.tip.style.top = Math.max(cy, 70) + 'px';
      s.tip.classList.add('on');
    };
    s.hideTip = () => s.tip.classList.remove('on');
    const areaTip = a => `<b>${a.n}</b><span class="v">${a.v} µg/m³</span>${a.r}`;

    svg.addEventListener('pointermove', e => {
      if (e.pointerType !== 'mouse') return;
      const t = e.target;
      if (t.__a) {
        const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
        const p = pt.matrixTransform(svg.getScreenCTM().inverse());
        showTip(areaTip(t.__a), p.x, p.y);
      } else if (t.__s) {
        showTip(`<b>${t.__s.n}</b><span class="v">${t.__s.v} µg/m³</span>${t.__s.k}`, t.__s.x, t.__s.y);
      } else s.hideTip();
    });
    svg.addEventListener('pointerleave', () => s.hideTip());
    svg.addEventListener('click', e => {
      const t = e.target;
      if (t.__s) {  // a station: show what it measured, here, without leaving the map
        showTip(`<b>${t.__s.n}</b><span class="v">${t.__s.v} µg/m³</span>${t.__s.k}`, t.__s.x, t.__s.y);
        clearTimeout(s.tipTimer); s.tipTimer = setTimeout(s.hideTip, 3500);
        return;
      }
      if (!t.__a) return;
      s.hideTip();
      select(t.__a.n, true);
      setTriggerValue('picked', t.__a.n);
    });
    window.addEventListener('resize', () => setView(s.view));
    s.reset.addEventListener('click', () => {
      select(null, true);
      setTriggerValue('picked', '');
    });
  }

  function setView(v) {
    s.view = v;
    s.svg.setAttribute('viewBox', v.join(' '));
    // drawing units per screen pixel: dots and labels keep their size at any zoom or width
    const px = v[2] / (s.svg.getBoundingClientRect().width || 560);
    s.stations.forEach(c => { c.setAttribute('r', 4.8 * px); c.setAttribute('stroke-width', 1.6); });
    s.labels.forEach(t => { t.setAttribute('font-size', 12.5 * px);
                            t.setAttribute('stroke-width', 3 * px); });
    s.pin.setAttribute('r', s.pinOn ? 7 * px : 0);
  }

  function animate(to) {
    cancelAnimationFrame(s.raf);
    const from = s.view.slice(), t0 = performance.now(), dur = 420;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) return setView(to);
    const step = now => {
      const t = Math.min((now - t0) / dur, 1), e = ease(t);
      setView(from.map((f, i) => f + (to[i] - f) * e));
      if (t < 1) s.raf = requestAnimationFrame(step);
    };
    s.raf = requestAnimationFrame(step);
  }

  function frame(name) {
    if (!name || !s.paths[name]) return [0, 0, data.w, data.h];
    const b = s.paths[name].getBBox(), aspect = data.w / data.h;
    const size = Math.max(b.width, b.height) * 3.6, minSize = data.w * 0.3;
    let vw = Math.max(size, minSize), vh = vw / aspect;
    const needH = Math.max(b.height * 3.6, minSize / aspect);
    if (vh < needH) { vh = needH; vw = vh * aspect; }
    vw = Math.min(vw, data.w); vh = Math.min(vh, data.h);
    let x = b.x + b.width / 2 - vw / 2, y = b.y + b.height / 2 - vh / 2;
    x = Math.min(Math.max(x, 0), data.w - vw); y = Math.min(Math.max(y, 0), data.h - vh);
    return [x, y, vw, vh];
  }

  // the strip over the map: the chosen neighbourhood, with the value the map is showing
  function showBar(name) {
    const a = name && s.paths[name] ? s.paths[name].__a : null;
    s.selbar.classList.toggle('on', !!a);
    if (a) s.selbar.innerHTML =
      `<b>${a.n}</b><span class="v">${a.v} µg/m³</span><span class="r">${a.r}</span>`;
  }

  function select(name, animated) {
    s.selected = name;
    s.selPath.setAttribute('d', name && s.paths[name] ? s.paths[name].getAttribute('d') : '');
    s.reset.classList.toggle('on', !!name);
    s.hint.style.display = name ? 'none' : '';
    s.gLabels.style.opacity = name ? 0 : 1;  // zoomed in, the strip names the place
    showBar(name);
    const to = frame(name);
    animated ? animate(to) : setView(to);
  }

  // Data from Python: colours may change (year), the selection may come from the search.
  data.areas.forEach(a => { const p = s.paths[a.n]; if (p) { p.setAttribute('fill', a.f); p.__a = a; } });
  const stById = {}; data.stations.forEach(st => stById[st.n] = st);
  s.stations.forEach(c => { if (stById[c.__s.n]) c.__s = stById[c.__s.n]; });
  s.pinOn = !!data.pin;
  if (data.pin) { s.pin.setAttribute('cx', data.pin.x); s.pin.setAttribute('cy', data.pin.y); }
  const want = data.selected || null;
  if (want !== s.selected) select(want, s.svg.isConnected && s.started);
  else { showBar(want); setView(s.view); }  // same place, new values (another year or day)
  s.started = true;
}
"""

_MAP = st.components.v2.component("aire_touch_map", css=CSS, js=JS)


@st.cache_data(show_spinner=False)
def _geometry(geo_key: str, geo: list[dict]) -> dict:
    pts = np.vstack([_project(*np.array(r).T) for b in geo for r in b["rings"]])
    x0, y0 = pts.min(axis=0) - PAD
    x1, y1 = pts.max(axis=0) + PAD

    def path(rings: list) -> str:
        parts = []
        for ring in rings:
            xy = _project(*np.array(ring).T) - (x0, y0)
            parts.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in xy) + "Z")
        return "".join(parts)

    return {"x0": float(x0), "y0": float(y0), "w": float(x1 - x0), "h": float(y1 - y0),
            "paths": {b["name"]: path(b["rings"]) for b in geo}}


def touch_map(geo: list[dict], estimates: list[dict], stations: list[dict], *, year: int,
              selected: str | None, pin: tuple[float, float] | None, lo: float, hi: float,
              key: str = "map", on_pick: Callable[[str], None] | None = None,
              note: str | None = None) -> str | None:
    """Draw the map; returns the neighbourhood just tapped ('' for 'Whole city'), else None.

    Pass on_pick to act on a tap before the page reruns. Reading the return value instead is
    one run too late: by then this run has already sent the map the old selection, so the
    map would jump back to the previous neighbourhood while the card shows the new one."""
    g = _geometry("barrios", geo)
    est = {e["name"]: e for e in estimates}

    def xy(lon: float, lat: float) -> tuple[float, float]:
        x, y = _project(lon, lat)[0]
        return round(float(x - g["x0"]), 1), round(float(y - g["y0"]), 1)

    areas = [{"n": html.escape(name), "d": d, "f": haze(est[name]["estimate"], lo, hi),
              "v": value(est[name]["estimate"]),
              "r": T("likely {lo} to {hi}", lo=value(est[name]["low"]),
                     hi=value(est[name]["high"]))}
             for name, d in g["paths"].items() if name in est]
    labels = []
    for name, (label, _dx, dy) in PLACES.items():
        if name in est:
            x, y = xy(est[name]["lon"], est[name]["lat"])
            labels.append({"t": _place(label), "x": x, "y": y + (6 if dy > 0 else -5)})
    stn = [{"n": html.escape(s["station_name"]),
            "v": num(s["value"], 1), "road": s["station_type"] == "urban traffic",
            "k": (note or T("Measured in {year}", year=year))
            + (T(", by a busy road") if s["station_type"] == "urban traffic" else ""),
            **dict(zip(("x", "y"), xy(s["longitude"], s["latitude"]), strict=True))}
           for s in stations]
    payload = {
        "sig": f"barrios-v1-{lang()}", "w": round(g["w"], 1), "h": round(g["h"], 1),
        "text": {"map": T("Map of Madrid neighbourhoods"), "whole": T("Whole city"),
                 "click": T("Click a neighbourhood"), "tap": T("Tap a neighbourhood")},
        "areas": areas, "labels": labels, "stations": stn, "selected": selected,
        "pin": dict(zip(("x", "y"), xy(*pin), strict=True)) if pin else None,
    }
    result = _MAP(data=payload, key=key, on_picked_change=_relay(key, on_pick))
    return getattr(result, "picked", None)


def _place(label: str) -> str:
    """The map's place labels are names, the same in both languages, except the airport."""
    return T("Barajas airport") if label == "Barajas airport" else label


def _relay(key: str, on_pick: Callable[[str], None] | None) -> Callable[[], None]:
    """A change callback that hands the tapped name to on_pick (it runs before the rerun)."""
    def changed() -> None:
        value = (st.session_state.get(key) or {}).get("picked")
        if on_pick is not None and value is not None:
            on_pick(value)
    return changed


# Changing tab should start the new page at the top (Streamlit keeps the scroll position,
# so a phone would land halfway down the next page). Runs in the page, not in an iframe.
_TOP_JS = """
export default function (component) {
  const { data, parentElement } = component;
  if (!data || parentElement.__tab === data.tab) return;
  const first = parentElement.__tab === undefined;
  parentElement.__tab = data.tab;
  if (first && !data.force) return;  // a fresh page load is already at the top
  const main = document.querySelector('[data-testid="stMain"]') || document.scrollingElement;
  [main, document.scrollingElement].forEach(el => el && el.scrollTo({ top: 0, behavior: 'instant' }));
  window.scrollTo({ top: 0, behavior: 'instant' });
}
"""
_TOP = st.components.v2.component("aire_scroll_top", js=_TOP_JS)


def scroll_to_top_on_change(tab: str) -> None:
    _TOP(data={"tab": tab}, key="scroll_top")
