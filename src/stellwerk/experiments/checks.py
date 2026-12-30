"""Data checks that explain experiment results but are not experiments themselves.

``db_exact``: how often DB's forecast at snapshot time *t* already equals the arrival delay DB
reported afterwards, by month, horizon and whether the ride had left its origin at *t* (FAIL-025).
A real-time forecast can be exact for a train that is already running and close to its stop;
for a delayed train that has not yet departed and is one to two hours away it should rarely be.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

import polars as pl

from stellwerk.experiments.common import DatasetHandle
from stellwerk.tracking import RunStart, provenance, write_results

EXACT_TOL_MIN: Final = 0.01
DELAYED_MIN: Final = 3.0


def exact_shares(frame: pl.DataFrame) -> list[dict[str, Any]]:
    """Share of rows where DB's forecast equals the later reported delay, per group.

    Groups: horizon bucket × ride already departed at *t* × label delay of at least
    ``DELAYED_MIN`` minutes (in either direction) or not.
    """
    exact = (pl.col("db_pred_delay_min") - pl.col("label_delay_min")).abs() < EXACT_TOL_MIN
    delayed = pl.col("label_delay_min").abs() >= DELAYED_MIN
    out = (
        frame.with_columns(delayed.alias("delayed"))
        .group_by("horizon_bucket", "ride_started", "delayed")
        .agg(
            pl.len().alias("n"),
            exact.mean().alias("db_equals_reported_share"),
            (pl.col("origin_elapsed_min") < -60).mean().alias("origin_departure_over_1h_after_t"),
        )
        .sort("horizon_bucket", "ride_started", "delayed")
    )
    return out.to_dicts()


def db_exact(datasets: list[Path], results_dir: Path, command: str = "") -> dict[str, Any]:
    """Write ``results/CHECK-DB-EXACT.json`` for the given monthly datasets."""
    run_start = RunStart.now()
    cols = ["horizon_bucket", "ride_started", "db_pred_delay_min", "label_delay_min",
            "origin_elapsed_min"]  # fmt: skip
    by_month: dict[str, Any] = {}
    data: dict[str, str] = {}
    for path in sorted(datasets):
        handle = DatasetHandle.open(path)
        month = str(handle.build_report.get("months", [path.stem])[0])
        frame = pl.scan_parquet(path).select(cols).collect()
        by_month[month] = exact_shares(frame)
        data[f"dataset {month}"] = handle.fingerprint
    payload: dict[str, Any] = {
        "check": "share of forecasts where DB's forecast at t equals the delay DB reported later",
        "exact_tolerance_min": EXACT_TOL_MIN,
        "delayed_threshold_min": DELAYED_MIN,
        "by_month": by_month,
    }
    payload["provenance"] = provenance(command, 0, data, run_start)
    write_results(results_dir / "CHECK-DB-EXACT.json", payload)
    return payload
