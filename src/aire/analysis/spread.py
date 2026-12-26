"""From station readings to all 128 neighbourhoods, for every pollutant.

Each pollutant is spread by the method that predicted hidden stations best (each station
hidden in turn, predicted from the others; see `validate`, scored in reports/pollutants.json):

* NO2: a slope across the city plus the traffic within about 250 m (aire.traffic);
* ozone: worked out from NO2. Traffic fumes destroy ozone, so ozone is low exactly where
  NO2 is high, and "ozone + k × NO2" is much smoother across the city than ozone itself.
  That total is spread, then each neighbourhood's own NO2 is taken back out;
* PM10 and PM2.5: one value for the whole city. They come mostly from the wider region, and
  no method placed them better than the plain average of the stations;
* SO2: also one value. Two or three stations still measure it, too few to test a method on
  or to work a range out from, so its range comes from the years when ten stations did.

Everything here is linear regression, so a day takes a millisecond and the whole history
can be rebuilt. Ranges are 90% prediction intervals for a new spot in the neighbourhood.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from aire import config, traffic
from aire.geo import to_km, to_lonlat

LEVEL = 0.90
# Student's t for a 90% range, by degrees of freedom from 1 to 30. A table, so the dashboard
# can spread the live readings without installing scipy.
T90 = (6.314, 2.920, 2.353, 2.132, 2.015, 1.943, 1.895, 1.860, 1.833, 1.812, 1.796, 1.782, 1.771,
       1.761, 1.753, 1.746, 1.740, 1.734, 1.729, 1.725, 1.721, 1.717, 1.714, 1.711, 1.708, 1.706,
       1.703, 1.701, 1.699, 1.697)
AREAS_ASSET = config.REPO_ROOT / "app" / "assets" / "madrid_areas.npz"
MIN_STATIONS = 8  # fewer than this and a pollutant isn't spread at all
MIN_NO2_STATIONS = 12
MIN_PM25_STATIONS = 4  # there were only 6 until 2018; PM2.5 hardly varies across the city
MIN_AVERAGE = {"PM10": MIN_STATIONS, "PM2.5": MIN_PM25_STATIONS, "SO2": 1}

# Ozone's k (µg/m³ of ozone, or days, per µg/m³ of NO2) and how the total is spread. Each
# was picked on hidden stations; the neighbouring values of k did nearly as well.
OZONE = {"day": (0.75, True), "hour": (0.5, False), "days_over": (1.5, True)}


@dataclass(frozen=True)
class Areas:
    """The neighbourhoods as averages over points spread across each one."""

    names: tuple[str, ...]
    centre: np.ndarray  # km
    mean: np.ndarray  # (n, 4): the average of [1, east, north, traffic]
    outer: np.ndarray  # (n, 4, 4): the average of its outer product, for the variance


@lru_cache(maxsize=1)
def areas() -> Areas:
    """Read from the file built by `aire traffic` (building it takes a few seconds)."""
    if not AREAS_ASSET.exists():
        return build_areas()
    with np.load(AREAS_ASSET) as f:
        return Areas(tuple(str(n) for n in f["names"]), f["centre"], f["mean"], f["outer"])


def write_areas() -> None:
    a = build_areas()
    np.savez_compressed(AREAS_ASSET, names=np.array(a.names), centre=a.centre.round(4),
                        mean=a.mean.round(5), outer=a.outer.round(5))
    areas.cache_clear()


def build_areas() -> Areas:
    from aire.analysis import neighbourhoods as nb

    names, centres, means, outers = [], [], [], []
    for b in nb.load_barrios():
        pts = nb.sample_points(b["rings"], 0.15)
        x = np.column_stack([np.ones(len(pts)), pts, traffic.intensity(pts)])
        names.append(b["name"])
        centres.append(pts.mean(axis=0))
        means.append(x.mean(axis=0))
        outers.append(x.T @ x / len(x))
    return Areas(tuple(names), np.array(centres), np.array(means), np.array(outers))


def station_design(stations: pd.DataFrame) -> np.ndarray:
    """[1, east, north, traffic] at each station."""
    xy = to_km(stations.longitude, stations.latitude)
    return np.column_stack([np.ones(len(xy)), xy, traffic.intensity(xy)])


@dataclass
class Fit:
    beta: np.ndarray
    cov: np.ndarray  # (X'X)^-1
    sigma: float
    dof: int
    cols: list[int]

    def at(self, a: Areas) -> tuple[np.ndarray, np.ndarray]:
        """Estimate and standard error of a new spot, for every neighbourhood."""
        mean = a.mean[:, self.cols] @ self.beta
        var = np.einsum("nij,ji->n", a.outer[np.ix_(range(len(a.names)), self.cols, self.cols)],
                        self.cov)
        return mean, self.sigma * np.sqrt(1 + var)

    @property
    def t(self) -> float:
        return T90[self.dof - 1] if self.dof <= len(T90) else 1.645 + 1.56 / self.dof


def regress(x: np.ndarray, y: np.ndarray, cols: list[int]) -> Fit:
    x = x[:, cols]
    cov = np.linalg.pinv(x.T @ x)
    beta = cov @ x.T @ y
    dof = max(len(y) - len(cols), 1)
    return Fit(beta, cov, float(np.sqrt(((y - x @ beta) ** 2).sum() / dof)), dof, cols)


FLAT, SLOPE, TRAFFIC = [0], [0, 1, 2], [0, 1, 2, 3]


def spread(readings: dict[str, pd.Series], stations: pd.DataFrame, *,
           ozone: str = "day") -> dict[str, dict]:
    """Every pollutant's neighbourhoods from one set of readings.

    readings: pollutant -> Series(station_code -> value); stations: indexed by code, with
    longitude and latitude. Returns pollutant -> {estimate, half} (arrays in the order of
    `areas().names`) or, for the particles, {city, half}. Pollutants with too few stations
    are left out."""
    a = areas()
    x = pd.DataFrame(station_design(stations), index=stations.index)
    out: dict[str, dict] = {}

    def rows(p: str) -> pd.Series:
        s = readings.get(p)
        return pd.Series(dtype=float) if s is None else s[s.index.isin(x.index)].dropna().astype(float)

    no2 = rows("NO2")
    no2_est = None
    if len(no2) >= MIN_NO2_STATIONS:
        f = regress(x.loc[no2.index].to_numpy(), no2.to_numpy(), TRAFFIC)
        est, se = f.at(a)
        # a straight line can run below anything measured; real air never reads zero
        no2_est = np.maximum(est, no2.min() / 2)
        out["NO2"] = {"estimate": no2_est, "half": f.t * se}

    o3 = rows("O3")
    both = o3.index.intersection(no2.index)
    if no2_est is not None and len(both) >= MIN_STATIONS:
        k, sloped = OZONE[ozone]
        f = regress(x.loc[both].to_numpy(), (o3[both] + k * no2[both]).to_numpy(),
                    SLOPE if sloped else FLAT)
        est, se = f.at(a)
        out["O3"] = {"estimate": np.maximum(est - k * no2_est, o3[both].min() / 2),
                     "half": f.t * se}

    for p, enough in MIN_AVERAGE.items():
        s = rows(p)
        if len(s) < enough:
            continue
        if p == "SO2":
            out[p] = {"city": float(s.mean()), "half": so2_half(float(s.mean()))}
            continue
        f = regress(np.ones((len(s), 1)), s.to_numpy(), FLAT)
        out[p] = {"city": float(f.beta[0]), "half": f.t * f.sigma * np.sqrt(1 + 1 / len(s))}
    return out


def so2_half(city: float) -> float:
    """The half-width of SO2's 90% range. Two readings can't give one, so it was measured on
    2014 to 2026: how far a third station was from the average of two others, nine times out
    of ten. About 4 µg/m³ up to an average of 6, then in proportion to the level."""
    return max(4.0, 0.65 * city)


def barrio_rows(estimate: np.ndarray, half: np.ndarray, stations: pd.DataFrame,
                digits: int = 1) -> list[dict]:
    """The rows the map and its cards read, one per neighbourhood."""
    a = areas()
    xy = to_km(stations.longitude, stations.latitude)
    names = stations.station_name.tolist()
    ranks = pd.Series(np.round(estimate, digits)).rank(method="min").astype(int)
    lonlat = to_lonlat(a.centre)
    out = []
    for i, name in enumerate(a.names):
        d = np.linalg.norm(xy - a.centre[i], axis=1)
        j = int(d.argmin())
        e, h = float(estimate[i]), float(half[i])
        out.append({"name": name, "lon": round(float(lonlat[i, 0]), 5),
                    "lat": round(float(lonlat[i, 1]), 5), "estimate": round(e, digits),
                    "low": round(max(e - h, 0.0), digits), "high": round(e + h, digits),
                    "rank": int(ranks[i]), "nearest_station": names[j],
                    "nearest_km": round(float(d[j]), 1)})
    return out


# --- Validation: every station hidden in turn ----------------------------------------------
def _hidden(x: np.ndarray, y: np.ndarray, cols: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Each row predicted from the others (exact for least squares), with the half-width of
    its 90% range."""
    n = len(y)
    pred, half = np.empty(n), np.empty(n)
    for i in range(n):
        keep = np.arange(n) != i
        f = regress(x[keep], y[keep], cols)
        xi = x[i, cols]
        pred[i] = xi @ f.beta
        half[i] = f.t * f.sigma * np.sqrt(1 + xi @ f.cov @ xi)
    return pred, half


def hidden_errors(readings: dict[str, pd.Series], stations: pd.DataFrame, *,
                  ozone: str = "day") -> pd.DataFrame:
    """One period's test: pollutant, station, method, absolute error, inside the range?"""
    x = pd.DataFrame(station_design(stations), index=stations.index)
    road = (stations.station_type == "urban traffic").astype(float)
    out = []

    def add(p, method, codes, truth, pred, half):
        for c, t, q, w in zip(codes, truth, pred, half, strict=True):
            out.append((p, int(c), method, abs(q - t), bool(abs(q - t) <= w)))

    def clean(p):
        s = readings.get(p)
        return pd.Series(dtype=float) if s is None else s[s.index.isin(x.index)].dropna().astype(float)

    no2, o3 = clean("NO2"), clean("O3")
    hidden_no2 = None
    if len(no2) >= MIN_NO2_STATIONS:
        xx, y = x.loc[no2.index].to_numpy(), no2.to_numpy()
        with_road = np.column_stack([xx[:, :3], road[no2.index].to_numpy()])
        for method, (m, cols) in {"average": (xx, FLAT), "slope": (with_road, TRAFFIC),
                                  "traffic": (xx, TRAFFIC)}.items():
            pred, half = _hidden(m, y, cols)
            add("NO2", method, no2.index, y, pred, half)
            if method == "traffic":
                hidden_no2 = pd.Series(pred, index=no2.index)
    if len(o3) >= MIN_STATIONS:
        for method, cols in {"average": FLAT, "slope": SLOPE}.items():
            pred, half = _hidden(x.loc[o3.index].to_numpy(), o3.to_numpy(), cols)
            add("O3", method, o3.index, o3.to_numpy(), pred, half)
        both = o3.index.intersection(no2.index)
        if hidden_no2 is not None and len(both) >= MIN_STATIONS:
            k, sloped = OZONE[ozone]
            pred, half = _hidden(x.loc[both].to_numpy(), (o3[both] + k * no2[both]).to_numpy(),
                                 SLOPE if sloped else FLAT)
            # the hidden station's NO2 is unknown too, so its own estimate is used
            add("O3", "from NO2", both, o3[both].to_numpy(),
                pred - k * hidden_no2[both].to_numpy(), half)
    for p in ("PM10", "PM2.5", "SO2"):  # SO2 only had this many stations until 2020
        s = clean(p)
        if len(s) >= MIN_STATIONS:
            for method, cols in {"average": FLAT, "slope": SLOPE}.items():
                pred, half = _hidden(x.loc[s.index].to_numpy(), s.to_numpy(), cols)
                add(p, method, s.index, s.to_numpy(), pred, half)
    return pd.DataFrame(out, columns=["pollutant", "station_code", "method", "error", "inside"])


CHOSEN = {"NO2": "traffic", "O3": "from NO2", "PM10": "average", "PM2.5": "average",
          "SO2": "average"}


def summarise(errors: pd.DataFrame, resamples: int = 4000) -> dict:
    """Average error per method, and how sure the ranking is: the share of station
    resamples in which the method beats the plain city average."""
    out = {}
    rng = np.random.default_rng(1)
    for p, g in errors.groupby("pollutant"):
        per = g.groupby(["method", "station_code"]).error.agg(["sum", "count"])
        base = per.loc["average"]
        rows = []
        for method, m in g.groupby("method"):
            s = per.loc[method].join(base, rsuffix="_avg", how="inner")
            gain = (s["sum_avg"] / s["count_avg"] - s["sum"] / s["count"]).to_numpy()
            pick = rng.integers(0, len(gain), (resamples, len(gain)))
            rows.append({"method": method, "mae": round(float(m.error.mean()), 2),
                         "coverage": round(float(m.inside.mean()), 2),
                         "beats_average": None if method == "average"
                         else round(float((gain[pick].mean(axis=1) > 0).mean()), 2),
                         "chosen": CHOSEN[p] == method})
        out[p] = sorted(rows, key=lambda r: r["mae"])
    return out
