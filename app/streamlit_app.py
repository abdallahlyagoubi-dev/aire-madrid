"""Madrid air quality dashboard.

Runs entirely from data/published/*.parquet and reports/*.json, so it can be deployed
(e.g. Streamlit Community Cloud) without the raw data or dbt.

    streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Make `aire` importable without installing the package (e.g. on Streamlit Community Cloud).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from aire import config
from aire.warehouse import open_published

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
GREY, TEXT_2 = "#c4c4c4", "#666666"
TYPE_COLORS = {"urban traffic": BLUE, "urban background": ORANGE, "suburban": AQUA}
STANDARD_LABELS = {
    "eu_2008": "EU limit in force (2008/50/EC)",
    "eu_2030": "EU 2030 limit (2024/2881)",
    "who_2021": "WHO 2021 guideline",
}

st.set_page_config(page_title="Aire Madrid", page_icon="🌫️", layout="wide")

MAX_QUESTIONS_PER_SESSION = 15  # protects the free LLM quota on a public deployment


def load_llm_settings() -> None:
    """Copy LLM settings from Streamlit secrets (deployed app) into the environment,
    where the LLM client reads them. Locally, plain environment variables work too."""
    try:
        secrets = dict(st.secrets)
    except Exception:  # noqa: BLE001 - st.secrets raises when no secrets file exists
        secrets = {}
    for name in ("AIRE_LLM_API_KEY", "AIRE_LLM_BASE_URL", "AIRE_LLM_MODEL"):
        if name in secrets:
            os.environ.setdefault(name, str(secrets[name]))


load_llm_settings()


@st.cache_resource
def db():
    return open_published()


@st.cache_data
def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    return db().execute(sql, list(params)).df()


@st.cache_data
def report(name: str) -> dict | None:
    path = config.REPORTS_DIR / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def style(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.08, x=0, title=None),
        hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.2)", zeroline=False)
    return fig


def llm_key() -> str | None:
    return os.environ.get("AIRE_LLM_API_KEY") or os.environ.get("GROQ_API_KEY")


def threshold(fig: go.Figure, y: float, label: str) -> None:
    fig.add_hline(y=y, line_width=1, line_color=TEXT_2,
                  annotation_text=label, annotation_position="top left",
                  annotation_font_color=TEXT_2, annotation_font_size=11)


# --------------------------------------------------------------------------------------
latest = q("select max(measured_on) as d, min(measured_on) as f from fct_daily_measurement")
st.title("Madrid air quality")
st.caption(
    f"Official daily data from the city's 24-station network, "
    f"{latest.f[0]:%b %Y} – {latest.d[0]:%b %Y}. Source: Ayuntamiento de Madrid open data "
    "(CC BY 4.0). Pipeline, warehouse and analysis: "
    "[github.com/abdallahlyagoubi-dev/aire-madrid](https://github.com/abdallahlyagoubi-dev/aire-madrid)"
)

tab_overview, tab_compliance, tab_mc, tab_forecast, tab_ask = st.tabs(
    ["Overview", "EU & WHO compliance", "Madrid Central", "Forecast", "Ask the data"]
)

# --- Overview -------------------------------------------------------------------------
with tab_overview:
    pollutants = q("select distinct pollutant from mart_annual_station "
                   "where pollutant in ('NO2','PM10','PM2.5','O3') order by 1").pollutant.tolist()
    pollutant = st.radio("Pollutant", pollutants, horizontal=True,
                         index=pollutants.index("NO2") if "NO2" in pollutants else 0)

    years = q("select year, count(*) filter (where meets_data_capture) as n "
              "from mart_annual_station where pollutant = ? group by year order by year",
              (pollutant,))
    complete = years[years.n > 0].year.tolist()
    last_year = complete[-1] if complete else None

    if last_year:
        kpi = q("""select round(avg(mean_value),1) as mean, count(*) as n,
                          arg_max(station_name, mean_value) as worst, max(mean_value) as worst_v
                   from mart_annual_station
                   where pollutant = ? and year = ? and meets_data_capture""",
                (pollutant, last_year))
        passing = q("""select count(*) filter (where passes) as p, count(*) filter (where is_assessable) as n
                       from mart_annual_compliance
                       where pollutant = ? and year = ? and standard = 'eu_2030'
                         and metric = 'annual_mean'""", (pollutant, last_year))
        c1, c2, c3 = st.columns(3)
        c1.metric(f"Network average, {last_year}", f"{kpi['mean'][0]} µg/m³")
        c2.metric(f"Highest station, {last_year}", f"{kpi.worst_v[0]:.1f} µg/m³", kpi.worst[0],
                  delta_color="off")
        if passing.n[0]:
            c3.metric("Stations meeting the EU 2030 annual limit",
                      f"{passing.p[0]} of {passing.n[0]}")

    city = q("select measured_on, mean_value, n_stations from mart_city_daily "
             "where pollutant = ? order by measured_on", (pollutant,))
    city["30-day average"] = city.mean_value.rolling(30, min_periods=15).mean()
    fig = go.Figure()
    fig.add_scatter(x=city.measured_on, y=city.mean_value, mode="lines", name="Daily",
                    line=dict(color=GREY, width=1))
    fig.add_scatter(x=city.measured_on, y=city["30-day average"], mode="lines",
                    name="30-day average", line=dict(color=BLUE, width=2))
    fig.update_layout(title=f"City-wide daily mean {pollutant} (µg/m³)")
    st.plotly_chart(style(fig), width="stretch")

    if last_year:
        left, right = st.columns([3, 2])
        annual = q("""select a.station_name, a.station_type, a.mean_value, s.latitude, s.longitude
                      from mart_annual_station a join dim_station s using (station_code)
                      where a.pollutant = ? and a.year = ? and a.meets_data_capture
                      order by a.mean_value desc""", (pollutant, last_year))
        with left:
            fig = px.scatter_map(annual, lat="latitude", lon="longitude", size="mean_value",
                                 color="mean_value", color_continuous_scale="Blues",
                                 hover_name="station_name",
                                 hover_data={"station_type": True, "mean_value": ":.1f",
                                             "latitude": False, "longitude": False},
                                 zoom=10.2, map_style="carto-positron", size_max=22)
            fig.update_layout(title=f"Annual mean {pollutant} by station, {last_year}",
                              coloraxis_colorbar_title="µg/m³")
            st.plotly_chart(style(fig, 460), width="stretch")
        with right:
            fig = px.bar(annual.sort_values("mean_value"), x="mean_value", y="station_name",
                         color="station_type", color_discrete_map=TYPE_COLORS, orientation="h",
                         labels={"mean_value": "µg/m³", "station_name": ""})
            fig.update_layout(title=f"Ranking, {last_year}", hovermode="closest")
            st.plotly_chart(style(fig, 460), width="stretch")

# --- Compliance -----------------------------------------------------------------------
with tab_compliance:
    st.markdown(
        "Each cell is one station-year, judged only when at least 85% of days have a valid "
        "reading. EU 2030 limits and WHO guidelines were not binding in past years: they "
        "show how far Madrid is from the next target. Hourly limits are out of scope "
        "(the source is daily data)."
    )
    c1, c2, c3 = st.columns(3)
    pol = c1.selectbox("Pollutant", ["NO2", "PM10", "PM2.5"])
    options = q("select distinct standard, metric from mart_annual_compliance where pollutant = ?",
                (pol,))
    std = c2.selectbox("Standard", sorted(options.standard.unique()),
                       format_func=STANDARD_LABELS.get)
    metrics_available = sorted(options[options.standard == std].metric.unique())
    metric = c3.selectbox("Metric", metrics_available,
                          format_func=lambda m: "Annual mean" if m == "annual_mean"
                          else "Days above daily limit")
    comp = q("""select station_name, year, passes, observed_value, exceedance_days, threshold,
                       max_exceedances
                from mart_annual_compliance
                where pollutant = ? and standard = ? and metric = ? and is_assessable""",
             (pol, std, metric))
    if comp.empty:
        st.info("No assessable station-years for this combination.")
    else:
        value_col = "observed_value" if metric == "annual_mean" else "exceedance_days"
        limit = comp.threshold[0] if metric == "annual_mean" else comp.max_exceedances[0]
        grid = comp.pivot(index="station_name", columns="year", values=value_col)
        grid = grid.loc[grid.mean(axis=1).sort_values(ascending=False).index]
        fig = px.imshow(grid, aspect="auto", text_auto=".0f",
                        color_continuous_scale=[(0, "#e8f1fc"), (1, "#0f4a96")],
                        labels=dict(color="µg/m³" if metric == "annual_mean" else "days"))
        unit = "µg/m³" if metric == "annual_mean" else "days allowed"
        fig.update_layout(title=f"{pol}: {value_col.replace('_', ' ')} (limit: {limit:g} {unit})",
                          hovermode="closest")
        st.plotly_chart(style(fig, 620), width="stretch")
        summary = comp.groupby("year").passes.agg(["sum", "count"]).rename(
            columns={"sum": "passing", "count": "assessed"})
        st.dataframe(summary.T, width="stretch")

# --- Madrid Central -------------------------------------------------------------------
with tab_mc:
    mc = report("madrid_central")
    if not mc:
        st.info("Run `aire analyze` to generate the Madrid Central study.")
    else:
        s = mc["summary"]
        st.markdown(
            "**Question.** Madrid Central restricted traffic in the city centre from 30 Nov 2018 "
            "(fines from 16 Mar 2019). Plaza del Carmen is the only monitoring station inside "
            "the zone. Did NO₂ there fall by more than it would have anyway?\n\n"
            "**Method.** A *synthetic control*: a weighted mix of the other stations that "
            "tracks Plaza del Carmen month by month before the scheme. After the start, the "
            "gap between the real station and its synthetic twin is the estimated effect. "
            "The window stops in Feb 2020, before the COVID lockdown."
        )
        c1, c2, c3 = st.columns(3)
        c1.metric("Estimated effect", f"{s['mean_effect_ugm3']:+.1f} µg/m³",
                  f"{s['mean_effect_pct']:+.1f}%", delta_color="inverse")
        c2.metric("Placebo p-value", f"{s['placebo_p_value']:.2f}",
                  f"rank {s['placebo_rank']} of {s['n_placebos'] + 1}", delta_color="off")
        c3.metric("Naive before/after at Plaza del Carmen", f"{s['naive_carmen_change_pct']:+.1f}%",
                  f"controls: {s['naive_network_change_pct']:+.1f}%", delta_color="off")
        series = pd.DataFrame(mc["series"])
        series["month"] = pd.to_datetime(series["month"])
        fig = go.Figure()
        fig.add_scatter(x=series.month, y=series.actual, name="Plaza del Carmen",
                        line=dict(color=BLUE, width=2))
        fig.add_scatter(x=series.month, y=series.synthetic, name="Synthetic Plaza del Carmen",
                        line=dict(color=ORANGE, width=2))
        fig.add_vline(x=pd.Timestamp(config.MADRID_CENTRAL_START), line_width=1,
                      line_color=TEXT_2)
        fig.add_annotation(x=pd.Timestamp(config.MADRID_CENTRAL_START), y=1, yref="paper",
                           text="Madrid Central", showarrow=False, xanchor="left",
                           font=dict(color=TEXT_2, size=11))
        fig.update_layout(title="Monthly NO₂ (µg/m³)")
        st.plotly_chart(style(fig), width="stretch")
        fig_path = config.FIGURES_DIR / "madrid_central_placebos.png"
        if fig_path.exists():
            st.image(str(fig_path), caption="Every control station run as a fake 'treated' "
                     "station. A real effect should stand out from the grey lines.")
        st.markdown("Full write-up with robustness checks: `reports/FINDINGS.md`. "
                    "Synthetic control weights: "
                    + ", ".join(f"{k} {v:.0%}" for k, v in s["top_weights"].items()))

# --- Forecast -------------------------------------------------------------------------
with tab_forecast:
    fc = report("forecast")
    if not fc:
        st.info("Run `aire analyze` to generate the forecast backtest.")
    else:
        m = pd.DataFrame(fc["metrics"])
        overall = m[m.test_year == "all"].set_index("model")
        st.markdown(
            "Next-day NO₂ for every station, scored with a rolling-origin backtest: each "
            "test year is predicted by a model trained only on earlier years. The model has to "
            "beat two free baselines: *tomorrow = today* and *same weekday last week*. "
            "No weather data is used, so this is a floor, not a ceiling."
        )
        c1, c2 = st.columns(2)
        c1.metric("LightGBM error (MAE)", f"{overall.loc['lightgbm', 'mae']:.1f} µg/m³")
        c2.metric("Improvement over 'tomorrow = today'",
                  f"{overall.loc['lightgbm', 'skill_vs_persistence_pct']:.0f}%")
        per_year = m[m.test_year != "all"]
        fig = px.line(per_year, x="test_year", y="mae", color="model", markers=True,
                      color_discrete_map={"lightgbm": BLUE, "ridge": ORANGE,
                                          "persistence": AQUA, "seasonal_naive": GREY},
                      labels={"mae": "MAE (µg/m³)", "test_year": "Test year"})
        fig.update_layout(title="Error by test year (lower is better)")
        st.plotly_chart(style(fig), width="stretch")
        st.dataframe(overall[["mae", "rmse", "skill_vs_persistence_pct", "mae_on_days_above_50",
                              "exceedance_recall", "exceedance_precision", "n"]],
                     width="stretch")

# --- Ask the data ---------------------------------------------------------------------
with tab_ask:
    st.markdown(
        "Ask in plain English. A language model writes SQL; the SQL is checked against an "
        "allow-list before it runs (read-only, published tables only, no file access, row "
        "cap, time limit), and every number in the answer is checked against the result."
    )
    key = llm_key()
    base_url = os.environ.get("AIRE_LLM_BASE_URL", "")
    if not key and "localhost" not in base_url:
        st.info("Set `AIRE_LLM_API_KEY` (a free Groq key works) or point `AIRE_LLM_BASE_URL` "
                "at a local Ollama server to enable this tab. See the README.")
    examples = ["Which station had the highest annual mean NO2 in 2024?",
                "How many stations met the EU 2030 NO2 limit each year?",
                "Average NO2 on weekdays vs weekends in 2023"]
    question = st.text_input("Question", placeholder=examples[0])
    st.caption("Try: " + " · ".join(examples))
    asked = st.session_state.setdefault("questions_asked", 0)
    if question and asked >= MAX_QUESTIONS_PER_SESSION:
        st.warning(f"This public demo allows {MAX_QUESTIONS_PER_SESSION} questions per visit, "
                   "to stay within the free LLM quota. Run it locally for unlimited use.")
    elif question and (key or "localhost" in base_url):
        from aire.llm.ask import ask
        from aire.llm.client import OpenAICompatibleChat

        st.session_state.questions_asked = asked + 1
        try:
            with st.spinner("Thinking…"):
                answer = ask(question, con=open_published(), model=OpenAICompatibleChat.from_env())
        except Exception as exc:  # noqa: BLE001 - provider down, quota hit, bad key...
            st.error("The language model didn't respond. If this is the public demo, the free "
                     f"quota may be used up for now. ({type(exc).__name__})")
            st.stop()
        if answer.ok:
            st.success(answer.text)
            if answer.unverified_numbers:
                st.warning("These numbers don't appear in the result table, so treat them with "
                           "care: " + ", ".join(answer.unverified_numbers))
            st.code(answer.sql, language="sql")
            st.dataframe(answer.result, width="stretch")
        else:
            st.error(answer.text)
            st.caption(answer.error)
            if answer.sql:
                st.code(answer.sql, language="sql")
