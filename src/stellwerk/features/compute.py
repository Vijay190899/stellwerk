"""Every model feature, computed from the source-neutral event schema (ADR-0012, decision 3).

Training (piebro history) and serving (GTFS-RT) call the same functions here; only the adapters
that fill ``plan`` and ``events`` differ (:mod:`stellwerk.features.schema`). Nothing here reads
``outcomes``: features never depend on how a stop turned out.

An *example* is a (stop, snapshot time ``t``) pair whose arrival was still pending at ``t`` by
the source's own prediction (docs/EVAL_PROTOCOL.md, section 1). Its features use only:

* the stop's predicted arrival and departure in the snapshot at ``t``;
* the furthest stop of the same ride observed as passed in snapshots at or before ``t``
  (as-of join on snapshot time);
* the other pending stops at the same station in the same snapshot;
* timetable facts (planned times, ride length, planned volume per station).

The SQL runs in DuckDB; the steps leave temp tables ``obs``, ``obs_run``, ``fc``, ``ride_info``,
``station_info`` and ``features`` on the connection.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final

import duckdb

from stellwerk.history.tables import scalar

HORIZON_BUCKETS: Final = ("overdue", "0-15", "15-30", "30-60", "60-120", "120-240")
# A changed time 12 h or more away from the planned time is treated as a corrupt timestamp, not
# a forecast (FAIL-004): in 2026-11 such values cluster at ~+18 h and ~+24 h for stops planned
# just after midnight. Such rows are excluded and counted in the build report.
MAX_SHIFT_MIN: Final = 720
MAX_HORIZON_MIN: Final = 240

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
class FeatureCounts:
    """Rows at each step of the feature build, for the build report."""

    candidates_pending_at_t: int
    excluded_implausible_db_time: int
    consistent_examples: int


def observations(con: duckdb.DuckDBPyConnection) -> None:
    """``obs``: stops already passed at snapshot time; ``obs_run``: furthest one so far per ride.

    At snapshot ``ts`` a departure (else arrival) whose reported time is at or before ``ts`` has
    happened. ``obs_run`` keeps, per ride and snapshot time, the furthest such stop seen in any
    snapshot up to then.
    """
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE obs AS
        WITH o AS (
            SELECT p.ride_key, e.snapshot_ts AS obs_ts, p.seq AS obs_seq,
                   (e.dep_time IS NOT NULL AND p.planned_dep IS NOT NULL
                    AND e.dep_time <= e.snapshot_ts) AS dep_seen,
                   e.arr_time AS ca, e.dep_time AS cd, p.planned_arr AS pa, p.planned_dep AS pd
            FROM events e JOIN plan p USING (stop_key)
            WHERE (e.dep_time IS NOT NULL AND p.planned_dep IS NOT NULL
                   AND e.dep_time <= e.snapshot_ts)
               OR (e.arr_time IS NOT NULL AND p.planned_arr IS NOT NULL
                   AND e.arr_time <= e.snapshot_ts)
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


def candidates(con: duckdb.DuckDBPyConnection, t0: datetime, t1: datetime) -> tuple[int, int]:
    """``fc``: arrivals still pending at snapshot time ``t`` in ``[t0, t1)``.

    Returns ``(candidates, excluded_implausible)``; implausible predictions (FAIL-004) are
    removed from ``fc``.
    """
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE fc AS
        SELECT e.stop_key AS id, p.ride_key, e.snapshot_ts AS t, p.station, p.station_name,
               coalesce(p.train_type, 'unknown') AS train_type,
               p.category,
               p.seq, p.planned_arr AS pa, p.planned_dep AS pd,
               e.arr_time AS ca, e.dep_time AS cd,
               p.replacement_train, p.additional_stop,
               (epoch(p.planned_arr) - epoch(e.snapshot_ts)) / 60.0 AS horizon_min,
               (epoch(e.arr_time) - epoch(p.planned_arr)) / 60.0 AS db_pred_delay_min,
               CASE WHEN e.dep_time IS NOT NULL AND p.planned_dep IS NOT NULL
                    THEN (epoch(e.dep_time) - epoch(p.planned_dep)) / 60.0
               END AS db_pred_dep_delay_min
        FROM events e JOIN plan p USING (stop_key)
        WHERE e.arr_time IS NOT NULL AND p.planned_arr IS NOT NULL
          AND e.arr_time > e.snapshot_ts
          AND p.planned_arr <= e.snapshot_ts + INTERVAL {MAX_HORIZON_MIN} MINUTE
          AND e.snapshot_ts >= TIMESTAMP '{t0}' AND e.snapshot_ts < TIMESTAMP '{t1}'
          AND NOT p.arrival_canceled
        """
    )
    n = int(scalar(con, "SELECT count(*) FROM fc"))
    bad = int(
        scalar(con, f"SELECT count(*) FROM fc WHERE abs(db_pred_delay_min) >= {MAX_SHIFT_MIN}")
    )
    con.execute(f"DELETE FROM fc WHERE abs(db_pred_delay_min) >= {MAX_SHIFT_MIN}")
    return n, bad


def context(con: duckdb.DuckDBPyConnection) -> None:
    """``ride_info`` and ``station_info``: timetable facts from ``plan`` (never outcomes)."""
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE ride_info AS
        SELECT ride_key, max(seq) AS ride_len,
               min(coalesce(planned_dep, planned_arr)) AS origin_planned_dep
        FROM plan GROUP BY ride_key
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE station_info AS
        SELECT station,
               count(*) / count(DISTINCT CAST(planned_arr AS DATE)) AS station_daily_stops,
               sum((category IN ('ICE', 'IC', 'EC'))::INT)
                   / count(DISTINCT CAST(planned_arr AS DATE)) AS station_daily_long_distance
        FROM plan WHERE planned_arr IS NOT NULL GROUP BY station
        """
    )


def assemble(con: duckdb.DuckDBPyConnection) -> int:
    """``features``: one row per consistent candidate with every feature; returns its row count.

    A candidate is consistent if no stop at or after it was already observed as passed by ``t``
    (otherwise DB's "pending" prediction contradicts its own observations). The station context
    (mean predicted delay and count of pending trains at the same station and snapshot) is taken
    over consistent candidates only. Predicted delays enter the mean as whole seconds, which both
    sources resolve exactly, so the mean does not depend on row order.
    """
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE features AS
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
            -- An exact sum of whole seconds: a floating-point sum would depend on the order in
            -- which rows reach the window (FAIL-017). Equal to avg() for minute-resolution data.
            sum(CAST(round(f.db_pred_delay_min * 60) AS BIGINT))
                OVER (PARTITION BY f.station, f.t) / 60.0
                / count(*) OVER (PARTITION BY f.station, f.t) AS station_mean_db_delay_min,
            count(*) OVER (PARTITION BY f.station, f.t) AS station_pending,
            f.seq, r.ride_len, r.ride_len - f.seq AS stops_remaining,
            (epoch(f.t) - epoch(r.origin_planned_dep)) / 60.0 AS origin_elapsed_min,
            r.origin_planned_dep <= f.t AS ride_started,
            CASE WHEN f.pd IS NOT NULL THEN (epoch(f.pd) - epoch(f.pa)) / 60.0 END
                AS planned_dwell_min,
            hour(f.pa) AS hour, isodow(f.pa) AS weekday,
            si.station_daily_stops,
            f.replacement_train, f.additional_stop
        FROM f
        JOIN ride_info r ON r.ride_key = f.ride_key
        LEFT JOIN station_info si ON si.station = f.station
        WHERE f.best_seq IS NULL OR f.best_seq < f.seq
        """
    )
    return int(scalar(con, "SELECT count(*) FROM features"))


def build_features(con: duckdb.DuckDBPyConnection, t0: datetime, t1: datetime) -> FeatureCounts:
    """Run every step on the ``plan``/``events`` relations already present on ``con``."""
    observations(con)
    n, bad = candidates(con, t0, t1)
    context(con)
    kept = assemble(con)
    return FeatureCounts(
        candidates_pending_at_t=n, excluded_implausible_db_time=bad, consistent_examples=kept
    )
