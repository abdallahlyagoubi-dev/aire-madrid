"""Madrid air quality dashboard.

Runs entirely from data/published/*.parquet, reports/*.json and app/assets/, so it can be
deployed (e.g. Streamlit Community Cloud) without the raw data or dbt.

    streamlit run app/streamlit_app.py

Design: the palette follows Madrid's "boina", the brown haze cap over the city. Pale sky
means clean air, ochre-brown means pollution; colour is only used for concentration.
Interactive controls use sky blue. One typeface (Archivo), with its wide cut for headlines.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Make `aire` importable without installing the package (e.g. on Streamlit Community Cloud).
APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR.parent / "src"))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from aire import config
from aire.warehouse import open_published

# --- Design tokens --------------------------------------------------------------------
INK, INK_2, HAIRLINE = "#1C2733", "#5E6E7C", "#DCE3E8"
SKY, SURFACE = "#2F6F9F", "#FFFFFF"
HAZE = ["#D2A86F", "#C9975A", "#B07A3C", "#8C5A24", "#5E3613"]  # concentration, light→dark
HAZE_SCALE = [[i / (len(HAZE) - 1), c] for i, c in enumerate(HAZE)]
ZONES = ["#EEF2F4", "#F4EADB", "#EBD5B5", "#DDB98A"]  # clean → above the legal limit
TYPE_COLORS = {"urban traffic": "#257de0", "urban background": "#f47230", "suburban": "#00b894"}
FONT = "Archivo, system-ui, sans-serif"
MAX_QUESTIONS_PER_SESSION = 15  # protects the free LLM quota on a public deployment
STANDARD_LABELS = {
    "eu_2008": "EU limit in force (2008/50/EC)",
    "eu_2030": "EU 2030 limit (2024/2881)",
    "who_2021": "WHO 2021 guideline",
}

st.set_page_config(page_title="Madrid air quality", page_icon="🌫️", layout="wide")

st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,100..900&display=swap');
html, body, .stApp, .stMarkdown, .stText, button, input, textarea, label, p, li, td, th {{
  font-family: {FONT};
}}
.block-container {{ max-width: 1160px; padding-top: 2.5rem; padding-bottom: 4rem; }}
header[data-testid="stHeader"] {{ background: transparent; }}
footer {{ visibility: hidden; }}
h1.hero {{
  font-family: {FONT}; font-stretch: 122%; font-weight: 650; color: {INK};
  font-size: clamp(2.1rem, 4.6vw, 3.6rem); line-height: 1.02; letter-spacing: -0.015em;
  margin: 0 0 0.6rem 0; padding: 0;
}}
p.dek {{ color: {INK_2}; font-size: 1.05rem; line-height: 1.55; max-width: 70ch; margin: 0; }}
p.dek a {{ color: {SKY}; }}
.facts {{
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 28px;
  border-top: 1px solid {HAIRLINE}; padding-top: 14px; margin: 4px 0 8px 0;
}}
.fact strong {{
  display: block; font-stretch: 112%; font-weight: 600; font-size: 1.7rem;
  font-variant-numeric: tabular-nums; color: {INK}; line-height: 1.1;
}}
.fact span {{ color: {INK_2}; font-size: 0.95rem; }}
@media (max-width: 720px) {{ .facts {{ grid-template-columns: 1fr; gap: 12px; }} }}
.stTabs [data-baseweb="tab-list"] {{ gap: 22px; border-bottom: 1px solid {HAIRLINE}; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 500; padding-left: 0; padding-right: 0; }}
div[data-testid="stMetricValue"] {{ font-stretch: 112%; font-variant-numeric: tabular-nums; }}
.note {{ color: {INK_2}; font-size: 0.9rem; max-width: 75ch; }}
</style>
""",
    unsafe_allow_html=True,
)


# --- Data access ----------------------------------------------------------------------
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


@st.cache_data
def barrios() -> list[dict]:
    return json.loads((APP_DIR / "assets" / "madrid_barrios.json").read_text())


def limits(pollutant: str) -> dict[str, float]:
    df = q("select standard, threshold from limit_values "
           "where pollutant = ? and metric = 'annual_mean'", (pollutant,))
    return dict(zip(df.standard, df.threshold, strict=True))


def latest_complete_year(pollutant: str) -> int | None:
    df = q("select max(year) as y from mart_annual_station "
           "where pollutant = ? and meets_data_capture", (pollutant,))
    return None if pd.isna(df.y[0]) else int(df.y[0])


def annual(pollutant: str, year: int) -> pd.DataFrame:
    return q("""select a.station_name, a.station_type, a.mean_value, s.latitude, s.longitude
                from mart_annual_station a join dim_station s using (station_code)
                where a.pollutant = ? and a.year = ? and a.meets_data_capture
                order by a.mean_value desc""", (pollutant, year))


def llm_key() -> str | None:
    return os.environ.get("AIRE_LLM_API_KEY") or os.environ.get("GROQ_API_KEY")


# --- Chart helpers --------------------------------------------------------------------
def style(fig: go.Figure, height: int = 380, hover: str = "x unified") -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=4, r=4, t=44, b=56),
        font=dict(family=FONT, color=INK, size=13),
        title_font=dict(family=FONT, size=15, color=INK),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.14, yanchor="top", x=0, xanchor="left",
                    title=None, font=dict(color=INK_2, size=12)),
        hovermode=hover,
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=HAIRLINE, font=dict(family=FONT, color=INK)),
    )
    fig.update_xaxes(showgrid=False, linecolor=HAIRLINE, tickfont=dict(color=INK_2))
    fig.update_yaxes(gridcolor=HAIRLINE, zeroline=False, tickfont=dict(color=INK_2))
    return fig


def haze_scale(df: pd.DataFrame, lim: dict[str, float], pollutant: str) -> go.Figure:
    """Every station as a dot on a band running from 'clean' to 'above the legal limit'."""
    who, eu30, eu08 = lim["who_2021"], lim["eu_2030"], lim["eu_2008"]
    top = max(eu08 * 1.3, df.mean_value.max() + 4)
    bands = [(0, who, "Meets<br>WHO"), (who, eu30, "Meets<br>EU 2030"),
             (eu30, eu08, "Meets<br>EU today"), (eu08, top, "Above the<br>legal limit")]
    fig = go.Figure()
    for i, ((x0, x1, label), color) in enumerate(zip(bands, ZONES, strict=True)):
        fig.add_shape(type="rect", x0=x0, x1=x1, y0=0, y1=1, yref="paper", fillcolor=color,
                      line_width=0, layer="below")
        last = i == len(bands) - 1  # right-align the last label so it never runs off the edge
        fig.add_annotation(x=x1 if last else (x0 + x1) / 2, xanchor="right" if last else "center",
                           y=1.0, yref="paper", yanchor="bottom", text=label, showarrow=False,
                           font=dict(size=12, color=INK_2))
    for x in (who, eu30, eu08):
        fig.add_annotation(x=x, y=0, yref="paper", yanchor="top", text=f"{x:g}",
                           showarrow=False, font=dict(size=11, color=INK_2))
    # Deterministic vertical spread so stations with similar values don't overlap.
    ranks = df.mean_value.rank(method="first").to_numpy()
    jitter = 0.2 + 0.6 * ((ranks * 0.618) % 1)
    fig.add_scatter(
        x=df.mean_value, y=jitter, mode="markers", customdata=df[["station_type"]],
        text=df.station_name,
        marker=dict(size=13, color=INK, line=dict(color=SURFACE, width=2)),
        hovertemplate="<b>%{text}</b><br>%{customdata[0]}<br>%{x:.1f} µg/m³<extra></extra>",
        showlegend=False,
    )
    worst = df.iloc[0]
    fig.add_annotation(x=worst.mean_value, y=float(jitter[0]), text=worst.station_name,
                       showarrow=False, xanchor="left", xshift=10, font=dict(size=12, color=INK))
    fig.update_xaxes(range=[0, top], visible=False)
    fig.update_yaxes(range=[0, 1], visible=False)
    fig = style(fig, height=190, hover="closest")
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=22))
    return fig


def madrid_map(df: pd.DataFrame, pollutant: str, year: int) -> go.Figure:
    """Stations on Madrid's neighbourhood outlines. Drawn from a local file, so there
    are no map tiles to load from a third-party server."""
    xs, ys, cx, cy = [], [], [], []
    for b in barrios():
        for ring in b["rings"]:
            lon, lat = zip(*ring, strict=True)
            tx, ty = (cx, cy) if b["centro"] else (xs, ys)
            tx.extend([*lon, None])
            ty.extend([*lat, None])
    fig = go.Figure()
    fig.add_scatter(x=xs, y=ys, mode="lines", fill="toself", fillcolor=SURFACE,
                    line=dict(color="#C9D3DB", width=0.7), hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=cx, y=cy, mode="lines", fill="toself", fillcolor="#E3EAEF",
                    line=dict(color="#8FA0AE", width=1), hoverinfo="skip",
                    name="Madrid Central zone (Centro district)")
    fig.add_scatter(
        x=df.longitude, y=df.latitude, mode="markers", text=df.station_name,
        customdata=df[["station_type", "mean_value"]],
        marker=dict(size=15, color=df.mean_value, colorscale=HAZE_SCALE,
                    line=dict(color=SURFACE, width=2),
                    colorbar=dict(title=dict(text="µg/m³", font=dict(size=12, color=INK_2)),
                                  thickness=10, len=0.55, outlinewidth=0,
                                  tickfont=dict(color=INK_2))),
        hovertemplate="<b>%{text}</b><br>%{customdata[0]}<br>%{customdata[1]:.1f} µg/m³"
                      "<extra></extra>",
        showlegend=False,
    )
    lat0 = np.radians(40.42)
    fig.update_xaxes(visible=False, range=[-3.80, -3.555])
    fig.update_yaxes(visible=False, range=[40.325, 40.54], scaleanchor="x",
                     scaleratio=1 / np.cos(lat0))
    fig = style(fig, height=520, hover="closest")
    fig.update_layout(title=f"Annual mean {pollutant} by station, {year}",
                      legend=dict(orientation="h", x=0, y=0, yanchor="bottom",
                                  bgcolor="rgba(255,255,255,0.85)"))
    return fig


def threshold_line(fig: go.Figure, y: float, label: str) -> None:
    fig.add_hline(y=y, line_width=1, line_color=INK_2, annotation_text=label,
                  annotation_position="top left", annotation_font_color=INK_2,
                  annotation_font_size=11)


# --- Hero -----------------------------------------------------------------------------
span = q("select min(measured_on) as f, max(measured_on) as l from fct_daily_measurement")
hero_year = latest_complete_year("NO2")

if hero_year:
    comp = q("""select standard, count(*) filter (where passes) as p,
                       count(*) filter (where is_assessable) as n
                from mart_annual_compliance
                where pollutant = 'NO2' and year = ? and metric = 'annual_mean'
                group by standard""", (hero_year,)).set_index("standard")
    n = int(comp.loc["eu_2008", "n"])
    p08, p30, pwho = (int(comp.loc[s, "p"]) for s in ("eu_2008", "eu_2030", "who_2021"))
    if p08 == n and pwho < n:
        headline = "Legal today.<br>Not yet clean."
    elif p08 < n:
        headline = f"{n - p08} stations above<br>the legal NO₂ limit."
    else:
        headline = "Clean by every standard."
    st.markdown(f'<h1 class="hero">{headline}</h1>', unsafe_allow_html=True)
    st.markdown(
        f'<p class="dek">Nitrogen dioxide at Madrid\'s monitoring stations in {hero_year}, '
        f"measured against the EU limit in force, the stricter EU limit that applies from 2030, "
        f"and the WHO health guideline. Official daily data, {span.f[0]:%B %Y} to "
        f"{span.l[0]:%B %Y}.</p>",
        unsafe_allow_html=True,
    )
    st.plotly_chart(haze_scale(annual("NO2", hero_year), limits("NO2"), "NO2"), width="stretch",
                    config={"displayModeBar": False})
    st.markdown(
        f"""<div class="facts">
  <div class="fact"><strong>{p08} of {n}</strong><span>stations meet today's EU limit (40 µg/m³)</span></div>
  <div class="fact"><strong>{p30} of {n}</strong><span>would meet the 2030 EU limit (20 µg/m³)</span></div>
  <div class="fact"><strong>{pwho} of {n}</strong><span>meet the WHO guideline (10 µg/m³)</span></div>
</div>""",
        unsafe_allow_html=True,
    )
else:
    st.markdown('<h1 class="hero">Madrid air quality</h1>', unsafe_allow_html=True)

st.write("")
tab_overview, tab_compliance, tab_mc, tab_forecast, tab_ask = st.tabs(
    ["Stations", "EU and WHO limits", "Madrid Central", "Forecast", "Ask the data"]
)

# --- Stations -------------------------------------------------------------------------
with tab_overview:
    pollutants = q("select distinct pollutant from mart_annual_station "
                   "where pollutant in ('NO2','PM10','PM2.5','O3') order by 1").pollutant.tolist()
    pollutant = st.radio("Pollutant", pollutants, horizontal=True,
                         index=pollutants.index("NO2") if "NO2" in pollutants else 0)
    year = latest_complete_year(pollutant)
    if year:
        stations = annual(pollutant, year)
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.plotly_chart(madrid_map(stations, pollutant, year), width="stretch",
                            config={"displayModeBar": False, "scrollZoom": False})
        with right:
            ranked = stations.sort_values("mean_value")
            fig = go.Figure()
            for st_type, color in TYPE_COLORS.items():
                d = ranked[ranked.station_type == st_type]
                fig.add_bar(x=d.mean_value, y=d.station_name, orientation="h", name=st_type,
                            marker=dict(color=color), width=0.6,
                            hovertemplate="%{y}: %{x:.1f} µg/m³<extra></extra>")
            fig.update_yaxes(categoryorder="array", categoryarray=ranked.station_name.tolist(),
                             showgrid=False)
            fig.update_xaxes(showgrid=True, gridcolor=HAIRLINE)
            fig = style(fig, 520, hover="closest")
            fig.update_layout(title=f"Ranking, {year} (µg/m³)", bargap=0.35,
                              legend=dict(orientation="h", x=0, xanchor="left", y=-0.06,
                                          yanchor="top"),
                              margin=dict(l=4, r=4, t=44, b=40))
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    city = q("select measured_on, mean_value from mart_city_daily "
             "where pollutant = ? order by measured_on", (pollutant,))
    city["avg30"] = city.mean_value.rolling(30, min_periods=15).mean()
    fig = go.Figure()
    fig.add_scatter(x=city.measured_on, y=city.mean_value, mode="lines", name="Daily",
                    line=dict(color="#B9C4CD", width=1))
    fig.add_scatter(x=city.measured_on, y=city.avg30, mode="lines", name="30-day average",
                    line=dict(color=SKY, width=2.2))
    fig.update_layout(title=f"City-wide daily mean {pollutant} (µg/m³)")
    st.plotly_chart(style(fig), width="stretch", config={"displayModeBar": False})

# --- EU and WHO limits ----------------------------------------------------------------
with tab_compliance:
    st.markdown(
        '<p class="note">Each cell is one station-year, judged only when at least 85% of days '
        "have a valid reading. EU 2030 limits and WHO guidelines were not binding in past "
        "years: they show how far Madrid is from the next target. Hourly limits are out of "
        "scope because the source is daily data.</p>", unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    pol = c1.selectbox("Pollutant", ["NO2", "PM10", "PM2.5"])
    options = q("select distinct standard, metric from mart_annual_compliance "
                "where pollutant = ?", (pol,))
    std = c2.selectbox("Standard", sorted(options.standard.unique()),
                       format_func=STANDARD_LABELS.get)
    metric = c3.selectbox("Measure", sorted(options[options.standard == std].metric.unique()),
                          format_func=lambda m: "Annual mean" if m == "annual_mean"
                          else "Days above the daily limit")
    comp_df = q("""select station_name, year, passes, observed_value, exceedance_days,
                          threshold, max_exceedances
                   from mart_annual_compliance
                   where pollutant = ? and standard = ? and metric = ? and is_assessable""",
                (pol, std, metric))
    if comp_df.empty:
        st.info("No station-year has enough data to judge against this standard yet.")
    else:
        value_col = "observed_value" if metric == "annual_mean" else "exceedance_days"
        limit = comp_df.threshold[0] if metric == "annual_mean" else comp_df.max_exceedances[0]
        grid = comp_df.pivot(index="station_name", columns="year", values=value_col)
        grid = grid.loc[grid.mean(axis=1).sort_values(ascending=False).index]
        # Diverging around the limit: sky = under it, haze = over it, grey = right at it.
        # Mid-tones only, so the dark ink numbers stay readable on every cell.
        fig = go.Figure(go.Heatmap(
            z=grid.values, x=[str(c) for c in grid.columns], y=grid.index,
            colorscale=[[0, "#8DB3D0"], [0.5, "#EEF0F2"], [1, "#C08A4A"]], zmid=float(limit),
            text=np.round(grid.values, 0), texttemplate="%{text:.0f}",
            textfont=dict(color=INK, size=12), xgap=2, ygap=2,
            colorbar=dict(thickness=10, outlinewidth=0, tickfont=dict(color=INK_2)),
            hovertemplate="%{y}, %{x}: %{z:.1f}<extra></extra>"))
        fig.update_xaxes(type="category", side="top")
        fig.update_yaxes(autorange="reversed")
        unit = "µg/m³" if metric == "annual_mean" else "days allowed"
        what = "Annual mean" if metric == "annual_mean" else "Days above the daily limit"
        fig.update_layout(title=f"{pol}: {what.lower()} (limit {limit:g} {unit})")
        fig.update_yaxes(showgrid=False)
        st.plotly_chart(style(fig, 640, hover="closest"), width="stretch",
                        config={"displayModeBar": False})
        summary = comp_df.groupby("year").passes.agg(["sum", "count"]).rename(
            columns={"sum": "Stations passing", "count": "Stations judged"})
        st.dataframe(summary.T, width="stretch")

# --- Madrid Central -------------------------------------------------------------------
with tab_mc:
    mc = report("madrid_central")
    st.markdown(
        "**The question.** Madrid Central restricted cars in the city centre from 30 November "
        "2018 (fines from 16 March 2019). Plaza del Carmen is the only monitoring station "
        "inside the zone. Did its NO₂ fall by more than it would have anyway?\n\n"
        "**The method.** Pollution was falling across the whole city, so a before/after "
        "comparison proves nothing. The study builds a comparison group: a weighted mix of "
        "the other stations' real readings that tracked Plaza del Carmen month by month for "
        "four years before the zone. After the zone starts, the gap between the two is the "
        "estimated effect. The window ends in February 2020, before the COVID lockdown."
    )
    if not mc:
        st.info("This study needs the 2015–2020 history, which hasn't been loaded yet. "
                "The method is built and tested; results will appear here once the data is in.")
    else:
        s = mc["summary"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Estimated effect", f"{s['mean_effect_ugm3']:+.1f} µg/m³",
                  f"{s['mean_effect_pct']:+.1f}%", delta_color="inverse")
        c2.metric("Placebo p-value", f"{s['placebo_p_value']:.2f}",
                  f"rank {s['placebo_rank']} of {s['n_placebos'] + 1}", delta_color="off")
        c3.metric("Naive before/after", f"{s['naive_carmen_change_pct']:+.1f}%",
                  f"comparison stations {s['naive_network_change_pct']:+.1f}%", delta_color="off")
        series = pd.DataFrame(mc["series"])
        series["month"] = pd.to_datetime(series["month"])
        fig = go.Figure()
        fig.add_scatter(x=series.month, y=series.actual, name="Plaza del Carmen (real)",
                        line=dict(color=INK, width=2.2))
        fig.add_scatter(x=series.month, y=series.synthetic,
                        name="Comparison group (weighted mix of other stations)",
                        line=dict(color=HAZE[2], width=2.2, dash="dash"))
        start = pd.Timestamp(config.MADRID_CENTRAL_START)
        fig.add_vline(x=start, line_width=1, line_color=INK_2)
        fig.add_annotation(x=start, y=1, yref="paper", text="Madrid Central starts",
                           showarrow=False, xanchor="left", xshift=6,
                           font=dict(color=INK_2, size=12))
        fig.update_layout(title="Monthly NO₂ (µg/m³)")
        st.plotly_chart(style(fig), width="stretch", config={"displayModeBar": False})
        fig_path = config.FIGURES_DIR / "madrid_central_placebos.png"
        if fig_path.exists():
            st.image(str(fig_path), caption="The same test run on every other station. "
                     "A real effect should stand out from the grey lines.")

# --- Forecast -------------------------------------------------------------------------
with tab_forecast:
    fc = report("forecast")
    st.markdown(
        "Next-day NO₂ for every station. Each test year is predicted by a model trained "
        "only on earlier years, and the model has to beat two free baselines: *tomorrow = "
        "today* and *same weekday last week*. No weather data is used, so this is a floor "
        "on what a forecast can do."
    )
    if not fc:
        st.info("The backtest needs several years of history, which haven't been loaded yet. "
                "The model and its tests are built; results will appear here once the data is in.")
    else:
        m = pd.DataFrame(fc["metrics"])
        overall = m[m.test_year == "all"].set_index("model")
        c1, c2 = st.columns(2)
        c1.metric("Average error (LightGBM)", f"{overall.loc['lightgbm', 'mae']:.1f} µg/m³")
        c2.metric("Better than 'tomorrow = today' by",
                  f"{overall.loc['lightgbm', 'skill_vs_persistence_pct']:.0f}%")
        per_year = m[m.test_year != "all"]
        fig = go.Figure()
        colors = {"lightgbm": SKY, "ridge": HAZE[2], "persistence": INK_2,
                  "seasonal_naive": "#B9C4CD"}
        for model, color in colors.items():
            d = per_year[per_year.model == model]
            fig.add_scatter(x=d.test_year.astype(str), y=d.mae, mode="lines+markers",
                            name=model.replace("_", " "), line=dict(color=color, width=2))
        fig.update_layout(title="Average error by test year (µg/m³, lower is better)")
        st.plotly_chart(style(fig), width="stretch", config={"displayModeBar": False})

# --- Ask the data ---------------------------------------------------------------------
with tab_ask:
    st.markdown(
        "Ask in plain English. A language model writes the SQL. Before it runs, the SQL is "
        "checked: read-only, published tables only, no file access, a row cap and a time "
        "limit. Afterwards, every number in the answer is checked against the result."
    )
    key = llm_key()
    base_url = os.environ.get("AIRE_LLM_BASE_URL", "")
    if not key and "localhost" not in base_url:
        st.info("Set `AIRE_LLM_API_KEY` (a free Groq or Gemini key works) to enable this tab. "
                "See the README.")

    def use_example(text: str) -> None:
        st.session_state["question"] = text

    examples = {
        "Worst station in 2025": "Which station had the highest annual mean NO2 in 2025?",
        "Stations meeting the 2030 limit": "How many stations met the EU 2030 annual NO2 "
                                           "limit in 2025?",
        "Weekdays vs weekends": "Average NO2 on weekdays vs weekends in 2025",
    }
    cols = st.columns(len(examples))
    for col, (label, full) in zip(cols, examples.items(), strict=True):
        col.button(label, on_click=use_example, args=(full,), width="stretch", help=full)
    question = st.text_input("Your question", key="question",
                             placeholder="e.g. Which month of 2025 had the cleanest air?")

    asked = st.session_state.setdefault("questions_asked", 0)
    if question and asked >= MAX_QUESTIONS_PER_SESSION:
        st.warning(f"This public demo allows {MAX_QUESTIONS_PER_SESSION} questions per visit "
                   "to stay within the free LLM quota. Run it locally for unlimited use.")
    elif question and (key or "localhost" in base_url):
        from aire.llm.ask import ask
        from aire.llm.client import OpenAICompatibleChat

        st.session_state.questions_asked = asked + 1
        try:
            with st.spinner("Writing and checking the query"):
                answer = ask(question, con=open_published(), model=OpenAICompatibleChat.from_env())
        except Exception as exc:  # noqa: BLE001 - provider down, quota hit, bad key...
            st.error("The language model didn't respond. On the public demo, the free quota "
                     f"may be used up for now. ({type(exc).__name__})")
            st.stop()
        if answer.ok:
            st.success(answer.text)
            if answer.unverified_numbers:
                st.warning("These numbers don't appear in the result table, so treat them with "
                           "care: " + ", ".join(answer.unverified_numbers))
            with st.expander("SQL and result", expanded=True):
                st.code(answer.sql, language="sql")
                st.dataframe(answer.result, width="stretch")
            if answer.attempts > 1:
                st.caption("The first query was rejected by a check and corrected on the retry.")
        else:
            st.error(answer.text)
            st.caption(answer.error)
            if answer.sql:
                st.code(answer.sql, language="sql")

st.markdown(
    '<p class="note" style="margin-top:3rem">Data: Ayuntamiento de Madrid open-data portal '
    "(CC BY 4.0). Neighbourhood outlines: Code for America, click_that_hood. Code and "
    'method: <a href="https://github.com/abdallahlyagoubi-dev/aire-madrid">github.com/'
    "abdallahlyagoubi-dev/aire-madrid</a>.</p>",
    unsafe_allow_html=True,
)
