"""Ride mapping: DB rides to gtfs.de trips (ADR-0012 decision 2 as amended, EXP-006).

The free gtfs.de feeds carry no train numbers (FAIL-020). A DB ride and a gtfs.de trip are
matched on (train category, origin station, first planned departure ± 2 min): the origin through
the station map, the departure in local time. Each side takes its nearest candidate in time;
a pair is kept only if the choice is mutual, and a tie leaves both unmatched.

The check uses what the key does not: the later stops. A DB stop after the origin at a mapped
station agrees if the trip calls at that station within ±1 min of DB's planned arrival or
departure there.

Needs ``db_calls`` and ``gtfs_calls`` (:mod:`stellwerk.mapping.timetable`) and a relation
``eva_cluster(eva, cluster)`` with the station map.
"""

from __future__ import annotations

from typing import Final

import duckdb

MAX_DEPARTURE_GAP_MIN: Final = 2
STOP_TOLERANCE_MIN: Final = 1
CONFIRMED_AT: Final = 0.8
REFUTED_BELOW: Final = 0.5
MIN_COMPARABLE: Final = 2


def keys(con: duckdb.DuckDBPyConnection) -> None:
    """``db_rides`` and ``gtfs_trips_day``: one row per ride or trip with its key, if any."""
    con.execute(
        """
        CREATE OR REPLACE TABLE db_rides AS
        SELECT d.ride_key, any_value(d.category) AS category,
               any_value(d.train_number) AS train_number,
               any_value(d.category_label) AS category_label,
               max(CASE WHEN d.idx = 1 THEN d.eva END) AS origin_eva,
               max(CASE WHEN d.idx = 1 THEN d.pd END) AS first_dep,
               max(CASE WHEN d.idx = 1 THEN m.cluster END) AS origin_cluster,
               count(*) AS calls
        FROM db_calls d LEFT JOIN eva_cluster m USING (eva)
        GROUP BY d.ride_key
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_trips_day AS
        SELECT trip_id, service_date, any_value(category) AS category,
               max(CASE WHEN seq = 1 THEN cluster END) AS origin_cluster,
               max(CASE WHEN seq = 1 THEN dep END) AS first_dep,
               count(*) AS calls
        FROM gtfs_calls GROUP BY trip_id, service_date
        HAVING max(CASE WHEN seq = 1 THEN dep END) IS NOT NULL
        """
    )


def match(con: duckdb.DuckDBPyConnection) -> None:
    """``ride_matches(ride_key, trip_id, service_date, gap_min)``: mutual nearest candidates.

    Also ``ride_status(ride_key, status)``: ``matched``, ``ambiguous``, ``no candidate`` or
    ``no key`` (origin stop missing from DB's plan, or origin station unmapped).
    """
    con.execute(
        f"""
        CREATE OR REPLACE TABLE ride_candidates AS
        SELECT r.ride_key, t.trip_id, t.service_date,
               abs(epoch(t.first_dep) - epoch(r.first_dep)) / 60.0 AS gap_min
        FROM db_rides r JOIN gtfs_trips_day t
          ON t.category = r.category AND t.origin_cluster = r.origin_cluster
         AND abs(epoch(t.first_dep) - epoch(r.first_dep)) <= {MAX_DEPARTURE_GAP_MIN * 60}
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE ride_matches AS
        WITH best_r AS (
            SELECT ride_key, min(gap_min) AS g FROM ride_candidates GROUP BY 1
        ), pick_r AS (
            SELECT c.* FROM ride_candidates c JOIN best_r b
              ON b.ride_key = c.ride_key AND b.g = c.gap_min
            QUALIFY count(*) OVER (PARTITION BY c.ride_key) = 1
        ), best_t AS (
            SELECT trip_id, service_date, min(gap_min) AS g FROM ride_candidates GROUP BY 1, 2
        ), pick_t AS (
            SELECT c.* FROM ride_candidates c JOIN best_t b
              ON b.trip_id = c.trip_id AND b.service_date = c.service_date AND b.g = c.gap_min
            QUALIFY count(*) OVER (PARTITION BY c.trip_id, c.service_date) = 1
        )
        SELECT r.ride_key, r.trip_id, r.service_date, r.gap_min
        FROM pick_r r JOIN pick_t t
          ON t.ride_key = r.ride_key AND t.trip_id = r.trip_id
         AND t.service_date = r.service_date
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE ride_status AS
        SELECT r.ride_key, r.category,
               CASE WHEN r.first_dep IS NULL THEN 'no key: origin not in plan'
                    WHEN r.origin_cluster IS NULL THEN 'no key: origin unmapped'
                    WHEN m.ride_key IS NOT NULL THEN 'matched'
                    WHEN c.ride_key IS NOT NULL THEN 'ambiguous'
                    ELSE 'no candidate' END AS status
        FROM db_rides r
        LEFT JOIN ride_matches m USING (ride_key)
        LEFT JOIN (SELECT DISTINCT ride_key FROM ride_candidates) c USING (ride_key)
        """
    )


def check(con: duckdb.DuckDBPyConnection) -> None:
    """``ride_check``: per matched pair, comparable later stops, agreeing ones and a verdict."""
    tol = STOP_TOLERANCE_MIN * 60
    con.execute(
        f"""
        CREATE OR REPLACE TABLE ride_check AS
        WITH later AS (
            SELECT m.ride_key, m.trip_id, m.service_date, d.stop_id, d.pa, d.pd, e.cluster
            FROM ride_matches m
            JOIN db_calls d ON d.ride_key = m.ride_key AND d.idx > 1
            JOIN eva_cluster e ON e.eva = d.eva
        ), hits AS (
            SELECT l.ride_key, l.stop_id,
                   bool_or(
                       (l.pa IS NOT NULL AND g.arr IS NOT NULL
                        AND abs(epoch(g.arr) - epoch(l.pa)) <= {tol})
                    OR (l.pa IS NOT NULL AND g.dep IS NOT NULL
                        AND abs(epoch(g.dep) - epoch(l.pa)) <= {tol})
                    OR (l.pd IS NOT NULL AND g.dep IS NOT NULL
                        AND abs(epoch(g.dep) - epoch(l.pd)) <= {tol})
                    OR (l.pd IS NOT NULL AND g.arr IS NOT NULL
                        AND abs(epoch(g.arr) - epoch(l.pd)) <= {tol})
                   ) AS agrees
            FROM later l LEFT JOIN gtfs_calls g
              ON g.trip_id = l.trip_id AND g.service_date = l.service_date
             AND g.cluster = l.cluster
            GROUP BY l.ride_key, l.stop_id
        )
        SELECT m.ride_key, m.trip_id, m.service_date, m.gap_min,
               count(h.stop_id) AS comparable,
               coalesce(sum(coalesce(h.agrees, false)::INT), 0) AS agreeing
        FROM ride_matches m LEFT JOIN hits h USING (ride_key)
        GROUP BY ALL
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE TABLE ride_check AS
        SELECT *,
               CASE WHEN comparable < {MIN_COMPARABLE} THEN 'unchecked'
                    WHEN agreeing >= {CONFIRMED_AT} * comparable THEN 'confirmed'
                    WHEN agreeing < {REFUTED_BELOW} * comparable THEN 'refuted'
                    ELSE 'unclear' END AS verdict
        FROM ride_check
        """
    )


def coupled(con: duckdb.DuckDBPyConnection) -> int:
    """Matched rides that share origin, category, departure (± 2 min) and later stops with
    another DB ride: coupled portions the key and the check cannot tell apart."""
    rows = con.execute(
        f"""
        WITH m AS (SELECT r.* FROM db_rides r JOIN ride_matches USING (ride_key)),
        twins AS (
            SELECT m.ride_key AS a, o.ride_key AS b
            FROM m JOIN db_rides o
              ON o.ride_key <> m.ride_key AND o.category = m.category
             AND o.origin_eva = m.origin_eva
             AND abs(epoch(o.first_dep) - epoch(m.first_dep)) <= {MAX_DEPARTURE_GAP_MIN * 60}
        ),
        later AS (SELECT ride_key, eva, minute FROM db_calls WHERE idx > 1)
        SELECT count(DISTINCT t.a) FROM twins t
        WHERE (SELECT count(*) FROM later x JOIN later y
                 ON y.ride_key = t.b AND y.eva = x.eva AND y.minute = x.minute
               WHERE x.ride_key = t.a)
              >= {CONFIRMED_AT} * (SELECT count(*) FROM later x WHERE x.ride_key = t.a)
          AND (SELECT count(*) FROM later x WHERE x.ride_key = t.a) > 0
        """
    ).fetchall()
    return int(rows[0][0])
