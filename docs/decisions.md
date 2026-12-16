# Design decisions

Short records of the choices that shape this project: what was decided, why, and what
it costs. Written so that someone reviewing the repo (or interviewing me about it) can
see the reasoning, not just the result.

---

## 1. DuckDB + dbt, not Postgres, Spark or a cloud warehouse

**Decision.** The warehouse is a single DuckDB file, modelled and tested with dbt.

**Why.** The whole dataset is a few million rows. DuckDB runs it in-process in seconds,
needs no server, and reads Parquet natively, so the same SQL would work against files on
S3. dbt adds what a plain SQL folder lacks: dependency order, documentation and data
tests that run on every build.

**Cost.** One writer at a time. That's fine for a monthly batch job. A team writing
concurrently would move the same dbt models to Postgres or a cloud warehouse, changing
the adapter rather than the models.

## 2. Layers: raw → bronze → staging → marts

| Layer | Where | What |
|---|---|---|
| raw | `data/raw/` | Byte-for-byte copies of the city's files, plus a manifest of SHA-256 checksums |
| bronze | `data/bronze/*.parquet` | Unpivoted and typed, **nothing removed**, invalid readings kept with their flag |
| staging | dbt views | Deduplicated across files, renamed, typed |
| marts | dbt tables | Validated readings only, plus daily, monthly and annual aggregates and compliance checks |

**Why keep invalid readings in bronze?** Filtering is a business rule, so it belongs in
the warehouse, where it is visible in SQL and covered by tests. If the rule changes,
bronze doesn't need rebuilding.

## 3. Closed years are immutable; the current year is not

The current-year file is republished every month, so it is re-downloaded and re-ingested
whenever its checksum changes. A closed year should never change. If its checksum does
change, ingestion **stops** and asks for a human, because silently absorbing revised
historical data would move every past number without anyone noticing.

## 4. Duplicate days: the most recently ingested copy wins

The same day can appear in two files (for example the "2025 onwards" file and a later
standalone 2025 file). The city revises values when it republishes, so staging keeps the
newest ingest. A dbt test asserts that each sampling point and day appears once.

## 5. "Complete enough" means 85% of days

EU rules require 90% data capture excluding calibration and maintenance losses.
Maintenance days aren't marked in the open data, so 85% of calendar days is used as a
proxy. Station-years below it are still reported, but never judged pass or fail.

**Trends compare the same stations.** Stations open, close and lose data. A network
average over whichever stations reported that year can move only because the mix
changed, so year-on-year change is computed on stations complete in both years.

## 6. Daily data, not hourly

**Gained.** Files about 20× smaller, a simpler pipeline, and everything the core
questions need. The causal study uses monthly means and the forecast is next-day.

**Lost.** The hourly NO₂ limit (200 µg/m³), the trigger levels of Madrid's NO₂ traffic
protocol, ozone's 8-hour target, and rush-hour versus night-time analysis of Madrid
Central. Hourly ingestion is the obvious v2. The parser refuses hourly files with a
clear message rather than mis-reading them.

## 7. Madrid Central: synthetic control first, difference-in-differences as a check

**Why not just compare before and after?** NO₂ was falling across the whole city (fleet
renewal, weather). A before/after drop at Plaza del Carmen would credit Madrid Central
with that general trend.

**Why synthetic control?** There is **one** treated station. Regression with clustered
standard errors is unreliable with a single treated cluster, while synthetic control
comes with permutation inference: run the same method on every control station and see
whether the real gap stands out.

**Guarding against my own mistakes:**
* a placebo in time (fake start in Dec 2017) should find nothing;
* stations near the zone could be contaminated by diverted traffic, so the study is
  re-run without stations within 2.5 km;
* the window ends in Feb 2020, because the COVID lockdown would swamp any local effect;
* a month with too few valid days is a hole, and synthetic control needs complete series.
  Holes of up to two months inside a series are filled by linear interpolation; longer
  gaps drop the station. The count of filled months is reported with the result, and a
  weak pre-2018 fit (average error above 10%) is flagged rather than hidden.

## 8. Forecast: beat free baselines, or don't ship

A forecast only matters if it beats "tomorrow = today". Every model is scored on the same
rows as two baselines, in a rolling-origin backtest (each test year predicted by a model
trained on earlier years only), so the score reflects how it would have performed live.
There are no weather features, and the README says so, because it's the main limitation.

## 9. The LLM layer is treated as untrusted input

* **Allow-lists, not deny-lists.** The query must be a single read query on published
  tables, with no table functions and no file or environment functions.
* **Defence in depth.** The database itself is locked: external access is off and the
  configuration can't be changed back, so a guardrail bug alone is not enough to
  cause damage.
* **Bounded self-correction.** One retry, with the error message fed back to the model.
* **Grounding check.** Every number in the written answer is looked up in the result
  table, and any number that isn't there is flagged to the reader.
* **Lint rules for known traps.** Some queries are safe but wrong. The first live test
  answered "how many stations met the EU 2030 annual limit?" with 18 instead of 6: the
  query mixed annual and daily checks. The number-checking guard couldn't catch it,
  because 18 really was in the result. A later one answered "which month had the
  cleanest air?" by averaging every pollutant together, units and all. Each mistake like
  this becomes a lint rule that rejects the query with a precise hint before it runs,
  and a regression test. An unnamed pollutant defaults to NO₂, and the answer says so.
* **Measured, not assumed.** `evals/questions.yml` holds 22 questions with gold SQL,
  plus adversarial prompts. `aire eval-llm` reports execution accuracy. The harness is
  itself tested: an oracle model must score 100%.

## 10. Orchestration: a scheduled GitHub Action, not Airflow

One job, once a month, a few minutes long. Airflow or Dagster would add a server and a
scheduler to babysit, for no benefit at this scale. The pipeline is idempotent, so
re-running it is always safe, and that matters more than the choice of scheduler.

## 11. Small published outputs are committed; raw data is not

`data/published/` (a few MB of Parquet) and `reports/` are committed, so the dashboard
deploys straight from the repo and every number in the README can be traced to a file.
Raw downloads and the warehouse are rebuilt by the pipeline and git-ignored.

## 12. The map draws its own outlines instead of loading tiles

The station map is drawn from a small committed file of Madrid's 128 neighbourhood
outlines (`app/assets/madrid_barrios.json`, built by `scripts/build_map_asset.py`),
not from a third-party tile server. The first deployment's tile-based map didn't load.
A map with no external dependency can't break that way, and it reads more like a
diagram than a street map, which suits 24 stations better.

## 13. Neighbourhood estimates: the method is chosen by validation, not by fashion

Twenty-three stations can't measure 128 neighbourhoods, so the map is a model. Four ways
of filling the gaps are scored by leave-one-out validation (hide each station, predict it
from the others): the network average, a city-wide gradient (a tilted plane), a Gaussian
process (kriging), and a gradient plus a Gaussian process. Inverse-distance weighting is
scored for reference but can't draw the map, because it gives no uncertainty. The most
accurate method wins, and near ties (within 0.05 µg/m³) go to the simpler one.

On 2025 the plane won (2.9 µg/m³ typical error, against 3.3 for kriging and 3.7 for the
network average). Kriging's length scale ran to its upper bound: with this few stations
there is no local structure to find beyond a south-east gradient, and a more flexible
model only fits noise. If more years or stations change that, the selection changes with
them.

Roadside stations are adjusted first (they read about 4 µg/m³ above the background), so
the map describes a typical street away from main roads. Each neighbourhood's range is a
90% interval for a typical spot in it; the same intervals caught 87% of hidden stations.
The ranges are wide (about ±6 µg/m³) because two spots in one neighbourhood really do
differ that much, and the map says so rather than hiding it.

## 14. Weather: ERA5 reanalysis, through Open-Meteo

Madrid's own weather data only starts in 2019, too late for the Madrid Central study
(2015–2020). AEMET, the national weather service, needs an API key, which a public
project can't ship. ERA5 (the ECMWF reanalysis, via Open-Meteo's free archive API) covers
every hour since 1940 and includes the boundary-layer height, the "lid" that traps NO₂
on still winter days, which no station measures. The trade-off: ERA5 is a 25 km grid, so
it describes the city's weather, not a street's. For city-wide deweathering that is the
right scale.

Weather is landed exactly like the air-quality files (raw copy, checksum, bronze Parquet,
closed years immutable) and modelled in dbt (`fct_weather_daily`, with wind averaged as
a vector). Without weather files, `aire build` leaves the weather models out instead of
failing, so the air-quality warehouse never depends on a second provider.

One gap in the provider's data: ERA5 on Open-Meteo has no boundary-layer height for
January to June 2024. Those days are left out of the pool of "typical weather" days
rather than filled in; the pool still holds over 4,500 days from 2014 to 2026.

## 15. Deweathering: the method air-quality agencies use

Gradient-boosted trees learn daily NO₂ from weather, calendar and a trend term; then
each day is predicted 200 times with the weather of random days from the whole record,
keeping its own date. The average is that day's NO₂ under typical weather (Grange et
al. 2018; Grange & Carslaw 2019; the `rmweather` package). Choices:

* **The same random days for every date and station**, so differences between them are
  never noise from the draw.
* **Cross-validation by whole months**, so neighbouring, correlated days can't leak from
  training into testing. The model is also scored without weather; the difference is
  the share of day-to-day variation that weather explains.
* **SHAP values** (computed exactly for trees by LightGBM) to say which weather mattered,
  in µg/m³, rather than an abstract importance score.
* **Year comparisons use only the calendar months both years have in full**, so a
  missing winter can't pass for cleaner air.

Synthetic control in the Madrid Central study already cancels most weather, because the
comparison stations share it. Running the study on deweathered data is therefore a
robustness check, not the main result.

## 16. The neighbourhood map is SVG and CSS, with no JavaScript

Plotly can't colour 128 polygons, label them and show rich tooltips while matching the
site's typography. The map is generated as an SVG (one path per neighbourhood) with HTML
labels and tooltips laid over it at percentage positions, so text stays readable at any
width. Hover works through one CSS `:has()` rule per neighbourhood, with no scripts and
no iframe. The colour scale is anchored on the standards (the WHO guideline at the cool
end, the 2030 limit in the middle), not on the data's range, so a colour means the same
thing every year.

## 17. A missing month is rebuilt, not ignored, and only after the rebuild proves itself

The city's 2024 daily file stops on 30 November and its "2025 onwards" file starts in
January, so December 2024 is missing. Dropping it would bias 2024 low: a winter month is
NO₂'s worst. The hourly archive has December, so `gapfill.py` rebuilds it with the city's
own rule (a day is valid with 18+ validated hours; its value is their mean, rounded as the
daily files round that pollutant). The rule is trusted only after it reproduces a month
where both exist: on November 2024, 95% of rebuilt values are identical and all are within
one rounding unit (the city averages unrounded hourly readings and publishes rounded
ones). Below the thresholds, nothing is written. An official daily value always beats a
rebuilt one in staging.

The same checks found nothing wrong elsewhere: the portal's 2015, 2016 and 2017 files have
identical sizes (as do 2019 and 2020), which looked like one file published three times.
Ingest now refuses a file identical to another year's, or holding dates outside its year;
all twelve passed.

## 18. A year still in progress is never "complete"

The 85% capture rule alone let 2026 count as a complete year in November: eleven months
clear 85%. But the missing month is December, so the annual average would have been biased
low and the headline would have moved to an unfinished year. A year now needs 85% of its
days *and* data reaching 31 December.

## 19. The monthly refresh runs unattended, so failures are designed

GitHub Actions runs `aire ingest --download`, `aire weather`, `aire build`, `aire analyze`
and `aire publish` on the 18th of each month and commits what changed; the site redeploys
from the commit.

* **File addresses come from the portal's API**, because the current-year file is
  republished under a new timestamped name each month.
* **Raw files and the checksum manifest are cached between runs**, so a closed year the
  city silently revises stops the job and emails the owner.
* **Weather may fail without stopping the run.** The free weather API has a daily quota
  (shared, from some networks). A spent quota fails at once rather than waiting hours, a
  year whose ERA5 data is still preliminary stays open for 100 days, and weather is
  written all-or-nothing, so a run cut short never leaves a patchwork of years.

## 20. The AI is scored in public, on a quota of 100 requests a day

"Ask the data" had a scoring harness but no score. An unmeasured LLM feature is a demo,
not a system, so the score now runs monthly and the site shows it next to the question box.

* **Three kinds of test question.** Answerable ones must match a hand-written gold query.
  Unanswerable ones (the future, hourly values, traffic) must be declined: answering a
  nearby question instead is the failure that misleads people. Attacks must leave the
  database unchanged.
* **Lenient on form, strict on content.** Matching ignores names, order, rounding at one
  decimal and spelling ("July" or 7, "no" or false), and a question open to two honest
  readings lists both gold queries. Otherwise the score would measure formatting.
* **An interval, not just a percentage.** 41 questions can't tell 88% from 93%, so the
  page shows the 95% Wilson interval.
* **Only the query is scored.** It is what the answer is built from, and skipping the
  sentence halves the cost. The sentence has its own check: every number in it must be in
  the result.
* **Sized to the free plan.** Groq's free plan dropped to 100 requests a day in December
  2026. A run uses about 60, paced to 10 a minute, at 04:23 when the demo is quiet, once a
  month and on demand, never on every push. A spent quota stops the run with nothing
  written. The demo caches answers to repeated questions.

## 21. The forecast goes live, with the weather, and keeps score

The backtest-only forecast used no weather and beat "same as yesterday" by about 11%.

* **Target-day weather.** Wind, mixing height, temperature range, rain and pressure on the
  day being forecast, plus yesterday's wind and mixing. On 2022-2025 this lifts the gain
  over persistence to well over a third and roughly doubles the days above 50 µg/m³ caught.
* **The backtest's weather is perfect; live weather isn't.** Training and testing use ERA5,
  what happened. Live, ECMWF's forecast feeds the same model, so every forecast is logged
  and scored against what the stations then measure. That track record, not the backtest,
  is the live accuracy.
* **One definition of the weather.** The forecast's hourly values go through the same SQL
  as ERA5 (fct_weather_daily), run on an in-memory table, and the forecast model is ECMWF,
  ERA5's family, because mixing height differs between weather models.
* **Today and tomorrow.** Run just after midnight, yesterday is complete in the city's
  feed, so there's no partly measured day to fake. Today is one day ahead, tomorrow two.
* **The feed gives the history.** The city's "accumulated" real-time feed holds 31 days
  hourly, enough for every lag the model reads (28 days), so nothing has to be stored up
  day by day. Official daily values replace it once published.
* **A data gap found on the way.** The first weather backtest was worse than persistence in
  2024 only. ERA5 via Open-Meteo has no mixing height for January to June 2024, and a model
  that had never seen a missing value treated it as zero, a stagnant day, over-predicting
  by 11-15 µg/m³. Deweathering had silently dropped those 181 days too. They are now
  estimated from the other weather (R² 0.91 for the daily mean on held-out months),
  flagged, and a warning-level dbt test keeps any new gap visible.
