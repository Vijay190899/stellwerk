"""Flatten GTFS-RT trip updates into one row per rail ``StopTimeUpdate`` and validate them.

The row contract (``LIVE_SCHEMA``) is what lands in Parquet. Rows that break the contract are
dropped and counted by reason; if more than ``max_invalid_share`` of a feed's rail rows break it
the whole feed is rejected as schema drift rather than silently thinned out.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

import pyarrow as pa

from stellwerk.collector.static_gtfs import RailTripIndex
from stellwerk.errors import DataContractError

# A train more than a day late or more than an hour early is not a forecast, it is an error.
MAX_DELAY_S: Final = 24 * 3600
MIN_DELAY_S: Final = -3600

LIVE_SCHEMA: Final = pa.schema(
    [
        pa.field("poll_ts", pa.timestamp("ms", tz="UTC"), nullable=False),
        pa.field("feed_ts", pa.timestamp("ms", tz="UTC"), nullable=False),
        pa.field("trip_id", pa.string(), nullable=False),
        pa.field("start_date", pa.string()),
        pa.field("route_id", pa.string(), nullable=False),
        pa.field("route_short_name", pa.string(), nullable=False),
        pa.field("category", pa.string(), nullable=False),
        pa.field("trip_relationship", pa.string(), nullable=False),
        pa.field("stop_sequence", pa.int32()),
        pa.field("stop_id", pa.string()),
        pa.field("stop_relationship", pa.string(), nullable=False),
        pa.field("arrival_delay_s", pa.int32()),
        pa.field("arrival_time", pa.timestamp("ms", tz="UTC")),
        pa.field("departure_delay_s", pa.int32()),
        pa.field("departure_time", pa.timestamp("ms", tz="UTC")),
        pa.field("static_feed_version", pa.string(), nullable=False),
        pa.field("run_id", pa.string(), nullable=False),
    ]
)

_TRIP_REL: Final = {0: "SCHEDULED", 1: "ADDED", 2: "UNSCHEDULED", 3: "CANCELED", 5: "REPLACEMENT"}
_STOP_REL: Final = {0: "SCHEDULED", 1: "SKIPPED", 2: "NO_DATA", 3: "UNSCHEDULED"}

Key = tuple[str, str, str]
Value = tuple[object, ...]


@dataclass
class FlattenStats:
    """Counts for one feed: what was seen, kept and dropped (and why)."""

    trip_updates: int = 0
    rail_trip_updates: int = 0
    unmatched_trip_updates: int = 0
    stop_time_updates: int = 0
    alerts: int = 0
    invalid: Counter[str] = field(default_factory=Counter)


def _event(stu: Any, name: str) -> tuple[int | None, int | None]:
    if not stu.HasField(name):
        return None, None
    ev = getattr(stu, name)
    delay = int(ev.delay) if ev.HasField("delay") else None
    when = int(ev.time) if ev.HasField("time") else None
    return delay, when


def _invalid_reason(stop_sequence: int | None, stop_id: str | None, delays: list[int]) -> str:
    if stop_sequence is None and not stop_id:
        return "no_stop_reference"
    if any(d > MAX_DELAY_S or d < MIN_DELAY_S for d in delays):
        return "delay_out_of_range"
    return ""


def _ts(epoch: int | None) -> datetime | None:
    return None if epoch is None else datetime.fromtimestamp(epoch, UTC)


def flatten(
    feed: Any,
    index: RailTripIndex,
    poll_ts: datetime,
    run_id: str,
    max_invalid_share: float = 0.05,
) -> tuple[list[tuple[Key, Value, dict[str, object]]], FlattenStats]:
    """Return ``(key, value, row)`` triples for every valid rail stop-time update.

    ``key`` identifies the stop event (trip, service day, stop), ``value`` is the part whose
    change is worth recording, and ``row`` is the full record matching ``LIVE_SCHEMA``.
    """
    stats = FlattenStats()
    out: list[tuple[Key, Value, dict[str, object]]] = []
    feed_ts = datetime.fromtimestamp(int(feed.header.timestamp), UTC)
    for entity in feed.entity:
        if entity.HasField("alert"):
            stats.alerts += 1
        if not entity.HasField("trip_update"):
            continue
        stats.trip_updates += 1
        tu = entity.trip_update
        trip_id = tu.trip.trip_id
        rail = index.get(trip_id) if trip_id else None
        if rail is None:
            stats.unmatched_trip_updates += 1
            continue
        stats.rail_trip_updates += 1
        start_date = tu.trip.start_date or None
        trip_rel = _TRIP_REL.get(int(tu.trip.schedule_relationship), "OTHER")
        for stu in tu.stop_time_update:
            stats.stop_time_updates += 1
            seq = int(stu.stop_sequence) if stu.HasField("stop_sequence") else None
            stop_id = stu.stop_id if stu.HasField("stop_id") else None
            arr_delay, arr_time = _event(stu, "arrival")
            dep_delay, dep_time = _event(stu, "departure")
            reason = _invalid_reason(
                seq, stop_id, [d for d in (arr_delay, dep_delay) if d is not None]
            )
            if reason:
                stats.invalid[reason] += 1
                continue
            stop_rel = _STOP_REL.get(int(stu.schedule_relationship), "OTHER")
            key: Key = (trip_id, start_date or "", str(seq) if seq is not None else f"id:{stop_id}")
            value: Value = (stop_id, arr_delay, arr_time, dep_delay, dep_time, stop_rel, trip_rel)
            row: dict[str, object] = {
                "poll_ts": poll_ts,
                "feed_ts": feed_ts,
                "trip_id": trip_id,
                "start_date": start_date,
                "route_id": rail.route_id,
                "route_short_name": rail.route_short_name,
                "category": rail.category,
                "trip_relationship": trip_rel,
                "stop_sequence": seq,
                "stop_id": stop_id,
                "stop_relationship": stop_rel,
                "arrival_delay_s": arr_delay,
                "arrival_time": _ts(arr_time),
                "departure_delay_s": dep_delay,
                "departure_time": _ts(dep_time),
                "static_feed_version": index.feed_version,
                "run_id": run_id,
            }
            out.append((key, value, row))
    n_invalid = sum(stats.invalid.values())
    if stats.stop_time_updates and n_invalid / stats.stop_time_updates > max_invalid_share:
        raise DataContractError(
            f"{n_invalid}/{stats.stop_time_updates} rail stop-time updates invalid: "
            f"{dict(stats.invalid)}"
        )
    return out, stats
