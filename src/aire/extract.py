"""Download the daily files listed in config/sources.yml from datos.madrid.es."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import requests
import yaml

from aire import config
from aire.ingest import IngestResult, ingest_file, load_manifest

log = logging.getLogger(__name__)

USER_AGENT = "aire-madrid/0.1 (+https://github.com/abdallahlyagoubi-dev/aire-madrid)"


def load_sources(path: Path = config.SOURCES_FILE) -> dict:
    return yaml.safe_load(path.read_text())


def resource_urls(sources: dict, *, timeout: int = 30) -> dict[str, str]:
    """Ask the portal's CKAN API where each file lives today.

    The addresses can't be guessed: the current-year file is republished monthly under a
    new, timestamped name. Falls back to the documented pattern if the API is down.
    """
    ds = sources["dataset"]
    try:
        resp = requests.get(ds["api_url"].format(package=ds["package"]), timeout=timeout,
                            headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        return {r["id"]: r["url"] for r in resp.json()["result"]["resources"]}
    except (requests.RequestException, KeyError, ValueError) as exc:
        log.warning("CKAN API unavailable (%s); using the URL pattern instead", exc)
        return {}


def resource_url(sources: dict, resource_id: str, urls: dict[str, str] | None = None) -> str:
    if urls and resource_id in urls:
        return urls[resource_id]
    ds = sources["dataset"]
    return ds["url_template"].format(package=ds["package"], resource=resource_id)


def download(url: str, dest: Path, *, retries: int = 3, timeout: int = 60) -> Path:
    """Stream a file to disk with retries and exponential backoff."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    for attempt in range(1, retries + 1):
        try:
            with requests.get(
                url, stream=True, timeout=timeout, headers={"User-Agent": USER_AGENT}
            ) as resp:
                resp.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=1 << 16):
                        fh.write(chunk)
            tmp.replace(dest)
            return dest
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            wait = 2**attempt
            log.warning("Download failed (%s), retry %d/%d in %ds", exc, attempt, retries, wait)
            time.sleep(wait)
    raise RuntimeError("unreachable")  # pragma: no cover


def download_and_ingest(*, force: bool = False) -> list[IngestResult]:
    """Fetch new or mutable resources, then ingest them.

    Immutable years already in the manifest are not downloaded again unless ``force``.
    """
    sources = load_sources()
    manifest = load_manifest()
    urls = resource_urls(sources)
    results = []
    for res in sources["resources"]:
        rid, mutable = res["id"], bool(res.get("mutable", False))
        if rid in manifest and not mutable and not force:
            log.info("%s already ingested and immutable, skipping download", rid)
            continue
        url = resource_url(sources, rid, urls)
        log.info("Downloading %s", url)
        path = download(url, config.RAW_DIR / "_downloads" / f"{rid}.csv")
        results.append(ingest_file(path, rid, mutable=mutable, url=url, years=res.get("years")))
    return results
