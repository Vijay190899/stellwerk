"""End-to-end batch steps with provenance: inspect the history, build the dataset."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

from stellwerk.dataset.snapshots import SplitSpec, build
from stellwerk.history.backfill import validate_months
from stellwerk.history.inspect import inspect
from stellwerk.history.tables import connect, month_files, stage
from stellwerk.tracking import RunStart, file_fingerprint, provenance, write_results

VAL_START_DAY = 15
TEST_START_DAY = 22


def split_for(months: list[str]) -> SplitSpec:
    """The November 2026 split rule applied to any months.

    Training runs from the first day of the first month to day 14 of the last month, validation
    covers days 15-21 of the last month and test day 22 to the end of the last month. For
    ``["2026-11"]`` this is exactly the split of EXP-001 and EXP-002.
    """
    ordered = validate_months(months)
    first_y, first_m = (int(x) for x in ordered[0].split("-"))
    last_y, last_m = (int(x) for x in ordered[-1].split("-"))
    end = date(last_y + last_m // 12, last_m % 12 + 1, 1)
    return SplitSpec(
        start=date(first_y, first_m, 1),
        val_start=date(last_y, last_m, VAL_START_DAY),
        test_start=date(last_y, last_m, TEST_START_DAY),
        end=end,
    )


def _source(raw_dir: Path, months: list[str]) -> dict[str, Any]:
    """Revision and fingerprints of the downloaded files for ``months`` only."""
    manifest = raw_dir / "manifest.json"
    if not manifest.exists():
        return {"manifest": None}
    data: dict[str, Any] = json.loads(manifest.read_text())
    wanted = {f"data-{m}.parquet" for m in months}
    return {
        "repo_id": data.get("repo_id"),
        "revision": data.get("revision"),
        "files": {
            f["path"]: f"sha256:{f['sha256']}"
            for f in data.get("files", [])
            if Path(f["path"]).name in wanted
        },
    }


def run_inspect(
    raw_dir: Path, months: list[str], work_dir: Path, results_dir: Path, command: str
) -> Path:
    run_start = RunStart.now()
    con = connect(work_dir / "stellwerk.duckdb")
    counts = stage(con, raw_dir, months)
    checks = inspect(con, month_files(raw_dir, "monthly_processed_data_change", months))
    source = _source(raw_dir, months)
    payload = {
        "months": months,
        "staged": counts,
        "checks": checks,
        "source": source,
        "provenance": provenance(command, 0, source.get("files") or {}, run_start),
    }
    return write_results(results_dir / f"INSPECT-{'_'.join(months)}.json", payload)


def run_build(
    raw_dir: Path, months: list[str], work_dir: Path, results_dir: Path, command: str
) -> Path:
    run_start = RunStart.now()
    con = connect(work_dir / "stellwerk.duckdb")
    counts = stage(con, raw_dir, months)
    out = work_dir / f"snapshots-{'_'.join(months)}.parquet"
    split = split_for(months)
    report = build(con, out, split)
    source = _source(raw_dir, months)
    payload = {
        "months": months,
        "staged": counts,
        "split": {k: str(v) for k, v in asdict(split).items()},
        **asdict(report),
        "output": {"path": str(out), "fingerprint": file_fingerprint(out)},
        "source": source,
        "provenance": provenance(command, 0, source.get("files") or {}, run_start),
    }
    write_results(out.with_suffix(".report.json"), payload)
    write_results(results_dir / f"DATASET-{'_'.join(months)}.json", payload)
    return out
