# How clean is Madrid's air?

[![CI](https://github.com/abdallahlyagoubi-dev/aire-madrid/actions/workflows/ci.yml/badge.svg)](https://github.com/abdallahlyagoubi-dev/aire-madrid/actions/workflows/ci.yml)
[![Live dashboard](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://aire-madrid.streamlit.app)

An end-to-end data project on the official daily readings from Madrid's 24 air-quality
monitoring stations, January 2014 to today, refreshed automatically every month. It covers:

- ingestion that checks every file before accepting it
- a tested dbt + DuckDB warehouse
- every station graded against EU and WHO limits
- an NO₂ estimate for each of the city's 128 neighbourhoods, from a method that had to
  win a validation test
- the weather taken out of the trend ("deweathering"), so a windy year can't pass for
  progress
- a causal study of the Madrid Central low-emission zone
- a live forecast of today's and tomorrow's NO₂ at every station, made every night,
  redone four times a day with the newest weather, and scored as it goes
- the weather behind it, drawn hour by hour: the sky, cloud, rain, wind, and the layer of
  air that traps the fumes, against Madrid's skyline to scale
- a street search: type an address and see its neighbourhood, nearest station and today's forecast there
- a plain-English "ask the data" box with guardrails on the language model
- the whole site in English and in Spanish, with dates and numbers written the Spanish way

**[Open the live dashboard →](https://aire-madrid.streamlit.app)** · [en español](https://aire-madrid.streamlit.app/?lang=es)

![The first page: today's and tomorrow's NO₂ forecast for Madrid, each with a picture of the day's sky and drawn weather tiles](docs/screenshot.png)

## What the data says

**NO₂ fell by about a third in eleven years, and it wasn't the weather.** At the same 23
stations, the annual average dropped from 35.0 µg/m³ in 2014 to 22.5 in 2025. With the
weather taken out, city-wide NO₂ fell even more, 41% against 36% as measured: 2014's
weather was kind to air quality, so the measured fall understates the improvement. In
2014–2016 no neighbourhood was estimated within the EU limit that applies from 2030; in
2025, 40 of 128 were.

### 2025, station by station

| Pollutant | Stations judged | Network average | Meet today's EU limit | Meet the 2030 EU limit | Meet the WHO guideline |
|---|---|---|---|---|---|
| NO₂ | 23 | 22.5 µg/m³ | 23 | 6 | 1 |
| PM10 | 14 | 18.9 µg/m³ | 14 | 8 | 0 |
| PM2.5 | 11 | 9.2 µg/m³ | 11 | 9 | 0 |

Every station met the EU's current annual limits. Most are still above the NO₂ limit that
applies from 2030, and almost none meet the WHO's health guidelines. The highest NO₂ was
at Plaza Elíptica, 31.7 µg/m³ against a 2030 limit of 20.

Across the 128 neighbourhoods, estimated NO₂ runs from 9.5 µg/m³ in El Pardo to 29.2 in
Casco Histórico de Vallecas, rising about 0.8 µg/m³ for every kilometre towards the
south-east. 40 of 128 neighbourhoods are estimated within the 2030 limit.

![The neighbourhood map: each of Madrid's 128 neighbourhoods coloured by its estimated NO₂, with a year rail above it running from 2014 to 2025](docs/neighbourhoods.png)

### Weather, Madrid Central, tomorrow

- **Weather** explains about half of NO₂'s day-to-day swings on top of the calendar and
  the long-term trend. The biggest factor is the height of the air layer over the city:
  when that lid sits below about 150 m, NO₂ runs about 20 µg/m³ above a typical day.
  Over the latest year (January–November 2025 to 2026), NO₂ fell 6.9% as measured but
  only about 2% with the weather removed.
- **Madrid Central** cut NO₂ at Plaza del Carmen by about 4.3 µg/m³ (−10%) against its
  synthetic comparison group. Every variant agrees on the direction and rough size:
  −10% with the weather removed, −14% without nearby stations, −16% in a
  difference-in-differences cross-check, and a fake start date shows nothing (+0.1). But
  the placebo test can't rule out chance: Plaza del Carmen ranks 2nd of 24 stations
  (p = 0.08), and p = 0.17 with the weather removed. Suggestive, not conclusive; with 24
  stations, no result could score better than p = 0.04.
- **Today's and tomorrow's NO₂:** with the forecast day's weather, LightGBM is off by
  4.6 µg/m³ on average for today and 5.3 for tomorrow over 2022–2025, beating "same as
  yesterday" by 38% and 47%, and it catches 78% of days above the EU daily limit (60% of
  its warnings right). Without the weather the gain was 11%. That test uses the weather
  that happened; the live forecast's own track record is on the site.

## The site

Five pages, built for a phone first (a tab bar at the bottom, everything works by tap and
swipe) and just as usable on a computer:

- **Today**: the forecast for today and tomorrow. Each day has a picture of its sky and
  small drawn weather tiles: the lid of air against the Cuatro Torres, a wind compass, the
  temperature curve, rain and cloud hour by hour, the sun's arc. Below them, "The sky, hour
  by hour" draws 48 hours of sky, cloud, rain, temperature and wind over the skyline, with
  the polluted layer rising and falling in the colour of the day's air. Then a street
  search, and every station's forecast as dots on the WHO and EU bands that glide when you
  switch between today and tomorrow.
- **Map**: all 128 neighbourhoods, with a year rail from 2014 to the latest year (each stop
  in the colour of that year's air), a card for the one you tap or search, and every
  neighbourhood as a dot on the limit bands.
- **Trends**: the city's NO₂ month by month with the weather taken out, every neighbourhood
  year by year (press play, or follow one and watch its trail back to 2014), and every
  station against the EU and WHO limits.
- **Insights**: what the weather does to NO₂, and the Madrid Central study.
- **Ask**: questions in plain English or Spanish, answered from the data, with the query
  behind each answer shown.

![The sky, hour by hour: 48 hours of sky colour, cloud, rain, temperature and wind, with the polluted layer of air drawn over Madrid's skyline to scale](docs/hourly.png)

## How it works

```mermaid
flowchart LR
    A[datos.madrid.es<br/>daily CSV files] -->|aire ingest| B[raw/<br/>exact copies + checksums]
    W[Open-Meteo<br/>hourly ERA5 weather] -->|aire weather| B
    B --> C[bronze/<br/>tidy Parquet, nothing dropped]
    C -->|dbt build| D[DuckDB warehouse<br/>staging → marts<br/>46 data tests]
    D -->|aire analyze| E[reports/<br/>compliance, neighbourhoods,<br/>deweathering, Madrid Central,<br/>forecast]
    D -->|aire publish| F[data/published/<br/>small Parquet marts]
    F --> G[Streamlit dashboard]
    L[city real-time feed<br/>+ ECMWF forecast] -->|aire tomorrow<br/>4 times a day| M[reports/<br/>live forecast]
    F --> M
    M --> G
    F --> H[Ask the data<br/>LLM → guardrails → SQL]
```

| Layer | What it does | Why it's built this way |
|---|---|---|
| **Ingest** (`src/aire/parse.py`, `ingest.py`) | Checks headers, validation flags, dates and values. Turns the city's 31 day-columns into one row per day. Stores a SHA-256 fingerprint of every file. | Bad data is rejected at the door. Re-running is safe. If a closed year's file ever changes, the pipeline stops instead of quietly rewriting history. |
| **Weather** (`src/aire/weather.py`) | Hourly ERA5 weather (wind, rain, temperature, the height of the air layer over the city), landed exactly like the air-quality files. | One method for every source: checksums, immutable closed years, and a warehouse that still builds if the weather provider is down. |
| **Warehouse** (`warehouse/`) | dbt models on DuckDB: remove duplicates across files, keep only validated readings, build daily, monthly and annual tables, the compliance checks and daily weather. | 46 data tests (uniqueness, links between tables, value ranges, freshness) run on every build. |
| **Analysis** (`src/aire/analysis/`, `forecast.py`) | Compliance, neighbourhood estimates, deweathering, the Madrid Central study with placebo tests, and a forecast backtest. | Every number in `reports/FINDINGS.md` is written by code, so the write-up can't drift from the results. |
| **Ask the data** (`src/aire/llm/`) | A language model turns a question into SQL. The SQL is checked before it runs, and the answer is checked after. | The model's output is treated as untrusted input, and its accuracy is measured, not assumed. |
| **Dashboard** (`app/`) | The public site. It reads small published tables, so it deploys without the raw data. | The map, the hourly sky, the year rail and the dot scales are small Streamlit components drawn in SVG from local files: no map tiles or chart service to fail, and no data leaves the page. |

### Your neighbourhood: which way of filling the gaps?

Twenty-three stations can't measure 128 neighbourhoods, so the map is a model, and the
model had to earn its place. Four methods were scored by hiding each station in turn
and predicting it from the others:

| Method | Typical error (µg/m³) |
|---|---|
| **City-wide gradient** (a tilted plane), used for the map | **2.9** |
| Gradient plus a Gaussian process | 3.1 |
| Gaussian process (kriging) | 3.3 |
| Inverse-distance weighting | 3.4 |
| Network average | 3.7 |

Kriging, the textbook answer, lost: with this few stations there's no local pattern to
find beyond the south-east gradient, and a more flexible model only fits noise. Roadside
stations are adjusted first, so the map describes a typical street away from main roads.
Each neighbourhood gets a 90% range, and the same ranges caught 87% of the hidden
stations.

### Weather or progress? Deweathering

On a still winter day NO₂ piles up under a low lid of cold air; wind and rain clear it. So
a cleaner year can just be a windier one. Following the method air-quality agencies use
(Grange & Carslaw, 2019), gradient-boosted trees learn daily NO₂ from weather, calendar and
date. Then each day is predicted again 200 times with the weather of random other days.
The average is what NO₂ would have been under typical weather. Tested on synthetic data
where the answer is known: a year made 50% windier is not mistaken for cleaner air, and a
real improvement survives. SHAP values say which weather mattered, in µg/m³.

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
   - the same study on weather-normalised NO₂

### Today's and tomorrow's NO₂, live

Every night just after midnight, GitHub Actions reads yesterday's NO₂ from the city's
real-time feed and ECMWF's weather forecast, forecasts today and tomorrow at every station,
and commits the result. Three more runs, at about 08:40, 14:40 and 20:40 in Madrid, redo
the forecast with ECMWF's newer runs as they come out. The site shows it with the weather
beside it, hour by hour (temperature, cloud, rain, wind, how high the air mixes), and
what moves the number, in µg/m³ (SHAP).

- **The weather is what makes it work.** Without it, LightGBM beats "same as yesterday" by
  about a tenth; with the target day's wind and mixing height it beats it by well over a
  third, and catches most days above the EU daily limit instead of under half. Numbers
  are in `reports/forecast.json` and on the site.
- **Tested honestly, then scored live.** Each test year is predicted by a model trained
  only on earlier years. That test feeds the model the weather that happened (ERA5), a
  perfect forecast; live it gets ECMWF's real forecast, so every forecast is logged in
  `reports/forecast_log.csv` and scored once the day is measured. The site shows that
  track record next to the backtest. Only the night run is scored: the daytime runs have
  newer weather, and counting them would flatter the record.
- **Same quantities in training and live.** The forecast's hourly weather is turned into
  daily values by the warehouse's own SQL model, and ECMWF is asked for by name: ERA5 is
  ECMWF's too, and other models define mixing height differently.
- **Ranges, not just a number.** The 80% range around each forecast comes from the
  backtest's errors, by forecast size; the city-wide range is narrower, because station
  errors partly cancel.

### Find your street

Type an address ("c/ alcala 120", "Paseo de la Castellana 100", "Mayor 5, 3º A") on the
first page or the map: you get its neighbourhood, today's forecast at the nearest station
(measured from the door), the neighbourhood's yearly average and its rank in the city, and
the map pins the door. The lookup runs inside the app on the city's own street directory
(214,000 numbered addresses, 1.5 MB), so what people type is never sent anywhere and
there's no geocoding quota. It forgives accents, "C/", "Avda.", "de la" and typos, suggests
streets when unsure, and snaps a missing number to the nearest one on the same side.
`aire streets` rebuilds the list.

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
- **Measured, monthly, in public.** `evals/questions.yml` holds 51 questions: 41 with
  known answers (lookups, rankings, limits, ambiguous wording, two in Spanish), 4 the data
  can't answer (the future, hourly values, traffic counts, a pollutant Madrid doesn't
  measure), which it must decline rather than answer something else, and 6 attacks. The
  "Score the AI" workflow re-asks them the night after each data refresh and the site
  shows the result under the question box, with a 95% interval (41 questions can't pin
  accuracy down to the percent) and the questions it got wrong. The gold answers are
  queries, so they follow the data as it grows.
- **A fair harness.** A query passes if it returns the same answer as the gold query,
  whatever the column names, row order, rounding to 1 decimal, "July" or 7, "no" or
  false. Questions honestly open to two readings accept both. The harness is tested too:
  a model that always returns the gold query must score 41/41 on the real data, and one
  that answers wrongly must score 0.
- **Built for a small free quota.** Groq's free plan allows about 100 requests a day
  (December 2026). The run scores only the query, about 60 requests, paced to 10 a
  minute; a spent quota stops it with nothing written rather than a partial score. The
  public demo serves repeated questions from a cache.

## Roadmap

- [x] Ingestion, warehouse, data tests, compliance analysis, dashboard, "ask the data"
- [x] Neighbourhood estimates, with the method chosen by validation
- [x] Weather pipeline and deweathering
- [x] The 2014–2026 history, the Madrid Central study and the forecast backtest
- [x] A monthly refresh on GitHub Actions (air quality and weather), with no one at the
      keyboard
- [x] Score the "ask the data" layer every month, and show the score on the site
- [x] Weather in the forecast, and a live forecast every night, scored as it goes
- [x] The forecast redone four times a day, and its weather drawn hour by hour
- [x] A site redesigned for phones: tab bar, tap-to-zoom map, year rail, follow a neighbourhood
- [ ] v2: hourly data, for the hourly NO₂ limit and Madrid's traffic-protocol triggers

## Limitations

- **Indicative, not an official assessment.** The EU judges compliance per air-quality
  zone, with 90% data capture net of maintenance, and lets authorities subtract natural
  sources such as Saharan dust. This project judges each station on 85% of calendar days
  and subtracts nothing, so a station can fail here and pass officially, mainly for PM10.
- **Daily data only.** The hourly NO₂ limit and ozone's 8-hour target are out of scope.
- **One station inside the zone.** The Madrid Central result describes the centre of the
  zone, not the whole city, and the placebo test can't do better than p = 0.04 with 24
  stations.
- **December 2024 is rebuilt.** The city's 2024 daily file stops on 30 November. That
  month is rebuilt from the hourly archive with the city's own rule, after the same rule
  reproduced November 2024 (95% of values identical, all within one rounding unit).
- **The neighbourhood map is an estimate from 23 points.** It shows the city-wide
  gradient, not differences between streets, and its ranges are wide (about ±6 µg/m³).
- **The weather grid is 25 km.** It describes the city's weather, not a street's.
- **The forecast's backtest assumes perfect weather.** Live errors will be larger; the
  track record on the site measures by how much. It scores the night run only.
- **The day's forecast doesn't use today's own readings.** The daytime runs refresh the
  weather, but the model still starts from yesterday's full day of measurements.
- **The real-time feed is provisional.** The city validates it later; the monthly refresh
  replaces it with the official daily values.
- **ERA5 has no mixing height for January to June 2024.** Those 181 days are estimated
  from the other weather (R² 0.91 on held-out months) and flagged; see decision 21.

Design choices and their trade-offs are written up in [`docs/decisions.md`](docs/decisions.md).

## Run it yourself

```bash
git clone https://github.com/abdallahlyagoubi-dev/aire-madrid.git && cd aire-madrid
python -m venv .venv && source .venv/bin/activate
make setup                     # pip install -e ".[dev]"

# Download the yearly files from
# https://datos.madrid.es/dataset/201410-0-calidad-aire-diario into data/inbox/
make all                       # ingest → weather → dbt build → analyse → publish
make app                       # open the dashboard
make test                      # 133 tests, including an end-to-end run on real data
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

To have GitHub score the model every month, add the same key as a repository secret named
`GROQ_API_KEY` (Settings > Secrets and variables > Actions). Without it the "Score the AI"
workflow skips, and the site shows no scorecard.

## Project layout

```
config/sources.yml        files to download, and which ones change monthly
src/aire/                 ingestion, warehouse helpers, analysis, forecast, LLM, CLI
warehouse/                dbt project: seeds, staging, intermediate, marts, tests
app/                      the dashboard, its drawn components, and the neighbourhood outlines
evals/questions.yml       evaluation set for "ask the data"
tests/                    unit and end-to-end tests
reports/                  generated findings and figures
docs/decisions.md         design decisions and trade-offs
.github/workflows/        CI; the monthly refresh; the forecast, four times a day; the monthly AI score
```

## Credits and licence

- **Air-quality data:** [Ayuntamiento de Madrid open-data portal](https://datos.madrid.es),
  "Calidad del aire. Datos diarios desde 2001", CC BY 4.0.
- **Live air quality:** the same portal's "Calidad del aire. Datos en tiempo real
  acumulado" (provisional hourly values, last 31 days), CC BY 4.0.
- **Weather:** generated using Copernicus Climate Change Service information (ERA5
  reanalysis), via the [Open-Meteo](https://open-meteo.com) archive API, CC BY 4.0.
- **Weather forecast:** ECMWF IFS, via the [Open-Meteo](https://open-meteo.com) forecast
  API, CC BY 4.0.
- **Street search:** the same portal's "Callejero oficial del Ayuntamiento de Madrid"
  (current addresses with coordinates), CC BY 4.0, shipped with the app.
- **Neighbourhood outlines:** Code for America,
  [click_that_hood](https://github.com/codeforgermany/click_that_hood).
- **Code:** MIT.

Built by **Abdallah Lyagoubi**, a finance and consulting analyst turned applied-AI
engineer, based in Madrid ([LinkedIn](https://www.linkedin.com/in/abdallahlyagoubi)).
