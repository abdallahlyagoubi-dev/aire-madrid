"""What moves ozone: sunshine and heat, where NO2 answers to wind and the lid of air.

The method is the one used to take the weather out of NO2 (aire.analysis.deweather), on the
city's average of each day's highest 8-hour mean. Writes reports/ozone_weather.json:

* `sunshine_curve`, `temperature_curve`: how far ozone runs above or below its average
  across the range of each, everything else held as it was;
* `hot`: how often the city's average passes the EU's 120 µg/m³ on days that reach 30 °C,
  and on the rest;
* `yearly`: the yearly average as measured and with the weather taken out.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from aire import config, ozone
from aire.analysis import deweather as dw

log = logging.getLogger(__name__)

HOT = 30.0  # °C, the day's highest temperature
MIN_DAYS_YEAR = 330


def run(con, out_dir: Path | None = None) -> dict:
    raw = dw.load_weather(con)
    weather = dw.weather_features(raw)
    city = ozone.load().groupby("measured_on").value.mean().sort_index()
    s = dw.deweather_series(city, weather, dw.draw_typical_days(weather))

    highest = raw.set_index(pd.to_datetime(raw.measured_on)).temperature_max_c
    d = pd.DataFrame({"o3": city, "t": highest}).dropna()
    hot, rest = d[d.t >= HOT].o3, d[d.t < HOT].o3

    both = pd.DataFrame({"observed": s["observed"], "normalised": s["normalised"]})
    yearly = both.groupby(both.index.year).agg(observed=("observed", "mean"),
                                               normalised=("normalised", "mean"),
                                               days=("observed", "size"))
    last = both.index.max()
    yearly = yearly[(yearly.days >= MIN_DAYS_YEAR)
                    & ((yearly.index < last.year) | ((last.month, last.day) == (12, 31)))]
    result = {
        "figure": "city average of the day's highest 8-hour mean", "metrics": s["metrics"],
        "drivers": dw.drivers(s["model"], s["x"]).round(2).to_dict(orient="records"),
        "sunshine_curve": dw.effect_curve(s["model"], s["x"], "Sunshine", "radiation_mj_m2"),
        "temperature_curve": dw.effect_curve(s["model"], s["x"], "Temperature", "temperature_mean_c"),
        "hot": {"from_c": HOT, "days": len(hot), "above_target": round(float((hot > ozone.TARGET).mean()), 3),
                "other_above_target": round(float((rest > ozone.TARGET).mean()), 3)},
        "yearly": yearly.round(1).rename_axis("year").reset_index().to_dict(orient="records"),
    }
    out_dir = Path(out_dir or config.REPORTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ozone_weather.json").write_text(json.dumps(result, indent=1) + "\n")
    log.info("Ozone and the weather: R² %.2f; above 120 on %.0f%% of hot days, %.1f%% of the rest",
             s["metrics"]["r2"], result["hot"]["above_target"] * 100,
             result["hot"]["other_above_target"] * 100)
    return result
