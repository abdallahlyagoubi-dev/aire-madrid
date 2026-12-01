"""Build app/assets/madrid_barrios.json: simplified outlines of Madrid's 128 barrios.

The dashboard draws its own map from these outlines instead of loading tiles from an
external tile server, so the map can't fail because a third-party server is blocked,
rate-limited or down.

Source: Code for America "click_that_hood" (public/data/madrid.geojson).
Usage:  python scripts/build_map_asset.py path/to/madrid.geojson
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

# Madrid Central covered the Centro district; these are its six barrios.
CENTRO = {"Palacio", "Embajadores", "Cortes", "Justicia", "Universidad", "Sol"}
TOLERANCE = 0.00025  # degrees, about 25 m: invisible at city scale


def simplify(points: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker line simplification."""
    if len(points) < 3:
        return points
    start, end = points[0], points[-1]
    seg = end - start
    norm = np.hypot(*seg)
    if norm == 0:
        dists = np.hypot(*(points - start).T)
    else:
        d = points - start
        dists = np.abs(seg[0] * d[:, 1] - seg[1] * d[:, 0]) / norm
    i = int(np.argmax(dists))
    if dists[i] > tol:
        left = simplify(points[: i + 1], tol)
        right = simplify(points[i:], tol)
        return np.vstack([left[:-1], right])
    return np.vstack([start, end])


def main(src: str) -> None:
    gj = json.loads(Path(src).read_text())
    out = []
    for feature in gj["features"]:
        geom = feature["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        rings = []
        for poly in polys:
            ring = np.array(poly[0], dtype=float)  # outer ring only
            s = simplify(ring, TOLERANCE)
            if len(s) >= 4:
                rings.append(np.round(s, 5).tolist())
        name = feature["properties"]["name"]
        out.append({"name": name, "centro": name in CENTRO, "rings": rings})
    dest = Path(__file__).resolve().parents[1] / "app" / "assets" / "madrid_barrios.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    n_points = sum(len(r) for b in out for r in b["rings"])
    print(f"{len(out)} barrios, {n_points} points, {dest.stat().st_size / 1024:.0f} KB -> {dest}")


if __name__ == "__main__":
    main(sys.argv[1])
