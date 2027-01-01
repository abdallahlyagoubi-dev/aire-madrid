"""Command-line entry point: `aire <command>`.

    aire ingest --from-dir ~/Downloads/aire   # files downloaded by hand
    aire ingest --download                    # fetch from datos.madrid.es
    aire weather                              # fetch hourly ERA5 weather (Open-Meteo)
    aire build                                # dbt seeds + models + tests
    aire analyze                              # trends, neighbourhoods, weather, ...
    aire publish                              # export marts for the dashboard
    aire ask "Which station had the highest NO2 in 2024?"
    aire eval-llm                             # score the LLM layer on evals/questions.yml
    aire tomorrow [--refresh]                 # today's and tomorrow's NO2 forecast (4 times a day)
    aire streets                              # rebuild the street search's address list
    aire ozone [--force]                      # ozone's 8-hour figures from the hourly archive
    aire traffic                              # rebuild the traffic behind the neighbourhood map
    aire all --from-dir ...                   # ingest + weather + build + analyze + publish
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path


def _ingest(args) -> None:
    from aire.extract import download_and_ingest, load_sources
    from aire.ingest import ingest_directory

    if args.download:
        results = download_and_ingest(force=args.force)
    elif args.from_dir:
        mutable = {r["id"] for r in load_sources()["resources"] if r.get("mutable")}
        results = ingest_directory(Path(args.from_dir).expanduser(), mutable_ids=mutable)
    else:
        sys.exit("Pass --from-dir DIR or --download")
    for r in results:
        print(f"{r.status:>9}  {r.source_id}  {r.rows:>8} rows  years={r.years}")


def _weather(args) -> None:
    from aire.weather import download_and_ingest

    for r in download_and_ingest(force=getattr(args, "force", False)):
        print(f"{r.status:>9}  {r.source_id}  {r.hours:>6} hours")


def _build(_args) -> None:
    from aire.warehouse import run_dbt

    run_dbt("build")


def _analyze(_args) -> None:
    from aire import forecast, forecast_all
    from aire.analysis import (
        deweather,
        madrid_central,
        neighbourhoods,
        ozone_weather,
        pollutants,
        trends,
    )
    from aire.config import FIGURES_DIR
    from aire.report import write_findings
    from aire.warehouse import connect

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    # Deweathering runs before Madrid Central, which uses it as a robustness check.
    analyses = {"trends": trends.run, "neighbourhoods": neighbourhoods.run,
                "pollutants": pollutants.run, "deweather": deweather.run,
                "ozone_weather": ozone_weather.run,
                "madrid_central": madrid_central.run, "forecast": forecast.run,
                "forecast_all": forecast_all.run}
    with connect() as con:
        for name, run in analyses.items():
            # Each analysis needs different years. One without enough data is skipped
            # with its reason, so it can't stop the others from running.
            try:
                run(con)
                print(f"{name:>15}: done")
            except (ValueError, FileNotFoundError) as exc:
                print(f"{name:>15}: skipped ({str(exc)[:160]})")
    print(f"Wrote {write_findings()}")


def _publish(_args) -> None:
    from aire.warehouse import publish

    for p in publish():
        print(p)


def _ask(args) -> None:
    from aire.llm.ask import ask

    answer = ask(" ".join(args.question))
    print(answer.render())


def _streets(_args) -> None:
    from aire import streets

    path = streets.write_asset(streets.download())
    print(f"Wrote {len(streets.load.__wrapped__(path)):,} addresses to {path}")


def _ozone(args) -> None:
    from aire import ozone

    d = ozone.update(force=args.force)
    print(f"{len(d):,} station-days, {d.measured_on.min()} to {d.measured_on.max()}")


def _traffic(_args) -> None:
    from aire import traffic
    from aire.analysis import spread

    print(f"{len(traffic.build()):,} traffic sensors")
    spread.write_areas()


def _tomorrow(args) -> None:
    import requests

    from aire import copernicus, live

    try:  # only ever shown, when something of the site's own is missing: see aire.copernicus
        copernicus.save()
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"copernicus: not saved ({str(exc)[:160]})")
    result = live.issue(refresh=args.refresh)
    print(live.summary(result))
    if not result["feed_answered"] and os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning::The city's feed is down: forecast made from the readings up to "
              f"{result['based_on']}")


def _eval_llm(_args) -> None:
    from aire.llm.client import QuotaExhausted
    from aire.llm.evaluate import run_eval

    try:
        report = run_eval()
    except QuotaExhausted as exc:
        # Nothing is written: a score from half the questions would mislead.
        raise SystemExit(f"Stopped, nothing written: {exc}. Run again once the quota refills.") from None
    print(report.summary())


def _all(args) -> None:
    import requests

    _ingest(args)
    from aire.weather import RateLimited

    try:
        _weather(args)
    except (requests.RequestException, RateLimited) as exc:  # optional: the rest still runs
        print(f"weather: skipped ({exc})")
    try:
        _ozone(argparse.Namespace(force=False))
    except (requests.RequestException, ValueError) as exc:  # the committed table still works
        print(f"ozone: skipped ({exc})")
    _build(args)
    _analyze(args)
    _publish(args)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="aire", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def add_ingest_args(p):
        g = p.add_mutually_exclusive_group()
        g.add_argument("--from-dir", help="Folder of daily CSVs downloaded from datos.madrid.es")
        g.add_argument("--download", action="store_true", help="Download from datos.madrid.es")
        p.add_argument("--force", action="store_true", help="Re-download immutable years too")

    add_ingest_args(sub.add_parser("ingest", help="Land raw files and write bronze Parquet"))
    p_weather = sub.add_parser("weather", help="Fetch hourly ERA5 weather from Open-Meteo")
    p_weather.add_argument("--force", action="store_true", help="Re-fetch closed years too")
    sub.add_parser("build", help="Run dbt build (seeds, models, tests)")
    sub.add_parser("analyze", help="Run every analysis the data supports")
    sub.add_parser("publish", help="Export marts to data/published for the dashboard")
    p_ask = sub.add_parser("ask", help="Ask a question about the data in plain English")
    p_ask.add_argument("question", nargs="+")
    sub.add_parser("eval-llm", help="Score the LLM layer against evals/questions.yml")
    tomorrow = sub.add_parser("tomorrow", help="Forecast today's and tomorrow's NO2 (live data + ECMWF)")
    tomorrow.add_argument("--refresh", action="store_true",
                          help="daytime refresh with ECMWF's newer run; leave the track record alone")
    sub.add_parser("streets", help="Rebuild the app's address list from the street directory")
    p_ozone = sub.add_parser("ozone", help="Ozone's highest 8-hour mean per day, from hourly data")
    p_ozone.add_argument("--force", action="store_true", help="Rebuild closed years too")
    sub.add_parser("traffic", help="Rebuild the traffic data behind the neighbourhood map")
    add_ingest_args(sub.add_parser("all", help="ingest + build + analyze + publish"))

    args = parser.parse_args(argv)
    handlers = {"ingest": _ingest, "weather": _weather, "build": _build, "analyze": _analyze,
                "publish": _publish, "ask": _ask, "eval-llm": _eval_llm, "tomorrow": _tomorrow,
                "streets": _streets, "ozone": _ozone, "traffic": _traffic, "all": _all}
    handlers[args.command](args)


if __name__ == "__main__":
    main()
