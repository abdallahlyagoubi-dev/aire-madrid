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

**Since then** (decision 23): the hourly archive is read for ozone alone, to work out its
8-hour figure, and the live feed's latest hour is shown on the map.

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

_First version, replaced by decision 22, which adds traffic and picks one method for every
year._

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

## 22. Traffic in the NO₂ map, and one method for every year

The first map could only say "roadside or not". The city publishes 15-minute vehicle counts
from about 4,600 sensors, so each point of the city can have its own traffic: the counts
around it, weighted by a bell curve, square-rooted because twice the cars don't make twice
the NO₂. A plane plus that term cuts the average error over 12 yearly averages from 4.6 to
3.8 µg/m³ and wins in every one of them.

* **The distance was not tuned on the answer.** Seven distances from 150 m to 1 km were
  tried. For each hidden station the distance was picked from the other stations only; the
  gain survived, and 250 m was the usual pick. Beyond 500 m traffic adds nothing.
* **One month of counts serves every year.** Which roads are busy changes slowly. The gain
  in 2014 is as large as in 2025, with counts from October 2025.
* **One method for all years.** The method used to be picked year by year, so 2014 and 2021
  fell back to the city average and showed one flat colour. The lowest error over all years
  now decides, and years can be compared.
* **What a number means changed.** Estimates now include the busy streets, where the old map
  described a street away from them, so fewer neighbourhoods meet the 2030 limit (16 of 128
  in 2025, 40 before). The air didn't change; the definition did.

## 23. Ozone from NO₂, and particles left flat

* **Ozone.** Spreading 13 ozone readings beat the city average only just. Exhaust fumes turn
  ozone into NO₂, so "ozone + k × NO₂" is smooth across the city: spread that, then subtract
  the neighbourhood's NO₂. The error on single days falls from 4.7 to 4.0 µg/m³, better than
  the average in every resample of the stations. The hidden station's NO₂ is hidden too, as it
  is for a neighbourhood. k is 0.75 for days and 0.5 for hours; values either side did nearly
  as well.
* **Particles.** No method beat the city average on single days, so PM10 and PM2.5 get one
  value for the city. A shaded map would have shown differences nobody measured.
* **Weather isn't used to tell neighbourhoods apart.** Its grid is far coarser than a
  neighbourhood. It says when the air will be bad, so it drives the forecasts.
* **Ozone's daily figure** is the highest 8-hour average, by the EU's rule (6 of 8 hours, 18
  of 24 averages), from the hourly archive. The city's own report for 2025 says all 13 stations
  passed the target more than 25 times; so do these numbers.

## 24. One rating: the European index, not a formula of our own

* **The worst pollutant counts.** Concentrations of different pollutants can't be added.
  Weighted sums exist (Canada's AQHI) but their weights come from deaths in Canadian cities.
  The European index is official, simple, and comparable with other cities.
* **European thresholds rather than Spain's.** Both keep the worst pollutant, but Spain's index
  still uses the older bands, where NO₂ is "good" up to 40. In the European one the top of
  "fair" is the WHO's short-term guideline, which the site already used. The page says Spain's
  own index can look better.
* **Whole days are an adaptation.** The index is defined on hourly readings. For days, the same
  bands go on the averages the WHO guidelines use, and the page says so.
* **Years are counted, not averaged.** The index means nothing on a yearly average, so a past
  year shows how many of its days were fair or better in each neighbourhood.
* **No "pick any two pollutants".** It added buttons and no answer. One pollutant, or all.
* **SO₂ was left out at first.** Since 2024 no hour has passed 14 µg/m³ and "good" ends at 20,
  so it can't change the rating. It was added later for completeness (section 26).
* **"Now" is asked for by the page itself**, cached for ten minutes, because a committed file
  would be hours old. If the city's service doesn't answer, the map falls back to today's
  forecast and says so.

## 25. The same rating on every page

* **What was wrong.** The first page rated the day on NO₂ alone. In 2025 it would have said
  "clean" on 241 days, and on 82 of them the overall rating was moderate or worse, nearly all
  of them for ozone between May and August. The Map, on the same day, said so.
* **The city's rating is the one most neighbourhoods have**, on the first page, in the Map's
  headline and in the daily table "ask the data" reads. Rating the city's average instead
  would let the pages disagree on days close to a threshold.
* **A word leads, not a number.** The pollutant behind the rating changes with the season, and
  a page going from "16" (NO₂) to "110" (ozone) would look like air seven times worse.
* **The reasons follow the pollutant.** Each model explains its own forecast (SHAP). NO₂'s
  causes have fixed wording; the others name the day's actual weather, because wind raises
  ozone in winter and lowers it in summer. A cause the day's weather doesn't bear out isn't
  mentioned: "mild weather" at 8 °C would be wrong even if the model's group says so.
* **A station is rated on what it measures.** Only four of the 22 in the forecast measure all
  four pollutants, so the page says a station without ozone can look better than its streets.
* **Trends no longer answers "yes".** NO₂ is down by a third and days with too much ozone have
  doubled, so the answer is "mostly", with both numbers.

## 26. SO₂: complete, not important

* **Why it's here.** SO₂ is the index's fifth pollutant, and the city still measures it. It is
  shown everywhere the others are, and nothing pretends it matters more than it does: its city
  average has been "good" every day since 2014, so it has never set the rating.
* **It can't block anything.** Only two stations are left in the live feed, and either can stop.
  A day, an hour or a neighbourhood is rated with SO₂ when it's there and without it when it
  isn't. Adding it changed none of the 4,691 days already rated: the old and new code were run
  side by side and every other number came out the same.
* **One value for the city.** Too few stations are left to test a method. On the yearly averages
  of 2014 to 2020, when nine or ten measured it, the plain average placed a hidden station better
  than a slope did (1.9 against 2.0 µg/m³).
* **Its range isn't a statistic of two readings.** With two stations a 90% range would be
  meaningless (one degree of freedom). It is instead how far a third station was from the average
  of two others, nine times out of ten: about 4 µg/m³ up to an average of 6, and 0.65 of the
  average above that. The same width is added to the forecast's own error.
* **The shared recipe lost.** It was off by 0.37 µg/m³ where "same as yesterday" was off by 0.30.
  SO₂'s day-to-day correlation is so high, and its stations agree so little, that the recipe's
  other inputs were noise.
* **The rounding was a third of the signal.** The daily files hold whole numbers, for a pollutant
  that averages 3. The hourly archive, already downloaded for ozone, gives the exact mean and how
  the day ended. Without the hours the model loses more than half of its
  gain for today.
* **What it predicts is the change from yesterday**, with the absolute error as its target, on the
  last five years. The window, the inputs and the size of the trees were picked on 2021 to 2024.
  On 2025 to November 2026, which it never saw, it beat "same as yesterday" by 16% for today and
  13% for tomorrow. All of this is scored in `reports/forecast_all.json` (`so2_models`).
* **The yearly rating keeps the daily files**, because the hourly archive only has four of the ten
  stations for 2018 to 2020.
* **Its limits are mostly daily.** The EU has no yearly health limit for SO₂ until 2030 (20 µg/m³)
  and the WHO sets none, so Trends counts days above 125 (EU) and 40 (WHO) instead.

## 27. "Ask the data" knows about today

* **What was wrong.** "What is the most polluted station today?" had no answer: the published
  history ends with the last month the city has checked, 24 days earlier.
* **A table, not a second assistant.** The latest hour and the forecast become one more table
  (`live_air`), built for each question. The query rules, the retry, the number check and the
  query shown under the answer all apply to it unchanged.
* **The same functions as the pages.** The rating of a place is computed in one module
  (`aire.moments`) used by Today, Map and Ask, and a test compares them on the published
  forecast. An assistant that disagreed with the map beside it would be worse than none.
* **"Today" means the forecast for the whole day**, as on the first page, and the last reading
  comes with it. The sentence must say which is which.
* **What is missing is left out of the table.** After midnight there is no forecast for
  tomorrow until the nightly run, and the city's feed can be down. The columns then don't
  exist, the model is told so, and the page says what the data covers. Days between the end
  of the history and today are turned down too: nothing here holds them.
* **Remembered for as long as it is true.** Answers about the past are kept until the monthly
  refresh. Answers about now are kept until the next reading, to spare the free quota.
