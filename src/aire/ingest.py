"""Land raw files and write the bronze layer.

raw/      exact copies of what the city published, plus a manifest with checksums
bronze/   one Parquet file per source file, tidy and typed, nothing filtered out

The step is idempotent: re-running it on unchanged files does nothing, so it is safe to
schedule. A closed (immutable) year whose checksum changes stops the run.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from aire import config
from aire.parse import parse_daily_file

log = logging.getLogger(__name__)

# Portal file names look like "201410-7-calidad-aire-diario-csv.csv"; uploads may add a prefix.
_SOURCE_ID = re.compile(r"(\d{6}-\d+-calidad-aire-diario[\w-]*?)(?:\.csv)?$", re.IGNORECASE)


class IntegrityError(RuntimeError):
    """A file that should never change has changed."""


@dataclass(frozen=True)
class IngestResult:
    source_id: str
    status: str  # "ingested" | "unchanged"
    rows: int
    years: list[int]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_id_from_filename(path: Path) -> str:
    match = _SOURCE_ID.search(path.name)
    return match.group(1).lower() if match else path.stem.lower()


def load_manifest() -> dict:
    if config.MANIFEST_PATH.exists():
        return json.loads(config.MANIFEST_PATH.read_text())
    return {}


def save_manifest(manifest: dict) -> None:
    config.MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = config.MANIFEST_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    tmp.replace(config.MANIFEST_PATH)


def ingest_file(
    path: Path, source_id: str | None = None, *, mutable: bool = True, url: str | None = None,
    years: list[int] | None = None,
) -> IngestResult:
    """Copy one raw file into raw/, parse it and write bronze/<source_id>.parquet.

    ``years``: the years this resource is published as. The file's own dates must fall
    in them, and it must not be byte-for-byte the same file as another resource: open
    data portals do sometimes publish one year's file under another year's name.
    """
    path = Path(path)
    source_id = source_id or source_id_from_filename(path)
    checksum = sha256(path)
    manifest = load_manifest()
    previous = manifest.get(source_id)
    bronze_path = config.BRONZE_DIR / f"{source_id}.parquet"
    twin = next((sid for sid, m in manifest.items()
                 if sid != source_id and m.get("sha256") == checksum), None)
    if twin:
        raise IntegrityError(f"{source_id} is the same file as {twin} (identical checksum): "
                             "one file has been published, or downloaded, under two names.")

    if previous and previous["sha256"] == checksum and bronze_path.exists():
        log.info("%s unchanged, skipping", source_id)
        return IngestResult(source_id, "unchanged", previous["parse"]["long_rows"],
                            previous["parse"]["years"])
    if previous and previous["sha256"] != checksum and not previous.get("mutable", True):
        raise IntegrityError(
            f"{source_id} is marked immutable but its checksum changed. "
            "Check whether the city revised historical data before re-ingesting."
        )

    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_copy = config.RAW_DIR / f"{source_id}.csv"
    if path.resolve() != raw_copy.resolve():
        shutil.copyfile(path, raw_copy)

    long, report = parse_daily_file(raw_copy)
    if years is not None and not set(report.years) <= set(years):
        raw_copy.unlink()
        raise IntegrityError(f"{source_id} is published as {sorted(years)} but holds data for "
                             f"{sorted(report.years)}.")
    ingested_at = datetime.now(UTC).replace(microsecond=0)
    long["source_id"] = source_id
    long["source_sha256"] = checksum
    long["ingested_at"] = pd.Timestamp(ingested_at)

    config.BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = bronze_path.with_suffix(".tmp")
    long.to_parquet(tmp, index=False)
    tmp.replace(bronze_path)  # atomic: readers never see a half-written file

    manifest[source_id] = {
        "sha256": checksum,
        "bytes": path.stat().st_size,
        "mutable": mutable,
        "url": url,
        "ingested_at": ingested_at.isoformat(),
        "parse": report.to_dict(),
    }
    save_manifest(manifest)
    log.info(
        "%s: %d rows (%d valid, %d invalid, %d impossible dates dropped) for %s",
        source_id, report.long_rows, report.valid_values, report.invalid_values,
        report.impossible_dates_dropped, report.years,
    )
    return IngestResult(source_id, "ingested", report.long_rows, report.years)


def ingest_directory(directory: Path, *, mutable_ids: set[str] | None = None) -> list[IngestResult]:
    """Ingest every daily-format CSV in a folder (e.g. files downloaded by hand).

    Zip files are opened and every CSV inside is ingested, so downloads can be used as
    they come from the portal.
    """
    directory = Path(directory)
    mutable_ids = mutable_ids or set()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        files = sorted(directory.glob("*.csv")) + _extract_zips(directory, Path(tmp))
        if not files:
            raise FileNotFoundError(f"No .csv or .zip files in {directory}")
        for f in files:
            sid = source_id_from_filename(f)
            results.append(ingest_file(f, sid, mutable=sid in mutable_ids))
    _check_year_overlap(results)
    return results


def _extract_zips(directory: Path, dest: Path) -> list[Path]:
    """Extract the CSV members of every zip in `directory` into `dest`."""
    extracted = []
    for zpath in sorted(directory.glob("*.zip")):
        with zipfile.ZipFile(zpath) as zf:
            for member in zf.namelist():
                name = Path(member).name
                if not name.lower().endswith(".csv") or name.startswith("."):
                    continue
                target = dest / name
                with zf.open(member) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)  # flat copy: no paths from inside the zip
                extracted.append(target)
    return extracted


def _check_year_overlap(results: list[IngestResult]) -> None:
    """Two files covering the same year is legal (the warehouse keeps the newest copy)
    but worth a warning, because it usually means a file was downloaded twice."""
    seen: dict[int, str] = {}
    for r in results:
        for y in r.years:
            if y in seen and seen[y] != r.source_id:
                log.warning("Year %s appears in both %s and %s", y, seen[y], r.source_id)
            seen.setdefault(y, r.source_id)
