"""Spreading readings over the neighbourhoods, and the live hour built on it."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from aire import now, traffic
from aire.analysis import spread as sp


@pytest.fixture(scope="module")
def stations() -> pd.DataFrame:
    from aire import config
    s = pd.read_parquet(config.REPO_ROOT / "data" / "published" / "dim_station.parquet")
    return s.assign(station_code=s.station_code.astype(int)).set_index("station_code")


def test_the_shipped_areas_match_the_code():
    shipped, built = sp.areas(), sp.build_areas()
    assert shipped.names == built.names and len(built.names) == 128
    np.testing.assert_allclose(shipped.mean, built.mean, atol=1e-3)


def test_t_table_is_students_t():
    stats = pytest.importorskip("scipy.stats")
    np.testing.assert_allclose(sp.T90, stats.t.ppf(0.95, np.arange(1, 31)), atol=6e-4)


def test_traffic_is_higher_in_the_centre_than_in_the_woods(stations):
    t = pd.Series(traffic.intensity(sp.to_km(stations.longitude, stations.latitude)),
                  index=stations.station_name)
    assert t["Plaza Elíptica"] > 10 and t["El Pardo"] < 1 and t["Casa de Campo"] < 1


def _made_up(stations) -> tuple[dict, np.ndarray]:
    """Readings that follow the model exactly, so it should recover them."""
    x = sp.station_design(stations)
    no2 = x @ np.array([20.0, 0.5, -0.4, 0.6])
    o3 = 90.0 + 0.3 * x[:, 1] - 0.75 * no2
    return {"NO2": pd.Series(no2, index=stations.index), "O3": pd.Series(o3, index=stations.index),
            "PM10": pd.Series(18.0, index=stations.index)}, x


def test_known_answers_are_recovered(stations):
    r, _ = _made_up(stations)
    out = sp.spread(r, stations)
    a = sp.areas()
    want = a.mean @ np.array([20.0, 0.5, -0.4, 0.6])
    np.testing.assert_allclose(out["NO2"]["estimate"], want, atol=1e-6)
    np.testing.assert_allclose(out["O3"]["estimate"], 90 + 0.3 * a.mean[:, 1] - 0.75 * want, atol=1e-6)
    assert out["PM10"]["city"] == pytest.approx(18.0) and "PM2.5" not in out


def test_too_few_stations_are_not_spread(stations):
    r, _ = _made_up(stations)
    assert "NO2" not in sp.spread({"NO2": r["NO2"].iloc[:11]}, stations)
    assert "O3" not in sp.spread({"O3": r["O3"]}, stations)  # ozone needs NO2


def test_estimates_never_reach_zero(stations):
    r, x = _made_up(stations)
    steep = pd.Series(np.clip(6 + 1.2 * x[:, 1], 1.0, None), index=stations.index)
    assert sp.spread({"NO2": steep}, stations)["NO2"]["estimate"].min() >= 0.5


def test_a_hidden_station_doesnt_help_predict_itself(stations):
    r, _ = _made_up(stations)
    spoiled = r["NO2"].copy()
    spoiled.iloc[0] += 500  # its own error must be large, or it leaked into its prediction
    e = sp.hidden_errors({"NO2": spoiled}, stations)
    mine = e[(e.method == "traffic") & (e.station_code == stations.index[0])]
    assert mine.error.iloc[0] == pytest.approx(500, rel=0.01)


# --- Now ------------------------------------------------------------------------------------
def _feed(stations, upto: int, late: tuple[int, ...] = ()) -> str:
    cols = ";".join(f"H{h:02d};V{h:02d}" for h in range(1, 25))
    lines = ["PROVINCIA;MUNICIPIO;ESTACION;MAGNITUD;PUNTO_MUESTREO;ANO;MES;DIA;" + cols]
    for code, base in ((8, 30), (14, 60), (10, 20), (9, 8)):
        for s in stations.index:
            last = upto - 1 if s in late else upto
            cells = ";".join(f"{base + h};V" if h <= last else "0;N" for h in range(1, 25))
            lines.append(f"28;079;{s};{code};28079{s:03d}_{code}_8;2026;12;22;{cells}")
    return "\n".join(lines)


MADRID_11_20 = dt.datetime(2026, 12, 22, 11, 20)


def test_now_is_the_last_hour_most_stations_have(stations):
    snap = now.snapshot(_feed(stations, 11), stations, MADRID_11_20)
    assert snap["ends_at"] == "2026-12-22T11:00:00"
    assert snap["pollutants"]["NO2"]["city"]["value"] == 41.0
    assert len(snap["pollutants"]["O3"]["barrios"]) == 128
    assert "barrios" not in snap["pollutants"]["PM10"]
    late = tuple(stations.index[:15])  # most stations haven't sent 11:00 yet
    assert now.snapshot(_feed(stations, 11, late), stations, MADRID_11_20)["ends_at"].endswith("10:00:00")


def test_an_old_feed_is_not_now(stations):
    assert now.snapshot(_feed(stations, 3), stations, MADRID_11_20) is None
