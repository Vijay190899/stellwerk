"""Evaluate several predictors on the same rows, overall and by slice, worst slices first."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np
import polars as pl

from stellwerk.evaluation.bootstrap import FloatArray, cluster_bootstrap, factorize

SLICE_COLUMNS: Final = (
    "horizon_bucket",
    "category",
    "disrupted_day",
    "ride_started",
    "has_obs",
    "hub",
)


@dataclass(frozen=True)
class EvalConfig:
    """Bootstrap settings shared by every table in one experiment."""

    reference: str = "db_forecast"
    n_boot: int = 1000
    seed: int = 20261217
    min_rides: int = 30  # slices with fewer rides are reported without CIs


def _errors(
    preds: Mapping[str, FloatArray], label: FloatArray, mask: np.ndarray
) -> dict[str, FloatArray]:
    return {name: (p[mask] - label[mask]).astype(np.float64) for name, p in preds.items()}


def evaluate(
    frame: pl.DataFrame,
    preds: Mapping[str, FloatArray],
    config: EvalConfig = EvalConfig(),
    slice_columns: Sequence[str] = SLICE_COLUMNS,
) -> dict[str, Any]:
    """Return overall metrics with CIs and per-slice metrics sorted worst-first by the reference.

    ``frame`` needs ``label_delay_min``, ``ride_key`` and the slice columns; a ``hub`` column is
    derived from ``is_hub``/``station_name`` if absent (hub station name, else ``"non-hub"``).
    """
    if "hub" in slice_columns and "hub" not in frame.columns:
        frame = frame.with_columns(
            pl.when(pl.col("is_hub"))
            .then(pl.col("station_name"))
            .otherwise(pl.lit("non-hub"))
            .alias("hub")
        )
    label = frame["label_delay_min"].to_numpy().astype(np.float64)
    codes_all, _ = factorize(frame["ride_key"].to_numpy())
    everything = np.ones(frame.height, dtype=bool)

    def block(mask: np.ndarray) -> dict[str, Any]:
        sub_codes, n_clusters = factorize(codes_all[mask])
        res: dict[str, Any] = {"n_rows": int(mask.sum()), "n_rides": n_clusters}
        if n_clusters >= config.min_rides:
            res["metrics"] = cluster_bootstrap(
                sub_codes,
                _errors(preds, label, mask),
                reference=config.reference,
                n_boot=config.n_boot,
                seed=config.seed,
            )
        else:
            res["metrics"] = None
        return res

    out: dict[str, Any] = {"overall": block(everything), "slices": []}
    for col in slice_columns:
        values = frame[col].to_numpy()
        for value in sorted({v for v in values.tolist() if v is not None}, key=str):
            mask = values == value
            entry = {"slice": col, "value": value, **block(mask)}
            out["slices"].append(entry)

    def worst_key(entry: dict[str, Any]) -> float:
        m = entry["metrics"]
        if not m or config.reference not in m:
            return float("-inf")
        return float(m[config.reference]["mae"]["value"])

    out["slices"].sort(key=worst_key, reverse=True)
    return out


def flat_rows(result: Mapping[str, Any], models: Sequence[str]) -> list[dict[str, Any]]:
    """Flatten an :func:`evaluate` result into table rows (one per slice and model)."""
    rows: list[dict[str, Any]] = []
    entries = [{"slice": "overall", "value": "all", **result["overall"]}, *result["slices"]]
    for entry in entries:
        if not entry["metrics"]:
            continue
        for model in models:
            m = entry["metrics"].get(model)
            if m is None:
                continue
            rows.append(
                {
                    "slice": entry["slice"],
                    "value": str(entry["value"]),
                    "model": model,
                    "n_rows": entry["n_rows"],
                    "n_rides": entry["n_rides"],
                    **{f"{k}": v["value"] for k, v in m.items()},
                    **{f"{k}_lo": v["lo"] for k, v in m.items()},
                    **{f"{k}_hi": v["hi"] for k, v in m.items()},
                }
            )
    return rows
