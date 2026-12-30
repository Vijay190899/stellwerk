"""Load the static gtfs.de rail feeds into DuckDB tables.

The collector only needs a ``trip_id -> route`` index (:mod:`stellwerk.collector.static_gtfs`).
Features and the station and ride mappings also need stops, stop times and service calendars.
This module reads them straight from the zips (no extraction) with every column as text, then
types them in SQL, so GTFS times past midnight (``25:10:00``) survive.

Tables written (``feed`` is the zip's stem, e.g. ``rv_free``). Stop and trip ids are shared
across the two rail feeds (a stop in both has identical rows), but route and service ids are not:
``fv_free`` route ``29`` and ``rv_free`` route ``29`` are different routes. Routes and calendars
are therefore keyed by ``(feed, id)``.

``gtfs_stops``           stop_id, stop_name, parent_id (the stop itself if it has no parent),
                         lat, lon, location_type
``gtfs_routes``          feed, route_id, route_short_name, route_type, agency_id
``gtfs_trips``           trip_id, feed, route_id, service_id
``gtfs_stop_times``      trip_id, stop_id, stop_sequence, arrival_s, departure_s, pickup_type,
                         drop_off_type (``*_s``: seconds from the service day's "noon minus 12 h")
``gtfs_calendar``        feed, service_id, start_date, end_date, mon ... sun
``gtfs_calendar_dates``  feed, service_id, date, exception_type
"""

from __future__ import annotations

import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Final

import duckdb
import pyarrow as pa
import pyarrow.csv as pacsv

from stellwerk.errors import SchemaDriftError

FILES: Final[dict[str, set[str]]] = {
    "stops.txt": {"stop_id", "stop_name", "parent_station", "stop_lat", "stop_lon"},
    "routes.txt": {"route_id", "route_short_name", "route_type", "agency_id"},
    "trips.txt": {"route_id", "service_id", "trip_id"},
    "stop_times.txt": {"trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"},
    "calendar.txt": {
        "service_id",
        "start_date",
        "end_date",
        *("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
    },
    "calendar_dates.txt": {"service_id", "date", "exception_type"},
}
RAIL_ROUTE_TYPES: Final = (2, *range(100, 118))


def _read(zf: zipfile.ZipFile, name: str) -> pa.Table:
    try:
        raw = zf.open(name)
    except KeyError as exc:
        raise SchemaDriftError(f"{name} missing from static GTFS {zf.filename}") from exc
    with raw:
        header = raw.readline().decode("utf-8-sig").strip().split(",")
    columns = [c.strip().strip('"') for c in header]
    missing = FILES[name] - set(columns)
    if missing:
        raise SchemaDriftError(f"{name} lacks columns {sorted(missing)}")
    with zf.open(name) as fh:
        return pacsv.read_csv(
            fh,
            read_options=pacsv.ReadOptions(encoding="utf8"),
            convert_options=pacsv.ConvertOptions(
                column_types=dict.fromkeys(columns, pa.string()),
                strings_can_be_null=False,
            ),
        )


def _seconds(col: str) -> str:
    """SQL for ``HH:MM:SS`` (HH may exceed 23) as seconds; NULL for an empty field."""
    return (
        f"CASE WHEN {col} = '' THEN NULL ELSE "
        f"CAST(split_part({col}, ':', 1) AS INTEGER) * 3600 "
        f"+ CAST(split_part({col}, ':', 2) AS INTEGER) * 60 "
        f"+ CAST(split_part({col}, ':', 3) AS INTEGER) END"
    )


def load(con: duckdb.DuckDBPyConnection, zips: Iterable[Path]) -> dict[str, int]:
    """Create the ``gtfs_*`` tables from the given zips and return their row counts."""
    parts: dict[str, list[pa.Table]] = {name: [] for name in FILES}
    for path in sorted(zips):
        with zipfile.ZipFile(path) as zf:
            for name in FILES:
                table = _read(zf, name)
                table = table.select(sorted(FILES[name] | _extra(name, table)))
                feed = pa.array([path.stem] * table.num_rows, pa.string())
                parts[name].append(table.append_column("feed", feed))
    for name, tables in parts.items():
        merged = pa.concat_tables(tables, promote_options="permissive")
        con.register(f"_raw_{name.removesuffix('.txt')}", merged)
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_stops AS
        SELECT DISTINCT ON (stop_id)
               stop_id, stop_name,
               CASE WHEN parent_station = '' THEN stop_id ELSE parent_station END AS parent_id,
               CAST(stop_lat AS DOUBLE) AS lat, CAST(stop_lon AS DOUBLE) AS lon,
               coalesce(TRY_CAST(nullif(location_type, '') AS INTEGER), 0) AS location_type
        FROM _raw_stops ORDER BY stop_id, feed
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_routes AS
        SELECT DISTINCT ON (feed, route_id) feed, route_id, route_short_name,
               TRY_CAST(route_type AS INTEGER) AS route_type, agency_id
        FROM _raw_routes ORDER BY feed, route_id
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_trips AS
        SELECT DISTINCT ON (trip_id) trip_id, feed, route_id, service_id
        FROM _raw_trips ORDER BY trip_id, feed
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE TABLE gtfs_stop_times AS
        SELECT DISTINCT ON (trip_id, CAST(stop_sequence AS INTEGER))
               trip_id, stop_id, CAST(stop_sequence AS INTEGER) AS stop_sequence,
               {_seconds("arrival_time")} AS arrival_s,
               {_seconds("departure_time")} AS departure_s,
               coalesce(TRY_CAST(nullif(pickup_type, '') AS INTEGER), 0) AS pickup_type,
               coalesce(TRY_CAST(nullif(drop_off_type, '') AS INTEGER), 0) AS drop_off_type
        FROM _raw_stop_times ORDER BY trip_id, CAST(stop_sequence AS INTEGER), feed
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_calendar AS
        SELECT DISTINCT ON (feed, service_id) feed, service_id,
               strptime(start_date, '%Y%m%d')::DATE AS start_date,
               strptime(end_date, '%Y%m%d')::DATE AS end_date,
               monday = '1' AS mon, tuesday = '1' AS tue, wednesday = '1' AS wed,
               thursday = '1' AS thu, friday = '1' AS fri, saturday = '1' AS sat,
               sunday = '1' AS sun
        FROM _raw_calendar ORDER BY feed, service_id
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE gtfs_calendar_dates AS
        SELECT DISTINCT feed, service_id, strptime(date, '%Y%m%d')::DATE AS date,
               CAST(exception_type AS INTEGER) AS exception_type
        FROM _raw_calendar_dates
        """
    )
    for name in FILES:
        con.unregister(f"_raw_{name.removesuffix('.txt')}")
    return {
        t: int(con.execute(f"SELECT count(*) FROM {t}").fetchall()[0][0])
        for t in ("gtfs_stops", "gtfs_routes", "gtfs_trips", "gtfs_stop_times")
    }


def _extra(name: str, table: pa.Table) -> set[str]:
    """Optional columns kept when present."""
    optional = {
        "stops.txt": {"location_type"},
        "stop_times.txt": {"pickup_type", "drop_off_type"},
    }.get(name, set())
    return optional & set(table.column_names)


def active_services(day: str) -> str:
    """SQL subquery: ``(feed, service_id)`` pairs running on ``day`` (``YYYY-MM-DD``).

    A service runs if its calendar covers the day and weekday and no exception removes it, or if
    an exception adds it.
    """
    return f"""
        (SELECT feed, service_id FROM gtfs_calendar
         WHERE DATE '{day}' BETWEEN start_date AND end_date
           AND CASE isodow(DATE '{day}') WHEN 1 THEN mon WHEN 2 THEN tue WHEN 3 THEN wed
               WHEN 4 THEN thu WHEN 5 THEN fri WHEN 6 THEN sat ELSE sun END
         EXCEPT SELECT feed, service_id FROM gtfs_calendar_dates
         WHERE date = DATE '{day}' AND exception_type = 2
         UNION SELECT feed, service_id FROM gtfs_calendar_dates
         WHERE date = DATE '{day}' AND exception_type = 1)
    """


def local_time_sql(service_date: str, seconds: str) -> str:
    """SQL for a GTFS stop time as a naive Europe/Berlin ``TIMESTAMP_NS``.

    GTFS measures times from "noon minus 12 h" of the service day in local time, which differs
    from midnight on the two daylight-saving change days; this follows the definition exactly.
    """
    noon = f"timezone('Europe/Berlin', CAST({service_date} AS TIMESTAMP) + INTERVAL 12 HOUR)"
    instant = f"({noon} - INTERVAL 12 HOUR + to_seconds({seconds}))"
    return f"CAST(timezone('Europe/Berlin', {instant}) AS TIMESTAMP_NS)"


def id_overlap(zips: Iterable[Path]) -> dict[str, dict[str, int]]:
    """For each file, ids shared by several feeds and how many of them differ in content.

    The check behind FAIL-021: stop ids are shared with identical rows, route and service ids
    are reused for different things.
    """
    keys = {"stops.txt": "stop_id", "routes.txt": "route_id", "calendar.txt": "service_id",
            "trips.txt": "trip_id"}  # fmt: skip
    out: dict[str, dict[str, int]] = {}
    for name, key in keys.items():
        seen: dict[str, dict[str, str]] = {}
        shared: set[str] = set()
        differ: set[str] = set()
        for path in sorted(zips):
            with zipfile.ZipFile(path) as zf:
                rows = _read(zf, name).to_pylist()
            for row in rows:
                first = seen.setdefault(row[key], row)
                if first is not row:
                    shared.add(row[key])
                    if first != row:
                        differ.add(row[key])
        out[name.removesuffix(".txt")] = {"ids": len(seen), "shared": len(shared),
                                          "shared_and_different": len(differ)}  # fmt: skip
    return out
