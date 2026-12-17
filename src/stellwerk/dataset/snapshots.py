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

The SQL runs in DuckDB within the configured memory limit; the result is one Parquet file.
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
from stellwerk.history.tables import scalar

log = logging.getLogger(__name__)

HORIZON_BUCKETS: Final = ("overdue", "0-15", "15-30", "30-60", "60-120", "120-240")
# A changed time 12 h or more away from the planned time is treated as a corrupt timestamp, not
# a forecast (FAIL-004): in 2026-11 such values cluster at ~+18 h and ~+24 h for stops planned
# just after midnight. Such rows are excluded and counted in the build report.
MAX_SHIFT_MIN: Final = 720
MAX_HORIZON_MIN: Final = 240
N_HUBS: Final = 20

# Columns a model may use. Everything here is known at snapshot time t (see check_leakage).
FEATURES: Final = (
    "horizon_min",
    "db_pred_delay_min",
    "db_pred_dep_delay_min",
    "has_obs",
    "last_obs_delay_min",
    "last_obs_age_min",
    "last_obs_seq_gap",
    "sched_gap_min",
    "station_mean_db_delay_min",
    "station_pending",
    "seq",
    "stops_remaining",
    "ride_len",
    "origin_elapsed_min",
    "planned_dwell_min",
    "hour",
    "weekday",
    "station_daily_stops",
    "category",
    "train_type",
    "station",
    "replacement_train",
    "additional_stop",
)
CATEGORICAL: Final = ("category", "train_type", "station")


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
    """Build the dataset from staged ``stops``/``changes`` tables and write it to ``out_path``."""
    report = BuildReport()
    t0 = datetime.combine(split.start, datetime.min.time())
    t1 = datetime.combine(split.end, datetime.min.time())

    # Labels: final arrival delay, flagged observed only if a snapshot saw the stop afterwards.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE labels AS
        WITH last AS (
            SELECT id, max(ts) AS last_ts, arg_max(ca, ts) AS last_ca
            FROM changes GROUP BY id
        )
        SELECT s.id, s.fa, l.last_ts, l.last_ca,
               (epoch(s.fa) - epoch(s.pa)) / 60.0 AS label_delay_min,
               l.last_ts >= s.fa + INTERVAL {int(label_margin_min)} MINUTE AS label_observed
        FROM stops s JOIN last l USING (id)
        WHERE s.pa IS NOT NULL AND s.fa IS NOT NULL AND NOT s.arrival_canceled
        """
    )
    report.counts["stops_with_arrival_label"] = int(scalar(con, "SELECT count(*) FROM labels"))
    report.shares["label_observed_all_stops"] = scalar(
        con, "SELECT avg(label_observed::INT) FROM labels"
    )
    report.shares["final_equals_last_snapshot"] = scalar(
        con, "SELECT avg((fa = last_ca)::INT) FROM labels WHERE last_ca IS NOT NULL"
    )

    # Observed events: at snapshot ts the departure (else arrival) at that stop already happened.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE obs AS
        WITH o AS (
            SELECT s.ride_key, c.ts AS obs_ts, s.seq AS obs_seq,
                   (c.cd IS NOT NULL AND s.pd IS NOT NULL AND c.cd <= c.ts) AS dep_seen,
                   c.ca, c.cd, s.pa, s.pd
            FROM changes c JOIN stops s USING (id)
            WHERE (c.cd IS NOT NULL AND s.pd IS NOT NULL AND c.cd <= c.ts)
               OR (c.ca IS NOT NULL AND s.pa IS NOT NULL AND c.ca <= c.ts)
        )
        SELECT * FROM (
            SELECT ride_key, obs_ts, obs_seq,
                   CASE WHEN dep_seen THEN cd ELSE ca END AS ev_time,
                   CASE WHEN dep_seen THEN pd ELSE pa END AS ev_planned,
                   (epoch(CASE WHEN dep_seen THEN cd ELSE ca END)
                    - epoch(CASE WHEN dep_seen THEN pd ELSE pa END)) / 60.0 AS obs_delay
            FROM o
        )
        WHERE abs(obs_delay) < {MAX_SHIFT_MIN}
        """
    )
    # Running "furthest observed stop" per ride, in snapshot-time order.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE obs_run AS
        SELECT ride_key, obs_ts,
               max(obs_seq) OVER w AS best_seq,
               arg_max(obs_delay, obs_seq * 1e10 + epoch(obs_ts)) OVER w AS best_delay,
               arg_max(ev_time, obs_seq * 1e10 + epoch(obs_ts)) OVER w AS best_ev_time,
               arg_max(ev_planned, obs_seq * 1e10 + epoch(obs_ts)) OVER w AS best_ev_planned
        FROM obs
        WINDOW w AS (PARTITION BY ride_key ORDER BY obs_ts, obs_seq
                     ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        QUALIFY row_number() OVER (PARTITION BY ride_key, obs_ts ORDER BY obs_seq DESC) = 1
        """
    )

    # Candidate examples: arrival still pending at t according to DB's snapshot at t.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE fc AS
        SELECT c.id, s.ride_key, c.ts AS t, s.eva AS station, s.station_name,
               coalesce(s.train_type, 'unknown') AS train_type,
               train_category(s.train_type) AS category,
               s.seq, s.pa, s.pd, c.ca, c.cd,
               s.replacement_train, s.additional_stop,
               (epoch(s.pa) - epoch(c.ts)) / 60.0 AS horizon_min,
               (epoch(c.ca) - epoch(s.pa)) / 60.0 AS db_pred_delay_min,
               CASE WHEN c.cd IS NOT NULL AND s.pd IS NOT NULL
                    THEN (epoch(c.cd) - epoch(s.pd)) / 60.0 END AS db_pred_dep_delay_min
        FROM changes c JOIN stops s USING (id)
        WHERE c.ca IS NOT NULL AND s.pa IS NOT NULL
          AND c.ca > c.ts
          AND s.pa <= c.ts + INTERVAL {MAX_HORIZON_MIN} MINUTE
          AND c.ts >= TIMESTAMP '{t0}' AND c.ts < TIMESTAMP '{t1}'
          AND NOT s.arrival_canceled
        """
    )
    report.counts["candidates_pending_at_t"] = int(scalar(con, "SELECT count(*) FROM fc"))
    report.counts["excluded_implausible_db_time"] = int(
        scalar(con, f"SELECT count(*) FROM fc WHERE abs(db_pred_delay_min) >= {MAX_SHIFT_MIN}")
    )
    con.execute(f"DELETE FROM fc WHERE abs(db_pred_delay_min) >= {MAX_SHIFT_MIN}")

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE ride_info AS
        SELECT ride_key, max(seq) AS ride_len,
               min(coalesce(pd, pa)) AS origin_planned_dep
        FROM stops GROUP BY ride_key
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE station_info AS
        SELECT eva AS station,
               count(*) / count(DISTINCT CAST(pa AS DATE)) AS station_daily_stops,
               sum((train_category(train_type) IN ('ICE', 'IC', 'EC'))::INT)
                   / count(DISTINCT CAST(pa AS DATE)) AS station_daily_long_distance
        FROM stops WHERE pa IS NOT NULL GROUP BY eva
        """
    )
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
            SELECT CAST(s.pa AS DATE) AS day, avg((l.label_delay_min >= 6)::INT) AS late_share
            FROM labels l JOIN stops s USING (id)
            WHERE l.label_observed AND s.pa >= TIMESTAMP '{t0}' AND s.pa < TIMESTAMP '{t1}'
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
        WITH f AS (
            SELECT fc.*, o.obs_ts, o.best_seq, o.best_delay, o.best_ev_time, o.best_ev_planned
            FROM fc ASOF LEFT JOIN obs_run o
              ON fc.ride_key = o.ride_key AND fc.t >= o.obs_ts
        )
        SELECT
            f.id, f.ride_key, f.t, f.station, f.station_name, f.train_type, f.category,
            f.pa, f.horizon_min,
            CASE WHEN f.horizon_min <= 0 THEN 'overdue'
                 WHEN f.horizon_min <= 15 THEN '0-15'
                 WHEN f.horizon_min <= 30 THEN '15-30'
                 WHEN f.horizon_min <= 60 THEN '30-60'
                 WHEN f.horizon_min <= 120 THEN '60-120'
                 ELSE '120-240' END AS horizon_bucket,
            f.db_pred_delay_min, f.db_pred_dep_delay_min,
            CASE WHEN f.db_pred_delay_min < 1 THEN '<1' WHEN f.db_pred_delay_min < 6 THEN '1-5'
                 WHEN f.db_pred_delay_min < 16 THEN '6-15'
                 WHEN f.db_pred_delay_min < 31 THEN '16-30'
                 ELSE '>30' END AS db_pred_bucket,
            (f.best_seq IS NOT NULL) AS has_obs,
            f.best_delay AS last_obs_delay_min,
            (epoch(f.t) - epoch(f.best_ev_time)) / 60.0 AS last_obs_age_min,
            f.seq - f.best_seq AS last_obs_seq_gap,
            (epoch(f.pa) - epoch(f.best_ev_planned)) / 60.0 AS sched_gap_min,
            f.obs_ts AS last_obs_snapshot_ts, f.best_ev_time AS last_obs_event_time,
            avg(f.db_pred_delay_min) OVER (PARTITION BY f.station, f.t)
                AS station_mean_db_delay_min,
            count(*) OVER (PARTITION BY f.station, f.t) AS station_pending,
            f.seq, r.ride_len, r.ride_len - f.seq AS stops_remaining,
            (epoch(f.t) - epoch(r.origin_planned_dep)) / 60.0 AS origin_elapsed_min,
            r.origin_planned_dep <= f.t AS ride_started,
            CASE WHEN f.pd IS NOT NULL THEN (epoch(f.pd) - epoch(f.pa)) / 60.0 END
                AS planned_dwell_min,
            hour(f.pa) AS hour, isodow(f.pa) AS weekday,
            si.station_daily_stops,
            f.replacement_train, f.additional_stop,
            f.station IN ({hub_list}) AS is_hub,
            coalesce(ds.disrupted, false) AS disrupted_day,
            l.label_delay_min, l.label_observed, l.fa AS label_time, l.last_ts AS label_snapshot_ts,
            CASE WHEN CAST(f.t AS DATE) < DATE '{split.val_start}' THEN 'train'
                 WHEN CAST(f.t AS DATE) < DATE '{split.test_start}' THEN 'val'
                 ELSE 'test' END AS split
        FROM f
        JOIN labels l ON l.id = f.id
        JOIN ride_info r ON r.ride_key = f.ride_key
        LEFT JOIN station_info si ON si.station = f.station
        LEFT JOIN day_state ds ON ds.day = CAST(f.pa AS DATE)
        WHERE f.best_seq IS NULL OR f.best_seq < f.seq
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
