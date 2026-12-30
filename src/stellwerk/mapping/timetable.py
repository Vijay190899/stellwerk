"""Timetable calls of one day from DB's plan and from the gtfs.de timetable, for the checks.

The station map is built from names and coordinates; the checks of EXP-005 and EXP-006 use
timetables only. A *call* is one train at one station: its planned departure, or its planned
arrival where it has no departure, as a local minute.

Tables written (``day`` is the service day checked, local time):

``db_calls``     eva, ride_key, idx, category, minute, pa, pd
                 from DB's plan, without replacement buses and trams (``Bus``, ``STR``)
``gtfs_calls``   cluster, trip_id, service_date, seq, category, minute, arr, dep
                 from trips running on ``day - 1`` or ``day`` (past-midnight times included)

Both keep calls between 02:00 on ``day`` and midnight: piebro's plan requests cover hours 02-23.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Final

import duckdb
import pyarrow as pa

from stellwerk.gtfs_tables import active_services, local_time_sql

ROAD_AND_TRAM: Final = ("bus", "str")
FIRST_HOUR: Final = 2


def window(day: date) -> tuple[str, str]:
    """SQL timestamp literals of the checked window: 02:00 on ``day`` to midnight."""
    start = f"TIMESTAMP '{day} {FIRST_HOUR:02d}:00:00'"
    end = f"TIMESTAMP '{day + timedelta(days=1)} 00:00:00'"
    return start, end


def db_calls(con: duckdb.DuckDBPyConnection, plan_file: str, day: date) -> int:
    """Create ``db_calls`` from a parsed plan file; return its row count."""
    start, end = window(day)
    con.execute(
        f"""
        CREATE OR REPLACE TABLE db_calls AS
        SELECT eva, ride_key, idx, stop_id,
               coalesce(nullif(train_category(category_label), 'other'),
                        train_category(line), 'other') AS category,
               category_label, train_number,
               date_trunc('minute', coalesce(pd, pa)) AS minute, pa, pd
        FROM read_parquet('{plan_file}')
        WHERE lower(coalesce(category_label, '')) NOT IN {ROAD_AND_TRAM}
          AND coalesce(pd, pa) >= {start} AND coalesce(pd, pa) < {end}
        """
    )
    return int(con.execute("SELECT count(*) FROM db_calls").fetchall()[0][0])


def gtfs_calls(con: duckdb.DuckDBPyConnection, day: date, clusters: pa.Table) -> int:
    """Create ``gtfs_calls`` (needs the ``gtfs_*`` tables); ``clusters``: stop_id -> cluster."""
    start, end = window(day)
    con.register("_clusters", clusters)
    parts = []
    for service in (day - timedelta(days=1), day):
        sd = f"DATE '{service}'"
        parts.append(
            f"""
            SELECT c.cluster, st.trip_id, {sd} AS service_date, st.stop_sequence,
                   train_category(r.route_short_name) AS category,
                   {local_time_sql(sd, "st.arrival_s")} AS arr_exact,
                   {local_time_sql(sd, "st.departure_s")} AS dep_exact
            FROM gtfs_stop_times st
            JOIN gtfs_trips t USING (trip_id)
            JOIN gtfs_routes r ON r.feed = t.feed AND r.route_id = t.route_id
            JOIN _clusters c ON c.stop_id = st.stop_id
            WHERE (t.feed, t.service_id) IN {active_services(str(service))}
            """
        )
    con.execute(
        f"""
        CREATE OR REPLACE TABLE gtfs_calls AS
        SELECT cluster, trip_id, service_date, category,
               row_number() OVER (PARTITION BY trip_id, service_date ORDER BY stop_sequence)
                   AS seq,
               count(*) OVER (PARTITION BY trip_id, service_date) AS n_stops,
               date_trunc('minute', arr_exact) AS arr, date_trunc('minute', dep_exact) AS dep
        FROM ({" UNION ALL ".join(parts)})
        """
    )
    # A call's minute: departure, or arrival at the terminus (GTFS sets both everywhere).
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_calls AS
        SELECT *, CASE WHEN seq < n_stops THEN dep ELSE arr END AS minute FROM gtfs_calls
        """
    )
    con.execute(
        f"""
        DELETE FROM gtfs_calls WHERE NOT (minute >= {start} AND minute < {end})
        """
    )
    con.unregister("_clusters")
    return int(con.execute("SELECT count(*) FROM gtfs_calls").fetchall()[0][0])


def agreement(con: duckdb.DuckDBPyConnection, pairs: pa.Table) -> pa.Table:
    """Agreement of ``(eva, cluster)`` pairs: share of DB's calls the timetable has there too.

    Calls are matched as multisets of minutes: ``sum over minutes of min(n_db, n_gtfs)`` divided
    by the number of DB calls at the EVA.
    """
    con.register("_pairs", pairs)
    out = con.execute(
        """
        WITH d AS (SELECT eva, minute, count(*) AS n FROM db_calls GROUP BY ALL),
             g AS (SELECT cluster, minute, count(*) AS n FROM gtfs_calls
                   WHERE minute IS NOT NULL GROUP BY ALL),
             tot AS (SELECT eva, sum(n) AS n_db FROM d GROUP BY eva),
             hit AS (
                SELECT p.eva, p.cluster, sum(least(d.n, g.n)) AS n_match
                FROM _pairs p JOIN d ON d.eva = p.eva
                JOIN g ON g.cluster = p.cluster AND g.minute = d.minute
                GROUP BY ALL
             )
        SELECT p.eva, p.cluster, coalesce(t.n_db, 0) AS n_db,
               coalesce(h.n_match, 0) AS n_match,
               CASE WHEN t.n_db > 0 THEN coalesce(h.n_match, 0) / t.n_db END AS agreement
        FROM _pairs p LEFT JOIN tot t USING (eva)
        LEFT JOIN hit h ON h.eva = p.eva AND h.cluster = p.cluster
        ORDER BY p.eva, p.cluster
        """
    ).to_arrow_table()
    con.unregister("_pairs")
    return out


def min_n_for_bound(bound: float, z: float = 1.959964) -> int:
    """Smallest *n* for which *n* out of *n* has a Wilson lower bound of at least ``bound``.

    Below it, a condition on the bound cannot pass even when every case is right (FAIL-023).
    """
    return math.ceil(bound * z * z / (1 - bound))


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    """95 % Wilson score interval for a proportion ``k / n``; ``None`` without observations."""
    if n == 0:
        return (None, None)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))
