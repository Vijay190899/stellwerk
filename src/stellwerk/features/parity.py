"""Offline adapter parity: the same live events through both adapters must give the same features.

:func:`live_as_piebro` renders GTFS-RT archive rows in piebro's layout (``monthly_processed_data``
and ``monthly_processed_data_change``), as DB's history would hold the same information. It is a
second, independent implementation of the GTFS-RT adapter's rules, in plain Python with
``zoneinfo`` instead of DuckDB SQL. :func:`compare` stages that rendering through the piebro
adapter, the archive itself through the GTFS-RT adapter, computes features from both with
:func:`stellwerk.features.compute.build_features` and compares the tables' content digests.

Identical digests mean both adapters put identical events into the event schema, including the
GTFS rules a hand-written test would most likely get wrong: times after midnight, the
"noon minus 12 h" service day, UTC to local time, stop positions and cancellations. It does not
show that DB and gtfs.de report the same thing for the same train; that is measured separately
(EXP-006).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from stellwerk import gtfs_tables
from stellwerk.errors import ConfigurationError
from stellwerk.features import gtfs_rt, piebro
from stellwerk.features.compute import build_features
from stellwerk.features.digest import TableDigest, table_digest
from stellwerk.features.gtfs_rt import AdapterCounts
from stellwerk.history.tables import connect, stage
from stellwerk.tracking import RunStart, file_fingerprint, provenance, write_results

BERLIN = ZoneInfo("Europe/Berlin")
_PREFIX = re.compile(r"^\s*([A-Za-zÄÖÜäöü]+)")

STOPS_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("eva", pa.string()),
        ("station_name", pa.string()),
        ("train_type", pa.string()),
        ("train_number", pa.string()),
        ("line_number", pa.string()),
        ("train_line_station_num", pa.int32()),
        ("arrival_planned_time", pa.timestamp("ns")),
        ("arrival_change_time", pa.timestamp("ns")),
        ("departure_planned_time", pa.timestamp("ns")),
        ("departure_change_time", pa.timestamp("ns")),
        ("arrival_is_canceled", pa.bool_()),
        ("departure_is_canceled", pa.bool_()),
        ("is_additional_stop", pa.bool_()),
        ("is_replacement_train", pa.bool_()),
    ]
)
CHANGES_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("eva", pa.string()),
        ("snapshot_timestamp", pa.timestamp("ns")),
        ("arrival_change_time", pa.timestamp("ns")),
        ("departure_change_time", pa.timestamp("ns")),
        ("arrival_cancellation_time", pa.timestamp("ns")),
    ]
)


@dataclass(frozen=True)
class StaticStop:
    stop_sequence: int
    stop_id: str
    arrival_s: int
    departure_s: int


def _read_zip_csv(path: Path, name: str) -> list[dict[str, str]]:
    with zipfile.ZipFile(path) as zf, zf.open(name) as raw:
        return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig")))


def _hms(value: str) -> int:
    h, m, s = (int(x) for x in value.split(":"))
    return h * 3600 + m * 60 + s


def gtfs_local(service_day: date, seconds: int) -> datetime:
    """Naive local time of a GTFS stop time ("noon minus 12 h" of the service day)."""
    noon = datetime(service_day.year, service_day.month, service_day.day, 12, tzinfo=BERLIN)
    instant = noon.astimezone(UTC) - timedelta(hours=12) + timedelta(seconds=seconds)
    return instant.astimezone(BERLIN).replace(tzinfo=None)


def _local(ts: datetime) -> datetime:
    return ts.astimezone(BERLIN).replace(tzinfo=None)


def _minute(ts: datetime) -> datetime:
    return ts.replace(second=0, microsecond=0)


def _load_static(
    zips: Iterable[Path], trips: set[str]
) -> tuple[dict[str, dict[str, str]], dict[str, list[StaticStop]]]:
    """Stops, and stop times of ``trips``; a row in several feeds is taken from the first."""
    stops: dict[str, dict[str, str]] = {}
    stop_times: dict[str, list[StaticStop]] = defaultdict(list)
    seen: set[tuple[str, int]] = set()
    for path in sorted(zips):
        for row in _read_zip_csv(path, "stops.txt"):
            stops.setdefault(row["stop_id"], row)
        for row in _read_zip_csv(path, "stop_times.txt"):
            key = (row["trip_id"], int(row["stop_sequence"]))
            if row["trip_id"] not in trips or key in seen:
                continue
            seen.add(key)
            stop_times[row["trip_id"]].append(
                StaticStop(
                    key[1], row["stop_id"], _hms(row["arrival_time"]), _hms(row["departure_time"])
                )
            )
    for times in stop_times.values():
        times.sort(key=lambda t: t.stop_sequence)
    return stops, stop_times


def _ride_stops(
    ride_key: str,
    ride_rows: list[Mapping[str, Any]],
    sts: list[StaticStop],
    station: Callable[[str], tuple[str, str]],
) -> list[dict[str, Any]]:
    """piebro ``monthly_processed_data`` rows for one ride."""
    day = datetime.strptime(ride_key.split("|")[1], "%Y%m%d").date()
    name = ride_rows[0]["route_short_name"]
    prefix = _PREFIX.match(name or "")
    skipped = {r["stop_sequence"] for r in ride_rows if r["stop_relationship"] == "SKIPPED"}
    trip_cancel = any(r["trip_relationship"] == "CANCELED" for r in ride_rows)
    replacement = any(r["trip_relationship"] == "REPLACEMENT" for r in ride_rows)
    out = []
    for i, st in enumerate(sts, start=1):
        eva, station_name = station(st.stop_id)
        out.append(
            {
                "id": f"{ride_key}-{i}",
                "eva": eva,
                "station_name": station_name,
                "train_type": prefix.group(1) if prefix else None,
                "train_number": None,
                "line_number": name,
                "train_line_station_num": i,
                "arrival_planned_time": _minute(gtfs_local(day, st.arrival_s)) if i > 1 else None,
                "arrival_change_time": None,
                "departure_planned_time": (
                    _minute(gtfs_local(day, st.departure_s)) if i < len(sts) else None
                ),
                "departure_change_time": None,
                "arrival_is_canceled": trip_cancel or st.stop_sequence in skipped,
                "departure_is_canceled": False,
                "is_additional_stop": False,
                "is_replacement_train": replacement,
                "_stop_sequence": st.stop_sequence,
                "_exact": (gtfs_local(day, st.arrival_s), gtfs_local(day, st.departure_s)),
            }
        )
    return out


def live_as_piebro(
    rows: Iterable[Mapping[str, Any]],
    zips: Iterable[Path],
    station_of: Mapping[str, str] | None = None,
    snapshot_every_s: int | None = None,
) -> tuple[pa.Table, pa.Table]:
    """Render archive rows as piebro ``(stops, changes)`` tables with the adapter's rules."""
    rows = list(rows)
    stops, stop_times = _load_static(zips, {r["trip_id"] for r in rows})

    def station(stop_id: str) -> tuple[str, str]:
        stop = stops[stop_id]
        parent = stop.get("parent_station") or stop_id
        name = stops[parent]["stop_name"] if parent in stops else stop["stop_name"]
        mapped = (station_of or {}).get(parent)
        return (mapped if mapped is not None else f"gtfs:{parent}"), name

    by_ride: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        if r["start_date"]:
            by_ride[f"{r['trip_id']}|{r['start_date']}"].append(r)
    stop_rows: list[dict[str, Any]] = []
    planned: dict[tuple[str, int], dict[str, Any]] = {}
    exact_times: dict[str, tuple[datetime, datetime]] = {}
    for ride_key, ride_rows in sorted(by_ride.items()):
        sts = stop_times.get(ride_key.split("|")[0], [])
        for stop in _ride_stops(ride_key, ride_rows, sts, station):
            planned[(ride_key, stop.pop("_stop_sequence"))] = stop
            exact_times[stop["id"]] = stop.pop("_exact")
            stop_rows.append(stop)

    def event(
        r: Mapping[str, Any], kind: str, plan_t: datetime | None, exact: datetime
    ) -> datetime | None:
        if plan_t is None:  # no arrival at the origin, no departure at the terminus
            return None
        if r[f"{kind}_time"] is not None:
            return _minute(_local(r[f"{kind}_time"]))
        if r[f"{kind}_delay_s"] is not None:
            return _minute(exact + timedelta(seconds=int(r[f"{kind}_delay_s"])))
        return None

    latest: dict[tuple[str, datetime], tuple[datetime, dict[str, Any]]] = {}
    for r in rows:
        hit = planned.get((f"{r['trip_id']}|{r['start_date']}", r["stop_sequence"]))
        if hit is None:
            continue
        snap = _local(r["feed_ts"])
        change = {
            "id": hit["id"],
            "eva": hit["eva"],
            "snapshot_timestamp": snap,
            "arrival_change_time": event(
                r, "arrival", hit["arrival_planned_time"], exact_times[hit["id"]][0]
            ),
            "departure_change_time": event(
                r, "departure", hit["departure_planned_time"], exact_times[hit["id"]][1]
            ),
            "arrival_cancellation_time": None,
        }
        previous = latest.get((hit["id"], snap))
        if previous is None or r["poll_ts"] > previous[0]:  # the later poll of the same feed
            latest[(hit["id"], snap)] = (r["poll_ts"], change)
    changes = [c for _, c in latest.values()]
    if snapshot_every_s is not None:
        changes = _expand(changes, snapshot_every_s)
    changes.sort(key=lambda c: (c["id"], c["snapshot_timestamp"]))
    return (
        pa.Table.from_pylist(stop_rows, schema=STOPS_SCHEMA),
        pa.Table.from_pylist(changes, schema=CHANGES_SCHEMA),
    )


def _expand(changes: list[dict[str, Any]], every_s: int) -> list[dict[str, Any]]:
    """State of every stop at a grid of snapshot times (latest change at or before each)."""
    buckets: dict[int, datetime] = {}
    for c in changes:
        ts = c["snapshot_timestamp"]
        b = int(ts.replace(tzinfo=UTC).timestamp() // every_s)
        if b not in buckets or ts < buckets[b]:
            buckets[b] = ts
    grid = sorted(buckets.values())
    by_stop: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in changes:
        by_stop[c["id"]].append(c)
    out: list[dict[str, Any]] = []
    for history in by_stop.values():
        history.sort(key=lambda c: c["snapshot_timestamp"])
        i = -1
        for ts in grid:
            while i + 1 < len(history) and history[i + 1]["snapshot_timestamp"] <= ts:
                i += 1
            if i >= 0:
                out.append({**history[i], "snapshot_timestamp": ts})
    return out


@dataclass(frozen=True)
class ParityResult:
    """Feature digests through both adapters."""

    via_piebro: TableDigest
    via_gtfs_rt: TableDigest
    adapter: AdapterCounts

    @property
    def identical(self) -> bool:
        return self.via_piebro.digest == self.via_gtfs_rt.digest


def compare(
    archive_files: list[str],
    zips: list[Path],
    work: Path,
    t0: datetime,
    t1: datetime,
    snapshot_every_s: int | None = None,
    memory_limit: str = "1500MB",
) -> ParityResult:
    """Features from the archive through the GTFS-RT adapter and through the piebro adapter."""
    live = connect(memory_limit=memory_limit, threads=2)
    gtfs_tables.load(live, zips)
    gtfs_rt.stage_archive(live, archive_files)
    counts = gtfs_rt.create_tables(live, snapshot_every_s=snapshot_every_s)
    build_features(live, t0, t1)
    live_digest = table_digest(live.sql("SELECT * FROM features").to_arrow_table())
    rows = live.sql("SELECT * FROM live_rows").to_arrow_table().to_pylist()

    stops_t, changes_t = live_as_piebro(rows, zips, snapshot_every_s=snapshot_every_s)
    month = "parity"
    raw = work / "raw"
    for table, data in (
        ("monthly_processed_data", stops_t),
        ("monthly_processed_data_change", changes_t),
    ):
        path = raw / table / f"data-{month}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(data, path)
    hist = connect(memory_limit=memory_limit, threads=2)
    stage(hist, raw, [month])
    piebro.create_views(hist)
    build_features(hist, t0, t1)
    hist_digest = table_digest(hist.sql("SELECT * FROM features").to_arrow_table())
    return ParityResult(via_piebro=hist_digest, via_gtfs_rt=live_digest, adapter=counts)


def run(
    archive_root: Path,
    zips: list[Path],
    work_dir: Path,
    out: Path,
    command: str,
    snapshot_grids: tuple[int | None, ...] = (None, 300),
) -> dict[str, Any]:
    """Replay the archive under ``archive_root`` through both adapters; write a results JSON."""
    run_start = RunStart.now()
    files = sorted(str(p) for p in archive_root.rglob("*.parquet"))
    if not files:
        raise ConfigurationError(f"no archive files under {archive_root}")
    probe = connect(memory_limit="512MB", threads=1)
    first, last = probe.execute(
        "SELECT min(timezone('Europe/Berlin', feed_ts)), max(timezone('Europe/Berlin', feed_ts)) "
        f"FROM read_parquet({files!r})"
    ).fetchall()[0]
    t0 = datetime.combine(first.date(), datetime.min.time())
    t1 = datetime.combine(last.date() + timedelta(days=1), datetime.min.time())
    modes: dict[str, Any] = {}
    for every in snapshot_grids:
        name = "archived_changes" if every is None else f"state_every_{every}s"
        result = compare(files, zips, work_dir / name, t0, t1, snapshot_every_s=every)
        modes[name] = {
            "identical": result.identical,
            "feature_rows": result.via_gtfs_rt.rows,
            "gtfs_rt_digest": result.via_gtfs_rt.digest,
            "piebro_digest": result.via_piebro.digest,
            "differing_columns": result.via_piebro.differing_columns(result.via_gtfs_rt),
            "adapter": asdict(result.adapter),
        }
    payload = {
        "question": "Do equivalent events give identical features through both adapters?",
        "archive": {"files": len(files), "first_feed_ts_local": str(first), "last": str(last)},
        "static_feeds": {p.name: file_fingerprint(p) for p in zips},
        "static_id_overlap": gtfs_tables.id_overlap(zips),
        "modes": modes,
        "identical": all(m["identical"] for m in modes.values()),
        "provenance": provenance(
            command, 0, {p.name: file_fingerprint(p) for p in zips}, run_start
        ),
    }
    write_results(out, payload)
    return payload
