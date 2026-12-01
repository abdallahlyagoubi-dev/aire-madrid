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


def resource_url(sources: dict, resource_id: str) -> str:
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
    results = []
    for res in sources["resources"]:
        rid, mutable = res["id"], bool(res.get("mutable", False))
        if rid in manifest and not mutable and not force:
            log.info("%s already ingested and immutable, skipping download", rid)
            continue
        url = resource_url(sources, rid)
        log.info("Downloading %s", url)
        path = download(url, config.RAW_DIR / "_downloads" / f"{rid}.csv")
        results.append(ingest_file(path, rid, mutable=mutable, url=url))
    return results
