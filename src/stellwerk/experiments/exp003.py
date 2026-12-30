"""EXP-003: Does LightGBM's gain over DB's forecast hold from September to November?

Pre-registered in docs/experiments/EXP-003-does-the-gain-hold.md (with amendments 1 and 2):

1. DB, persistence and the timetable on all rows of each month (EXP-001's definitions); for
   November this must reproduce EXP-001 exactly.
2. Week-level blocked cross-validation (:mod:`stellwerk.experiments.cv`): EXP-002's frozen
   LightGBM (L1 on the correction to DB's forecast, seed 0) trained on two weeks, stopped early on
   the next, scored on the week after. The last fold has EXP-002's rows and must reproduce its
   seed-0 model.
3. Paired differences to DB per week, per month and pooled (equal-weight and row-weighted), and
   the decision rule applied in code.

Per-row test predictions are written next to the datasets (not committed) for EXP-004.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
import polars as pl

from stellwerk.dataset.snapshots import FEATURES, HORIZON_BUCKETS
from stellwerk.evaluation.bootstrap import FloatArray
from stellwerk.evaluation.report import SLICE_COLUMNS, EvalConfig, evaluate
from stellwerk.experiments import cv
from stellwerk.experiments.common import DatasetHandle
from stellwerk.models import gbm
from stellwerk.models.baselines import BASELINES
from stellwerk.tracking import RunStart, file_fingerprint, log_mlflow, provenance, write_results

log = logging.getLogger(__name__)

OBJECTIVE: Final = "l1"
TARGET: Final[gbm.Target] = "residual"
SEED: Final = 0
MODEL: Final = "lightgbm"
DIFF: Final = f"{MODEL} - db_forecast"
MONTH_SLICES: Final = ("horizon_bucket", "category", "obs_age_bucket")
BASELINE_SLICES: Final = ("horizon_bucket", "category", "disrupted_day", "ride_started")


def month_baselines(
    handle: DatasetHandle, config: EvalConfig
) -> tuple[dict[str, Any], dict[str, Any], int]:
    """EXP-001's predictors on every row of one monthly dataset, plus the DST exposure count."""
    cols = ["ride_key", "t", "pa", "label_time", "label_delay_min", "db_pred_delay_min",
            "last_obs_delay_min", *BASELINE_SLICES]  # fmt: skip
    frame = cv.scan([handle.path]).select(cols).collect()
    preds = {name: fn(frame) for name, fn in BASELINES.items()}
    full = evaluate(frame, preds, config, slice_columns=BASELINE_SLICES)
    return cv.compact(full), full["overall"], cv.dst_exposure(frame)


def reproduces(overall: dict[str, Any], reference: dict[str, Any]) -> bool:
    """True if every MAE value and interval matches the reference to four decimals."""
    for model in BASELINES:
        a, b = overall["metrics"][model]["mae"], reference["metrics"][model]["mae"]
        if any(round(a[k], 4) != round(b[k], 4) for k in ("value", "lo", "hi")):
            return False
    return bool(overall["n_rows"] == reference["n_rows"])


@dataclass(frozen=True)
class FoldModel:
    """A trained fold: its encoder, booster and the sizes of its training and validation sets."""

    encoder: gbm.FeatureEncoder
    model: gbm.TrainedModel
    train_rows: int
    val_rows: int
    train_rides: int
    val_rides: int


def train_fold(
    lf: pl.LazyFrame,
    fold: cv.Fold,
    max_rounds: int,
    features: tuple[str, ...] = FEATURES,
    target: gbm.Target = TARGET,
) -> FoldModel:
    """Train the frozen configuration (L1, seed 0) on a fold's training and validation weeks."""
    train = lf.filter(cv.train_filter(fold)).collect()
    val = lf.filter(cv.val_filter(fold)).collect()
    enc = gbm.FeatureEncoder(features=features).fit(train)
    model = gbm.train(
        enc.transform(train),
        gbm.make_target(train, target),
        enc.transform(val),
        gbm.make_target(val, target),
        enc.categorical_indices,
        features,
        OBJECTIVE,
        target,
        seed=SEED,
        max_rounds=max_rounds,
    )
    return FoldModel(
        enc,
        model,
        train.height,
        val.height,
        int(train["ride_key"].n_unique()),
        int(val["ride_key"].n_unique()),
    )


def predict(fm: FoldModel, frame: pl.DataFrame) -> FloatArray:
    raw = gbm.predict(fm.model, fm.encoder.transform(frame))
    return gbm.to_delay(frame, raw, fm.model.target)


def fit_fold(
    lf: pl.LazyFrame,
    fold: cv.Fold,
    max_rounds: int,
    features: tuple[str, ...] = FEATURES,
    target: gbm.Target = TARGET,
) -> tuple[pl.DataFrame, FloatArray, dict[str, Any], gbm.TrainedModel]:
    """Train on one fold and predict its test week (rows labelled before the week ends)."""
    t0 = time.perf_counter()
    fm = train_fold(lf, fold, max_rounds, features, target)
    in_week = lf.filter(cv.between("t", fold.test.start, fold.test.end)).collect()
    test = in_week.filter(cv.test_filter(fold))
    pred = predict(fm, test)
    info = {
        **fold.to_json(),
        "rows": {"train": fm.train_rows, "val": fm.val_rows, "test": test.height},
        "rides": {
            "train": fm.train_rides,
            "val": fm.val_rides,
            "test": int(test["ride_key"].n_unique()),
        },
        "test_rows_label_after_week": in_week.height - test.height,
        "best_iteration": fm.model.best_iteration,
        "seconds": time.perf_counter() - t0,
    }
    log.info("fold done", extra=info)
    return test, pred, info, fm.model


def reproduce_exp002(
    dataset: Path, results_dir: Path, command: str = "", max_rounds: int = 3000
) -> dict[str, Any]:
    """Pass/fail check: the last fold's model is EXP-002's seed-0 model.

    EXP-003's last fold trains on 1-14 Nov and validates on 15-21 Nov, EXP-002's own rows. Its
    test rule drops rows whose label arrives after 30 Nov, which EXP-002 kept, so the model is
    retrained here (deterministic) and scored on exactly EXP-002's test rows (every snapshot
    from 22 Nov to the end of the month).
    """
    run_start = RunStart.now()
    handle = DatasetHandle.open(dataset)
    month = str(handle.build_report["months"][0])
    fold = cv.sliding_folds(cv.month_weeks(month))[-1]
    lf = cv.scan([handle.path])
    exp2_test = lf.filter(cv.between("t", fold.test.start, fold.test.end)).collect()
    fm = train_fold(lf, fold, max_rounds)
    pred = predict(fm, exp2_test)
    mae = float(np.abs(pred - exp2_test["label_delay_min"].to_numpy()).mean())
    exp002 = json.loads((results_dir / "EXP-002.json").read_text())
    rows = exp002["dataset"]["rows"]
    checks: dict[str, list[float]] = {
        "train_rows": [fm.train_rows, int(rows["train"])],
        "val_rows": [fm.val_rows, int(rows["val"])],
        "test_rows": [exp2_test.height, int(rows["test"])],
        "best_iteration": [
            fm.model.best_iteration,
            int(exp002["selection_on_val"]["chosen"]["best_iteration"]),
        ],
        "test_mae_4dp": [
            round(mae, 4),
            round(float(exp002["lightgbm_test_mae_by_seed"]["seed0"]), 4),
        ],
    }
    payload: dict[str, Any] = {
        "check": "EXP-003's last fold reproduces EXP-002's seed-0 model",
        "fold": fold.to_json(),
        "checks_observed_vs_expected": checks,
        "pass": all(a == b for a, b in checks.values()),
        "test_mae": mae,
        "dataset": {"path": str(dataset), "fingerprint": handle.fingerprint},
    }
    payload["provenance"] = provenance(command, SEED, {"dataset": handle.fingerprint}, run_start)
    write_results(results_dir / "EXP-003-REPRO.json", payload)
    return payload


def evaluate_levels(
    test: pl.DataFrame,
    preds: dict[str, FloatArray],
    config: EvalConfig,
    week_slices: tuple[str, ...] = ("horizon_bucket",),
    month_slices: tuple[str, ...] = MONTH_SLICES,
    pooled_slices: tuple[str, ...] = (*SLICE_COLUMNS, "obs_age_bucket"),
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Per week, per month and pooled (row-weighted) evaluations, compacted."""

    def sub(mask: np.ndarray) -> tuple[pl.DataFrame, dict[str, FloatArray]]:
        return test.filter(pl.Series(mask)), {n: p[mask] for n, p in preds.items()}

    weeks, months = test["week"].to_numpy(), test["month"].to_numpy()
    by_week = {}
    for w in sorted(set(weeks.tolist())):
        frame, p = sub(weeks == w)
        by_week[w] = cv.compact(evaluate(frame, p, config, slice_columns=week_slices))
    by_month = {}
    for m in sorted(set(months.tolist())):
        frame, p = sub(months == m)
        by_month[m] = cv.compact(evaluate(frame, p, config, slice_columns=month_slices))
    pooled = cv.compact(evaluate(test, preds, config, slice_columns=pooled_slices))
    return by_week, by_month, pooled


def equal_weight(
    test: pl.DataFrame,
    preds: dict[str, FloatArray],
    pairs: list[tuple[str, str]],
    config: EvalConfig,
) -> dict[str, Any]:
    """Pooled MAE with each month weighted equally, overall and by horizon (Amendment 2)."""
    months = test["month"].to_numpy()
    buckets = test["horizon_bucket"].to_numpy()

    def strata(extra: np.ndarray) -> list[cv.Stratum]:
        out = []
        for m in sorted(set(months.tolist())):
            mask = (months == m) & extra
            out.append(
                cv.stratum(test.filter(pl.Series(mask)), {n: p[mask] for n, p in preds.items()})
            )
        return out

    everything = np.ones(test.height, dtype=bool)
    result: dict[str, Any] = {"weighting": "each month counts once", "overall": None}
    obs, draws = cv.pooled_mae(strata(everything), True, config.n_boot, config.seed)
    result["overall"] = cv.pooled_summary(obs, draws, pairs)
    result["by_horizon"] = {}
    for b in HORIZON_BUCKETS:
        mask = buckets == b
        if not mask.any():
            continue
        obs, draws = cv.pooled_mae(strata(mask), True, config.n_boot, config.seed)
        result["by_horizon"][b] = cv.pooled_summary(obs, draws, pairs)
    return result


def row_shares(test: pl.DataFrame) -> dict[str, float]:
    counts = test.group_by("month").len().sort("month")
    total = test.height
    return {str(m): n / total for m, n in counts.iter_rows()}


def exp002_check(
    last: dict[str, Any], by_week: dict[str, Any], results_dir: Path
) -> dict[str, Any] | None:
    """The last fold has EXP-002's training and validation rows: same model, same test MAE."""
    path = results_dir / "EXP-002.json"
    if not path.exists() or last["test_week"] != "2026-11-22":
        return None
    exp002 = json.loads(path.read_text())
    expected_iter = int(exp002["selection_on_val"]["chosen"]["best_iteration"])
    expected_rows = int(exp002["dataset"]["rows"]["test"])
    expected_mae = float(exp002["lightgbm_test_mae_by_seed"]["seed0"])
    mae = float(by_week[last["test_week"]]["overall"]["metrics"][MODEL]["mae"]["value"])
    same_rows = last["rows"]["test"] == expected_rows
    out = {
        "best_iteration": last["best_iteration"],
        "expected_best_iteration": expected_iter,
        "test_rows": last["rows"]["test"],
        "expected_test_rows": expected_rows,
        "test_mae": mae,
        "expected_test_mae": expected_mae,
        "same_test_rows": same_rows,
    }
    out["pass"] = last["best_iteration"] == expected_iter and (
        not same_rows or round(mae, 4) == round(expected_mae, 4)
    )
    return out


def run(
    datasets: list[Path],
    results_dir: Path,
    predictions_out: Path,
    n_boot: int = 1000,
    seed: int = 20261217,
    command: str = "",
    track: bool = True,
    max_rounds: int = 3000,
) -> dict[str, Any]:
    run_start = RunStart.now()
    handles = [DatasetHandle.open(p) for p in datasets]
    months = [str(h.build_report.get("months", [h.path.stem])[0]) for h in handles]
    order = np.argsort(months)
    handles = [handles[i] for i in order]
    months = [months[i] for i in order]
    config = EvalConfig(reference="db_forecast", n_boot=n_boot, seed=seed)

    # 1. DB and the baselines on every row of each month (EXP-001 definitions).
    baselines: dict[str, Any] = {}
    dst: dict[str, int] = {}
    exp001_check: dict[str, Any] | None = None
    for month, handle in zip(months, handles, strict=True):
        log.info("baselines", extra={"month": month})
        compacted, overall, dst[month] = month_baselines(handle, config)
        baselines[month] = compacted
        exp001 = results_dir / "EXP-001.json"
        if month == "2026-11" and exp001.exists():
            ref = json.loads(exp001.read_text())["all_weeks"]["overall"]
            exp001_check = {"reproduces_exp001_all_weeks_mae": reproduces(overall, ref)}

    # 2. Week-level blocked cross-validation.
    weeks = cv.weeks_for(months)
    folds = cv.sliding_folds(weeks)
    lf = cv.scan([h.path for h in handles])
    parts, fold_info = [], []
    last_model: gbm.TrainedModel | None = None
    for fold in folds:
        test, pred, info, last_model = fit_fold(lf, fold, max_rounds)
        fold_info.append(info)
        parts.append(
            cv.narrow(test).with_columns(
                pl.lit(fold.test.key).alias("week"), pl.Series(MODEL, pred)
            )
        )
    test_all = pl.concat(parts)
    preds: dict[str, FloatArray] = {n: fn(test_all) for n, fn in BASELINES.items()}
    preds[MODEL] = test_all[MODEL].to_numpy().astype(np.float64)

    # 3. Evaluation at every level, and the pre-registered decision.
    log.info("evaluating", extra={"rows": test_all.height})
    by_week, by_month, pooled = evaluate_levels(test_all, preds, config)
    pairs = [(MODEL, "db_forecast"), ("persistence", "db_forecast"), ("schedule", "db_forecast")]
    equal = equal_weight(test_all, preds, pairs, config)
    decision = cv.verdict(by_month, DIFF, by_week)

    predictions_out.parent.mkdir(parents=True, exist_ok=True)
    test_all.select("id", "t", "week", MODEL).write_parquet(predictions_out)
    week_labels = {w.key: w.label for w in weeks}
    payload: dict[str, Any] = {
        "experiment": "EXP-003",
        "question": "Does LightGBM's gain over DB's forecast hold from September to November?",
        "pre_registration": "docs/experiments/EXP-003-does-the-gain-hold.md",
        "datasets": [
            {"month": m, "path": str(h.path), "fingerprint": h.fingerprint}
            for m, h in zip(months, handles, strict=True)
        ],
        "weeks": week_labels,
        "folds": fold_info,
        "model": {
            "objective": OBJECTIVE,
            "target": TARGET,
            "seed": SEED,
            "max_rounds": max_rounds,
            "early_stopping_rounds": 100,
            "train_weeks": cv.TRAIN_WEEKS,
            "params": {k: v for k, v in gbm.BASE_PARAMS.items() if k != "verbose"},
            "features": list(FEATURES),
        },
        "feature_importance_last_fold": gbm.importance(last_model, FEATURES)
        if last_model
        else None,
        "bootstrap": {
            "method": "cluster (train ride); equal-weight pools resample rides within each month",
            "n_boot": n_boot,
            "seed": seed,
            "ci": 0.95,
        },
        "baselines_all_rows_by_month": baselines,
        "exp001_check": exp001_check,
        "dst_rows_by_month": dst,
        "test_rows_by_month": {m: int(n) for m, n in test_all.group_by("month").len().iter_rows()},
        "by_week": by_week,
        "by_month": by_month,
        "pooled_row_weighted": {"row_share_by_month": row_shares(test_all), "result": pooled},
        "pooled_equal_weight": equal,
        "decision": decision,
        "exp002_check": exp002_check(fold_info[-1], by_week, results_dir) if fold_info else None,
        "predictions": {
            "path": str(predictions_out),
            "fingerprint": file_fingerprint(predictions_out),
            "rows": test_all.height,
        },
    }
    data = {f"dataset {m}": h.fingerprint for m, h in zip(months, handles, strict=True)}
    payload["provenance"] = provenance(command, seed, data, run_start)
    out = write_results(results_dir / "EXP-003.json", payload)
    if track:
        metrics = {
            f"{m}.mae_minus_db": by_month[m]["overall"]["metrics"][DIFF]["mae"]["value"]
            for m in by_month
        }
        metrics["equal_weight.mae_minus_db"] = equal["overall"]["mae_difference"][DIFF]["value"]
        payload["mlflow_run_id"] = log_mlflow(
            "stellwerk-EXP-003",
            "blocked-cv-sliding-2w",
            params={"objective": OBJECTIVE, "target": TARGET, "seed": SEED, "folds": len(folds)},
            metrics=metrics,
            tags={"git_sha": payload["provenance"]["git_sha"], **data},
            artifacts=[out],
        )
        write_results(out, payload)
    return payload
