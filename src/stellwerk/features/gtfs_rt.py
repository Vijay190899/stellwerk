"""Adapter: the live GTFS-RT archive plus the static gtfs.de timetable to the event schema.

The collector archives one row per rail stop-time update whose value changed (ADR-0010). This
adapter turns those rows into the same ``plan`` and ``events`` relations the piebro adapter
writes, so :mod:`stellwerk.features.compute` treats live and historical data alike:

* ``ride_key`` is ``trip_id|start_date`` (one trip on one service day); ``stop_key`` is
  ``ride_key-seq``, mirroring DB's ``<ride>-<stop index>`` ids.
* ``seq`` is the 1-based position in the static ``stop_times`` (GTFS ``stop_sequence`` starts at
  0 and may have gaps). Planned times come from the static timetable of the trip's service day,
  converted with the GTFS "noon minus 12 h" rule and truncated to the minute (some agencies
  publish seconds; DB's timetable has minutes). As in DB's timetable, the origin has no planned
  arrival and the terminus no planned departure.
* ``station`` is the EVA number of the stop's parent station if ``station_of`` maps it, else
  ``gtfs:<parent_stop_id>``.
* ``train_type`` is the letter prefix of ``route_short_name`` (``RE`` for ``RE1``); ``category``
  is the archive's own (:func:`stellwerk.categories.train_category`).
* ``arrival_canceled`` is set if the stop was ever ``SKIPPED`` or its trip ``CANCELED`` in the
  archive, which matches the history's final cancellation flag in batch use. A live server only
  knows cancellations up to now.
* Event times are the exact planned time plus the reported delay (or the reported absolute
  time), truncated to the minute, because DB's history has minute resolution. ``snapshot_ts`` is the
  feed's own timestamp in local time.

The archive stores changes only. ``snapshot_every_s`` rebuilds the full state on a grid of
snapshot times (the latest row of every stop at or before each snapshot), which is what a live
server sees when it computes features every N seconds; without it the events are the archived
change rows.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb

from stellwerk.errors import DataContractError
from stellwerk.features import schema
from stellwerk.gtfs_tables import local_time_sql

_LOCAL = "CAST(timezone('Europe/Berlin', {}) AS TIMESTAMP_NS)"


def _minute(sql: str) -> str:
    return f"CAST(date_trunc('minute', {sql}) AS TIMESTAMP_NS)"


@dataclass(frozen=True)
class AdapterCounts:
    """What the adapter kept and dropped."""

    archive_rows: int
    rows_without_static_trip: int
    rows_without_static_stop: int
    rides: int
    planned_stops: int
    events: int


def stage_archive(
    con: duckdb.DuckDBPyConnection, files: list[str], run_id: str | None = None
) -> int:
    """Load archived rows (``LIVE_SCHEMA``) into ``live_rows``; optionally one collector run."""
    where = f"WHERE run_id = '{run_id}'" if run_id else ""
    con.execute(
        f"""
        CREATE OR REPLACE TABLE live_rows AS
        SELECT poll_ts, feed_ts, trip_id, coalesce(start_date, '') AS start_date, route_id,
               route_short_name, category, trip_relationship, stop_sequence, stop_id,
               stop_relationship, arrival_delay_s, arrival_time, departure_delay_s,
               departure_time, run_id
        FROM read_parquet({files!r}, hive_partitioning = false, union_by_name = true)
        {where}
        """
    )
    return int(con.execute("SELECT count(*) FROM live_rows").fetchall()[0][0])


def create_tables(
    con: duckdb.DuckDBPyConnection,
    station_of: str | None = None,
    snapshot_every_s: int | None = None,
    check: bool = True,
) -> AdapterCounts:
    """Write ``plan`` and ``events`` from ``live_rows`` and the ``gtfs_*`` tables.

    ``station_of`` names a relation ``(gtfs_parent_stop_id, station)`` with at most one station
    per parent, e.g. the EVA side of the station map.
    """
    if station_of is not None:
        dup = con.execute(
            f"SELECT count(*) - count(DISTINCT gtfs_parent_stop_id) FROM {station_of}"
        ).fetchall()[0][0]
        if dup:
            raise DataContractError(f"{station_of} maps {dup} GTFS parents to several stations")
    station_join = (
        f"LEFT JOIN {station_of} m ON m.gtfs_parent_stop_id = g.parent_id" if station_of else ""
    )
    station_expr = (
        "coalesce(m.station, 'gtfs:' || g.parent_id)" if station_of else ("'gtfs:' || g.parent_id")
    )
    service_day = "strptime(lt.start_date, '%Y%m%d')"
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE live_trips AS
        SELECT trip_id || '|' || start_date AS ride_key, trip_id, start_date,
               any_value(route_short_name) AS route_short_name, any_value(category) AS category,
               bool_or(trip_relationship = 'REPLACEMENT') AS replacement,
               bool_or(trip_relationship = 'CANCELED') AS trip_canceled
        FROM live_rows WHERE start_date <> '' GROUP BY ALL
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE live_stop_times AS
        SELECT lt.ride_key, lt.route_short_name, lt.category, lt.replacement, lt.trip_canceled,
               st.stop_id, st.stop_sequence,
               row_number() OVER (PARTITION BY lt.ride_key ORDER BY st.stop_sequence) AS seq,
               count(*) OVER (PARTITION BY lt.ride_key) AS n_stops,
               {local_time_sql(service_day, "st.arrival_s")} AS arr_exact,
               {local_time_sql(service_day, "st.departure_s")} AS dep_exact
        FROM live_trips lt JOIN gtfs_stop_times st USING (trip_id)
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE TABLE plan AS
        WITH skipped AS (
            SELECT trip_id || '|' || start_date AS ride_key, stop_sequence
            FROM live_rows WHERE stop_relationship = 'SKIPPED' GROUP BY ALL
        )
        SELECT s.ride_key || '-' || s.seq AS stop_key, s.ride_key,
               {station_expr} AS station,
               p.stop_name AS station_name,
               nullif(regexp_extract(s.route_short_name, '^\\s*([A-Za-zÄÖÜäöü]+)', 1), '')
                   AS train_type,
               s.category,
               CAST(s.seq AS INTEGER) AS seq,
               CASE WHEN s.seq > 1 THEN {_minute("s.arr_exact")} END AS planned_arr,
               CASE WHEN s.seq < s.n_stops THEN {_minute("s.dep_exact")} END AS planned_dep,
               s.trip_canceled OR k.stop_sequence IS NOT NULL AS arrival_canceled,
               false AS additional_stop,
               s.replacement AS replacement_train
        FROM live_stop_times s
        JOIN gtfs_stops g ON g.stop_id = s.stop_id
        LEFT JOIN gtfs_stops p ON p.stop_id = g.parent_id
        LEFT JOIN skipped k ON k.ride_key = s.ride_key AND k.stop_sequence = s.stop_sequence
        {station_join}
        ORDER BY s.ride_key, s.seq
        """
    )
    feed_ts = _LOCAL.format("r.feed_ts")
    arr_abs = _LOCAL.format("r.arrival_time")
    dep_abs = _LOCAL.format("r.departure_time")
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE live_events AS
        SELECT DISTINCT ON (stop_key, snapshot_ts) stop_key, snapshot_ts, arr_time, dep_time
        FROM (
            SELECT s.ride_key || '-' || s.seq AS stop_key, {feed_ts} AS snapshot_ts, r.poll_ts,
                   CASE WHEN p.planned_arr IS NULL THEN NULL
                        WHEN r.arrival_time IS NOT NULL
                            THEN date_trunc('minute', {arr_abs})
                        WHEN r.arrival_delay_s IS NOT NULL
                            THEN date_trunc('minute', s.arr_exact
                                 + to_seconds(r.arrival_delay_s))
                   END AS arr_time,
                   CASE WHEN p.planned_dep IS NULL THEN NULL
                        WHEN r.departure_time IS NOT NULL
                            THEN date_trunc('minute', {dep_abs})
                        WHEN r.departure_delay_s IS NOT NULL
                            THEN date_trunc('minute', s.dep_exact
                                 + to_seconds(r.departure_delay_s))
                   END AS dep_time
            FROM live_rows r
            JOIN live_stop_times s
              ON s.ride_key = r.trip_id || '|' || r.start_date
             AND s.stop_sequence = r.stop_sequence
            JOIN plan p ON p.stop_key = s.ride_key || '-' || s.seq
        )
        ORDER BY stop_key, snapshot_ts, poll_ts DESC
        """
    )
    if snapshot_every_s is None:
        con.execute(
            """
            CREATE OR REPLACE TABLE events AS
            SELECT stop_key, snapshot_ts,
                   CAST(arr_time AS TIMESTAMP_NS) AS arr_time,
                   CAST(dep_time AS TIMESTAMP_NS) AS dep_time
            FROM live_events ORDER BY stop_key, snapshot_ts
            """
        )
    else:
        every = int(snapshot_every_s)
        con.execute(
            f"""
            CREATE OR REPLACE TABLE events AS
            WITH snaps AS (
                SELECT min(snapshot_ts) AS snapshot_ts FROM live_events
                GROUP BY floor(epoch(snapshot_ts) / {every})
            ),
            keys AS (SELECT stop_key, min(snapshot_ts) AS first_ts FROM live_events GROUP BY 1),
            grid AS (
                SELECT k.stop_key, s.snapshot_ts FROM keys k JOIN snaps s
                ON s.snapshot_ts >= k.first_ts
            )
            SELECT g.stop_key, g.snapshot_ts,
                   CAST(e.arr_time AS TIMESTAMP_NS) AS arr_time,
                   CAST(e.dep_time AS TIMESTAMP_NS) AS dep_time
            FROM grid g ASOF JOIN live_events e
              ON g.stop_key = e.stop_key AND g.snapshot_ts >= e.snapshot_ts
            ORDER BY g.stop_key, g.snapshot_ts
            """
        )

    def count(sql: str) -> int:
        return int(con.execute(sql).fetchall()[0][0])

    counts = AdapterCounts(
        archive_rows=count("SELECT count(*) FROM live_rows"),
        rows_without_static_trip=count(
            "SELECT count(*) FROM live_rows r ANTI JOIN gtfs_trips t USING (trip_id)"
        ),
        rows_without_static_stop=count(
            """
            SELECT count(*) FROM live_rows r SEMI JOIN gtfs_trips t USING (trip_id)
            WHERE NOT EXISTS (
                SELECT 1 FROM gtfs_stop_times st
                WHERE st.trip_id = r.trip_id AND st.stop_sequence = r.stop_sequence)
            """
        ),
        rides=count("SELECT count(DISTINCT ride_key) FROM plan"),
        planned_stops=count("SELECT count(*) FROM plan"),
        events=count("SELECT count(*) FROM events"),
    )
    if check:
        schema.check(con, ("plan", "events"))
    return counts
