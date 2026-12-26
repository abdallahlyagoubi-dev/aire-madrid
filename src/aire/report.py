"""Turn the analysis outputs (reports/*.json) into one readable reports/FINDINGS.md.

Every number in FINDINGS.md is generated from the JSON written by the analysis code,
so the write-up can't drift from what the code actually computed.
"""

from __future__ import annotations

import json
from pathlib import Path

from aire import config

MODEL_LABELS = {
    "persistence": "Persistence (tomorrow = today)",
    "seasonal_naive": "Same weekday last week",
    "ridge": "Ridge regression",
    "lightgbm": "LightGBM",
}


def _load(name: str) -> dict | None:
    path = config.REPORTS_DIR / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def _trends_section(t: dict) -> list[str]:
    comp = [c for c in t["compliance"] if c["pollutant"] == "NO2" and c["metric"] == "annual_mean"]
    years = sorted({c["year"] for c in comp if c["n_assessable"] > 0})
    rows = ["| Year | Stations assessed | Pass EU limit (40) | Pass EU 2030 (20) | Pass WHO (10) |",
            "|---|---|---|---|---|"]
    for y in years:
        by = {c["standard"]: c for c in comp if c["year"] == y}
        n = by["eu_2008"]["n_assessable"]
        rows.append(f"| {y} | {n} | {by['eu_2008']['n_passing']} | "
                    f"{by['eu_2030']['n_passing']} | {by['who_2021']['n_passing']} |")
    worst = ", ".join(f"{w['station_name']} ({w['mean_value']:.1f})"
                      for w in t["worst_no2_stations_last_year"])
    return [
        "## 1. Trends and compliance",
        "",
        (f"Across the {t['no2_same_stations_n']} stations with a complete record in both years, "
         f"average annual NO₂ went from **{t['no2_network_mean_first']} µg/m³** in "
         f"{t['first_year']} to **{t['no2_network_mean_last']} µg/m³** in {t['last_year']}. "
         if t["first_year"] != t["last_year"] else
         f"Only one complete year so far ({t['last_year']}): average annual NO₂ across "
         f"{t['no2_same_stations_n']} stations was **{t['no2_network_mean_last']} µg/m³**. ")
        + f"Highest stations in {t['last_year']}: {worst}.",
        "",
        "![NO2 trend](figures/no2_trend_by_station_type.png)",
        "",
        "NO₂ annual mean, number of stations passing each standard (complete years only):",
        "",
        *rows,
        "",
        "EU 2030 limits and WHO guidelines are shown as benchmarks: they were not legally "
        "binding in these years.",
        "",
    ]


def _madrid_central_section(m: dict) -> list[str]:
    s = m["summary"]
    weights = ", ".join(f"{k} {v:.0%}" for k, v in s["top_weights"].items())
    return [
        "## 4. Did Madrid Central cut NO₂? (synthetic control)",
        "",
        f"Window {s['window']}: {s['n_pre_months']} months before the scheme, "
        f"{s['n_post_months']} after (stopping before the COVID lockdown).",
        "",
        "| Estimate | Effect on NO₂ at Plaza del Carmen |",
        "|---|---|",
        f"| Synthetic control, all {s['n_donors']} control stations | "
        f"**{s['mean_effect_ugm3']:+.1f} µg/m³ ({s['mean_effect_pct']:+.1f}%)** |",
        f"| … warning-letter phase (Dec 2018 – Feb 2019) | {s['effect_warning_phase_ugm3']:+.1f} µg/m³ |",
        f"| … fines phase (Mar 2019 – Feb 2020) | {s['effect_fines_phase_ugm3']:+.1f} µg/m³ |",
        f"| Excluding the {s['n_donors'] - s['no_spillover_n_donors']} stations within 2.5 km "
        f"(spillover check) | {s['no_spillover_effect_ugm3']:+.1f} µg/m³ "
        f"({s['no_spillover_effect_pct']:+.1f}%) |",
        f"| Difference-in-differences (log NO₂, station + month fixed effects) | "
        f"{s['did_effect_pct']:+.1f}% |",
        f"| Placebo in time (fake start Dec 2017) | {s['placebo_in_time_effect_ugm3']:+.1f} µg/m³ |",
        f"| Naive before/after at Plaza del Carmen (12 months vs 12 months) | "
        f"{s['naive_carmen_change_pct']:+.1f}% |",
        f"| Same naive comparison at the control stations | {s['naive_network_change_pct']:+.1f}% |",
        *([f"| Synthetic control on weather-normalised NO₂ (see section 3) | "
           f"{s['deweathered_effect_ugm3']:+.1f} µg/m³ ({s['deweathered_effect_pct']:+.1f}%), "
           f"placebo p = {s['deweathered_placebo_p_value']:.2f} |"]
          if s.get("deweathered_effect_ugm3") is not None else []),
        "",
        ("" if s["good_pre_fit"] else
         f"> **Warning:** before the zone, the comparison group missed Plaza del Carmen by "
         f"{s['pre_fit_error_pct']:.0f}% of its level on average, so this estimate should not be "
         "trusted.\n\n"),
        f"Months filled by interpolation (outages of up to 2 months): "
        f"{s['months_interpolated_carmen']} at Plaza del Carmen, "
        f"{s['months_interpolated_controls']} across the control stations.",
        "",
        f"Placebo test: Plaza del Carmen's post/pre fit ratio ranks **{s['placebo_rank']} of "
        f"{s['n_placebos'] + 1}** stations, a permutation p-value of **{s['placebo_p_value']:.2f}**. "
        f"Pre-period fit error (RMSPE): {s['pre_rmspe']:.1f} µg/m³.",
        "",
        f"Synthetic Plaza del Carmen is built from: {weights}.",
        "",
        "![Synthetic control fit](figures/madrid_central_fit.png)",
        "",
        "![Placebo gaps](figures/madrid_central_placebos.png)",
        "",
    ]


def _neighbourhoods_section(n: dict) -> list[str]:
    year = max(n["years"])
    y = n["years"][year]
    rows = ["| Method | Typical error (µg/m³) | Inside the 90% interval |", "|---|---|---|"]
    for r in sorted(y["scores"], key=lambda r: r["mae"]):
        cov = "no interval" if r["coverage"] is None else f"{r['coverage']:.0%}"
        mark = " **(map)**" if r["method"] == y["method"] else ""
        rows.append(f"| {r['label']}{mark} | {r['mae']:.2f} | {cov} |")
    b = sorted(y["barrios"], key=lambda r: r["estimate"])
    g = y["gradient"]
    gradient = (f" NO₂ rises by about {g['per_km']:.1f} µg/m³ per km towards the "
                f"{g['rises_towards']}." if g else "")
    below_2030 = sum(r["estimate"] <= 20 for r in b)
    return [
        f"## 2. Neighbourhood estimates ({year})",
        "",
        f"{len(y['stations'])} stations, interpolated to Madrid's {len(b)} neighbourhoods "
        + ("(position in the city plus the traffic within about 250 m, busy streets included)."
           if y["method"] == "traffic" else "(level away from main roads; roadside stations read "
           f"{y['roadside_increment']:+.1f} µg/m³ above it on average).") + gradient,
        "",
        "Each method predicted every station from the others (leave-one-out). The most accurate "
        f"over all {len(n['years'])} years draws every year's map"
        + (f" (average error {min(n['mean_error'].values()):.1f} µg/m³)" if n.get("mean_error") else "")
        + f". On {year} alone:",
        "",
        *rows,
        "",
        f"Estimates run from {b[0]['estimate']:.1f} ({b[0]['name']}) to {b[-1]['estimate']:.1f} "
        f"({b[-1]['name']}); {below_2030} of {len(b)} neighbourhoods are estimated at or below "
        "the 2030 limit of 20 µg/m³.",
        "",
    ]


def _deweather_section(d: dict) -> list[str]:
    c, m = d["city"]["comparison"], d["city"]["metrics"]
    top = ", ".join(f"{r['driver'].lower()} ({r['ugm3']:.1f})" for r in d["city"]["drivers"][:4])
    lines = [
        "## 3. Weather or progress? (deweathering)",
        "",
        f"Weather: {d['weather_source']}. Modelled days: {d['period'][0]} to {d['period'][1]}. "
        f"Typical weather is drawn from {d['weather_pool']['n_days']:,} days with complete "
        f"weather between {d['weather_pool']['first']} and {d['weather_pool']['last']}.",
        "",
        f"City-wide model, scored on months it never saw: R² {m['r2']:.2f} with weather, "
        f"{m['r2_without_weather']:.2f} without, so weather explains about "
        f"**{m['weather_share']:.0%}** of the day-to-day variation in NO₂ "
        f"(mean error {m['mae']:.1f} µg/m³).",
        "",
        f"What moves NO₂ on a typical day (mean absolute SHAP value, µg/m³): {top}.",
        "",
    ]
    if c:
        months = ", ".join(str(x) for x in c["months"])
        lines += [
            f"| {c['from_year']} → {c['to_year']} (months {months}) | City-wide NO₂ |",
            "|---|---|",
            f"| As measured | {c['observed_from']} → {c['observed_to']} µg/m³ "
            f"(**{c['observed_change_pct']:+.1f}%**) |",
            f"| Weather removed | {c['normalised_from']} → {c['normalised_to']} µg/m³ "
            f"(**{c['normalised_change_pct']:+.1f}%**) |",
            f"| Weather's part of the change | {c['weather_contribution_pts']:+.1f} points |",
            "",
            f"Re-fitted {c['n_runs']} times with different random seeds, the weather-removed "
            f"change ranged from {c['normalised_change_range'][0]:+.1f}% to "
            f"{c['normalised_change_range'][1]:+.1f}%.",
            "",
        ]
    if d["city"].get("short_record"):
        lines += ["With under three years of air data, the trend term can't fully separate a "
                  "real change from an unusual season; treat the weather-removed change as "
                  "approximate until the 2015–2024 history is loaded.", ""]
    return lines


def _forecast_section(f: dict) -> list[str]:
    overall = {r["model"]: r for r in f["metrics"] if r["test_year"] == "all"}
    rows = ["| Model | MAE (µg/m³) | Skill vs persistence | MAE on days > 50 | "
            "Exceedance recall | Precision |", "|---|---|---|---|---|---|"]
    for key in ("seasonal_naive", "persistence", "ridge", "lightgbm"):
        r = overall[key]
        rows.append(f"| {MODEL_LABELS[key]} | {r['mae']:.2f} | {r['skill_vs_persistence_pct']:+.1f}% "
                    f"| {r['mae_on_days_above_50']} | {r['exceedance_recall']} | "
                    f"{r['exceedance_precision']} |")
    top = ", ".join(f"{k} ({v:.0f}%)" for k, v in list(f["feature_importance_pct"].items())[:5])
    years = f["test_years"]
    return [
        "## 5. Next-day NO₂ forecast",
        "",
        f"Rolling-origin backtest over {years[0]}–{years[-1]} (each year scored by a model "
        f"trained only on earlier years), {overall['lightgbm']['n']:,} station-days.",
        "",
        *rows,
        "",
        f"Most important features (share of gain): {top}.",
        "",
        "![Forecast MAE](figures/forecast_mae.png)",
        "",
        "![Forecast example](figures/forecast_example.png)",
        "",
        "No weather data is used, so this is a lower bound on what a forecast can do.",
        "",
    ]


METHODS = {"traffic": "position and nearby traffic", "slope": "position in the city",
           "from NO2": "worked out from NO₂", "average": "city average"}


def _pollutants_section(p: dict, f: dict | None) -> list[str]:
    import numpy as np

    years = [y for y in sorted(p["years"]) if "overall" in p["years"][y]]
    if not years:
        return []

    def summary(y: str) -> tuple[int, np.ndarray]:
        b = p["years"][y]["overall"]["barrios"].values()
        causes = np.sum([x["causes"] for x in b], axis=0)
        return int(np.median([x["levels"][0] + x["levels"][1] for x in b])), causes / causes.sum()

    rows = ["| Year | Days fair or better, typical neighbourhood | Of the rest, set by NO₂ | "
            "set by ozone | Days ozone passed 120 µg/m³ (stations) |", "|---|---|---|---|---|"]
    order = p["pollutants"]
    for y in years:
        days, share = summary(y)
        o3 = [s["value"] for s in p["years"][y].get("O3", {}).get("stations", [])]
        rows.append(f"| {y} | {days} of {p['years'][y]['overall']['days']} | "
                    f"{share[order.index('NO2')]:.0%} | {share[order.index('O3')]:.0%} | "
                    f"{np.mean(o3):.0f} |" if o3 else "")
    tests = ["| Pollutant | Method | Off by, single days (µg/m³) | Beats the city average |",
             "|---|---|---|---|"]
    for name in order:
        for r in p["tests"]["day"]["scores"].get(name, []):
            sure = "" if r["beats_average"] is None else f"in {r['beats_average']:.0%} of resamples"
            tests.append(f"| {name} | {METHODS[r['method']]}{' **(map)**' if r['chosen'] else ''} | "
                         f"{r['mae']:.2f} | {sure} |")
    out = ["## 6. Every pollutant together", "",
           "Each day since 2014 was rated in every neighbourhood on the European Air Quality Index: "
           "each pollutant against its own thresholds, and the worst one counts.", "", *rows, "",
           f"How each pollutant is spread over the neighbourhoods, tested on {p['tests']['day']['days']} "
           f"days since {p['tests']['day']['since'][:4]} by hiding every station in turn:", "", *tests, ""]
    so2 = next((r for r in p["tests"]["year"]["scores"].get("SO2", []) if r["chosen"]), None)
    if so2:
        out += [f"SO₂ gets the city average too. Since 2021 at most five stations have measured it, too "
                f"few for this test; on the yearly averages of 2014 to 2020, when nine or ten did, a "
                f"hidden station was {so2['mae']:.1f} µg/m³ from the average of the others.", ""]
    if f:
        out += [f"Forecasts, tested on {f['test_years'][0]}–{f['test_years'][-1]} (average error in "
                "µg/m³, against \"same as yesterday\"):", "",
                "| Pollutant | Today | Same as yesterday | Tomorrow | Same as yesterday |",
                "|---|---|---|---|---|"]
        for name, t in f["pollutants"].items():
            d = 1 if t["1"]["mae"] >= 1 else 2  # SO2's errors are a fraction of a microgram
            out.append(f"| {name} | {t['1']['mae']:.{d}f} | {t['1']['persistence_mae']:.{d}f} | "
                       f"{t['2']['mae']:.{d}f} | {t['2']['persistence_mae']:.{d}f} |")
        out.append("")
        if s := f.get("so2_models"):
            on = f"{s['chosen_on'][0]}–{s['chosen_on'][-1]}"
            after = f"{s['judged_from']} to {s['judged_to'][:7]}"
            out += [f"SO₂ has a model of its own (`src/aire/so2.py`), chosen on {on} and then judged "
                    f"on {after} (average error in µg/m³):", "",
                    f"| Model | Today, {on} | Today, {after} | Tomorrow, {on} | Tomorrow, {after} |",
                    "|---|---|---|---|---|",
                    *[f"| {m['model']}{' **(used)**' if m['chosen'] else ''} | "
                      + " | ".join(f"{m[part][h]:.2f}" for h in "12"
                                   for part in ("chosen_on", "judged_on")) + " |"
                      for m in s["models"]], ""]
    return out


def _ozone_weather_section(o: dict) -> list[str]:
    hot, years = o["hot"], o["yearly"]
    top = [d for d in o["drivers"] if d["kind"] == "weather"][:3]
    return ["## 7. What moves ozone", "",
            f"The weather study of section 3, on {o['figure']} (R² {o['metrics']['r2']:.2f} on months "
            "it never saw). On a typical day the biggest movers are "
            + ", ".join(f"{d['driver'].lower()} ({d['ugm3']:.0f} µg/m³)" for d in top) + ".", "",
            f"On the {hot['days']:,} days that reached {hot['from_c']:.0f} °C it passed 120 µg/m³ "
            f"{hot['above_target']:.0%} of the time; on the rest, {hot['other_above_target']:.1%}.", "",
            "| Year | As measured (µg/m³) | With the weather taken out |", "|---|---|---|",
            *[f"| {y['year']} | {y['observed']} | {y['normalised']} |" for y in years], ""]


def write_findings() -> Path:
    parts = ["# Findings", "",
             "_Generated by `aire analyze` from the JSON files in this folder. Do not edit by hand._",
             ""]
    if t := _load("trends"):
        parts += _trends_section(t)
    if n := _load("neighbourhoods"):
        parts += _neighbourhoods_section(n)
    if d := _load("deweather"):
        parts += _deweather_section(d)
    else:
        parts += ["## 3. Weather or progress? (deweathering)", "",
                  "Not run yet: it needs the hourly weather (`aire weather`). The method is "
                  "built and tested on synthetic data (`src/aire/analysis/deweather.py`).", ""]
    if m := _load("madrid_central"):
        parts += _madrid_central_section(m)
    else:
        parts += ["## 4. Did Madrid Central cut NO₂?", "",
                  "Not run yet: the study needs monthly data from January 2015 to February 2020. "
                  "The method is built and unit-tested (`src/aire/analysis/`).", ""]
    if f := _load("forecast"):
        parts += _forecast_section(f)
    else:
        parts += ["## 5. Next-day NO₂ forecast", "",
                  "Not run yet: the backtest needs at least three complete years of history. "
                  "The model is built and unit-tested (`src/aire/forecast.py`).", ""]
    if p := _load("pollutants"):
        parts += _pollutants_section(p, _load("forecast_all"))
    if o := _load("ozone_weather"):
        parts += _ozone_weather_section(o)
    out = config.REPORTS_DIR / "FINDINGS.md"
    out.write_text("\n".join(parts))
    return out
