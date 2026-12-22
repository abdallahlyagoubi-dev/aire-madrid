"""Design tokens shared by the dashboard and the HTML it generates.

The page is Madrid's night sky; pollution is drawn as warm haze that gets brighter as
concentrations rise. Colour is used for concentration only. Anything you can click is
clear-sky blue.
"""

from __future__ import annotations

NIGHT, RAISED, HAIRLINE = "#0E1A26", "#132433", "#22364A"
TEXT, MUTED, SKY = "#EDF1F4", "#9AACBB", "#7CC4F0"
# Concentration: cool and dim when clean, warm and bright when polluted (monotonic lightness).
HAZE = ["#4F7A93", "#8E9479", "#C9A35F", "#EBA24A", "#FFC27A"]
# The European index's six ratings, Good to Extremely poor. Unlike the haze they need telling
# apart at a glance, colour-blind or not: neighbours differ by 11+ (OKLab) in every simulation.
INDEX = ["#3D84B8", "#7DBB8C", "#F0D06A", "#EE8238", "#CC3B40", "#8A3F93"]
ZONES = ["#123049", "#1E3340", "#33372F", "#4B3B24"]  # clean → over the legal limit
FONT = "Archivo, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _to_oklab(hex_color: str) -> tuple[float, float, float]:
    r, g, b = (_srgb_to_linear(int(hex_color[i:i + 2], 16) / 255) for i in (1, 3, 5))
    lo = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * lo + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * lo - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * lo + 0.7827717662 * m - 0.8086757660 * s)


def _from_oklab(lab: tuple[float, float, float]) -> str:
    L, a, b = lab
    lo = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * lo - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * lo + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * lo - 0.7034186147 * m + 1.7076147010 * s)
    return "#" + "".join(f"{round(_linear_to_srgb(c) * 255):02X}" for c in rgb)


def haze(value: float, lo: float, hi: float, stops: list[str] = HAZE) -> str:
    """Colour for a concentration: the haze ramp spread over [lo, hi], interpolated in
    OKLab so equal steps in value look like equal steps in colour. Clipped at both ends."""
    t = 0.0 if hi == lo else min(max((value - lo) / (hi - lo), 0.0), 1.0)
    pos = t * (len(stops) - 1)
    i = min(int(pos), len(stops) - 2)
    f = pos - i
    a, b = _to_oklab(stops[i]), _to_oklab(stops[i + 1])
    return _from_oklab(tuple(x + (y - x) * f for x, y in zip(a, b, strict=True)))


def index_color(position: float) -> str:
    """Colour for a place on the index (aire.airindex.position): each rating's own colour in
    the middle of its band, blending towards the next. One pollutant's map uses it, so the
    same colour means the same rating on every map."""
    return haze(position, 0.5, 5.5, INDEX)


def dim(color: str, amount: float = 0.72) -> str:
    """A colour sunk towards the page's background, for bands behind the dots."""
    a, b = _to_oklab(color), _to_oklab(NIGHT)
    return _from_oklab(tuple(x + (y - x) * amount for x, y in zip(a, b, strict=True)))
