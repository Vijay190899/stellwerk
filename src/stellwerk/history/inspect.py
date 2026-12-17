"""Empirical checks of the snapshot semantics the forecast reconstruction relies on (ADR-0005).

The plan assumed: change snapshots hold DB's predicted time for future stops at snapshot time;
labels come from the final actual times. Each check below either confirms or contradicts a part
of that assumption; the numbers go to ``results/INSPECT-<months>.json`` and into FAIL-002/3.
"""

from __future__ import annotations

from typing import Any

import duckdb

from stellwerk.history.tables import scalar


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description or []]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


_BUCKET = """
CASE WHEN h <= -360 THEN '<=-6h' WHEN h <= -60 THEN '-6h..-1h' WHEN h <= 0 THEN '-1h..0'
     WHEN h <= 15 THEN '0-15' WHEN h <= 30 THEN '15-30' WHEN h <= 60 THEN '30-60'
     WHEN h <= 120 THEN '60-120' WHEN h <= 360 THEN '2h-6h' ELSE '>6h' END
"""


def inspect(con: duckdb.DuckDBPyConnection, raw_change_files: list[str]) -> dict[str, Any]:
    """Run all checks against staged ``stops``/``changes`` and return a JSON-ready dict."""
    out: dict[str, Any] = {}

    # 1. Do change rows carry planned times? (They mostly do not: FAIL-002.)
    out["change_rows_raw"] = int(
        scalar(con, f"SELECT count(*) FROM read_parquet({raw_change_files!r})")
    )
    out["change_rows_with_planned_arrival_share"] = scalar(
        con,
        "SELECT avg((arrival_planned_time IS NOT NULL)::INT) "
        f"FROM read_parquet({raw_change_files!r})",
    )

    # 2. Snapshot runs: gaps > 30 min separate runs.
    out["snapshot_runs"] = _rows(
        con,
        """
        WITH t AS (SELECT DISTINCT ts FROM changes),
        g AS (SELECT ts, (date_diff('minute', lag(ts) OVER (ORDER BY ts), ts) > 30)::INT AS nr
              FROM t),
        r AS (SELECT ts, sum(coalesce(nr, 1)) OVER (ORDER BY ts) AS run FROM g),
        d AS (SELECT run, min(ts) AS s, date_diff('second', min(ts), max(ts)) / 60.0 AS dur
              FROM r GROUP BY run)
        SELECT count(*) AS runs,
               count(*) / count(DISTINCT CAST(s AS DATE)) AS runs_per_day,
               quantile_cont(dur, 0.5) AS median_run_minutes,
               max(dur) AS max_run_minutes,
               quantile_cont(gap, 0.5) AS median_gap_hours,
               max(gap) AS max_gap_hours
        FROM (SELECT *, date_diff('minute', lag(s) OVER (ORDER BY s), s) / 60.0 AS gap FROM d)
        """,
    )[0]

    # 3. Snapshots per stop.
    out["snapshots_per_stop"] = _rows(
        con,
        """
        SELECT quantile_cont(n, 0.5) AS p50, quantile_cont(n, 0.9) AS p90, avg(n) AS mean
        FROM (SELECT id, count(*) AS n FROM changes GROUP BY id)
        """,
    )[0]

    # 4. Horizon of change rows relative to snapshot time (planned arrival - ts).
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE j AS
        SELECT c.id, c.ts, c.ca, s.pa, s.fa, (epoch(s.pa) - epoch(c.ts)) / 60.0 AS h
        FROM changes c JOIN stops s USING (id)
        WHERE s.pa IS NOT NULL AND c.ca IS NOT NULL
        """
    )
    out["horizon_distribution"] = _rows(
        con, f"SELECT {_BUCKET} AS bucket, count(*) AS rows FROM j GROUP BY 1 ORDER BY min(h)"
    )
    out["future_rows_share"] = scalar(con, "SELECT avg((ca > ts)::INT) FROM j")
    out["future_rows_db_predicts_on_time_share"] = scalar(
        con, "SELECT avg((ca = pa)::INT) FROM j WHERE ca > ts"
    )
    out["stops_with_pending_forecast"] = int(
        scalar(con, "SELECT count(DISTINCT id) FROM j WHERE ca > ts")
    )
    out["stops_with_planned_arrival"] = int(
        scalar(con, "SELECT count(*) FROM stops WHERE pa IS NOT NULL")
    )

    # 5. How often does DB's prediction for a pending stop change between successive snapshots?
    out["forecast_revisions"] = _rows(
        con,
        """
        SELECT count(*) AS pairs,
               avg((ca <> prev)::INT) AS changed_share,
               avg(abs(epoch(ca) - epoch(prev)) / 60.0) AS mean_abs_change_min,
               quantile_cont(abs(epoch(ca) - epoch(prev)) / 60.0, 0.99) AS p99_abs_change_min
        FROM (SELECT id, ts, ca, lag(ca) OVER (PARTITION BY id ORDER BY ts) AS prev
              FROM j WHERE ca > ts)
        WHERE prev IS NOT NULL
        """,
    )[0]

    # 6. Coverage: share of stops planned 0-120 min after a station snapshot that the snapshot
    #    lists with a predicted time.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE snaps AS SELECT DISTINCT eva, ts FROM changes
        """
    )
    out["coverage_of_planned_future_stops"] = _rows(
        con,
        """
        WITH cov AS (
            SELECT sn.ts, p.id, (epoch(p.pa) - epoch(sn.ts)) / 60.0 AS h
            FROM snaps sn JOIN stops p
              ON p.eva = sn.eva AND p.pa > sn.ts AND p.pa <= sn.ts + INTERVAL 120 MINUTE
        )
        SELECT CASE WHEN h <= 15 THEN '0-15' WHEN h <= 30 THEN '15-30'
                    WHEN h <= 60 THEN '30-60' ELSE '60-120' END AS bucket,
               count(*) AS planned_stops,
               avg((c.ca IS NOT NULL)::INT) AS listed_with_prediction
        FROM cov LEFT JOIN changes c ON c.id = cov.id AND c.ts = cov.ts
        GROUP BY 1 ORDER BY 1
        """,
    )

    # 7. Is the "final" time an observation? Only if a snapshot was taken after it (FAIL-002).
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE lastobs AS
        SELECT id, max(ts) AS last_ts, arg_max(ca, ts) AS last_ca FROM changes GROUP BY id
        """
    )
    out["final_equals_last_snapshot_share"] = scalar(
        con,
        "SELECT avg((s.fa = l.last_ca)::INT) FROM stops s JOIN lastobs l USING (id) "
        "WHERE s.fa IS NOT NULL AND l.last_ca IS NOT NULL",
    )
    out["label_observed_share_all_stops"] = scalar(
        con,
        "SELECT avg((l.last_ts >= s.fa + INTERVAL 2 MINUTE)::INT) FROM stops s "
        "JOIN lastobs l USING (id) WHERE s.fa IS NOT NULL",
    )
    out["label_observed_share_stops_with_pending_forecast"] = scalar(
        con,
        """
        SELECT avg((l.last_ts >= s.fa + INTERVAL 2 MINUTE)::INT)
        FROM (SELECT DISTINCT id FROM j WHERE ca > ts) f
        JOIN stops s USING (id) JOIN lastobs l USING (id) WHERE s.fa IS NOT NULL
        """,
    )
    # Selection check: does observability depend on DB's predicted delay (known at t)?
    out["label_observed_by_db_predicted_delay"] = _rows(
        con,
        """
        WITH f AS (
            SELECT j.id, (epoch(j.ca) - epoch(j.pa)) / 60.0 AS pred,
                   (l.last_ts >= j.fa + INTERVAL 2 MINUTE) AS observed
            FROM j JOIN lastobs l USING (id) WHERE j.ca > j.ts AND j.fa IS NOT NULL
        )
        SELECT CASE WHEN pred < 1 THEN 'a: <1' WHEN pred < 6 THEN 'b: 1-5'
                    WHEN pred < 16 THEN 'c: 6-15' WHEN pred < 31 THEN 'd: 16-30'
                    ELSE 'e: >30' END AS db_predicted_delay_min,
               count(*) AS rows, avg(observed::INT) AS observed_share
        FROM f GROUP BY 1 ORDER BY 1
        """,
    )

    # 8. Ride identifiers: train_line_ride_id is not unique per day (FAIL-003).
    out["ride_ids"] = _rows(
        con,
        """
        SELECT count(DISTINCT split_part(ride_key, '-', -2)) AS dummy,
               count(DISTINCT regexp_replace(ride_key, '-[0-9]{10}$', '')) AS train_line_ride_ids,
               count(DISTINCT ride_key) AS ride_days
        FROM stops
        """,
    )[0]
    out["ride_ids"].pop("dummy", None)
    return out
