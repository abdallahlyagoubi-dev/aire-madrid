"""The weather under each forecast, drawn rather than listed.

Each tile is one thing that moves NO₂, with a small picture of the day:

* the lid of air: how high the air mixes, drawn against the Cuatro Torres, with the haze
  below it in the colour of the day's forecast;
* wind: a compass with the arrow pointing where the air goes;
* temperature: the day's curve, coloured from cold blue to warm amber;
* rain: hour by hour;
* cloud: the sky through the day, night to day to night, greyed by cloud;
* daylight: the sun's arc from sunrise to sunset, with the sun where it is now.

Plain SVG strings, so they stay crisp at any size and cost nothing to draw.
"""

from __future__ import annotations

import math

from i18n import T, compass, es, num

from aire.theme import HAIRLINE, MUTED, NIGHT, TEXT, haze

W, H = 160, 60
WARM = "#FFD58A"
RAIN = "#9CC3E0"
# temperature colours, by degrees: icy blue to hot amber
TEMP_STOPS = [(-5, (111, 168, 220)), (8, (156, 195, 224)), (17, (226, 214, 166)),
              (27, (242, 180, 92)), (38, (232, 128, 86))]
TOWERS = [(249, 10), (248, 10), (236, 9), (224, 9)]  # Cristal, Cepsa, PwC, Emperador (m, px)
COMPASS = {"north": 0, "north-east": 45, "east": 90, "south-east": 135, "south": 180,
           "south-west": 225, "west": 270, "north-west": 315}

CSS = f"""
<style>
.tiles {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-top: 1.2rem; }}
.card.quiet .tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
.tile {{ background: rgba(237, 241, 244, 0.035); border: 1px solid rgba(237, 241, 244, 0.06);
  border-radius: 14px; padding: 11px 12px 10px; display: flex; flex-direction: column; min-width: 0; }}
.card.quiet .tile {{ background: rgba(237, 241, 244, 0.025); }}
.tile .tt {{ color: {MUTED}; font-size: 0.78rem; }}
.tile .tv {{ color: {TEXT}; font-size: 1.28rem; font-weight: 600; letter-spacing: -0.015em;
  font-variant-numeric: tabular-nums; line-height: 1.25; margin-top: 1px; white-space: nowrap; }}
.tile .tv small {{ font-size: 0.8rem; font-weight: 500; color: {MUTED}; margin-left: 2px; }}
.tile svg {{ display: block; width: 100%; height: auto; margin: 8px 0 6px; overflow: visible; }}
.tile .tc {{ color: {MUTED}; font-size: 0.78rem; line-height: 1.38; margin-top: auto; }}
.tile svg text {{ font-family: Archivo, -apple-system, sans-serif; font-variant-numeric: tabular-nums; }}
@media (max-width: 640px) {{
  .tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }}
  .tile {{ padding: 10px 10px 9px; }}
}}
</style>
"""


def temp_color(t: float) -> str:
    for (t0, c0), (t1, c1) in zip(TEMP_STOPS, TEMP_STOPS[1:], strict=False):
        if t <= t1 or t1 == TEMP_STOPS[-1][0]:
            k = min(max((t - t0) / (t1 - t0), 0), 1)
            return "#" + "".join(f"{round(a + (b - a) * k):02x}" for a, b in zip(c0, c1, strict=True))
    return "#" + "".join(f"{c:02x}" for c in TEMP_STOPS[-1][1])


def smooth(pts: list[tuple[float, float]]) -> str:
    """A smooth line through points (Catmull-Rom as cubic Béziers)."""
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0, p1, p2 = pts[max(i - 1, 0)], pts[i], pts[i + 1]
        p3 = pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {p2[0]:.1f} {p2[1]:.1f}"
    return d


def _svg(body: str, label: str) -> str:
    return f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{label}">{body}</svg>'


def tile(title: str, value: str, picture: str, caption: str) -> str:
    return (f'<div class="tile"><span class="tt">{title}</span><b class="tv">{value}</b>'
            f'{picture}<span class="tc">{caption}</span></div>')


def _hour_x(i: float, pad: float = 5) -> float:
    return pad + i * (W - 2 * pad) / 23


# --- the lid of air ----------------------------------------------------------------------
def lid_tile(w: dict, hourly: list[dict] | None, no2: float, month: str, uid: str) -> str:
    mean = w["mixing_mean_m"]
    ground, room = H - 3, H - 8
    top = max(320.0, mean * 1.35)
    y = lambda m: ground - min(m, top) / top * room  # noqa: E731
    tint = haze(no2, 10, 60)
    body = (f'<defs><linearGradient id="lid{uid}" x1="0" x2="0" y1="0" y2="1">'
            f'<stop offset="0" stop-color="{tint}" stop-opacity="0.22"/>'
            f'<stop offset="1" stop-color="{tint}" stop-opacity="0.75"/></linearGradient></defs>')
    if hourly:
        pts = [(_hour_x(i, 2), y(h["m"])) for i, h in enumerate(hourly)]
        line = smooth(pts)
        body += (f'<path d="{line} L{pts[-1][0]:.1f} {ground} L{pts[0][0]:.1f} {ground} Z" '
                 f'fill="url(#lid{uid})"/>')
        body += f'<path d="{line}" fill="none" stroke="{TEXT}" stroke-width="1.3" opacity="0.8"/>'
    else:
        body += (f'<rect x="0" y="{y(mean):.1f}" width="{W}" height="{ground - y(mean):.1f}" '
                 f'fill="url(#lid{uid})"/>'
                 f'<line x1="0" x2="{W}" y1="{y(mean):.1f}" y2="{y(mean):.1f}" stroke="{TEXT}" '
                 'stroke-width="1.3" opacity="0.8"/>')
    # the Cuatro Torres, to scale, standing in it
    x, towers = 104.0, ""
    for metres, width in TOWERS:
        towers += (f'<rect x="{x:.1f}" y="{y(metres):.1f}" width="{width}" '
                   f'height="{ground - y(metres):.1f}" rx="1"/>')
        x += width + 3.5
    low = "".join(f'<rect x="{x0}" y="{y(hm):.1f}" width="{wd}" height="{ground - y(hm):.1f}"/>'
                  for x0, wd, hm in ((6, 14, 28), (22, 10, 40), (34, 16, 22), (52, 12, 34),
                                     (66, 18, 26), (86, 12, 46)))
    body += (f'<g fill="{NIGHT}" stroke="#5B7086" stroke-width="1" stroke-linejoin="round">'
             f'{low}{towers}</g>'
             f'<line x1="0" x2="{W}" y1="{ground}" y2="{ground}" stroke="{HAIRLINE}" stroke-width="1"/>')
    below = mean < 230
    rank = w.get("mixing_rank", 0.5)
    note = (T(", very low for {month}", month=month) if rank <= 0.15
            else T(", high for {month}", month=month) if rank >= 0.85 else "")
    caption = (T("Below the tops of the Cuatro Torres: fumes stay near the street") if below
               else T("Above the Cuatro Torres: fumes spread up and thin out")) + note + "."
    return tile(T("Lid of air"), f"{num(mean)}<small>m</small>",
                _svg(body, T("Air mixes up to {m} metres on average", m=num(mean))), caption)


# --- wind --------------------------------------------------------------------------------
def wind_tile(w: dict, hourly: list[dict] | None, month: str) -> str:
    cx, cy, r = 28.0, 30.0, 25.0
    ticks = "".join(
        f'<line x1="{cx + (r - (4 if a % 90 == 0 else 2.2)) * math.sin(math.radians(a)):.1f}" '
        f'y1="{cy - (r - (4 if a % 90 == 0 else 2.2)) * math.cos(math.radians(a)):.1f}" '
        f'x2="{cx + r * math.sin(math.radians(a)):.1f}" y2="{cy - r * math.cos(math.radians(a)):.1f}"/>'
        for a in range(0, 360, 30))
    goes = math.radians(COMPASS.get(w["wind_from"], 0) + 180)  # arrows point where the air goes
    ln = 8 + min(w["wind_mean_kmh"], 25) / 25 * 7
    tx, ty = cx + ln * math.sin(goes), cy - ln * math.cos(goes)
    bx, by = cx - ln * math.sin(goes), cy + ln * math.cos(goes)
    head = "".join(
        f'<line x1="{tx:.1f}" y1="{ty:.1f}" x2="{tx - 6 * math.sin(goes + s):.1f}" '
        f'y2="{ty + 6 * math.cos(goes + s):.1f}"/>' for s in (-0.5, 0.5))
    body = (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="rgba(237,241,244,0.03)" stroke="{HAIRLINE}"/>'
            f'<g stroke="{MUTED}" stroke-width="1" opacity="0.7">{ticks}</g>'
            f'<text x="{cx}" y="{cy - r + 12.5}" text-anchor="middle" font-size="9" fill="{MUTED}">N</text>'
            f'<g stroke="{TEXT}" stroke-width="2" stroke-linecap="round">'
            f'<line x1="{bx:.1f}" y1="{by:.1f}" x2="{tx:.1f}" y2="{ty:.1f}"/>{head}</g>'
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="2.2" fill="{TEXT}"/>')
    if hourly:  # the day's speed, hour by hour, beside the dial
        speeds = [h["w"] for h in hourly]
        top = max(max(speeds), 10)
        pts = [(64 + i * (W - 68) / 23, 54 - s / top * 30) for i, s in enumerate(speeds)]
        line = smooth(pts)
        body += (f'<path d="{line} L{pts[-1][0]:.1f} 54 L{pts[0][0]:.1f} 54 Z" fill="{TEXT}" '
                 f'opacity="0.07"/><path d="{line}" fill="none" stroke="{MUTED}" stroke-width="1.4"/>'
                 f'<line x1="64" x2="{W - 4}" y1="54" y2="54" stroke="{HAIRLINE}"/>'
                 f'<text x="{W - 4}" y="{min(p[1] for p in pts) - 4:.1f}" text-anchor="end" '
                 f'font-size="9.5" fill="{MUTED}">{T("up to {n}", n=max(speeds))}</text>')
    rank = w.get("wind_rank", 0.5)
    note = (T(", very calm for {month}", month=month) if rank <= 0.15
            else T(", windy for {month}", month=month) if rank >= 0.85 else "")
    where = compass(w["wind_from"])
    return tile(T("Wind"), f"{w['wind_mean_kmh']}<small>km/h</small>",
                _svg(body, T("Wind from the {where}", where=where)),
                T("From the {where}", where=where) + f"{note}.")


# --- temperature -------------------------------------------------------------------------
def temp_tile(w: dict, hourly: list[dict] | None, uid: str, now_h: float | None) -> str:
    lo_t, hi_t = w["temperature_min_c"], w["temperature_max_c"]
    value = T("{lo} to {hi}", lo=_deg(lo_t), hi=_deg(hi_t))
    if not hourly:
        body = (f'<defs><linearGradient id="tb{uid}"><stop offset="0" stop-color="{temp_color(lo_t)}"/>'
                f'<stop offset="1" stop-color="{temp_color(hi_t)}"/></linearGradient></defs>'
                f'<rect x="4" y="22" width="{W - 8}" height="6" rx="3" fill="url(#tb{uid})"/>')
        return tile(T("Temperature"), value, _svg(body, T("Temperature range")), "")
    ts = [h["t"] for h in hourly]
    lo, hi = min(ts), max(ts)
    span = max(hi - lo, 5.0)
    base = lo - (span - (hi - lo)) / 2
    y = lambda t: H - 7 - (t - base) / span * (H - 16)  # noqa: E731
    pts = [(_hour_x(i), y(t)) for i, t in enumerate(ts)]
    line = smooth(pts)
    body = (f'<defs><linearGradient id="tg{uid}" x1="0" x2="0" y1="{y(hi):.1f}" y2="{y(lo):.1f}" '
            f'gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{temp_color(hi)}"/>'
            f'<stop offset="1" stop-color="{temp_color(lo)}"/></linearGradient>'
            f'<linearGradient id="tf{uid}" x1="0" x2="0" y1="0" y2="1">'
            f'<stop offset="0" stop-color="{temp_color(hi)}" stop-opacity="0.22"/>'
            f'<stop offset="1" stop-color="{temp_color(lo)}" stop-opacity="0"/></linearGradient></defs>'
            f'<path d="{line} L{pts[-1][0]:.1f} {H} L{pts[0][0]:.1f} {H} Z" fill="url(#tf{uid})"/>'
            f'<path d="{line}" fill="none" stroke="url(#tg{uid})" stroke-width="2.4" '
            'stroke-linecap="round"/>')
    i_lo, i_hi = ts.index(lo), ts.index(hi)
    for i, t in ((i_lo, lo), (i_hi, hi)):
        body += (f'<circle cx="{pts[i][0]:.1f}" cy="{pts[i][1]:.1f}" r="2.8" fill="{temp_color(t)}" '
                 f'stroke="{NIGHT}" stroke-width="1.5"/>')
    if now_h is not None and 0 <= now_h <= 23:
        k = int(now_h)
        f = now_h - k
        t_now = ts[k] + (ts[min(k + 1, 23)] - ts[k]) * f
        body += (f'<line x1="{_hour_x(now_h):.1f}" x2="{_hour_x(now_h):.1f}" y1="2" y2="{H}" '
                 f'stroke="{TEXT}" stroke-width="1" opacity="0.25"/>'
                 f'<circle cx="{_hour_x(now_h):.1f}" cy="{y(t_now):.1f}" r="3.8" fill="{TEXT}" '
                 f'stroke="{NIGHT}" stroke-width="2"/>')
    caption = T("Coldest around {cold}, warmest around {warm}.",
                cold=f"{hourly[i_lo]['h']:02d}:00", warm=f"{hourly[i_hi]['h']:02d}:00")
    return tile(T("Temperature"), value, _svg(body, T("Temperature through the day")), caption)


def _deg(v: float) -> str:
    v = round(v)
    return f"−{abs(v)}°" if v < 0 else f"{v}°"


# --- rain --------------------------------------------------------------------------------
def rain_tile(w: dict, hourly: list[dict] | None) -> str:
    mm = w["precipitation_mm"]
    dry = mm < 0.1
    value = T("Dry") if dry else f"{_mm(mm)}<small>mm</small>"
    if not hourly:
        return tile(T("Rain"), value, "", T("No rain expected.") if dry
                    else T("Over {n} h.", n=w["rain_hours"]))
    ps = [h["p"] for h in hourly]
    top = max(max(ps), 1.5)
    base, room, bw = H - 10, H - 16, 3.6
    bars = ""
    for i, p in enumerate(ps):
        x = _hour_x(i) - bw / 2
        if p < 0.05:
            bars += f'<circle cx="{_hour_x(i):.1f}" cy="{base - 1:.1f}" r="1" fill="{HAIRLINE}"/>'
        else:
            hgt = max(p / top * room, 3)
            bars += (f'<rect x="{x:.1f}" y="{base - hgt:.1f}" width="{bw}" height="{hgt:.1f}" rx="1.8" '
                     f'fill="{RAIN}" opacity="{0.55 + 0.45 * min(p / top, 1):.2f}"/>')
    axis = "".join(f'<text x="{_hour_x(h):.1f}" y="{H}" text-anchor="middle" font-size="9.5" '
                   f'fill="{MUTED}">{h:02d}</text>' for h in (0, 12, 23))
    body = bars + axis
    if dry:
        caption = T("No rain expected.")
    else:
        wet = ps.index(max(ps))
        caption = T("Over {n} h, heaviest around {when}. Rain cleans the air.",
                    n=w["rain_hours"], when=f"{hourly[wet]['h']:02d}:00")
    return tile(T("Rain"), value, _svg(body, T("Rain hour by hour")), caption)


def _mm(mm: float) -> str:
    return f"{mm:g}".replace(".", ",") if es() else f"{mm:g}"


# --- cloud -------------------------------------------------------------------------------
def sky_tile(w: dict, hourly: list[dict] | None, uid: str) -> str:
    value = T("{pct}<small>% cloud</small>", pct=w["cloud_cover_pct"])
    if not hourly:
        return tile(T("Sky"), value, "", "")
    cells, cw = "", (W - 10) / 24
    for i, h in enumerate(hourly):
        e = h["e"]
        sky = ("#0B1824" if e <= -8 else "#1D2E46" if e <= -2 else "#2E4F72" if e <= 6 else "#3E6F96")
        x = 5 + i * cw
        cells += (f'<rect x="{x + 0.6:.1f}" y="6" width="{cw - 1.2:.1f}" height="38" rx="2.4" fill="{sky}"/>'
                  f'<rect x="{x + 0.6:.1f}" y="6" width="{cw - 1.2:.1f}" height="38" rx="2.4" '
                  f'fill="#C9D4DD" opacity="{h["c"] / 100 * 0.62:.2f}"/>')
    axis = "".join(f'<text x="{5 + (hh + 0.5) * cw:.1f}" y="{H - 4}" text-anchor="middle" font-size="9.5" '
                   f'fill="{MUTED}">{hh:02d}</text>' for hh in (0, 12, 23))
    clearest = min(range(6, 20), key=lambda i: hourly[i]["c"])
    caption = (T("Clearest around {when}. Humidity {rh}%.", when=f"{hourly[clearest]['h']:02d}:00",
                 rh=w["humidity_pct"]) if "humidity_pct" in w else "")
    return tile(T("Sky"), value, _svg(cells + axis, T("Cloud cover hour by hour")), caption)


# --- daylight ----------------------------------------------------------------------------
def _bezier(t: float, p: list[tuple[float, float]]) -> tuple[float, float]:
    u = 1 - t
    return (u ** 3 * p[0][0] + 3 * u * u * t * p[1][0] + 3 * u * t * t * p[2][0] + t ** 3 * p[3][0],
            u ** 3 * p[0][1] + 3 * u * u * t * p[1][1] + 3 * u * t * t * p[2][1] + t ** 3 * p[3][1])


def daylight_tile(sun: dict, uid: str, now_h: float | None) -> str:
    rise_h, set_h = (int(sun[k][:2]) + int(sun[k][3:]) / 60 for k in ("rise", "set"))
    mins = round((set_h - rise_h) * 60)
    horizon = H - 15
    p = [(16.0, horizon), (46.0, -6.0), (114.0, -6.0), (144.0, horizon)]
    arc = f"M{p[0][0]} {p[0][1]} C{p[1][0]} {p[1][1]} {p[2][0]} {p[2][1]} {p[3][0]} {p[3][1]}"
    body = (f'<defs><radialGradient id="sg{uid}"><stop offset="0" stop-color="{WARM}" stop-opacity="0.55"/>'
            f'<stop offset="1" stop-color="{WARM}" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="sf{uid}" x1="0" x2="0" y1="0" y2="1">'
            f'<stop offset="0" stop-color="{WARM}" stop-opacity="0.28"/>'
            f'<stop offset="1" stop-color="{WARM}" stop-opacity="0.02"/></linearGradient></defs>'
            f'<line x1="2" x2="{W - 2}" y1="{horizon}" y2="{horizon}" stroke="{HAIRLINE}"/>'
            f'<path d="{arc}" fill="none" stroke="{MUTED}" stroke-width="1.3" stroke-dasharray="2 3.5" '
            'opacity="0.7"/>')
    f = None if now_h is None else (now_h - rise_h) / (set_h - rise_h)
    if f is not None and 0 <= f <= 1:
        n = 24
        trace = [_bezier(f * k / n, p) for k in range(n + 1)]
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in trace)
        sx, sy = trace[-1]
        body += (f'<path d="{d} L{sx:.1f} {horizon} L{p[0][0]} {horizon} Z" fill="url(#sf{uid})"/>'
                 f'<path d="{d}" fill="none" stroke="{WARM}" stroke-width="2" stroke-linecap="round"/>'
                 f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="11" fill="url(#sg{uid})"/>'
                 f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.6" fill="{WARM}"/>')
    else:
        sx, sy = _bezier(0.5, p)
        dim = 0.35 if f is not None else 0.8
        body += f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="3.6" fill="{WARM}" opacity="{dim}"/>'
    for x, when in ((p[0][0], sun["rise"]), (p[3][0], sun["set"])):
        body += f'<text x="{x}" y="{H}" text-anchor="middle" font-size="9.5" fill="{MUTED}">{when}</text>'
    if f is None:
        caption = T("Sunrise to sunset.")
    elif f < 0:
        caption = T("The sun rises at {time}.", time=sun["rise"])
    elif f > 1:
        caption = T("The sun set at {time}.", time=sun["set"])
    else:
        caption = T("The sun sets at {time}.", time=sun["set"])
    return tile(T("Daylight"), f"{mins // 60}<small>h</small> {mins % 60:02d}<small>min</small>",
                _svg(body, T("Sunrise {rise}, sunset {set}", rise=sun["rise"], set=sun["set"])),
                caption)


def weather_tiles(day: dict, no2: float, month: str, now_h: float | None, full: bool) -> str:
    w, hourly, uid = day["weather"], day.get("hourly"), day["date"].replace("-", "")
    tiles = [lid_tile(w, hourly, no2, month, uid), wind_tile(w, hourly, month),
             temp_tile(w, hourly, uid, now_h), rain_tile(w, hourly)]
    if full:
        if "cloud_cover_pct" in w:
            tiles.append(sky_tile(w, hourly, uid))
        if day.get("sun"):
            tiles.append(daylight_tile(day["sun"], uid, now_h))
    return f'<div class="tiles">{"".join(tiles)}</div>'
