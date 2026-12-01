from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest

from aire import config
from aire.ingest import IntegrityError, ingest_file, load_manifest, source_id_from_filename

from .conftest import SAMPLE_FILE


def test_source_id_survives_upload_prefixes():
    assert source_id_from_filename(Path("a684e3d9-201410-2-calidad-aire-diario-csv.csv")) \
        == "201410-2-calidad-aire-diario-csv"
    assert source_id_from_filename(Path("whatever.csv")) == "whatever"


def test_ingest_is_idempotent(tmp_data):
    first = ingest_file(SAMPLE_FILE)
    second = ingest_file(SAMPLE_FILE)
    assert first.status == "ingested"
    assert second.status == "unchanged"
    bronze = pd.read_parquet(config.BRONZE_DIR / f"{first.source_id}.parquet")
    assert len(bronze) == first.rows
    assert {"source_id", "source_sha256", "ingested_at"} <= set(bronze.columns)
    assert load_manifest()[first.source_id]["parse"]["years"] == [2025]


def test_changed_immutable_file_stops_the_run(tmp_data, tmp_path):
    copy = tmp_path / "201410-9-calidad-aire-diario-csv.csv"
    shutil.copyfile(SAMPLE_FILE, copy)
    ingest_file(copy, mutable=False)
    with copy.open("a", encoding="utf-8") as fh:  # the city "revises" a closed year
        fh.write(fh.newlines or "")
        lines = SAMPLE_FILE.read_text(encoding="utf-8-sig").splitlines()
        fh.write(lines[1].replace('"2025";"01"', '"2025";"03"') + "\r\n")
    with pytest.raises(IntegrityError):
        ingest_file(copy, mutable=False)


def test_changed_mutable_file_is_reingested(tmp_data, tmp_path):
    copy = tmp_path / "201410-2-calidad-aire-diario-csv.csv"
    shutil.copyfile(SAMPLE_FILE, copy)
    ingest_file(copy, mutable=True)
    lines = SAMPLE_FILE.read_text(encoding="utf-8-sig").splitlines()
    with copy.open("a", encoding="utf-8") as fh:
        fh.write(lines[1].replace('"2025";"01"', '"2025";"03"') + "\r\n")
    assert ingest_file(copy, mutable=True).status == "ingested"
