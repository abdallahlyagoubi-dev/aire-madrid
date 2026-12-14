import numpy as np
import pandas as pd
import pytest

from aire.analysis import neighbourhoods as nb
from aire.geo import to_km, to_lonlat


def _stations(field, n=24, seed=1, noise=0.5, roadside=4.0):
    """Synthetic stations on a known NO2 field (km coordinates in, lon/lat out)."""
    rng = np.random.default_rng(seed)
    xy = rng.uniform(-10, 10, size=(n, 2))
    traffic = np.arange(n) % 3 == 0
    lonlat = to_lonlat(xy)
    value = field(xy) + roadside * traffic + rng.normal(0, noise, n)
    return pd.DataFrame({
        "station_code": range(n), "station_name": [f"S{i}" for i in range(n)],
        "station_type": np.where(traffic, "urban traffic", "urban background"),
        "longitude": lonlat[:, 0], "latitude": lonlat[:, 1], "value": value,
    })


def plane(xy):
    return 20 + 0.6 * xy[:, 0] - 0.5 * xy[:, 1]


def test_projection_round_trips_and_puts_sol_at_zero():
    assert np.allclose(to_km(-3.7038, 40.4168), 0)
    xy = np.array([[3.0, -4.0], [-12.5, 20.0]])
    assert np.allclose(to_km(*to_lonlat(xy).T), xy)
    # 1 degree of latitude is ~111 km
    assert to_km(-3.7038, 41.4168)[0, 1] == pytest.approx(111.32)


def test_gradient_recovers_the_plane_and_the_roadside_increment():
    s = nb.fit(_stations(plane), "gradient")
    g = s.gradient()
    assert g["per_km_east"] == pytest.approx(0.6, abs=0.1)
    assert g["per_km_north"] == pytest.approx(-0.5, abs=0.1)
    assert g["rises_towards"] == "south-east"
    assert s.roadside_increment == pytest.approx(4.0, abs=0.8)
    mean, _ = s.predict(np.array([[0.0, 0.0]]))  # background, no roadside term
    assert mean[0] == pytest.approx(20, abs=0.8)


def test_selection_picks_the_gradient_on_a_planar_field():
    st = _stations(plane)
    scores = nb.score(nb.leave_one_out(st))
    assert nb.choose(scores) == "gradient"
    assert scores.set_index("method").loc["gradient", "mae"] < \
        scores.set_index("method").loc["network_mean", "mae"]


def test_selection_prefers_the_simpler_method_on_a_near_tie():
    scores = pd.DataFrame({"method": ["network_mean", "gradient", "gp", "gradient_gp", "idw"],
                           "mae": [3.0, 2.50, 2.47, 2.9, 2.0]})
    # IDW is the most accurate here but gives no uncertainty, so it can't draw the map;
    # the GP is only 0.03 better than the gradient, which counts as a tie.
    assert nb.choose(scores) == "gradient"


def test_intervals_cover_about_ninety_percent_of_left_out_stations():
    st = _stations(plane, n=40, noise=2.0, seed=3)
    scores = nb.score(nb.leave_one_out(st)).set_index("method")
    assert 0.75 <= scores.loc["gradient", "coverage"] <= 1.0


def test_sample_points_fall_inside_the_outline_and_tiny_shapes_get_one():
    square = [[list(p) for p in to_lonlat(np.array([[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]))]]
    pts = nb.sample_points(square, spacing_km=0.25)
    assert len(pts) > 30
    assert (pts >= -1e-9).all() and (pts <= 2 + 1e-9).all()
    tiny = [[list(p) for p in to_lonlat(np.array([[0, 0], [0.05, 0], [0.05, 0.05], [0, 0]]))]]
    assert len(nb.sample_points(tiny, spacing_km=0.25)) == 1


def test_estimates_rank_cleanest_first_and_name_the_nearest_station():
    st = _stations(plane)
    s = nb.fit(st, "gradient")
    west = [[list(p) for p in to_lonlat(np.array([[-9, -1], [-8, -1], [-8, 1], [-9, 1], [-9, -1]]))]]
    east = [[list(p) for p in to_lonlat(np.array([[8, -1], [9, -1], [9, 1], [8, 1], [8, -1]]))]]
    est = nb.estimate_barrios(s, [{"name": "W", "rings": west}, {"name": "E", "rings": east}], st)
    by = est.set_index("name")
    assert by.loc["W", "estimate"] < by.loc["E", "estimate"]
    assert (by["rank"].to_dict()) == {"W": 1, "E": 2}
    assert (by.low < by.estimate).all() and (by.estimate < by.high).all()
    assert set(by.nearest_station) <= set(st.station_name)


def test_the_report_has_no_nan_for_methods_without_an_interval(tmp_path):
    import json

    st = _stations(plane)
    con = __import__("duckdb").connect()
    con.register("st", st.assign(pollutant="NO2", year=2025, meets_data_capture=True,
                                 mean_value=st.value))
    con.execute("create table mart_annual_station as select station_code, station_name, "
                "pollutant, year, meets_data_capture, mean_value from st")
    con.execute("create table dim_station as select station_code, station_type, longitude, "
                "latitude from st")
    sq = [[list(p) for p in to_lonlat(np.array([[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]))]]
    result = nb.run_year(con, 2025, barrios=[{"name": "A", "rings": sq}])
    text = json.dumps(result)
    assert "NaN" not in text
    idw = next(r for r in result["scores"] if r["method"] == "idw")
    assert idw["coverage"] is None
