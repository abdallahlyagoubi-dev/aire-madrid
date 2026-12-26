"""One moment of the city's air: now, or a forecast day.

A moment is a dict of pollutant -> {city, stations, barrios}; the particles and SO2 have no
`barrios`, because they get one value for the whole city. The Today and Map pages and "ask
the data" all rate a moment with these functions, so they can't disagree.
"""

from __future__ import annotations

from collections import Counter

from aire import airindex


def forecast_days(live: dict | None) -> dict[str, dict]:
    """date -> moment, from reports/live_forecast.json."""
    return {d["date"]: {"NO2": {k: d[k] for k in ("city", "stations", "barrios")},
                        **d.get("pollutants", {})}
            for d in (live or {}).get("days", []) if d.get("barrios")}


def by_area(blocks: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """neighbourhood -> pollutant -> {value, low, high}; the city's value for the particles and SO2."""
    names = next((  # NO2 is always spread; ozone too, except on a night its stations failed
        [r["name"] for r in b["barrios"]] for b in blocks.values() if b.get("barrios")), [])
    out: dict[str, dict[str, dict]] = {n: {} for n in names}
    for p, b in blocks.items():
        if b.get("barrios"):
            for r in b["barrios"]:
                out[r["name"]][p] = {"value": r["estimate"], "low": r["low"], "high": r["high"]}
        else:
            for n in names:
                out[n][p] = b["city"]
    return out


def by_station(blocks: dict[str, dict]) -> dict[str, dict]:
    """station -> {code, type, values: {pollutant: {value, low, high}}}."""
    out: dict[str, dict] = {}
    for p in airindex.POLLUTANTS:
        for s in blocks.get(p, {}).get("stations", []):
            out.setdefault(s["name"], {"code": str(s["code"]), "type": s["type"], "values": {}})
            out[s["name"]]["values"][p] = s
    return out


def rated(areas: dict[str, dict[str, dict]]) -> dict[str, dict]:
    return {n: airindex.overall({p: v["value"] for p, v in ps.items()}) for n, ps in areas.items()}


def city_level(ratings: dict[str, dict]) -> tuple[int, str, int]:
    """(the rating most neighbourhoods have, what sets it in most of them, how many have it).
    A tie goes to the worse rating, as in aire.analysis.pollutants.city_rating."""
    levels = Counter(r["level"] for r in ratings.values())
    top = max(levels, key=lambda k: (levels[k], k))
    causes = Counter(r["cause"] for r in ratings.values() if r["level"] == top)
    return top, causes.most_common(1)[0][0], levels[top]
