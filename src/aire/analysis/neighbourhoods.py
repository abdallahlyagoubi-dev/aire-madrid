"""Estimate NO2 in each of Madrid's 128 neighbourhoods (barrios) from the station network.

Two dozen stations can't measure 128 neighbourhoods, so this module interpolates between
them and says how sure it is. Which interpolation? The one that predicts stations it
hasn't seen best. Several candidates are scored by leave-one-out validation (each station
is predicted from all the others) on every complete year, and the one with the lowest
error over all of them draws every year's map, so years can be compared:

* network mean: every neighbourhood gets the network average (the baseline to beat);
* gradient: a plane fitted across the city (NO2 changes steadily in one direction);
* Gaussian process: kriging, which lets NO2 rise and fall locally around stations;
* gradient + Gaussian process: a plane, with kriging on what the plane misses;
* traffic: a plane plus the traffic counted within about 250 m (aire.traffic).

Inverse-distance weighting is scored too, for reference. It gives no uncertainty, so it
can't draw the map.

The first four can only tell roadside stations from the rest, so they estimate how much
higher those read and describe the level away from main roads. The traffic method measures
the traffic around every point instead, so its estimates include the busy streets.

A neighbourhood's estimate is the average over points spread across its area. Its range is
a 90% interval for a spot in it. The same intervals are checked on the left-out stations:
about 9 in 10 should fall inside them.
"""

from __future__ import annotations

import json
import logging
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.path import Path as PolygonPath
from scipy import stats
from sklearn.exceptions import ConvergenceWarning
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

from aire import config
from aire.geo import to_km, to_lonlat
from aire.traffic import intensity as traffic_intensity

log = logging.getLogger(__name__)

BARRIOS_FILE = config.REPO_ROOT / "app" / "assets" / "madrid_barrios.json"
POLLUTANT = "NO2"
GRID_KM = 0.3  # spacing of the points averaged over each neighbourhood
MIN_STATIONS = 8
LEVEL = 0.90
METHODS = ("network_mean", "gradient", "traffic", "gp", "gradient_gp")
METHOD_LABELS = {
    "network_mean": "Network average",
    "gradient": "City-wide gradient",
    "traffic": "City-wide gradient plus nearby traffic",
    "gp": "Gaussian process (kriging)",
    "gradient_gp": "Gradient plus Gaussian process",
    "idw": "Inverse-distance weighting",
}
SIMPLICITY = {m: i for i, m in enumerate(METHODS)}  # ties go to the simpler method


def load_barrios(path: Path = BARRIOS_FILE) -> list[dict]:
    return json.loads(path.read_text())


def sample_points(rings: list[list[list[float]]], spacing_km: float = GRID_KM) -> np.ndarray:
    """A regular grid of points (in km) inside a neighbourhood's outline.

    Always returns at least one point (the vertex average of the largest ring), so
    neighbourhoods smaller than one grid cell still get an estimate.
    """
    polys = [to_km(*np.array(r).T) for r in rings]
    allpts = np.vstack(polys)
    (x0, y0), (x1, y1) = allpts.min(axis=0), allpts.max(axis=0)
    gx, gy = np.meshgrid(np.arange(x0, x1 + spacing_km, spacing_km),
                         np.arange(y0, y1 + spacing_km, spacing_km))
    grid = np.column_stack([gx.ravel(), gy.ravel()])
    inside = np.zeros(len(grid), dtype=bool)
    for p in polys:
        inside |= PolygonPath(p).contains_points(grid)
    if inside.any():
        return grid[inside]
    return max(polys, key=len).mean(axis=0, keepdims=True)


def load_stations(con, year: int, pollutant: str = POLLUTANT) -> pd.DataFrame:
    """Annual means for one year, for stations with a complete enough record."""
    return con.execute(
        """
        select a.station_code, a.station_name, s.station_type, s.longitude, s.latitude,
               a.mean_value as value
        from mart_annual_station a join dim_station s using (station_code)
        where a.pollutant = ? and a.year = ? and a.meets_data_capture
        order by a.station_code
        """,
        [pollutant, year],
    ).df()


def complete_years(con, pollutant: str = POLLUTANT) -> list[int]:
    df = con.execute(
        """
        select year from mart_annual_station
        where pollutant = ? and meets_data_capture
        group by year having count(*) >= ?
        order by year
        """,
        [pollutant, MIN_STATIONS],
    ).df()
    return [int(y) for y in df.year]


# --- The candidate models ---------------------------------------------------------------
def _is_traffic(df: pd.DataFrame) -> np.ndarray:
    return (df.station_type == "urban traffic").to_numpy(dtype=float)


@dataclass
class Surface:
    """A fitted model of the background level, plus the roadside increment."""

    method: str
    roadside_increment: float
    beta: np.ndarray  # regression coefficients: [const, roadside, (east, north)]
    xtx_inv: np.ndarray
    sigma: float  # residual standard deviation of the regression
    dof: int
    gp: GaussianProcessRegressor | None = None

    @property
    def uses_gradient(self) -> bool:
        return self.method in ("gradient", "gradient_gp", "traffic")

    def _design(self, xy: np.ndarray) -> np.ndarray:
        cols = [np.ones(len(xy)), np.zeros(len(xy))]  # background: no roadside term
        if self.uses_gradient:
            cols += [xy[:, 0], xy[:, 1]]
        if self.method == "traffic":
            cols.append(traffic_intensity(xy))
        return np.column_stack(cols)

    def predict(self, xy: np.ndarray, traffic: np.ndarray | None = None):
        """Mean and predictive standard deviation for a new station at each point."""
        x0 = self._design(xy)
        mean = x0 @ self.beta
        if self.gp is None:
            fit_var = np.einsum("ij,jk,ik->i", x0, self.xtx_inv, x0) * self.sigma**2
            sd = np.sqrt(fit_var + self.sigma**2)
        else:
            gp_mean, gp_sd = self.gp.predict(xy, return_std=True)
            mean, sd = mean + gp_mean, gp_sd
        if traffic is not None:
            mean = mean + self.roadside_increment * traffic
        return mean, sd

    def multiplier(self) -> float:
        """Half-width of the interval, in standard deviations."""
        q = 0.5 + LEVEL / 2
        return float(stats.t.ppf(q, self.dof) if self.gp is None else stats.norm.ppf(q))

    def gradient(self) -> dict | None:
        if not self.uses_gradient:
            return None
        east, north = float(self.beta[2]), float(self.beta[3])
        bearing = (np.degrees(np.arctan2(east, north)) + 360) % 360
        return {"per_km_east": round(east, 3), "per_km_north": round(north, 3),
                "per_km": round(float(np.hypot(east, north)), 2),
                "rises_towards_deg": round(float(bearing), 0),
                "rises_towards": compass(bearing)}


def compass(bearing: float) -> str:
    names = ["north", "north-east", "east", "south-east", "south", "south-west", "west",
             "north-west"]
    return names[int((bearing + 22.5) // 45) % 8]


def fit(stations: pd.DataFrame, method: str) -> Surface:
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    xy = to_km(stations.longitude, stations.latitude)
    traffic = _is_traffic(stations)
    if method == "traffic":  # the traffic itself replaces the roadside yes/no
        traffic = np.zeros_like(traffic)
    y = stations.value.to_numpy(dtype=float)
    cols = [np.ones_like(y), traffic]
    if method in ("gradient", "gradient_gp", "traffic"):
        cols += [xy[:, 0], xy[:, 1]]
    if method == "traffic":
        cols.append(traffic_intensity(xy))
    x = np.column_stack(cols)
    if not 0 < traffic.sum() < len(y):  # no roadside contrast to estimate
        x = np.delete(x, 1, axis=1)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ beta
    dof = max(len(y) - x.shape[1], 1)
    sigma = float(np.sqrt(resid @ resid / dof))
    xtx_inv = np.linalg.pinv(x.T @ x)
    if x.shape[1] < len(cols):  # put the (zero) roadside coefficient back in place
        beta = np.insert(beta, 1, 0.0)
        xtx_inv = np.insert(np.insert(xtx_inv, 1, 0.0, axis=0), 1, 0.0, axis=1)
    surface = Surface(method, float(beta[1]), beta, xtx_inv, sigma, dof)
    if method in ("gp", "gradient_gp"):
        kernel = (ConstantKernel(1.0, (0.05, 20.0))
                  * Matern(length_scale=4.0, length_scale_bounds=(1.0, 25.0), nu=1.5)
                  + WhiteKernel(noise_level=0.2, noise_level_bounds=(1e-3, 2.0)))
        gp = GaussianProcessRegressor(kernel=kernel, normalize_y=True, n_restarts_optimizer=8,
                                      random_state=0)
        with warnings.catch_warnings():
            # A length scale at its upper bound means "no local structure": a finding, not a bug.
            warnings.simplefilter("ignore", ConvergenceWarning)
            gp.fit(xy, resid if method == "gradient_gp" else resid + beta[0])
        if method == "gp":  # the GP carries the level itself
            surface.beta = np.array([0.0, beta[1]])
            surface.xtx_inv = np.zeros((2, 2))
        surface.gp = gp
    return surface


# --- Validation ---------------------------------------------------------------------------
def _idw(xy_train: np.ndarray, y: np.ndarray, xy: np.ndarray, power: float = 2.0) -> np.ndarray:
    d = np.linalg.norm(xy[:, None, :] - xy_train[None, :, :], axis=2)
    w = 1.0 / np.maximum(d, 0.05) ** power
    return (w * y).sum(axis=1) / w.sum(axis=1)


def leave_one_out(stations: pd.DataFrame) -> pd.DataFrame:
    """Predict each station from all the others, with every candidate method."""
    rows = []
    for i in range(len(stations)):
        train, test = stations.drop(stations.index[i]), stations.iloc[[i]]
        xy_test = to_km(test.longitude, test.latitude)
        traffic = _is_traffic(test)
        row = {"station_name": test.station_name.iloc[0], "observed": float(test.value.iloc[0])}
        for method in METHODS:
            s = fit(train, method)
            mean, sd = s.predict(xy_test, traffic)
            row[method] = float(mean[0])
            row[f"{method}_half"] = float(s.multiplier() * sd[0])
        # IDW, on the same roadside-adjusted values, for reference.
        inc = fit(train, "network_mean").roadside_increment
        adj = train.value.to_numpy() - inc * _is_traffic(train)
        row["idw"] = float(_idw(to_km(train.longitude, train.latitude), adj, xy_test)[0]
                           + inc * traffic[0])
        rows.append(row)
    return pd.DataFrame(rows)


def score(loo: pd.DataFrame) -> pd.DataFrame:
    out = []
    for m in (*METHODS, "idw"):
        err = (loo[m] - loo.observed).abs()
        half = loo.get(f"{m}_half")  # inverse-distance weighting has no interval
        out.append({"method": m, "label": METHOD_LABELS[m], "mae": round(float(err.mean()), 2),
                    "coverage": None if half is None else round(float((err <= half).mean()), 2)})
    return pd.DataFrame(out)


def choose(scores: pd.DataFrame) -> str:
    """The method with the lowest leave-one-out error (ties to 0.05 go to the simpler).
    Given several years' scores, each method's average over the years."""
    scores = scores.groupby("method", as_index=False).mae.mean()
    eligible = scores[scores.method.isin(METHODS)].copy()
    best = eligible.mae.min()
    eligible = eligible[eligible.mae <= best + 0.05]
    return min(eligible.method, key=SIMPLICITY.get)


# --- Neighbourhood estimates --------------------------------------------------------------
def estimate_barrios(surface: Surface, barrios: list[dict],
                     stations: pd.DataFrame) -> pd.DataFrame:
    station_xy = to_km(stations.longitude, stations.latitude)
    k = surface.multiplier()
    rows = []
    for b in barrios:
        pts = sample_points(b["rings"])
        mean, sd = surface.predict(pts)
        est = float(mean.mean())
        half = k * float(np.sqrt((sd**2).mean()))  # a typical spot in the neighbourhood
        centre = pts.mean(axis=0)
        dist = np.linalg.norm(station_xy - centre, axis=1)
        nearest = int(dist.argmin())
        lon, lat = to_lonlat(centre)[0]
        rows.append({
            "name": b["name"],
            "lon": round(float(lon), 5),
            "lat": round(float(lat), 5),
            "estimate": round(est, 1),
            "low": round(est - half, 1),
            "high": round(est + half, 1),
            "half_width": round(half, 2),
            "nearest_station": stations.station_name.iloc[nearest],
            "nearest_km": round(float(dist[nearest]), 1),
        })
    out = pd.DataFrame(rows)
    out["rank"] = out.estimate.rank(method="min").astype(int)  # 1 = cleanest
    return out


def run_year(con, year: int, barrios: list[dict] | None = None, method: str | None = None,
             loo: pd.DataFrame | None = None) -> dict:
    stations = load_stations(con, year)
    if len(stations) < MIN_STATIONS:
        raise ValueError(f"{year}: only {len(stations)} stations with a complete year")
    loo = leave_one_out(stations) if loo is None else loo
    scores = score(loo)
    method = method or choose(scores)
    surface = fit(stations, method)
    est = estimate_barrios(surface, barrios or load_barrios(), stations)
    chosen = scores.set_index("method").loc[method]
    return {
        "year": year,
        "method": method,
        "method_label": METHOD_LABELS[method],
        "level": LEVEL,
        "roadside_increment": round(surface.roadside_increment, 2),
        "gradient": surface.gradient(),
        "mae": float(chosen.mae),
        "coverage": float(chosen.coverage),
        # pandas turns a missing interval into NaN, which isn't valid JSON: store null.
        "scores": scores.astype(object).where(scores.notna(), None).to_dict(orient="records"),
        "leave_one_out": loo[["station_name", "observed", method, f"{method}_half"]]
            .rename(columns={method: "predicted", f"{method}_half": "half_width"})
            .round(2).to_dict(orient="records"),
        "barrios": est.to_dict(orient="records"),
        "stations": stations.round(4).to_dict(orient="records"),
    }


def run(con, out_dir: Path | None = None) -> dict:
    years = complete_years(con)
    if not years:
        raise ValueError(f"no year has {MIN_STATIONS}+ stations with a complete {POLLUTANT} record")
    barrios = load_barrios()
    loo = {y: leave_one_out(load_stations(con, y)) for y in years}
    all_scores = pd.concat([score(table) for table in loo.values()])
    method = choose(all_scores)  # one method for every year, or their maps couldn't be compared
    mean = all_scores.groupby("method").mae.mean().round(2)
    result = {"pollutant": POLLUTANT, "method": method, "method_label": METHOD_LABELS[method],
              "mean_error": mean.sort_values().to_dict(),
              "years": {str(y): run_year(con, y, barrios, method, loo[y]) for y in years}}
    out_dir = Path(out_dir or config.REPORTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "neighbourhoods.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    latest = result["years"][str(years[-1])]
    log.info("Neighbourhoods %s: %s chosen, leave-one-out error %.2f µg/m³, %.0f%% inside "
             "the 90%% interval", years[-1], latest["method"], latest["mae"],
             100 * latest["coverage"])
    return result
