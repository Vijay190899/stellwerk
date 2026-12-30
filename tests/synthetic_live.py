"""A tiny static gtfs.de-style timetable and a live archive for the GTFS-RT adapter tests.

Static feeds (``fv_free.zip`` and ``rv_free.zip``) reuse route id ``r1`` and service id ``s1``
for different things, as the real feeds do. Stops: parents ``P1`` (Aheim Hbf, children ``P1a``,
``P1b``), ``P2`` (Bdorf, child ``P2a``), ``P4`` (Dburg, child ``P4a``) and ``P3`` (Cstadt, no
parent).

Trips (service day 2026-12-17 unless noted):

``T1`` ICE 23 (fv): P1a 23:50 -> P2a 24:20:30 -> P3 24:55 -> P4a 25:30, stop_sequence 0, 1, 3, 4
    (times past midnight, a planned time with seconds, a gap in the sequence numbers).
``T3`` S6 (rv): P4a 23:30 -> P2a 24:20 -> P1a 24:40, stop_sequence 1, 2, 3: pending at Bdorf at
    the same time as T1, so the station context sees two trains.
``T2`` RE1 (rv): P3 08:00 -> P4a 08:20 -> P1b 08:45 on 2026-12-18: beyond the 4 h horizon.
``T5`` RB90 (rv) on 2026-10-25, the day daylight saving time ends: P3 01:30 -> P1a 02:30. GTFS
    measures from "noon minus 12 h", which is 01:00 local time on that day.

The archive has two polls (22:40 and 23:30 UTC on 2026-12-17) plus rows that must be dropped: a
trip missing from the static feed, a stop sequence missing from it and a row without start date.
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from stellwerk.collector.records import LIVE_SCHEMA

AGENCY = "agency_id,agency_name,agency_url,agency_timezone\na,X,https://x.de,Europe/Berlin\n"
FEEDS: dict[str, dict[str, str]] = {
    "fv_free": {
        "stops.txt": "stop_name,parent_station,stop_id,stop_lat,stop_lon,location_type\n"
        "Aheim Hbf,,P1,50.0,8.0,1\n"
        "Aheim Hbf,P1,P1a,50.0,8.0,\n"
        "Bdorf,,P2,50.1,8.1,1\n"
        "Bdorf,P2,P2a,50.1,8.1,\n"
        "Cstadt,,P3,50.2,8.2,\n"
        "Dburg,,P4,50.3,8.3,1\n"
        "Dburg,P4,P4a,50.3,8.3,\n",
        "routes.txt": "route_long_name,route_short_name,agency_id,route_type,route_id\n"
        ",ICE 23,a,2,r1\n",
        "trips.txt": "route_id,service_id,trip_id\nr1,s1,T1\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence,"
        "pickup_type,drop_off_type\n"
        "T1,23:50:00,23:50:00,P1a,0,,1\n"
        "T1,24:20:30,24:22:00,P2a,1,,\n"
        "T1,24:55:00,24:56:00,P3,3,,\n"
        "T1,25:30:00,25:30:00,P4a,4,1,\n",
        "calendar.txt": "monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date,service_id\n1,1,1,1,1,1,1,20261201,20261231,s1\n",
        "calendar_dates.txt": "service_id,date,exception_type\ns1,20261224,2\n",
    },
    "rv_free": {
        "stops.txt": "stop_name,parent_station,stop_id,stop_lat,stop_lon,location_type\n"
        "Aheim Hbf,,P1,50.0,8.0,1\n"
        "Aheim Hbf,P1,P1a,50.0,8.0,\n"
        "Aheim Hbf,P1,P1b,50.0,8.0,\n"
        "Bdorf,,P2,50.1,8.1,1\n"
        "Bdorf,P2,P2a,50.1,8.1,\n"
        "Cstadt,,P3,50.2,8.2,\n"
        "Dburg,,P4,50.3,8.3,1\n"
        "Dburg,P4,P4a,50.3,8.3,\n",
        "routes.txt": "route_long_name,route_short_name,agency_id,route_type,route_id\n"
        ",RE1,a,2,r1\n,S6,a,109,r2\n,RB90,a,2,r3\n",
        "trips.txt": "route_id,service_id,trip_id\nr1,s1,T2\nr2,s1,T3\nr3,s2,T5\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence,"
        "pickup_type,drop_off_type\n"
        "T2,08:00:00,08:00:00,P3,0,,1\n"
        "T2,08:20:00,08:21:00,P4a,1,,\n"
        "T2,08:45:00,08:45:00,P1b,2,1,\n"
        "T3,23:30:00,23:30:00,P4a,1,,1\n"
        "T3,24:20:00,24:21:00,P2a,2,,\n"
        "T3,24:40:00,24:40:00,P1a,3,1,\n"
        "T5,01:30:00,01:30:00,P3,0,,1\n"
        "T5,02:30:00,02:30:00,P1a,1,1,\n",
        "calendar.txt": "monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date,service_id\n1,1,1,1,1,0,0,20261201,20261231,s1\n"
        "0,0,0,0,0,0,1,20261001,20261031,s2\n",
        "calendar_dates.txt": "service_id,date,exception_type\ns1,20261219,1\n",
    },
}


def write_static(root: Path) -> list[Path]:
    """Write both zips under ``root`` and return their paths."""
    root.mkdir(parents=True, exist_ok=True)
    paths = []
    for feed, files in FEEDS.items():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("agency.txt", AGENCY)
            for name, text in files.items():
                zf.writestr(name, text)
        path = root / f"{feed}.zip"
        path.write_bytes(buf.getvalue())
        paths.append(path)
    return paths


def _utc(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def _row(
    poll: str,
    trip: str,
    seq: int,
    stop: str,
    start_date: str = "20261217",
    route: str = "ICE 23",
    category: str = "ICE",
    arr: int | None = None,
    dep: int | None = None,
    arr_abs: str | None = None,
    stop_rel: str = "SCHEDULED",
    trip_rel: str = "SCHEDULED",
) -> dict[str, Any]:
    return {
        "poll_ts": _utc(poll),
        "feed_ts": _utc(poll),
        "trip_id": trip,
        "start_date": start_date,
        "route_id": "r",
        "route_short_name": route,
        "category": category,
        "trip_relationship": trip_rel,
        "stop_sequence": seq,
        "stop_id": stop,
        "stop_relationship": stop_rel,
        "arrival_delay_s": arr,
        "arrival_time": _utc(arr_abs) if arr_abs else None,
        "departure_delay_s": dep,
        "departure_time": None,
        "static_feed_version": "test",
        "run_id": "run-1",
    }


def rows() -> list[dict[str, Any]]:
    p1, p2 = "2026-12-17 22:40:00", "2026-12-17 23:30:00"
    return [
        _row(p1, "T1", 0, "P1a", dep=120),
        _row(p1, "T1", 1, "P2a", arr=150, dep=150),
        _row(p1, "T1", 3, "P3", arr=90, dep=90),
        _row(p1, "T1", 4, "P4a", arr=60),
        _row(p1, "T3", 1, "P4a", dep=60, route="S6", category="S"),
        _row(p1, "T3", 2, "P2a", arr=30, dep=30, route="S6", category="S"),
        _row(p1, "T3", 3, "P1a", arr_abs="2026-12-17 23:41:10", route="S6", category="S"),
        _row(p1, "T2", 0, "P3", start_date="20261218", route="RE1", category="RE", dep=0),
        _row(p1, "T2", 1, "P4a", start_date="20261218", route="RE1", category="RE", arr=0),
        _row(p2, "T1", 1, "P2a", arr=200, dep=210),
        _row(p2, "T1", 3, "P3", arr=200, dep=200),
        _row(p2, "T1", 4, "P4a", stop_rel="SKIPPED"),
        _row(p2, "T3", 2, "P2a", arr=-20, dep=40, trip_rel="REPLACEMENT", route="S6", category="S"),
        _row(p2, "T9", 1, "P2a", arr=0),  # not in the static feed
        _row(p2, "T1", 7, "P2a", arr=0),  # stop sequence not in the static feed
        _row(p2, "T1", 1, "P2a", start_date="", arr=0),  # no service day
    ]


def write_archive(root: Path) -> Path:
    """Write the archive in the collector's layout and return its root."""
    path = root / "stop_time_updates" / "date=2026-12-17" / "hour=22" / "part-1.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows(), schema=LIVE_SCHEMA), path)
    return root / "stop_time_updates"
