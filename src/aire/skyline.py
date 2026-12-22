"""Madrid's skyline under today's air: the line under the site's name.

A line drawing of landmarks a Madrileño would name (west to east: the Royal Palace and
the Almudena's dome, Plaza de España's two towers, Telefónica on Gran Vía, the Metrópolis
dome, Torre Picasso, the leaning Puerta de Europa towers, and the Cuatro Torres), with a
haze behind it whose strength is today's place on the European index. On a clean day the sky
behind the towers is clear; on a day like 16 December 2026 (56 µg/m³ of NO₂, Moderate and
close to Poor) an amber band sits on them.
"""

from __future__ import annotations

import html

from aire.theme import MUTED, NIGHT, haze

W, H = 1000.0, 74.0  # drawing units; the ground is y = H


def _rect(x: float, w: float, h: float) -> str:
    return f"M{x:g} {H:g}V{H - h:g}H{x + w:g}V{H:g}"


def _poly(*pts: tuple[float, float]) -> str:
    """Points as (x, height above the ground)."""
    head, *rest = pts
    return f"M{head[0]:g} {H - head[1]:g}" + "".join(f"L{x:g} {H - y:g}" for x, y in rest) + "Z"


def _dome(cx: float, r: float, base: float) -> str:
    return f"M{cx - r:g} {H - base:g}A{r:g} {r:g} 0 0 1 {cx + r:g} {H - base:g}Z"


def buildings() -> list[str]:
    """Each landmark as one or more closed SVG paths (even-odd, so holes work)."""
    return [
        # Low city: a few blocks so the landmarks stand on a street, not on nothing.
        _rect(0, 34, 6), _rect(34, 22, 9),
        # Royal Palace: long, with a raised centre and corner pavilions.
        _poly((58, 0), (58, 15), (66, 15), (66, 13), (96, 13), (96, 18), (112, 18),
              (112, 13), (142, 13), (142, 15), (150, 15), (150, 0)),
        # Almudena Cathedral: nave, drum, dome, lantern.
        _rect(156, 30, 17), _rect(164, 14, 23), _dome(171, 9, 23), _rect(169.8, 2.4, 36),
        _rect(186, 30, 8), _rect(216, 16, 12),
        # Edificio España (stepped crown) and Torre de Madrid (slender).
        _poly((236, 0), (236, 40), (240, 40), (240, 44), (250, 44), (250, 40), (254, 40),
              (254, 0)),
        _poly((262, 0), (262, 50), (265, 52), (271, 52), (274, 50), (274, 0)),
        _rect(278, 26, 14), _rect(304, 20, 10),
        # Telefónica: the stepped Gran Vía tower with its mast.
        _poly((328, 0), (328, 30), (331, 30), (331, 36), (334, 36), (334, 41), (340, 41),
              (340, 36), (343, 36), (343, 30), (346, 30), (346, 0)),
        _rect(336.6, 0.8, 49),
        _rect(350, 22, 12),
        # Metrópolis: rounded corner building with its dome and the winged figure.
        _poly((376, 0), (376, 18), (380, 21), (396, 21), (400, 18), (400, 0)),
        _dome(388, 7, 21), _rect(387.4, 1.2, 33),
        _rect(404, 36, 9), _rect(440, 24, 13), _rect(464, 40, 8), _rect(504, 30, 15),
        _rect(534, 42, 10),
        # Torre Picasso: the plain white slab of AZCA.
        _poly((584, 0), (584, 46), (603, 46), (603, 0)),
        _rect(603, 24, 16), _rect(627, 18, 11),
        # Puerta de Europa: the two towers leaning into each other over Plaza de Castilla.
        _poly((652, 0), (664, 0), (676, 42), (664, 42)),
        _poly((716, 0), (704, 0), (692, 42), (704, 42)),
        _rect(722, 30, 12),
        # Cuatro Torres. Torre Cepsa: two legs and the open frame at the top.
        _poly((764, 0), (764, 64), (786, 64), (786, 0))
        + _poly((768, 54.5), (768, 61), (782, 61), (782, 54.5)),
        # Torre PwC: rounded, with the crown of its rooftop garden.
        _poly((796, 0), (796, 56), (799, 60), (812, 60), (815, 56), (815, 0)),
        # Torre de Cristal: the tallest, the glass box of its top garden slanting.
        _poly((826, 0), (826, 69), (845, 71), (845, 0)),
        # Torre Emperador: tapering in at the top.
        _poly((856, 0), (856, 60), (858, 63), (872, 63), (874, 60), (874, 0)),
        _rect(880, 28, 11), _rect(908, 34, 7), _rect(942, 26, 10), _rect(968, 32, 6),
    ]


BEACON = (835.5, H - 71 - 2.2)  # the aviation light on Torre de Cristal


def haze_strength(position: float | None) -> float:
    """0 (clear) to 1 (thick), from aire.airindex.position: clear up to a third of the way
    through Fair (15 µg/m³ of NO₂, 73 of ozone), thick from Poor (60 and 120)."""
    if position is None:
        return 0.15
    return min(max((position - 4 / 3) / (3 - 4 / 3), 0.0), 1.0)


def svg(position: float | None = None, label: str = "", uid: str = "sky") -> str:
    """The drawing. Outlines are drawn first and all the shapes filled over them, so only
    the silhouette's outer edge shows: one continuous skyline, no seams between blocks."""
    k = haze_strength(position)
    color = haze(position if position is not None else 4 / 3, 1, 3)
    shapes = "".join(f'<path d="{d}"/>' for d in buildings())
    cx, r = 540.0, 470.0  # the smog sits over the centre and fades out before either edge
    flat = f"translate({cx:g} {H:g}) scale(1 0.15) translate({-cx:g} {-H:g})"
    return (
        f'<svg class="skyline" viewBox="0 0 {W:g} {H:g}" preserveAspectRatio="xMidYMax meet" '
        f'role="img" aria-label="{html.escape(label or "Madrid skyline")}">'
        f'<defs><radialGradient id="{uid}-smog" gradientUnits="userSpaceOnUse" cx="{cx:g}" '
        f'cy="{H:g}" r="{r:g}" gradientTransform="{flat}">'
        + "".join(f'<stop offset="{o:g}" stop-color="{color}" '
                  f'stop-opacity="{(0.16 + 0.5 * k) * f:.3f}"/>'
                  for o, f in ((0, 1), (0.25, 0.78), (0.5, 0.42), (0.75, 0.13), (1, 0)))
        + '</radialGradient></defs>'
        f'<rect width="{W:g}" height="{H:g}" fill="url(#{uid}-smog)"/>'
        f'<g fill="none" stroke="{MUTED}" stroke-opacity="0.6" stroke-width="2" '
        f'stroke-linejoin="round">{shapes}</g>'
        f'<g fill="{NIGHT}" fill-rule="evenodd" stroke="none">{shapes}</g>'
        f'<circle class="beacon" cx="{BEACON[0]:g}" cy="{BEACON[1]:g}" r="1.6" fill="#FF6A5C"/>'
        "</svg>"
    )


__all__ = ["svg", "haze_strength", "buildings"]
