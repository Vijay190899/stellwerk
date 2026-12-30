"""Build the leakage-safe forecast-snapshot dataset (ADR-0005, docs/EVAL_PROTOCOL.md).

One example is a triple (stop of a train ride, snapshot time ``t``) such that, *using only what
was known at t*, the arrival at that stop was still pending: DB's own predicted arrival time in
the snapshot at ``t`` lies after ``t``. Selecting on the planned time instead would drop exactly
the overdue trains (planned time already passed, train not yet there), which are the delayed ones.

For each example:

* features come from the DB snapshot at ``t`` (DB's predicted delay) and from earlier snapshots
  of the same ride (the last delay observed at a stop the train had already left);
* the label is the final arrival delay, and is used only if some snapshot of that stop was taken
  at least ``label_margin_min`` minutes after the final arrival time. Otherwise the "final" time
  in the processed data is itself DB's last forecast, not an observation (FAIL-002).

Features come from :mod:`stellwerk.features.compute`, which reads only the source-neutral event
schema (ADR-0012); this module adds what exists in history only: labels, slices, the temporal
split and the leakage and contract checks. The SQL runs in DuckDB within the configured memory
limit; the result is one Parquet file.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Final

import duckdb

from stellwerk.categories import CATEGORIES
from stellwerk.errors import DataContractError, LeakageError
from stellwerk.features import piebro
from stellwerk.features.compute import (
    CATEGORICAL,
    FEATURES,
    HORIZON_BUCKETS,
    MAX_HORIZON_MIN,
    MAX_SHIFT_MIN,
    build_features,
)
from stellwerk.history.tables import scalar

# Feature definitions live in stellwerk.features.compute; they are re-exported here because the
# models and experiments import them from the dataset module.
__all__ = [
    "CATEGORICAL",
    "DEFAULT_SPLIT",
    "FEATURES",
    "HORIZON_BUCKETS",
    "MAX_HORIZON_MIN",
    "MAX_SHIFT_MIN",
    "N_HUBS",
    "BuildReport",
    "SplitSpec",
    "build",
    "check_contract",
    "check_leakage",
    "day_range",
]

log = logging.getLogger(__name__)

N_HUBS: Final = 20


@dataclass(frozen=True)
class SplitSpec:
    """Temporal split by snapshot date with an embargo on label time.

    A training example is kept only if its label (final arrival) is known before validation
    starts; likewise for validation before test. Dates are local (Europe/Berlin) calendar days.
    """

    start: date
    val_start: date
    test_start: date
    end: date  # exclusive

    def __post_init__(self) -> None:
        if not self.start < self.val_start < self.test_start < self.end:
            raise ValueError("split dates must be strictly increasing")


DEFAULT_SPLIT: Final = SplitSpec(
    start=date(2026, 11, 1),
    val_start=date(2026, 11, 15),
    test_start=date(2026, 11, 22),
    end=date(2026, 12, 1),
)


@dataclass
class BuildReport:
    """Row counts at every filter step, written next to the dataset."""

    counts: dict[str, int] = field(default_factory=dict)
    shares: dict[str, float] = field(default_factory=dict)
    hubs: list[str] = field(default_factory=list)
    disrupted_days: list[str] = field(default_factory=list)
    observation_cells: list[dict[str, object]] = field(default_factory=list)


def build(
    con: duckdb.DuckDBPyConnection,
    out_path: Path,
    split: SplitSpec = DEFAULT_SPLIT,
    label_margin_min: int = 2,
) -> BuildReport:
    """Build the dataset from staged ``stops``/``changes`` tables and write it to ``out_path``.

    The staged history is read through the piebro adapter (``plan``, ``events``, ``outcomes``)
    and every feature through :func:`stellwerk.features.compute.build_features`.
    """
    report = BuildReport()
    t0 = datetime.combine(split.start, datetime.min.time())
    t1 = datetime.combine(split.end, datetime.min.time())
    piebro.create_views(con)

    # Labels: final arrival delay, flagged observed only if a snapshot saw the stop afterwards.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE labels AS
        WITH last AS (
            SELECT stop_key, max(snapshot_ts) AS last_ts,
                   arg_max(arr_time, snapshot_ts) AS last_ca
            FROM events GROUP BY stop_key
        )
        SELECT p.stop_key AS id, o.final_arr AS fa, l.last_ts, l.last_ca,
               (epoch(o.final_arr) - epoch(p.planned_arr)) / 60.0 AS label_delay_min,
               l.last_ts >= o.final_arr + INTERVAL {int(label_margin_min)} MINUTE
                   AS label_observed
        FROM plan p JOIN outcomes o USING (stop_key) JOIN last l USING (stop_key)
        WHERE p.planned_arr IS NOT NULL AND o.final_arr IS NOT NULL AND NOT p.arrival_canceled
        """
    )
    report.counts["stops_with_arrival_label"] = int(scalar(con, "SELECT count(*) FROM labels"))
    report.shares["label_observed_all_stops"] = scalar(
        con, "SELECT avg(label_observed::INT) FROM labels"
    )
    report.shares["final_equals_last_snapshot"] = scalar(
        con, "SELECT avg((fa = last_ca)::INT) FROM labels WHERE last_ca IS NOT NULL"
    )

    counts = build_features(con, t0, t1)
    report.counts["candidates_pending_at_t"] = counts.candidates_pending_at_t
    report.counts["excluded_implausible_db_time"] = counts.excluded_implausible_db_time

    # Hubs: busiest long-distance nodes (timetable only, never outcomes). Ranking by all stops
    # would pick S-Bahn trunk stations such as Berlin Ostkreuz instead of Koeln Hbf.
    hubs = con.execute(
        "SELECT station FROM station_info "
        f"ORDER BY station_daily_long_distance DESC, station LIMIT {N_HUBS}"
    ).fetchall()
    report.hubs = [str(h[0]) for h in hubs]

    # Disrupted days: top quartile of days by share of observed arrivals >= 6 min late.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE day_state AS
        WITH d AS (
            SELECT CAST(p.planned_arr AS DATE) AS day,
                   avg((l.label_delay_min >= 6)::INT) AS late_share
            FROM labels l JOIN plan p ON p.stop_key = l.id
            WHERE l.label_observed
              AND p.planned_arr >= TIMESTAMP '{t0}' AND p.planned_arr < TIMESTAMP '{t1}'
            GROUP BY 1
        )
        SELECT day, late_share,
               late_share >= quantile_cont(late_share, 0.75) OVER () AS disrupted
        FROM d
        """
    )
    report.disrupted_days = [
        str(r[0])
        for r in con.execute("SELECT day FROM day_state WHERE disrupted ORDER BY day").fetchall()
    ]

    hub_list = ", ".join(f"'{h}'" for h in report.hubs) or "''"
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE examples AS
        SELECT
            x.*,
            x.station IN ({hub_list}) AS is_hub,
            coalesce(ds.disrupted, false) AS disrupted_day,
            l.label_delay_min, l.label_observed, l.fa AS label_time, l.last_ts AS label_snapshot_ts,
            CASE WHEN CAST(x.t AS DATE) < DATE '{split.val_start}' THEN 'train'
                 WHEN CAST(x.t AS DATE) < DATE '{split.test_start}' THEN 'val'
                 ELSE 'test' END AS split
        FROM features x
        JOIN labels l ON l.id = x.id
        LEFT JOIN day_state ds ON ds.day = CAST(x.pa AS DATE)
        """
    )
    report.counts["with_label_row"] = int(scalar(con, "SELECT count(*) FROM examples"))
    report.shares["label_observed_among_candidates"] = scalar(
        con, "SELECT avg(label_observed::INT) FROM examples"
    )
    # Observation rate per (horizon, DB-predicted delay) cell, for the reweighting check.
    cur = con.execute(
        """
        SELECT horizon_bucket, db_pred_bucket, count(*) AS candidates,
               sum(label_observed::INT) AS observed
        FROM examples GROUP BY 1, 2 ORDER BY 1, 2
        """
    )
    report.observation_cells = [
        {"horizon_bucket": r[0], "db_pred_bucket": r[1], "candidates": r[2], "observed": r[3]}
        for r in cur.fetchall()
    ]
    con.execute("DELETE FROM examples WHERE NOT label_observed")
    report.counts["label_observed"] = int(scalar(con, "SELECT count(*) FROM examples"))
    # Embargo: a training (validation) label must be known before validation (test) starts.
    con.execute(
        f"""
        DELETE FROM examples
        WHERE (split = 'train' AND label_snapshot_ts >= TIMESTAMP '{split.val_start}')
           OR (split = 'val' AND label_snapshot_ts >= TIMESTAMP '{split.test_start}')
        """
    )
    report.counts["after_embargo"] = int(scalar(con, "SELECT count(*) FROM examples"))
    for name in ("train", "val", "test"):
        report.counts[f"rows_{name}"] = int(
            scalar(con, f"SELECT count(*) FROM examples WHERE split = '{name}'")
        )
        report.counts[f"rides_{name}"] = int(
            scalar(con, f"SELECT count(DISTINCT ride_key) FROM examples WHERE split = '{name}'")
        )

    check_leakage(con, "examples")
    check_contract(con, "examples")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f".{out_path.name}.tmp")
    con.execute(
        f"COPY (SELECT * FROM examples ORDER BY t, id) TO '{tmp}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    tmp.replace(out_path)
    log.info("dataset written", extra={"path": str(out_path), **report.counts})
    return report


def check_leakage(con: duckdb.DuckDBPyConnection, table: str) -> None:
    """Raise :class:`LeakageError` if any row uses information from after its snapshot time."""
    rules = {
        "observation snapshot after t": "last_obs_snapshot_ts > t",
        "observed event after its snapshot": "last_obs_event_time > last_obs_snapshot_ts",
        "observed stop at or after target": "last_obs_seq_gap <= 0",
        "label not observed": "NOT label_observed",
        "label snapshot not after t": "label_snapshot_ts <= t",
        "label snapshot before event": "label_snapshot_ts < label_time",
    }
    bad = {
        name: int(scalar(con, f"SELECT count(*) FROM {table} WHERE {cond}"))
        for name, cond in rules.items()
    }
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        raise LeakageError(f"leakage rules violated: {bad}")


def check_contract(con: duckdb.DuckDBPyConnection, table: str) -> None:
    """Raise :class:`DataContractError` on impossible values in the built dataset."""
    rules = {
        "null key": "id IS NULL OR ride_key IS NULL OR t IS NULL",
        "null label": "label_delay_min IS NULL",
        "label out of range": "label_delay_min < -60 OR label_delay_min > 1440",
        "db forecast out of range": "db_pred_delay_min < -60 OR db_pred_delay_min > 1440",
        "horizon out of range": f"horizon_min > {MAX_HORIZON_MIN}",
        "unknown category": "category NOT IN (" + ", ".join(f"'{c}'" for c in CATEGORIES) + ")",
    }
    total = scalar(con, f"SELECT count(*) FROM {table}")
    bad = {
        name: int(scalar(con, f"SELECT count(*) FROM {table} WHERE {cond}"))
        for name, cond in rules.items()
    }
    # Out-of-range values are allowed at a tiny rate (real data has a few wild DB timestamps).
    hard = {k: v for k, v in bad.items() if v and (k.startswith("null") or k == "unknown category")}
    soft = {k: v for k, v in bad.items() if v and k not in hard}
    if hard or (total and sum(soft.values()) / total > 1e-3):
        raise DataContractError(f"dataset contract violated: {bad}")


def day_range(split: SplitSpec) -> list[date]:
    """Calendar days covered by the split (for reports)."""
    n = (split.end - split.start).days
    return [split.start + timedelta(days=i) for i in range(n)]
