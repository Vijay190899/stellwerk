"""Collector tests: static index, HTTP client, flattening, dedupe, sink and the poll loop."""

from __future__ import annotations

import csv
import io
import json
import threading
import zipfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest
from google.transit import gtfs_realtime_pb2
from prometheus_client import generate_latest

from stellwerk.collector.dedupe import ChangeTracker
from stellwerk.collector.feed import (
    FeedClient,
    FetchResult,
    RetryPolicy,
    _retry_after_seconds,
    parse_feed,
)
from stellwerk.collector.metrics import CollectorMetrics
from stellwerk.collector.records import LIVE_SCHEMA, flatten
from stellwerk.collector.service import Collector, CollectorConfig, install_signal_handlers
from stellwerk.collector.sink import HourlyParquetSink, partition_dir, write_atomic
from stellwerk.collector.static_gtfs import RailTripIndex, ensure_static
from stellwerk.errors import (
    DataContractError,
    SchemaDriftError,
    UpstreamRejectedError,
    UpstreamUnavailableError,
)

NOW = 1_797_544_600  # 2026-12-17T21:56:40Z


# --------------------------------------------------------------------------- fixtures


def _csv(rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def make_static_zip(path: Path, routes: list[dict[str, str]], trips: list[dict[str, str]]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("routes.txt", _csv(routes))
        zf.writestr("trips.txt", _csv(trips))
        zf.writestr("feed_info.txt", _csv([{"feed_version": "test-1"}]))
    return path


@pytest.fixture
def index(tmp_path: Path) -> RailTripIndex:
    rv = make_static_zip(
        tmp_path / "rv_free.zip",
        [
            {"route_id": "r1", "route_short_name": "RE2", "route_type": "2", "agency_id": "a"},
            {"route_id": "r2", "route_short_name": "S1", "route_type": "109", "agency_id": "a"},
            {"route_id": "bus", "route_short_name": "42", "route_type": "3", "agency_id": "b"},
        ],
        [
            {"route_id": "r1", "trip_id": "t1"},
            {"route_id": "r2", "trip_id": "t2"},
            {"route_id": "bus", "trip_id": "t3"},
        ],
    )
    return RailTripIndex.from_zips([rv])


def make_feed(
    ts: int = NOW,
    trips: dict[str, list[tuple[int | None, str | None, int | None, int | None]]] | None = None,
    alerts: int = 1,
) -> bytes:
    """Build a FeedMessage; ``trips`` maps trip_id -> [(seq, stop_id, arr_delay, dep_delay)]."""
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.incrementality = gtfs_realtime_pb2.FeedHeader.FULL_DATASET
    feed.header.timestamp = ts
    trips = (
        trips
        if trips is not None
        else {
            "t1": [(1, "s1", 60, 60), (2, "s2", 120, None)],
            "t2": [(5, "s5", 0, 0)],
            "t3": [(1, "b1", 0, 0)],
            "unknown": [(1, "x", 0, 0)],
        }
    )
    for i, (trip_id, stus) in enumerate(trips.items()):
        ent = feed.entity.add()
        ent.id = f"e{i}"
        ent.trip_update.trip.trip_id = trip_id
        ent.trip_update.trip.start_date = "20261217"
        for seq, stop_id, arr, dep in stus:
            stu = ent.trip_update.stop_time_update.add()
            if seq is not None:
                stu.stop_sequence = seq
            if stop_id is not None:
                stu.stop_id = stop_id
            if arr is not None:
                stu.arrival.delay = arr
            if dep is not None:
                stu.departure.delay = dep
    for j in range(alerts):
        ent = feed.entity.add()
        ent.id = f"a{j}"
        ent.alert.header_text.translation.add().text = "Bauarbeiten"
    return feed.SerializeToString()


# --------------------------------------------------------------------------- static GTFS


def test_rail_index_keeps_only_rail_route_types(index: RailTripIndex) -> None:
    assert len(index) == 2
    t1 = index.get("t1")
    assert t1 is not None and t1.category == "RE" and t1.route_short_name == "RE2"
    t2 = index.get("t2")
    assert t2 is not None and t2.category == "S"
    assert index.get("t3") is None
    assert index.feed_version == "rv_free:test-1"


def test_rail_index_schema_drift(tmp_path: Path) -> None:
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("routes.txt", "route_id,route_type\nr,2\n")
        zf.writestr("trips.txt", "route_id,trip_id\nr,t\n")
    with pytest.raises(SchemaDriftError, match="lacks columns"):
        RailTripIndex.from_zips([bad])
    no_rail = make_static_zip(
        tmp_path / "bus.zip",
        [{"route_id": "b", "route_short_name": "1", "route_type": "3", "agency_id": "x"}],
        [{"route_id": "b", "trip_id": "t"}],
    )
    with pytest.raises(SchemaDriftError, match="no rail trips"):
        RailTripIndex.from_zips([no_rail])
    missing = tmp_path / "empty.zip"
    with zipfile.ZipFile(missing, "w") as zf:
        zf.writestr("agency.txt", "x\n")
    with pytest.raises(SchemaDriftError, match="missing"):
        RailTripIndex.from_zips([missing])


def test_ensure_static_conditional_download(tmp_path: Path) -> None:
    calls: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(dict(request.headers))
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=b"zipbytes", headers={"ETag": '"v1"'})

    feeds = {"fv_free": "https://example.test/fv.zip"}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = ensure_static(tmp_path, client, feeds)
        second = ensure_static(tmp_path, client, feeds)
    assert first == second == [tmp_path / "fv_free.zip"]
    assert (tmp_path / "fv_free.zip").read_bytes() == b"zipbytes"
    assert calls[1]["if-none-match"] == '"v1"'


def test_ensure_static_failures(tmp_path: Path) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    feeds = {"fv_free": "https://example.test/fv.zip"}
    with httpx.Client(transport=httpx.MockTransport(down)) as client:
        with pytest.raises(UpstreamUnavailableError):
            ensure_static(tmp_path, client, feeds)
        (tmp_path / "fv_free.zip").write_bytes(b"cached")
        assert ensure_static(tmp_path, client, feeds) == [tmp_path / "fv_free.zip"]
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as client:
        assert ensure_static(tmp_path, client, feeds) == [tmp_path / "fv_free.zip"]
        with pytest.raises(UpstreamRejectedError):
            ensure_static(tmp_path / "fresh", client, feeds)


# --------------------------------------------------------------------------- feed client


def scripted(
    responses: list[httpx.Response | Exception],
) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    it: Iterator[httpx.Response | Exception] = iter(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        item = next(it)
        if isinstance(item, Exception):
            raise item
        return item

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_fetch_uses_validators_and_handles_304() -> None:
    client, seen = scripted(
        [
            httpx.Response(200, content=b"x", headers={"ETag": '"e1"', "Last-Modified": "Thu"}),
            httpx.Response(304),
        ]
    )
    fc = FeedClient(client, url="https://feed.test/rt.pb")
    assert fc.fetch().status == "new"
    second = fc.fetch()
    assert second.status == "not_modified" and second.body is None
    assert seen[1].headers["If-None-Match"] == '"e1"'
    assert seen[1].headers["If-Modified-Since"] == "Thu"
    assert seen[0].headers["User-Agent"].startswith("stellwerk-collector/")


def test_fetch_retries_with_backoff_then_succeeds() -> None:
    sleeps: list[float] = []
    client, _ = scripted(
        [
            httpx.ConnectError("boom"),
            httpx.Response(503),
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, content=b"ok"),
        ]
    )
    fc = FeedClient(
        client,
        retry=RetryPolicy(max_attempts=5, base_s=1, cap_s=60),
        sleep=sleeps.append,
        rng=lambda: 0.5,
    )
    res = fc.fetch()
    assert res.status == "new" and res.attempts == 4
    assert sleeps == [0.5, 1.0, 7.0]


def test_fetch_gives_up_and_rejects() -> None:
    client, _ = scripted([httpx.Response(502)] * 3)
    fc = FeedClient(client, retry=RetryPolicy(max_attempts=3), sleep=lambda s: None)
    with pytest.raises(UpstreamUnavailableError, match="after 3 attempts"):
        fc.fetch()
    client, _ = scripted([httpx.Response(403)])
    with pytest.raises(UpstreamRejectedError):
        FeedClient(client, sleep=lambda s: None).fetch()


def test_retry_after_parsing() -> None:
    assert _retry_after_seconds(None) is None
    assert _retry_after_seconds("3") == 3.0
    assert _retry_after_seconds("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0
    assert _retry_after_seconds("soon") is None
    assert RetryPolicy(base_s=1, cap_s=4).delay(5, rng=lambda: 1.0) == 4.0


def test_parse_feed_rejects_garbage_and_wrong_shape() -> None:
    assert parse_feed(make_feed()).header.timestamp == NOW
    with pytest.raises(SchemaDriftError):
        parse_feed(b"\xff\xff\xff not protobuf")
    with pytest.raises(SchemaDriftError):  # required header missing: rejected while decoding
        parse_feed(gtfs_realtime_pb2.FeedMessage().SerializePartialToString())
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.gtfs_realtime_version = "1.0"
    with pytest.raises(SchemaDriftError, match="version"):
        parse_feed(msg.SerializeToString())
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.incrementality = gtfs_realtime_pb2.FeedHeader.DIFFERENTIAL
    with pytest.raises(SchemaDriftError, match="FULL_DATASET"):
        parse_feed(msg.SerializeToString())


# --------------------------------------------------------------------------- flatten


def test_flatten_keeps_rail_and_counts(index: RailTripIndex) -> None:
    poll = datetime.fromtimestamp(NOW + 5, UTC)
    triples, stats = flatten(parse_feed(make_feed()), index, poll, "run")
    assert stats.trip_updates == 4 and stats.rail_trip_updates == 2
    assert stats.unmatched_trip_updates == 2 and stats.alerts == 1
    rows = [r for _, _, r in triples]
    assert [r["trip_id"] for r in rows] == ["t1", "t1", "t2"]
    assert rows[1]["departure_delay_s"] is None and rows[1]["arrival_delay_s"] == 120
    assert rows[0]["category"] == "RE" and rows[0]["run_id"] == "run"
    assert set(rows[0]) == set(LIVE_SCHEMA.names)


def test_flatten_drops_invalid_rows_and_rejects_bad_feeds(index: RailTripIndex) -> None:
    poll = datetime.fromtimestamp(NOW, UTC)
    good = [(i, f"s{i}", 0, 0) for i in range(100)]
    feed = make_feed(trips={"t1": [*good, (None, None, 0, 0), (200, "s", 10**6, 0)]})
    triples, stats = flatten(parse_feed(feed), index, poll, "run")
    assert len(triples) == 100
    assert stats.invalid == {"no_stop_reference": 1, "delay_out_of_range": 1}
    bad = make_feed(trips={"t1": [(1, "s", 10**6, None), (2, "s", 0, 0)]})
    with pytest.raises(DataContractError):
        flatten(parse_feed(bad), index, poll, "run")


# --------------------------------------------------------------------------- dedupe and sink


def test_change_tracker() -> None:
    tr = ChangeTracker(ttl_s=10)
    assert tr.changed("k", 1, now=0)
    assert not tr.changed("k", 1, now=1)
    assert tr.changed("k", 2, now=2)
    assert tr.changed("j", 1, now=20)
    assert tr.evict(now=20) == 1 and len(tr) == 1


def _row(poll: datetime, trip: str = "t1") -> dict[str, object]:
    return {
        "poll_ts": poll, "feed_ts": poll, "trip_id": trip, "start_date": "20261217",
        "route_id": "r", "route_short_name": "RE2", "category": "RE",
        "trip_relationship": "SCHEDULED", "stop_sequence": 1, "stop_id": "s",
        "stop_relationship": "SCHEDULED", "arrival_delay_s": 60, "arrival_time": None,
        "departure_delay_s": None, "departure_time": None, "static_feed_version": "v",
        "run_id": "run",
    }  # fmt: skip


def test_sink_partitions_by_hour_and_writes_atomically(tmp_path: Path) -> None:
    clock = [0.0]
    written: list[tuple[Path, int]] = []
    sink = HourlyParquetSink(
        tmp_path, LIVE_SCHEMA, "run", flush_rows=3, flush_interval_s=60,
        clock=lambda: clock[0], on_write=lambda p, n: written.append((p, n)),
    )  # fmt: skip
    h21 = datetime(2026, 12, 17, 21, 59, tzinfo=UTC)
    h22 = datetime(2026, 12, 17, 22, 0, tzinfo=UTC)
    sink.add([_row(h21)], h21)
    assert sink.buffered_rows == 1 and not written
    sink.add([_row(h22)], h22)  # hour change flushes the 21:00 buffer
    assert written[0][0].parent == partition_dir(tmp_path, h21)
    sink.add([_row(h22), _row(h22)], h22)  # reaches flush_rows
    assert written[-1][1] == 3
    clock[0] = 120.0
    sink.add([_row(h22)], h22)  # interval elapsed
    sink.close()
    assert sink.rows_written == 5 and len(sink.files_written) == 3
    assert not list(tmp_path.rglob(".*.tmp"))
    table = pq.read_table(sink.files_written[-1])
    assert table.schema.equals(LIVE_SCHEMA)


def test_write_atomic_replaces(tmp_path: Path) -> None:
    import pyarrow as pa

    target = tmp_path / "a" / "x.parquet"
    write_atomic(pa.table({"v": [1]}), target)
    write_atomic(pa.table({"v": [2]}), target)
    assert pq.read_table(target)["v"].to_pylist() == [2]


# --------------------------------------------------------------------------- service


class FakeClient:
    """Plays back a list of FetchResults or exceptions."""

    def __init__(self, items: list[FetchResult | Exception]) -> None:
        self.items = items

    def fetch(self) -> FetchResult:
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def new(body: bytes) -> FetchResult:
    return FetchResult("new", body, 1, 0.01)


def make_collector(
    tmp_path: Path, index: RailTripIndex, items: list[FetchResult | Exception], **cfg: float
) -> tuple[Collector, CollectorMetrics, Callable[[], float]]:
    clock = [float(NOW + 5)]

    def now() -> float:
        clock[0] += 30
        return clock[0]

    metrics = CollectorMetrics()
    sink = HourlyParquetSink(tmp_path / "stu", LIVE_SCHEMA, "run", flush_interval_s=1e9)
    config = CollectorConfig(out_dir=tmp_path, poll_interval_s=0, **cfg)  # type: ignore[arg-type]
    col = Collector(config, FakeClient(items), index, sink, metrics, "run", wall_clock=now)  # type: ignore[arg-type]
    return col, metrics, now


def test_poll_outcomes_and_metrics(tmp_path: Path, index: RailTripIndex) -> None:
    f1 = make_feed(ts=NOW + 30)
    f2 = make_feed(ts=NOW + 60, trips={"t1": [(1, "s1", 120, 60), (2, "s2", 120, None)]})
    items: list[FetchResult | Exception] = [
        new(f1),
        new(f1),  # same header timestamp: unchanged
        FetchResult("not_modified", None, 1, 0.0),
        new(f2),
        UpstreamUnavailableError("down"),
        new(b"garbage"),
    ]
    col, metrics, _ = make_collector(tmp_path, index, items, max_feed_age_s=1e9)
    outcomes = [col.poll_once() for _ in range(6)]
    assert outcomes == ["new", "unchanged", "not_modified", "new", "failed", "failed"]
    assert col.summary.stop_updates_changed == 3 + 1  # first poll writes all, then one change
    text = generate_latest(metrics.registry).decode()
    assert 'stellwerk_collector_failures_total{kind="upstream_unavailable"} 1.0' in text
    assert 'stellwerk_collector_failures_total{kind="schema_drift"} 1.0' in text
    assert "stellwerk_collector_rail_trip_updates 1.0" in text


def test_stale_feed_is_archived_but_flagged(tmp_path: Path, index: RailTripIndex) -> None:
    col, _, _ = make_collector(
        tmp_path, index, [new(make_feed(ts=NOW - 10_000))], max_feed_age_s=60
    )
    assert col.poll_once() == "failed"
    assert col.summary.failures["stale_feed"] == 1
    assert col.sink.buffered_rows == 3


def test_run_stops_on_duration_and_writes_summary(tmp_path: Path, index: RailTripIndex) -> None:
    items: list[FetchResult | Exception] = [new(make_feed(ts=NOW + i)) for i in range(50)]
    col, _, _ = make_collector(tmp_path, index, items, duration_s=0.0, evict_every_polls=1)
    summary = col.run(threading.Event())
    assert summary.stop_reason == "duration" and summary.rows_written == 3
    saved = json.loads((tmp_path / "_runs" / "run.json").read_text())
    assert saved["polls"] == {"new": 1} and saved["feed_age_s"]["n"] == 1


def test_run_stops_on_event(tmp_path: Path, index: RailTripIndex) -> None:
    col, _, _ = make_collector(tmp_path, index, [])
    stop = threading.Event()
    stop.set()
    summary = col.run(stop)
    assert summary.stop_reason == "signal" and summary.to_json()["feed_age_s"] == {"n": 0}


def test_signal_handlers_set_event() -> None:
    import signal

    stop = threading.Event()
    old_int, old_term = signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)
    try:
        install_signal_handlers(stop)
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)
        handler(signal.SIGTERM, None)
        assert stop.is_set()
    finally:
        signal.signal(signal.SIGINT, old_int)
        signal.signal(signal.SIGTERM, old_term)


# --------------------------------------------------------------------------- archive summary


def test_archive_summary_detects_gaps(tmp_path: Path) -> None:
    from stellwerk.collector.archive import summarise
    from stellwerk.errors import ConfigurationError

    with pytest.raises(ConfigurationError):
        summarise(tmp_path)
    sink = HourlyParquetSink(tmp_path, LIVE_SCHEMA, "run")
    t0 = datetime(2026, 12, 17, 22, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 17, 22, 0, 30, tzinfo=UTC)
    t2 = datetime(2026, 12, 17, 22, 20, tzinfo=UTC)  # 19.5 min gap
    for t in (t0, t1, t2):
        sink.add([_row(t), _row(t, trip="t2")], t)
    sink.close()
    out = summarise(tmp_path, gap_threshold_s=300)
    assert out["rows"] == 6 and out["distinct_trips"] == 2 and out["polls_with_changes"] == 3
    assert out["max_gap_between_polls_s"] == pytest.approx(1170.0)
    assert out["gaps_over_300s"] == 1
    assert out["rows_by_category"] == {"RE": 6}
    assert out["first_poll"].startswith("2026-12-17 22:00:00")
