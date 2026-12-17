"""EXP-002: Can a tabular model beat Deutsche Bahn's own forecast?

Protocol (docs/EVAL_PROTOCOL.md):

1. Choose objective and target parameterisation on the validation week only (seed 0).
2. Retrain the chosen configuration with three seeds; score each on the test weeks.
3. Paired cluster-bootstrap differences to DB's forecast on identical rows.
4. Quantile models (10 % / 90 %) give an 80 % interval; coverage is compared with an empirical
   interval around DB's forecast built from training-week residuals.

The test split is read once, after the configuration is frozen.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stellwerk.dataset.snapshots import FEATURES, HORIZON_BUCKETS
from stellwerk.evaluation.bootstrap import FloatArray, point_metrics
from stellwerk.evaluation.report import EvalConfig, evaluate
from stellwerk.experiments.common import DatasetHandle, headline
from stellwerk.models import gbm
from stellwerk.models.baselines import BASELINES
from stellwerk.tracking import log_mlflow, provenance, write_results

log = logging.getLogger(__name__)

GRID: tuple[tuple[str, gbm.Target], ...] = (
    ("l2", "direct"),
    ("l1", "direct"),
    ("huber", "direct"),
    ("l2", "residual"),
    ("l1", "residual"),
    ("huber", "residual"),
)
SEEDS = (0, 1, 2)
INTERVAL = (0.1, 0.9)


def coverage_by_horizon(
    frame: pl.DataFrame, lo: FloatArray, hi: FloatArray
) -> list[dict[str, Any]]:
    label = frame["label_delay_min"].to_numpy()
    bucket = frame["horizon_bucket"].to_numpy()
    rows = []
    for b in ("all", *HORIZON_BUCKETS):
        m = np.ones(len(label), dtype=bool) if b == "all" else bucket == b
        if not m.any():
            continue
        inside = (label[m] >= lo[m]) & (label[m] <= hi[m])
        rows.append(
            {
                "horizon_bucket": b,
                "n": int(m.sum()),
                "coverage": float(inside.mean()),
                "mean_width_min": float((hi[m] - lo[m]).mean()),
            }
        )
    return rows


def db_empirical_interval(
    train: pl.DataFrame, test: pl.DataFrame, q: tuple[float, float] = INTERVAL
) -> tuple[FloatArray, FloatArray]:
    """DB forecast plus training-week residual quantiles per horizon bucket."""
    resid = train.with_columns((pl.col("label_delay_min") - pl.col("db_pred_delay_min")).alias("r"))
    qs = resid.group_by("horizon_bucket").agg(
        pl.col("r").quantile(q[0]).alias("qlo"), pl.col("r").quantile(q[1]).alias("qhi")
    )
    joined = test.select("horizon_bucket", "db_pred_delay_min").join(
        qs, on="horizon_bucket", how="left", maintain_order="left"
    )
    db = joined["db_pred_delay_min"].to_numpy().astype(np.float64)
    return db + joined["qlo"].fill_null(0).to_numpy(), db + joined["qhi"].fill_null(0).to_numpy()


def run(
    dataset: Path,
    results_dir: Path,
    n_boot: int = 1000,
    seed: int = 20261217,
    command: str = "",
    track: bool = True,
    max_rounds: int = 3000,
) -> dict[str, Any]:
    start = time.monotonic()
    handle = DatasetHandle.open(dataset)
    train_df, val_df = handle.load("train"), handle.load("val")
    enc = gbm.FeatureEncoder().fit(train_df)
    x_tr, x_va = enc.transform(train_df), enc.transform(val_df)
    cats = enc.categorical_indices
    y_val_label = val_df["label_delay_min"].to_numpy().astype(np.float64)

    # 1. Model selection on validation.
    selection: list[dict[str, Any]] = []
    for objective, target in GRID:
        model = gbm.train(
            x_tr,
            gbm.make_target(train_df, target),
            x_va,
            gbm.make_target(val_df, target),
            cats,
            FEATURES,
            objective,
            target,
            seed=0,
            max_rounds=max_rounds,
        )
        pred = gbm.to_delay(val_df, gbm.predict(model, x_va), target)
        m = point_metrics(pred - y_val_label)
        selection.append(
            {"objective": objective, "target": target, "best_iteration": model.best_iteration, **m}
        )
        log.info("selection", extra=selection[-1])
    db_val = point_metrics(val_df["db_pred_delay_min"].to_numpy() - y_val_label)
    best = min(selection, key=lambda r: float(r["mae"]))
    objective = str(best["objective"])
    target = "residual" if best["target"] == "residual" else "direct"

    # 2. Frozen configuration, three seeds, test read once.
    test_df = handle.load("test")
    x_te = enc.transform(test_df)
    preds: dict[str, FloatArray] = {n: fn(test_df) for n, fn in BASELINES.items()}
    seed_models = {}
    for s in SEEDS:
        model = gbm.train(
            x_tr,
            gbm.make_target(train_df, target),
            x_va,
            gbm.make_target(val_df, target),
            cats,
            FEATURES,
            objective,
            target,
            seed=s,
            max_rounds=max_rounds,
        )
        seed_models[s] = model
        preds[f"lightgbm_seed{s}"] = gbm.to_delay(test_df, gbm.predict(model, x_te), target)

    config = EvalConfig(reference="db_forecast", n_boot=n_boot, seed=seed)
    result = evaluate(test_df, preds, config)

    # 3. Quantile models for an 80 % interval (residual parameterisation, seed 0).
    quantiles = {}
    for a in INTERVAL:
        qm = gbm.train(
            x_tr,
            gbm.make_target(train_df, "residual"),
            x_va,
            gbm.make_target(val_df, "residual"),
            cats,
            FEATURES,
            "quantile",
            "residual",
            seed=0,
            alpha=a,
            max_rounds=max_rounds,
        )
        quantiles[a] = gbm.to_delay(test_df, gbm.predict(qm, x_te), "residual")
    lo, hi = (
        np.minimum(quantiles[INTERVAL[0]], quantiles[INTERVAL[1]]),
        np.maximum(quantiles[INTERVAL[0]], quantiles[INTERVAL[1]]),
    )
    db_lo, db_hi = db_empirical_interval(train_df, test_df)
    intervals = {
        "nominal": INTERVAL[1] - INTERVAL[0],
        "lightgbm_quantile": coverage_by_horizon(test_df, lo, hi),
        "db_plus_empirical_residual_quantiles": coverage_by_horizon(test_df, db_lo, db_hi),
    }

    seed_mae = [headline(result, f"lightgbm_seed{s}")["value"] for s in SEEDS]
    payload: dict[str, Any] = {
        "experiment": "EXP-002",
        "question": "Can a tabular model beat Deutsche Bahn's own forecast?",
        "dataset": {
            "path": str(dataset),
            "fingerprint": handle.fingerprint,
            "rows": {"train": train_df.height, "val": val_df.height, "test": test_df.height},
            "rides": {
                "train": int(train_df["ride_key"].n_unique()),
                "val": int(val_df["ride_key"].n_unique()),
                "test": int(test_df["ride_key"].n_unique()),
            },
        },
        "features": list(FEATURES),
        "selection_on_val": {"grid": selection, "db_forecast_on_val": db_val, "chosen": best},
        "seeds": list(SEEDS),
        "lightgbm_test_mae_by_seed": dict(zip([f"seed{s}" for s in SEEDS], seed_mae, strict=True)),
        "lightgbm_test_mae_seed_spread": {
            "mean": float(np.mean(seed_mae)),
            "min": float(np.min(seed_mae)),
            "max": float(np.max(seed_mae)),
        },
        "feature_importance_seed0": gbm.importance(seed_models[0], FEATURES),
        "bootstrap": {"method": "cluster (train ride)", "n_boot": n_boot, "seed": seed, "ci": 0.95},
        "test_weeks": result,
        "intervals_80": intervals,
    }
    payload["provenance"] = provenance(
        command, seed, {"dataset": handle.fingerprint}, time.monotonic() - start
    )
    out = write_results(results_dir / "EXP-002.json", payload)
    if track:
        run_ids = {}
        for s in SEEDS:
            trained = seed_models[s]
            name = f"lightgbm_seed{s}"
            run_ids[name] = log_mlflow(
                "stellwerk-EXP-002",
                f"{name}-{objective}-{target}",
                params={
                    "objective": objective,
                    "target": target,
                    "seed": s,
                    "best_iteration": trained.best_iteration,
                    "features": ",".join(FEATURES),
                    **{k: v for k, v in gbm.BASE_PARAMS.items() if k != "verbose"},
                },
                metrics={
                    f"test.{k}": headline(result, name, k)["value"]
                    for k in ("mae", "rmse", "within_2", "within_5")
                }
                | {
                    "test.mae_minus_db": result["overall"]["metrics"][f"{name} - db_forecast"][
                        "mae"
                    ]["value"]
                },
                tags={
                    "git_sha": payload["provenance"]["git_sha"],
                    "data_fingerprint": handle.fingerprint,
                },
                artifacts=[out] if s == SEEDS[-1] else None,
            )
        payload["mlflow_run_ids"] = run_ids
        write_results(out, payload)
    return payload
