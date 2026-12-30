"""EXP-004: How much of LightGBM's gain is DB's own information?

Pre-registered in docs/experiments/EXP-004-without-db-forecast.md (with amendments 1 and 2).
The folds of EXP-003, the same frozen hyperparameters and seed, but without the three features
computed from DB's predicted times and with the arrival delay itself as the target (L1). The
full model's predictions are read from EXP-003's stored per-row output, whose fingerprint must
match the one recorded in ``results/EXP-003.json``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Final

import numpy as np
import polars as pl

from stellwerk.dataset.snapshots import FEATURES, HORIZON_BUCKETS
from stellwerk.errors import ConfigurationError, DataContractError
from stellwerk.evaluation.bootstrap import FloatArray
from stellwerk.evaluation.report import EvalConfig
from stellwerk.experiments import cv, exp003
from stellwerk.experiments.common import DatasetHandle
from stellwerk.models import gbm
from stellwerk.models.baselines import BASELINES
from stellwerk.tracking import RunStart, file_fingerprint, log_mlflow, provenance, write_results

log = logging.getLogger(__name__)

DB_FEATURES: Final = ("db_pred_delay_min", "db_pred_dep_delay_min", "station_mean_db_delay_min")
NO_DB_FEATURES: Final = tuple(f for f in FEATURES if f not in DB_FEATURES)
TARGET: Final[gbm.Target] = "direct"
NO_DB: Final = "lightgbm_no_db"
FULL: Final = "lightgbm_full"
PAIRS: Final = ((NO_DB, "db_forecast"), (NO_DB, "persistence"), (NO_DB, FULL))


def load_full_predictions(path: Path, results_dir: Path) -> pl.DataFrame:
    """EXP-003's per-row predictions, checked against the fingerprint EXP-003 recorded."""
    record = results_dir / "EXP-003.json"
    if not path.exists() or not record.exists():
        raise ConfigurationError(f"run EXP-003 first: {path} or {record} missing")
    expected = json.loads(record.read_text())["predictions"]["fingerprint"]
    actual = file_fingerprint(path)
    if actual != expected:
        raise DataContractError(f"EXP-003 predictions changed: {actual} != {expected}")
    return pl.read_parquet(path).rename({exp003.MODEL: FULL}).drop("week")


def share_of_gain(observed: dict[str, float], draws: dict[str, FloatArray]) -> dict[str, float]:
    """(MAE persistence − MAE without DB) / (MAE persistence − MAE full), with a 95 % interval."""

    def ratio(p: Any, n: Any, f: Any) -> Any:
        return (p - n) / (p - f)

    point = float(ratio(observed["persistence"], observed[NO_DB], observed[FULL]))
    return cv.interval(point, ratio(draws["persistence"], draws[NO_DB], draws[FULL]))


def shares(
    test_all: pl.DataFrame, preds: dict[str, FloatArray], n_boot: int, seed: int
) -> dict[str, Any]:
    """Share of the full model's gain over persistence that needs no DB forecast.

    Per month, then pooled with equal month weights and row-weighted (stratified bootstrap).
    """
    month_arr = test_all["month"].to_numpy()
    strata = []
    per_month_share = {}
    for m in sorted(set(month_arr.tolist())):
        mask = month_arr == m
        s = cv.stratum(test_all.filter(pl.Series(mask)), {n: p[mask] for n, p in preds.items()})
        strata.append(s)
        obs, draws = cv.pooled_mae([s], True, n_boot, seed)
        per_month_share[m] = share_of_gain(obs, draws)
    share: dict[str, Any] = {"by_month": per_month_share}
    for name, eq in (("equal_weight", True), ("row_weighted", False)):
        obs, draws = cv.pooled_mae(strata, eq, n_boot, seed)
        share[name] = share_of_gain(obs, draws)
    return share


def run(
    datasets: list[Path],
    results_dir: Path,
    exp003_predictions: Path,
    n_boot: int = 1000,
    seed: int = 20261217,
    command: str = "",
    track: bool = True,
    max_rounds: int = 3000,
) -> dict[str, Any]:
    run_start = RunStart.now()
    full = load_full_predictions(exp003_predictions, results_dir)
    handles = [DatasetHandle.open(p) for p in datasets]
    months = [str(h.build_report.get("months", [h.path.stem])[0]) for h in handles]
    order = np.argsort(months)
    handles = [handles[i] for i in order]
    months = [months[i] for i in order]
    config = EvalConfig(reference="db_forecast", n_boot=n_boot, seed=seed)

    folds = cv.sliding_folds(cv.weeks_for(months))
    lf = cv.scan([h.path for h in handles])
    parts, fold_info = [], []
    last_model: gbm.TrainedModel | None = None
    for fold in folds:
        test, pred, info, last_model = exp003.fit_fold(
            lf, fold, max_rounds, features=NO_DB_FEATURES, target=TARGET
        )
        fold_info.append(info)
        parts.append(
            cv.with_slices(test).with_columns(
                pl.lit(fold.test.key).alias("week"), pl.Series(NO_DB, pred)
            )
        )
    test_all = pl.concat(parts).join(full, on=["id", "t"], how="left", maintain_order="left")
    missing = test_all[FULL].null_count()
    if missing or test_all.height != full.height:
        raise DataContractError(
            f"EXP-003 predictions do not cover the test rows: {missing} missing, "
            f"{test_all.height} test rows vs {full.height} stored"
        )
    preds: dict[str, FloatArray] = {n: fn(test_all) for n, fn in BASELINES.items()}
    for name in (FULL, NO_DB):
        preds[name] = test_all[name].to_numpy().astype(np.float64)

    log.info("evaluating", extra={"rows": test_all.height})
    month_slices = ("horizon_bucket", "obs_age_bucket")
    by_week, by_month, pooled = exp003.evaluate_levels(
        test_all, preds, config, (), month_slices, month_slices
    )
    # Paired differences to persistence and to the full model, on the same resamples.
    others: dict[str, Any] = {}
    for a, b in PAIRS[1:]:
        pair_preds = {a: preds[a], b: preds[b]}
        cfg = EvalConfig(reference=b, n_boot=n_boot, seed=seed)
        wk, mo, po = exp003.evaluate_levels(
            test_all, pair_preds, cfg, (), month_slices, month_slices
        )
        others[f"{a} - {b}"] = {"by_week": wk, "by_month": mo, "pooled_row_weighted": po}
    equal = exp003.equal_weight(test_all, preds, [*PAIRS, (FULL, "db_forecast")], config)

    share = shares(test_all, preds, n_boot, seed)

    decision = {
        "without_db_vs_db": cv.verdict(by_month, f"{NO_DB} - db_forecast", by_week),
        "without_db_vs_full": cv.verdict(
            others[f"{NO_DB} - {FULL}"]["by_month"], f"{NO_DB} - {FULL}",
            others[f"{NO_DB} - {FULL}"]["by_week"],
        ),
        "without_db_vs_persistence": cv.verdict(
            others[f"{NO_DB} - persistence"]["by_month"], f"{NO_DB} - persistence",
            others[f"{NO_DB} - persistence"]["by_week"],
        ),
    }  # fmt: skip
    payload: dict[str, Any] = {
        "experiment": "EXP-004",
        "question": "How much of LightGBM's gain is DB's own information?",
        "pre_registration": "docs/experiments/EXP-004-without-db-forecast.md",
        "datasets": [
            {"month": m, "path": str(h.path), "fingerprint": h.fingerprint}
            for m, h in zip(months, handles, strict=True)
        ],
        "exp003_predictions": {
            "path": str(exp003_predictions),
            "fingerprint": file_fingerprint(exp003_predictions),
        },
        "folds": fold_info,
        "model": {
            "objective": exp003.OBJECTIVE,
            "target": TARGET,
            "seed": exp003.SEED,
            "max_rounds": max_rounds,
            "early_stopping_rounds": 100,
            "params": {k: v for k, v in gbm.BASE_PARAMS.items() if k != "verbose"},
            "features": list(NO_DB_FEATURES),
            "removed_features": list(DB_FEATURES),
        },
        "feature_importance_last_fold": gbm.importance(last_model, NO_DB_FEATURES)
        if last_model
        else None,
        "bootstrap": {
            "method": "cluster (train ride); equal-weight pools resample rides within each month",
            "n_boot": n_boot,
            "seed": seed,
            "ci": 0.95,
        },
        "test_rows_by_month": {m: int(n) for m, n in test_all.group_by("month").len().iter_rows()},
        "by_week": by_week,
        "by_month": by_month,
        "pooled_row_weighted": {
            "row_share_by_month": exp003.row_shares(test_all),
            "result": pooled,
        },
        "other_pairs": others,
        "pooled_equal_weight": equal,
        "share_of_gain_over_persistence_without_db": share,
        "decision": decision,
        "horizon_buckets": list(HORIZON_BUCKETS),
    }
    data = {f"dataset {m}": h.fingerprint for m, h in zip(months, handles, strict=True)}
    data["exp003 predictions"] = payload["exp003_predictions"]["fingerprint"]
    payload["provenance"] = provenance(command, seed, data, run_start)
    out = write_results(results_dir / "EXP-004.json", payload)
    if track:
        diff = f"{NO_DB} - db_forecast"
        metrics = {
            f"{m}.no_db_minus_db": by_month[m]["overall"]["metrics"][diff]["mae"]["value"]
            for m in by_month
        }
        metrics["share_of_gain_equal_weight"] = share["equal_weight"]["value"]
        payload["mlflow_run_id"] = log_mlflow(
            "stellwerk-EXP-004",
            "blocked-cv-no-db-forecast",
            params={
                "objective": exp003.OBJECTIVE,
                "target": TARGET,
                "features": len(NO_DB_FEATURES),
            },
            metrics=metrics,
            tags={"git_sha": payload["provenance"]["git_sha"], **data},
            artifacts=[out],
        )
        write_results(out, payload)
    return payload
