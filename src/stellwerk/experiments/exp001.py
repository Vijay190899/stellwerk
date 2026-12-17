"""EXP-001: How good is Deutsche Bahn's own forecast?

Scores DB's predicted arrival delay, persistence and the timetable against observed arrival
delays on every example of the built dataset (no training involved, so all weeks are usable),
and separately on the test weeks used by EXP-002. A reweighting check estimates how much the
label-observability filter (FAIL-002) moves the headline.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stellwerk.evaluation.bootstrap import point_metrics
from stellwerk.evaluation.report import EvalConfig, evaluate
from stellwerk.experiments.common import DatasetHandle, headline
from stellwerk.models.baselines import BASELINES
from stellwerk.tracking import log_mlflow, provenance, write_results

log = logging.getLogger(__name__)
MODELS = tuple(BASELINES)


def reweighted_mae(frame: pl.DataFrame, cells: list[dict[str, Any]]) -> dict[str, float]:
    """MAE per model after weighting rows by 1 / observation rate of their cell.

    Cells are (horizon bucket, DB-predicted-delay bucket); both are known at snapshot time, so
    the weights only undo selection on observables. Selection on the unobserved outcome itself
    cannot be corrected this way.
    """
    rate = {
        (c["horizon_bucket"], c["db_pred_bucket"]): c["observed"] / c["candidates"]
        for c in cells
        if c["observed"]
    }
    keys = zip(frame["horizon_bucket"].to_list(), frame["db_pred_bucket"].to_list(), strict=True)
    w = np.array([1.0 / rate[k] for k in keys])
    label = frame["label_delay_min"].to_numpy()
    return {
        name: float(np.average(np.abs(fn(frame) - label), weights=w))
        for name, fn in BASELINES.items()
    }


def run(
    dataset: Path,
    results_dir: Path,
    n_boot: int = 1000,
    seed: int = 20261217,
    command: str = "",
    track: bool = True,
) -> dict[str, Any]:
    start = time.monotonic()
    handle = DatasetHandle.open(dataset)
    frame = handle.load()
    config = EvalConfig(reference="db_forecast", n_boot=n_boot, seed=seed)
    preds = {name: fn(frame) for name, fn in BASELINES.items()}
    log.info("evaluating all weeks", extra={"rows": frame.height})
    all_weeks = evaluate(frame, preds, config)
    test = frame.filter(pl.col("split") == "test")
    log.info("evaluating test weeks", extra={"rows": test.height})
    test_weeks = evaluate(test, {n: fn(test) for n, fn in BASELINES.items()}, config)
    cells = handle.build_report.get("observation_cells", [])
    sensitivity = {
        "unweighted_mae": {
            n: point_metrics(p - frame["label_delay_min"].to_numpy())["mae"]
            for n, p in preds.items()
        },
        "reweighted_mae": reweighted_mae(frame, cells) if cells else None,
    }
    payload: dict[str, Any] = {
        "experiment": "EXP-001",
        "question": "How good is Deutsche Bahn's own forecast?",
        "dataset": {
            "path": str(dataset),
            "fingerprint": handle.fingerprint,
            "rows": frame.height,
            "rides": int(frame["ride_key"].n_unique()),
            "build": {
                k: handle.build_report.get(k)
                for k in ("counts", "hubs", "disrupted_days", "source")
            },
        },
        "bootstrap": {"method": "cluster (train ride)", "n_boot": n_boot, "seed": seed, "ci": 0.95},
        "all_weeks": all_weeks,
        "test_weeks": test_weeks,
        "selection_sensitivity": sensitivity,
    }
    payload["provenance"] = provenance(
        command, seed, {"dataset": handle.fingerprint}, time.monotonic() - start
    )
    out = write_results(results_dir / "EXP-001.json", payload)
    if track:
        metrics = {}
        for model in MODELS:
            for metric in ("mae", "rmse", "within_2", "within_5"):
                metrics[f"{model}.{metric}"] = headline(all_weeks, model, metric)["value"]
        payload["mlflow_run_id"] = log_mlflow(
            "stellwerk-EXP-001",
            "baselines-2026-11",
            params={"dataset": str(dataset), "n_boot": n_boot, "seed": seed},
            metrics=metrics,
            tags={
                "git_sha": payload["provenance"]["git_sha"],
                "data_fingerprint": handle.fingerprint,
            },
            artifacts=[out],
        )
        write_results(out, payload)
    return payload
