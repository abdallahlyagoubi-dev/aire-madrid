"""Find a Madrid address without a geocoding service.

The city's official street directory (Callejero oficial, datos.madrid.es dataset 213605,
"direcciones vigentes") lists every current street number with its coordinates. `build()`
reduces it to street, number and position (app/assets/madrid_addresses.parquet, about
2 MB); `find()` matches what someone types against it. Nothing typed leaves the app, and
there is no rate limit or key.

Matching is forgiving about the ways people write Madrid addresses: accents, case, "C/",
"Avda.", "Pº", "de la", a comma before the number, a floor after it ("Mayor 5, 3º A").
A typo gets the closest streets as suggestions instead of a guess. A number that doesn't
exist snaps to the nearest one on the same side of the street.
"""

from __future__ import annotations

import difflib
import io
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from aire import config

DATASET = "213605-0-callejero-oficial-madrid"
RESOURCE = "213605-4-callejero-oficial-madrid-csv"  # direcciones vigentes, with coordinates
ASSET = config.REPO_ROOT / "app" / "assets" / "madrid_addresses.parquet"

# Street types as people write them -> the directory's VIA_CLASE (accents stripped).
TYPES = {
    "calle": "CALLE", "c": "CALLE", "cl": "CALLE", "cll": "CALLE",
    "avenida": "AVENIDA", "av": "AVENIDA", "avd": "AVENIDA", "avda": "AVENIDA",
    "paseo": "PASEO", "p": "PASEO", "po": "PASEO", "pso": "PASEO",
    "plaza": "PLAZA", "pl": "PLAZA", "pza": "PLAZA", "plz": "PLAZA",
    "glorieta": "GLORIETA", "glta": "GLORIETA", "ronda": "RONDA", "rda": "RONDA",
    "camino": "CAMINO", "cno": "CAMINO", "carretera": "CARRETERA", "ctra": "CARRETERA",
    "travesia": "TRAVESIA", "trva": "TRAVESIA", "costanilla": "COSTANILLA",
    "cuesta": "CUESTA", "pasaje": "PASAJE", "psje": "PASAJE", "callejon": "CALLEJON",
    "plazuela": "PLAZUELA", "bulevar": "BULEVAR", "pasadizo": "PASADIZO",
}
PARTICLES = {"de", "del", "la", "las", "los", "el", "y", "d"}
_SMALL = {"de", "del", "la", "las", "los", "el", "y", "e", "en", "a"}
_DMS = re.compile(r"(\d+)°(\d+)'([\d.]+)''\s*([NSEW])")


def fold(text: str) -> str:
    """Lowercase, no accents, letters and digits only."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9ñ]+", " ", text.replace("ñ", "n")).strip()


def key(name: str) -> str:
    """A street name reduced to what identifies it: no type, no particles."""
    tokens = fold(name).split()
    while tokens and tokens[0] in TYPES:
        tokens = tokens[1:]
    return " ".join(t for t in tokens if t not in PARTICLES)


def _dms(series: pd.Series) -> np.ndarray:
    parts = series.str.extract(_DMS)
    value = parts[0].astype(float) + parts[1].astype(float) / 60 + parts[2].astype(float) / 3600
    return np.where(parts[3].isin(["S", "W"]), -value, value)


def _title(words: str) -> str:
    out = []
    for i, w in enumerate(words.lower().split()):
        out.append(w if i and w in _SMALL else w[:1].upper() + w[1:])
    return " ".join(out)


def build(raw: bytes) -> pd.DataFrame:
    """The directory CSV (latin-1, ';') -> one row per street number."""
    df = pd.read_csv(io.BytesIO(raw), sep=";", encoding="latin-1", dtype=str)
    df = df[df.CLASE_APP.str.strip() == "NUMERO"].copy()
    name = df.VIA_NOMBRE_ACENTOS.str.strip()
    particle = df.VIA_PAR.fillna("").str.strip().str.lower()
    street = (df.VIA_CLASE.str.strip().map(_title) + " "
              + particle.where(particle == "", particle + " ") + name.map(_title))
    out = pd.DataFrame({
        "street": street.str.replace(r"\s+", " ", regex=True),
        "street_type": df.VIA_CLASE.str.strip().map(fold).str.upper(),
        "key": name.map(key),
        "number": pd.to_numeric(df.NUMERO, errors="coerce"),
        "letter": df.CALIFICADOR.fillna("").str.strip().str.upper(),
        "lon": _dms(df.LONGITUD), "lat": _dms(df.LATITUD),
    }).dropna(subset=["number", "lon", "lat"])
    out["number"] = out.number.astype("int32")
    out[["lon", "lat"]] = out[["lon", "lat"]].astype("float32")
    for c in ("street", "street_type", "key", "letter"):
        out[c] = out[c].astype("category")
    return out.sort_values(["key", "street", "number", "letter"]).reset_index(drop=True)


def download(timeout: int = 180) -> bytes:
    """The current address list. Its file name carries a date, so ask the portal's API."""
    import requests

    from aire.extract import USER_AGENT

    api = "https://datos.madrid.es/api/3/action/package_show?id={package}"
    resp = requests.get(api.format(package=DATASET), timeout=60, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    resources = resp.json()["result"]["resources"]
    url = next(r["url"] for r in resources
               if RESOURCE in (r.get("id"), r.get("name")) or "direccionesvigentes" in r["url"])
    data = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    data.raise_for_status()
    return data.content


def write_asset(raw: bytes, path: Path = ASSET) -> Path:
    build(raw).to_parquet(path, compression="zstd", index=False)
    return path


@lru_cache(maxsize=2)
def load(path: Path = ASSET) -> pd.DataFrame:
    return pd.read_parquet(path)


@dataclass
class Found:
    query: str
    street: str | None = None     # as the city writes it: "Calle de Alcalá"
    number: int | None = None     # the number found (may differ from the one asked for)
    asked: int | None = None
    lon: float | None = None
    lat: float | None = None
    note: str = ""                # e.g. "No 999 on that street; the nearest is 461."
    suggestions: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.street is not None

    @property
    def label(self) -> str:
        return f"{self.street}, {self.number}" if self.number is not None else str(self.street)


def _split(text: str) -> tuple[str, str | None, int | None, str]:
    """(street words, type, number, letter). The number is the first one after the
    street's words, so '26 de Abril 2' and 'Mayor 5, 3º A' both work."""
    tokens = fold(text).split()
    street_type = TYPES.get(tokens[0]) if tokens else None
    number, letter, cut = None, "", len(tokens)
    for i, t in enumerate(tokens):
        m = re.fullmatch(r"(\d+)([a-z]?)", t)
        if m and any(re.search("[a-z]", x) for x in tokens[:i]) and \
                not (i + 1 < len(tokens) and tokens[i + 1] in PARTICLES):
            number, letter, cut = int(m.group(1)), m.group(2).upper(), i
            break
    return " ".join(tokens[:cut]), street_type, number, letter


def find(text: str, addresses: pd.DataFrame | None = None) -> Found:
    addresses = load() if addresses is None else addresses
    words, street_type, number, letter = _split(text)
    k = key(words)
    found = Found(query=text, asked=number)
    if not k:
        return found
    keys = addresses.key.cat.categories
    if k in keys:
        candidates = addresses[addresses.key == k]
    else:
        close = difflib.get_close_matches(k, keys, n=4, cutoff=0.8)
        if len(close) == 1 or (close and difflib.SequenceMatcher(None, k, close[0]).ratio() >= 0.9):
            candidates = addresses[addresses.key == close[0]]
        else:
            close = close or difflib.get_close_matches(k, keys, n=4, cutoff=0.6)
            found.suggestions = [addresses[addresses.key == c].street.iloc[0] for c in close]
            return found
    # Same name, several types (Calle / Plaza / Travesía de X): the type typed wins,
    # otherwise the one with the most numbers, i.e. the main street.
    by_type = candidates.groupby("street", observed=True).size().sort_values(ascending=False)
    if street_type:
        typed = [s for s in by_type.index
                 if candidates[candidates.street == s].street_type.iloc[0] == street_type]
        street = typed[0] if typed else by_type.index[0]
    else:
        street = by_type.index[0]
    rows = candidates[candidates.street == street]
    found.street = street

    if number is None:
        mid = rows.iloc[len(rows) // 2]  # no number: the middle of the street
        found.lon, found.lat = float(mid.lon), float(mid.lat)
        found.note = "No number given, so this is a point midway along it."
        return found
    exact = rows[(rows.number == number) & ((rows.letter == letter) | (letter == ""))]
    if exact.empty:
        same_side = rows[rows.number % 2 == number % 2]
        pool = same_side if not same_side.empty else rows
        exact = pool.iloc[[int(np.argmin(np.abs(pool.number.to_numpy() - number)))]]
        found.note = f"There's no number {number} on that street; the nearest is {exact.number.iloc[0]}."
    hit = exact.iloc[0]
    found.number, found.lon, found.lat = int(hit.number), float(hit.lon), float(hit.lat)
    return found


__all__ = ["find", "build", "write_asset", "Found", "fold", "key"]
