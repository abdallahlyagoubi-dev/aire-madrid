# How clean is Madrid's air?

[![CI](https://github.com/abdallahlyagoubi-dev/aire-madrid/actions/workflows/ci.yml/badge.svg)](https://github.com/abdallahlyagoubi-dev/aire-madrid/actions/workflows/ci.yml)
[![Live dashboard](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://aire-madrid.streamlit.app)

An end-to-end data project on the official readings from Madrid's 24 air-quality
monitoring stations. It covers:

- ingestion that checks every file before accepting it
- a tested dbt + DuckDB warehouse
- every station graded against EU and WHO limits
- a causal study of the Madrid Central low-emission zone
- a next-day NO₂ forecast
- a plain-English "ask the data" box with guardrails on the language model

**[Open the live dashboard →](https://aire-madrid.streamlit.app)**

![The dashboard: every monitoring station placed on bands from "meets the WHO guideline" to "over the legal limit"](docs/screenshot.png)

## What the data says (2025)

| Pollutant | Stations judged | Network average | Meet today's EU limit | Meet the 2030 EU limit | Meet the WHO guideline |
|---|---|---|---|---|---|
| NO₂ | 23 | 22.5 µg/m³ | 23 | 6 | 1 |
| PM10 | 14 | 18.9 µg/m³ | 14 | 8 | 0 |
| PM2.5 | 11 | 9.2 µg/m³ | 11 | 9 | 0 |

Every station met the EU's current annual limits. Most are still above the NO₂ limit that
applies from 2030, and almost none meet the WHO's health guidelines. The highest NO₂ was
at Plaza Elíptica, 31.7 µg/m³ against a 2030 limit of 20.

## How it works

```mermaid
flowchart LR
    A[datos.madrid.es<br/>daily CSV files] -->|aire ingest| B[raw/<br/>exact copies + checksums]
    B --> C[bronze/<br/>tidy Parquet, nothing dropped]
    C -->|dbt build| D[DuckDB warehouse<br/>staging → marts<br/>39 data tests]
    D -->|aire analyze| E[reports/<br/>compliance, Madrid Central,<br/>forecast]
    D -->|aire publish| F[data/published/<br/>small Parquet marts]
    F --> G[Streamlit dashboard]
    F --> H[Ask the data<br/>LLM → guardrails → SQL]
```

| Layer | What it does | Why it's built this way |
|---|---|---|
| **Ingest** (`src/aire/parse.py`, `ingest.py`) | Checks headers, validation flags, dates and values. Turns the city's 31 day-columns into one row per day. Stores a SHA-256 fingerprint of every file. | Bad data is rejected at the door. Re-running is safe. If a closed year's file ever changes, the pipeline stops instead of quietly rewriting history. |
| **Warehouse** (`warehouse/`) | dbt models on DuckDB: remove duplicates across files, keep only validated readings, build daily, monthly and annual tables and the compliance checks. | 39 data tests (uniqueness, links between tables, value ranges, freshness) run on every build. |
| **Analysis** (`src/aire/analysis/`, `forecast.py`) | Compliance, the Madrid Central study with placebo tests, and a forecast backtest. | Every number in `reports/FINDINGS.md` is written by code, so the write-up can't drift from the results. |
| **Ask the data** (`src/aire/llm/`) | A language model turns a question into SQL. The SQL is checked before it runs, and the answer is checked after. | The model's output is treated as untrusted input, and its accuracy is measured, not assumed. |
| **Dashboard** (`app/`) | The public site. It reads small published tables, so it deploys without the raw data. | The neighbourhood map is drawn from a local outline file, with no external map tiles that could fail to load. |

### Did Madrid Central cut pollution? The method

Pollution was falling across the whole city in those years, so "NO₂ went down after the zone
started" proves nothing. The study:

1. **Builds a comparison group.** It takes a weighted mix of the other stations' real
   readings that tracked Plaza del Carmen (the only station inside the zone) month by month
   from 2015 to 2018. This is a *synthetic control*.
2. **Measures the gap.** After the zone starts in December 2018, the gap between Plaza del
   Carmen and its comparison group is the estimated effect. The window ends in February
   2020, before the COVID lockdown.
3. **Tests itself:**
   - the same method run on every other station, to see if the gap stands out from noise
   - a fake start date a year early, which should show nothing
   - a re-run without nearby stations, in case traffic was pushed to the edges
   - a difference-in-differences estimate as a cross-check

### Tomorrow's NO₂

A next-day forecast for every station, using only what's known the day before: recent
levels, NO and ozone, the city average, the day of the week and holidays. Each test year is
predicted by a model trained only on earlier years. To count, LightGBM has to beat two
free guesses: "tomorrow equals today" and "same weekday last week".

### Ask the data, safely

- **Checked before it runs:** one read-only query, published tables only, no file access,
  a 500-row cap and a 10-second limit. The database itself is also locked, so a bug in
  those checks alone can't cause damage.
- **Known traps caught.** Two live mistakes became lint rules. Asked how many stations met
  the 2030 limit, the model answered 18 instead of 6: its query mixed the annual limit
  with the daily one. Asked which month of 2025 had the cleanest air, it averaged NO₂,
  ozone, particles and carbon monoxide together (different units) and answered "Month 3";
  for NO₂ the answer is July. Such queries are now rejected with a precise hint, the
  model gets one retry, and a question that names no pollutant is answered for NO₂ and
  says so.
- **Every number in the written answer** is checked against the query result.
- **Measured.** `evals/questions.yml` has 22 questions with known answers and 4 attack
  prompts. The scoring harness is itself tested: a model that always returns the right SQL
  must score 100%.

## Roadmap

- [x] Ingestion, warehouse, data tests, compliance analysis, dashboard, "ask the data"
- [ ] Load the 2015–2024 history, then publish the Madrid Central and forecast results
      (both are built and unit-tested and only need the data)
- [ ] Score the "ask the data" layer on the full evaluation set
- [ ] Re-enable the monthly refresh once every yearly file is listed in `config/sources.yml`
- [ ] v2: hourly data, for the hourly NO₂ limit and Madrid's traffic-protocol triggers

## Limitations

- **Indicative, not an official assessment.** The EU judges compliance per air-quality
  zone, with 90% data capture net of maintenance, and lets authorities subtract natural
  sources such as Saharan dust. This project judges each station on 85% of calendar days
  and subtracts nothing, so a station can fail here and pass officially, mainly for PM10.
- **Daily data only.** The hourly NO₂ limit and ozone's 8-hour target are out of scope.
- **One station inside the zone.** The Madrid Central result describes the centre of the
  zone, not the whole city.
- **No weather data in the forecast.** It's a floor on what a forecast can do.
- **The forecast is a backtest, not a live service.** Going live would mean connecting the
  city's real-time feed.

Design choices and their trade-offs are written up in [`docs/decisions.md`](docs/decisions.md).

## Run it yourself

```bash
git clone https://github.com/abdallahlyagoubi-dev/aire-madrid.git && cd aire-madrid
python -m venv .venv && source .venv/bin/activate
make setup                     # pip install -e ".[dev]"

# Download the yearly files from
# https://datos.madrid.es/dataset/201410-0-calidad-aire-diario into data/inbox/
make all                       # ingest → dbt build → analyse → publish
make app                       # open the dashboard
make test                      # 65 tests, including an end-to-end run on real data
```

The "ask the data" box works with any OpenAI-compatible endpoint. Free options:

| Provider | Settings |
|---|---|
| Groq (default) | `AIRE_LLM_API_KEY` = a free key from console.groq.com |
| Google Gemini | `AIRE_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, `AIRE_LLM_MODEL` = a current Gemini Flash model, `AIRE_LLM_API_KEY` |
| Ollama (local) | `AIRE_LLM_BASE_URL=http://localhost:11434/v1`, `AIRE_LLM_MODEL=qwen2.5-coder:7b` |

```bash
aire ask "Which station had the highest annual mean NO2 in 2025?"
aire eval-llm                  # scores the model on evals/questions.yml
```

## Project layout

```
config/sources.yml        files to download, and which ones change monthly
src/aire/                 ingestion, warehouse helpers, analysis, forecast, LLM, CLI
warehouse/                dbt project: seeds, staging, intermediate, marts, tests
app/                      the dashboard, and the neighbourhood outlines it draws
evals/questions.yml       evaluation set for "ask the data"
tests/                    unit and end-to-end tests
reports/                  generated findings and figures
docs/decisions.md         design decisions and trade-offs
```

## Credits and licence

- **Air-quality data:** [Ayuntamiento de Madrid open-data portal](https://datos.madrid.es),
  "Calidad del aire. Datos diarios desde 2001", CC BY 4.0.
- **Neighbourhood outlines:** Code for America,
  [click_that_hood](https://github.com/codeforgermany/click_that_hood).
- **Code:** MIT.

Built by **Abdallah Lyagoubi**, a finance and consulting analyst turned applied-AI
engineer, based in Madrid ([LinkedIn](https://www.linkedin.com/in/abdallahlyagoubi)).
