"""Week-level blocked cross-validation across months (EXP-003, EXP-004).

Each month is cut into four weeks by the calendar day of the snapshot time ``t``: days 1-7,
8-14, 15-21 and 22 to the end. The cuts at days 15 and 22 are where the dataset build applies
its embargo, so no week straddles rows the build removed.

A fold tests one week, stops early on the week before it and trains on the two weeks before
that (a sliding window, the shape of EXP-002). Embargo: a training row needs its label snapshot
before the validation week starts, a validation row before the test week starts, and a test row
before the test week ends (the build's rule, applied to every week alike).

The pre-registered decision rules are applied here, in code, from the bootstrap intervals.
"""

from __future__ import annotations

import calendar
import itertools
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final, Literal

import numpy as np
import polars as pl

from stellwerk.dataset.snapshots import FEATURES, HORIZON_BUCKETS
from stellwerk.evaluation.bootstrap import ClusterSums, FloatArray, IntArray, factorize
from stellwerk.history.backfill import validate_months

WEEK_START_DAYS: Final = (1, 8, 15, 22)
TRAIN_WEEKS: Final = 2
OBS_AGE_BUCKETS: Final = ("none", "<2h", "2-6h", ">6h")
# Columns kept from the built datasets: model features plus what evaluation and slicing need.
EVAL_COLUMNS: Final = (
    "id",
    "ride_key",
    "t",
    "label_snapshot_ts",
    "label_time",
    "pa",
    "label_delay_min",
    "horizon_bucket",
    "station_name",
    "is_hub",
    "disrupted_day",
    "ride_started",
)
Verdict = Literal["better", "worse", "inconclusive"]


@dataclass(frozen=True)
class Week:
    """A block of calendar days ``[start, end)`` in local time."""

    start: datetime
    end: datetime

    @property
    def key(self) -> str:
        """Start date, e.g. ``2026-09-22``."""
        return self.start.date().isoformat()

    @property
    def month(self) -> str:
        return self.start.strftime("%Y-%m")

    @property
    def label(self) -> str:
        """Human-readable span, e.g. ``22–30 Sep``."""
        last = self.end - timedelta(days=1)
        return f"{self.start.day}–{last.day} {self.start.strftime('%b')}"


@dataclass(frozen=True)
class Fold:
    """Train on ``train`` weeks, stop early on ``val``, score on ``test``."""

    train: tuple[Week, ...]
    val: Week
    test: Week

    def to_json(self) -> dict[str, Any]:
        return {
            "test_week": self.test.key,
            "test_label": self.test.label,
            "month": self.test.month,
            "val_week": self.val.key,
            "train_weeks": [w.key for w in self.train],
        }


def month_weeks(month: str) -> list[Week]:
    """The four weeks of ``YYYY-MM``: days 1-7, 8-14, 15-21, 22-end."""
    (m,) = validate_months([month])
    year, mon = (int(x) for x in m.split("-"))
    last_day = calendar.monthrange(year, mon)[1]
    starts = [datetime(year, mon, d) for d in WEEK_START_DAYS]
    ends = [*starts[1:], datetime(year, mon, last_day) + timedelta(days=1)]
    return [Week(s, e) for s, e in zip(starts, ends, strict=True)]


def weeks_for(months: Iterable[str]) -> list[Week]:
    """All weeks of ``months``, in time order; the months must be consecutive."""
    ordered = validate_months(months)
    weeks = [w for m in ordered for w in month_weeks(m)]
    for a, b in itertools.pairwise(weeks):
        if a.end != b.start:
            raise ValueError(f"months are not consecutive: {a.key} ends {a.end}, next {b.key}")
    return weeks


def sliding_folds(weeks: Sequence[Week], train_weeks: int = TRAIN_WEEKS) -> list[Fold]:
    """One fold per week that has ``train_weeks`` weeks and a validation week before it."""
    return [
        Fold(train=tuple(weeks[i - 1 - train_weeks : i - 1]), val=weeks[i - 1], test=weeks[i])
        for i in range(train_weeks + 1, len(weeks))
    ]


def between(col: str, start: datetime, end: datetime) -> pl.Expr:
    return (pl.col(col) >= start) & (pl.col(col) < end)


def train_filter(fold: Fold) -> pl.Expr:
    return between("t", fold.train[0].start, fold.val.start) & (
        pl.col("label_snapshot_ts") < fold.val.start
    )


def val_filter(fold: Fold) -> pl.Expr:
    return between("t", fold.val.start, fold.val.end) & (
        pl.col("label_snapshot_ts") < fold.test.start
    )


def test_filter(fold: Fold) -> pl.Expr:
    return between("t", fold.test.start, fold.test.end) & (
        pl.col("label_snapshot_ts") < fold.test.end
    )


def scan(paths: Sequence[Path], features: Sequence[str] = FEATURES) -> pl.LazyFrame:
    """Lazily read the monthly datasets in the given order with the columns a fold needs.

    Row order within each file (``t``, ``id``) is kept, so a fold's training rows are in the
    same order as in a single-month run (LightGBM's bagging depends on it).
    """
    cols = list(dict.fromkeys([*EVAL_COLUMNS, *features, "db_pred_delay_min", "has_obs",
                               "last_obs_delay_min", "last_obs_age_min", "category"]))  # fmt: skip
    return pl.scan_parquet([str(p) for p in paths]).select(cols)


def with_slices(frame: pl.DataFrame) -> pl.DataFrame:
    """Add ``month`` and the secondary slice ``obs_age_bucket`` (Amendment 2)."""
    age = pl.col("last_obs_age_min")
    return frame.with_columns(
        pl.col("t").dt.strftime("%Y-%m").alias("month"),
        pl.when(~pl.col("has_obs") | age.is_null())
        .then(pl.lit("none"))
        .when(age < 120)
        .then(pl.lit("<2h"))
        .when(age < 360)
        .then(pl.lit("2-6h"))
        .otherwise(pl.lit(">6h"))
        .alias("obs_age_bucket"),
    )


# What evaluation needs from a test row; model features are dropped once predictions exist so
# that months of test rows fit the memory budget (FAIL-024).
TEST_COLUMNS: Final = (
    "id",
    "t",
    "ride_key",
    "label_delay_min",
    "horizon_bucket",
    "category",
    "station_name",
    "is_hub",
    "disrupted_day",
    "ride_started",
    "has_obs",
    "db_pred_delay_min",
    "last_obs_delay_min",
    "month",
    "obs_age_bucket",
)


def narrow(test: pl.DataFrame) -> pl.DataFrame:
    """The evaluation columns of a fold's test rows, with the slices added."""
    return with_slices(test).select(TEST_COLUMNS)


def dst_exposure(frame: pl.DataFrame) -> int:
    """Rows touching the repeated local hour of a clock change back (last Sunday of October).

    Timestamps are naive local time; a horizon or delay that spans 02:00-03:00 on that night is
    off by up to 60 minutes. Counted, not corrected.
    """
    total = 0
    for year in sorted({int(y) for y in frame["t"].dt.year().unique().to_list()}):
        last = calendar.monthrange(year, 10)[1]
        day = max(d for d in range(last - 6, last + 1) if calendar.weekday(year, 10, d) == 6)
        lo, hi = datetime(year, 10, day, 2), datetime(year, 10, day, 3)
        hit = (
            ((pl.col("t") < hi) & (pl.col("pa") >= lo))
            | between("pa", lo, hi)
            | between("label_time", lo, hi)
        )
        total += frame.filter(hit).height
    return total


# --- reporting ------------------------------------------------------------------------------

OVERALL_DIFF_METRICS: Final = ("mae", "rmse", "within_2")
SLICE_MODEL_METRICS: Final = ("mae", "bias")
SLICE_DIFF_METRICS: Final = ("mae",)


def compact(result: Mapping[str, Any]) -> dict[str, Any]:
    """Shrink an :func:`evaluate` result: all metrics overall, MAE and bias in slices.

    Paired differences keep MAE, RMSE and the ±2 min share overall and MAE in slices. This keeps
    a results file with weeks, months and slices small (FAIL-013).
    """

    def trim(entry: Mapping[str, Any], overall: bool) -> dict[str, Any]:
        metrics = entry.get("metrics")
        out = {k: v for k, v in entry.items() if k != "metrics"}
        if not metrics:
            out["metrics"] = None
            return out
        kept: dict[str, Any] = {}
        for name, block in metrics.items():
            if " - " in name:
                keep: Sequence[str] = OVERALL_DIFF_METRICS if overall else SLICE_DIFF_METRICS
            else:
                keep = tuple(block) if overall else SLICE_MODEL_METRICS
            kept[name] = {m: block[m] for m in keep}
        out["metrics"] = kept
        return out

    return {
        "overall": trim(result["overall"], overall=True),
        "slices": [trim(e, overall=False) for e in result["slices"]],
    }


def diff_ci(result: Mapping[str, Any], diff: str, slice_col: str | None = None,
            value: str | None = None) -> dict[str, float] | None:  # fmt: skip
    """``{value, lo, hi}`` of the MAE difference ``diff`` overall or in one slice."""
    if slice_col is None:
        entry: Mapping[str, Any] | None = result["overall"]
    else:
        entry = next(
            (e for e in result["slices"] if e["slice"] == slice_col and str(e["value"]) == value),
            None,
        )
    if entry is None or not entry.get("metrics") or diff not in entry["metrics"]:
        return None
    ci: dict[str, float] = entry["metrics"][diff]["mae"]
    return ci


def classify(ci: Mapping[str, float] | None) -> Verdict:
    """``better`` if the interval lies below 0, ``worse`` if above, else ``inconclusive``."""
    if ci is None:
        return "inconclusive"
    if ci["hi"] < 0:
        return "better"
    if ci["lo"] > 0:
        return "worse"
    return "inconclusive"


def across(verdicts: Iterable[Verdict]) -> str:
    """Combine monthly verdicts: the same verdict in every month, else ``mixed``."""
    vs = set(verdicts)
    if vs == {"better"}:
        return "better in every month"
    if vs == {"worse"}:
        return "worse in every month"
    return "mixed"


def verdict(
    by_month: Mapping[str, Mapping[str, Any]],
    diff: str,
    by_week: Mapping[str, Mapping[str, Any]] | None = None,
    buckets: Sequence[str] = HORIZON_BUCKETS,
) -> dict[str, Any]:
    """Apply the pre-registered rule to the paired MAE difference ``diff`` ("A - B").

    Per month, overall: better (interval below 0), worse (above 0) or inconclusive. Per horizon
    bucket: better in every month, worse in every month, or mixed. Weeks: the number of test
    weeks whose overall interval lies below 0; "week-stable" if that holds in all but at most
    one week.
    """
    overall = {m: classify(diff_ci(r, diff)) for m, r in by_month.items()}
    horizons = {}
    for b in buckets:
        per_month = {
            m: classify(diff_ci(r, diff, "horizon_bucket", b)) for m, r in by_month.items()
        }
        horizons[b] = {"by_month": per_month, "across_months": across(per_month.values())}
    out: dict[str, Any] = {
        "difference": diff,
        "overall_by_month": overall,
        "overall_across_months": across(overall.values()),
        "by_horizon": horizons,
    }
    if by_week is not None:
        weekly = {w: classify(diff_ci(r, diff)) for w, r in by_week.items()}
        n_better = sum(v == "better" for v in weekly.values())
        out["weeks"] = {
            "by_week": weekly,
            "better": n_better,
            "of": len(weekly),
            "week_stable": n_better >= len(weekly) - 1,
        }
    return out


@dataclass(frozen=True)
class Stratum:
    """Cluster sums of every model's absolute error for one month (or one slice of it)."""

    sums: dict[str, ClusterSums]
    n_clusters: int


def stratum(frame: pl.DataFrame, preds: Mapping[str, FloatArray]) -> Stratum:
    codes: IntArray
    codes, k = factorize(frame["ride_key"].to_numpy())
    label = frame["label_delay_min"].to_numpy().astype(np.float64)
    return Stratum({n: ClusterSums.from_errors(codes, p - label, k) for n, p in preds.items()}, k)


def pooled_mae(
    strata: Sequence[Stratum],
    equal_weight: bool,
    n_boot: int = 1000,
    seed: int = 20261217,
    chunk: int = 100,
) -> tuple[dict[str, float], dict[str, FloatArray]]:
    """Pooled MAE per model and its bootstrap draws, resampling rides within each stratum.

    ``equal_weight``: the mean of the strata's MAEs (each month counts once); otherwise
    row-weighted (total absolute error over total rows). Every model sees the same resamples, so
    differences and ratios of the draws are paired.
    """
    models = list(strata[0].sums)

    def pool(abs_parts: list[FloatArray], n_parts: list[FloatArray]) -> FloatArray:
        if equal_weight:
            return np.mean([a / n for a, n in zip(abs_parts, n_parts, strict=True)], axis=0)
        return np.sum(abs_parts, axis=0) / np.sum(n_parts, axis=0)

    observed = {
        m: float(
            pool(
                [np.array([s.sums[m].abs_sum.sum()]) for s in strata],
                [np.array([s.sums[m].n.sum()]) for s in strata],
            )[0]
        )
        for m in models
    }
    draws: dict[str, list[FloatArray]] = {m: [] for m in models}
    rngs = [np.random.default_rng([seed, i]) for i in range(len(strata))]
    done = 0
    while done < n_boot:
        size = min(chunk, n_boot - done)
        weights = []
        for s, rng in zip(strata, rngs, strict=True):
            w = np.empty((size, s.n_clusters))
            for j in range(size):
                w[j] = np.bincount(
                    rng.integers(0, s.n_clusters, s.n_clusters), minlength=s.n_clusters
                )
            weights.append(w)
        for m in models:
            draws[m].append(
                pool(
                    [w @ s.sums[m].abs_sum for s, w in zip(strata, weights, strict=True)],
                    [w @ s.sums[m].n for s, w in zip(strata, weights, strict=True)],
                )
            )
        done += size
    return observed, {m: np.concatenate(v) for m, v in draws.items()}


def interval(point: float, draws: FloatArray, alpha: float = 0.05) -> dict[str, float]:
    lo, hi = np.quantile(draws, [alpha / 2, 1 - alpha / 2])
    return {"value": point, "lo": float(lo), "hi": float(hi)}


def pooled_summary(
    observed: Mapping[str, float],
    draws: Mapping[str, FloatArray],
    pairs: Sequence[tuple[str, str]],
) -> dict[str, Any]:
    """MAE per model and paired MAE differences ``a - b`` with 95 % intervals."""
    return {
        "mae": {m: interval(observed[m], draws[m]) for m in observed},
        "mae_difference": {
            f"{a} - {b}": interval(observed[a] - observed[b], draws[a] - draws[b]) for a, b in pairs
        },
    }
