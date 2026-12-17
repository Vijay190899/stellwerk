"""End-to-end batch steps with provenance: inspect the history, build the dataset."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from stellwerk.dataset.snapshots import DEFAULT_SPLIT, build
from stellwerk.history.inspect import inspect
from stellwerk.history.tables import connect, month_files, stage
from stellwerk.tracking import file_fingerprint, provenance, write_results


def _source(raw_dir: Path) -> dict[str, Any]:
    manifest = raw_dir / "manifest.json"
    if not manifest.exists():
        return {"manifest": None}
    data: dict[str, Any] = json.loads(manifest.read_text())
    return {
        "repo_id": data.get("repo_id"),
        "revision": data.get("revision"),
        "files": {f["path"]: f"sha256:{f['sha256']}" for f in data.get("files", [])},
    }


def run_inspect(
    raw_dir: Path, months: list[str], work_dir: Path, results_dir: Path, command: str
) -> Path:
    start = time.monotonic()
    con = connect(work_dir / "stellwerk.duckdb")
    counts = stage(con, raw_dir, months)
    checks = inspect(con, month_files(raw_dir, "monthly_processed_data_change", months))
    source = _source(raw_dir)
    payload = {
        "months": months,
        "staged": counts,
        "checks": checks,
        "source": source,
        "provenance": provenance(command, 0, source.get("files") or {}, time.monotonic() - start),
    }
    return write_results(results_dir / f"INSPECT-{'_'.join(months)}.json", payload)


def run_build(
    raw_dir: Path, months: list[str], work_dir: Path, results_dir: Path, command: str
) -> Path:
    start = time.monotonic()
    con = connect(work_dir / "stellwerk.duckdb")
    counts = stage(con, raw_dir, months)
    out = work_dir / f"snapshots-{'_'.join(months)}.parquet"
    report = build(con, out, DEFAULT_SPLIT)
    source = _source(raw_dir)
    payload = {
        "months": months,
        "staged": counts,
        "split": {k: str(v) for k, v in asdict(DEFAULT_SPLIT).items()},
        **asdict(report),
        "output": {"path": str(out), "fingerprint": file_fingerprint(out)},
        "source": source,
        "provenance": provenance(command, 0, source.get("files") or {}, time.monotonic() - start),
    }
    write_results(out.with_suffix(".report.json"), payload)
    write_results(results_dir / f"DATASET-{'_'.join(months)}.json", payload)
    return out
