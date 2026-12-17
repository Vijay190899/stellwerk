"""Point metrics and cluster-bootstrap confidence intervals (ADR-0009, docs/EVAL_PROTOCOL.md).

Observations within one train ride are strongly dependent: the same delay propagates to every
later stop and to every snapshot. Resampling rows would understate uncertainty, so the bootstrap
resamples whole rides (clusters) with replacement and recomputes each metric from cluster sums.

Paired comparisons reuse the same resampled rides for both models, so the interval of the
difference reflects the correlation between their errors.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray

METRICS: Final = ("mae", "rmse", "bias", "within_2", "within_5")
FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


@dataclass(frozen=True)
class ClusterSums:
    """Per-cluster sufficient statistics of one error vector."""

    n: FloatArray
    abs_sum: FloatArray
    sq_sum: FloatArray
    signed_sum: FloatArray
    within_2: FloatArray
    within_5: FloatArray

    @classmethod
    def from_errors(cls, codes: IntArray, err: FloatArray, n_clusters: int) -> ClusterSums:
        def agg(values: FloatArray) -> FloatArray:
            return np.bincount(codes, weights=values, minlength=n_clusters).astype(np.float64)

        a = np.abs(err)
        return cls(
            n=agg(np.ones_like(err)),
            abs_sum=agg(a),
            sq_sum=agg(err * err),
            signed_sum=agg(err),
            within_2=agg((a <= 2).astype(np.float64)),
            within_5=agg((a <= 5).astype(np.float64)),
        )

    def metrics(self, w: FloatArray | None = None) -> dict[str, FloatArray]:
        """Metrics for cluster weights ``w`` of shape (B, K); ``None`` means the observed sample."""
        if w is None:
            w = np.ones((1, self.n.shape[0]))
        n = w @ self.n
        return {
            "mae": (w @ self.abs_sum) / n,
            "rmse": np.sqrt((w @ self.sq_sum) / n),
            "bias": (w @ self.signed_sum) / n,
            "within_2": (w @ self.within_2) / n,
            "within_5": (w @ self.within_5) / n,
        }


def point_metrics(err: FloatArray) -> dict[str, float]:
    """MAE, RMSE, mean error and share of |error| within 2 and 5 minutes."""
    if err.size == 0:
        return {m: float("nan") for m in METRICS}
    a = np.abs(err)
    return {
        "mae": float(a.mean()),
        "rmse": float(np.sqrt((err * err).mean())),
        "bias": float(err.mean()),
        "within_2": float((a <= 2).mean()),
        "within_5": float((a <= 5).mean()),
    }


def factorize(keys: NDArray[np.generic] | list[str]) -> tuple[IntArray, int]:
    """Map cluster keys (strings or integers) to dense integer codes ``0..K-1``."""
    arr = np.asarray(keys)
    if arr.size == 0:
        return np.zeros(0, dtype=np.int64), 0
    _, codes = np.unique(arr, return_inverse=True)
    codes = codes.astype(np.int64).reshape(-1)
    return codes, int(codes.max()) + 1


def _weights(rng: np.random.Generator, n_clusters: int, size: int) -> FloatArray:
    w = np.empty((size, n_clusters), dtype=np.float64)
    for i in range(size):
        w[i] = np.bincount(rng.integers(0, n_clusters, n_clusters), minlength=n_clusters)
    return w


def cluster_bootstrap(
    codes: IntArray,
    errors: Mapping[str, FloatArray],
    reference: str | None = None,
    n_boot: int = 1000,
    seed: int = 20261217,
    alpha: float = 0.05,
    chunk: int = 100,
) -> dict[str, dict[str, dict[str, float]]]:
    """Cluster-bootstrap CIs for each model's metrics and paired differences to ``reference``.

    Returns ``{model: {metric: {"value", "lo", "hi"}}}``; paired differences appear under
    ``"<model> - <reference>"`` (negative MAE difference means the model is better).
    """
    if not errors:
        return {}
    n_clusters = int(codes.max()) + 1 if codes.size else 0
    sums = {name: ClusterSums.from_errors(codes, e, n_clusters) for name, e in errors.items()}
    observed = {name: {k: float(v[0]) for k, v in s.metrics().items()} for name, s in sums.items()}
    draws: dict[str, dict[str, list[FloatArray]]] = {
        name: {m: [] for m in METRICS} for name in sums
    }
    rng = np.random.default_rng(seed)
    done = 0
    while done < n_boot:
        size = min(chunk, n_boot - done)
        w = _weights(rng, n_clusters, size)
        for name, s in sums.items():
            for m, values in s.metrics(w).items():
                draws[name][m].append(values)
        done += size
    stacked = {name: {m: np.concatenate(v) for m, v in d.items()} for name, d in draws.items()}

    def summary(point: float, samples: FloatArray) -> dict[str, float]:
        lo, hi = np.quantile(samples, [alpha / 2, 1 - alpha / 2])
        return {"value": point, "lo": float(lo), "hi": float(hi)}

    out: dict[str, dict[str, dict[str, float]]] = {
        name: {m: summary(observed[name][m], stacked[name][m]) for m in METRICS} for name in sums
    }
    if reference is not None and reference in sums:
        for name in sums:
            if name == reference:
                continue
            out[f"{name} - {reference}"] = {
                m: summary(
                    observed[name][m] - observed[reference][m],
                    stacked[name][m] - stacked[reference][m],
                )
                for m in METRICS
            }
    return out
