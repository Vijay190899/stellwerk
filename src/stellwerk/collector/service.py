"""The collector loop: poll, decode, filter to rail, dedupe, buffer, flush.

Shutdown is cooperative: SIGINT/SIGTERM set a :class:`threading.Event`; the loop finishes the
poll in progress, flushes the sink and writes a run summary to ``<out>/_runs/<run_id>.json``.
"""

from __future__ import annotations

import json
import logging
import signal
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from stellwerk.collector.dedupe import ChangeTracker
from stellwerk.collector.feed import FeedClient, parse_feed
from stellwerk.collector.metrics import CollectorMetrics
from stellwerk.collector.records import flatten
from stellwerk.collector.sink import HourlyParquetSink
from stellwerk.collector.static_gtfs import RailTripIndex
from stellwerk.errors import StaleFeedError, StellwerkError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CollectorConfig:
    """Runtime settings (all exposed on the ``stellwerk collect`` command line)."""

    out_dir: Path
    poll_interval_s: float = 30.0
    max_feed_age_s: float = 300.0
    duration_s: float | None = None
    evict_every_polls: int = 20


@dataclass
class RunSummary:
    """What a collector run did; written as JSON when the run ends."""

    run_id: str
    started_at: str
    ended_at: str = ""
    wall_s: float = 0.0
    polls: Counter[str] = field(default_factory=Counter)
    failures: Counter[str] = field(default_factory=Counter)
    distinct_feed_timestamps: int = 0
    feed_age_s: list[float] = field(default_factory=list)
    rail_trip_updates_last: int = 0
    unmatched_trip_updates_last: int = 0
    stop_updates_seen: int = 0
    stop_updates_changed: int = 0
    rows_written: int = 0
    files_written: int = 0
    static_feed_version: str = ""
    stop_reason: str = ""

    def to_json(self) -> dict[str, Any]:
        out = asdict(self)
        ages = sorted(self.feed_age_s)
        out["feed_age_s"] = (
            {
                "n": len(ages),
                "min": ages[0],
                "median": ages[len(ages) // 2],
                "max": ages[-1],
            }
            if ages
            else {"n": 0}
        )
        out["polls"] = dict(self.polls)
        out["failures"] = dict(self.failures)
        return out


class Collector:
    """Owns the poll loop. Dependencies are injected so tests run without network or disk."""

    def __init__(
        self,
        config: CollectorConfig,
        client: FeedClient,
        index: RailTripIndex,
        sink: HourlyParquetSink,
        metrics: CollectorMetrics,
        run_id: str,
        tracker: ChangeTracker | None = None,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.client = client
        self.index = index
        self.sink = sink
        self.metrics = metrics
        self.run_id = run_id
        self.tracker = tracker or ChangeTracker()
        self._now = wall_clock
        self._last_feed_ts: int | None = None
        self._feed_timestamps: set[int] = set()
        self.summary = RunSummary(
            run_id=run_id,
            started_at=datetime.fromtimestamp(self._now(), UTC).isoformat(timespec="seconds"),
            static_feed_version=index.feed_version,
        )

    def poll_once(self) -> str:
        """Run one poll. Returns the outcome label; never raises a :class:`StellwerkError`."""
        try:
            outcome = self._poll()
        except StellwerkError as exc:
            outcome = "failed"
            self.metrics.failures.labels(kind=exc.kind).inc()
            self.summary.failures[exc.kind] += 1
            log.error("poll failed", extra={"kind": exc.kind, "error": str(exc)})
        self.metrics.polls.labels(outcome=outcome).inc()
        self.summary.polls[outcome] += 1
        return outcome

    def _poll(self) -> str:
        with self.metrics.fetch_seconds.time():
            result = self.client.fetch()
        poll_epoch = self._now()
        self.metrics.last_success.set(poll_epoch)
        if result.status == "not_modified" or result.body is None:
            self.sink.add([], datetime.fromtimestamp(poll_epoch, UTC))
            return "not_modified"
        feed = parse_feed(result.body)
        feed_ts = int(feed.header.timestamp)
        age = poll_epoch - feed_ts
        self.metrics.feed_age.set(age)
        self.metrics.feed_bytes.set(len(result.body))
        self.summary.feed_age_s.append(round(age, 1))
        if feed_ts == self._last_feed_ts:
            self.sink.add([], datetime.fromtimestamp(poll_epoch, UTC))
            return "unchanged"
        self._last_feed_ts = feed_ts
        self._feed_timestamps.add(feed_ts)
        self.summary.distinct_feed_timestamps = len(self._feed_timestamps)

        poll_ts = datetime.fromtimestamp(poll_epoch, UTC)
        triples, stats = flatten(feed, self.index, poll_ts, self.run_id)
        changed_rows = [
            row for key, value, row in triples if self.tracker.changed(key, value, poll_epoch)
        ]
        self.sink.add(changed_rows, poll_ts)

        for reason, n in stats.invalid.items():
            self.metrics.invalid_rows.labels(reason=reason).inc(n)
        self.metrics.updates_seen.inc(len(triples))
        self.metrics.updates_changed.inc(len(changed_rows))
        self.metrics.rail_trips.set(stats.rail_trip_updates)
        self.metrics.unmatched_trips.set(stats.unmatched_trip_updates)
        self.metrics.tracked_keys.set(len(self.tracker))
        self.summary.stop_updates_seen += len(triples)
        self.summary.stop_updates_changed += len(changed_rows)
        self.summary.rail_trip_updates_last = stats.rail_trip_updates
        self.summary.unmatched_trip_updates_last = stats.unmatched_trip_updates
        log.info(
            "poll",
            extra={
                "feed_ts": feed_ts,
                "feed_age_s": round(age, 1),
                "rail_trips": stats.rail_trip_updates,
                "stop_updates": len(triples),
                "changed": len(changed_rows),
                "buffered": self.sink.buffered_rows,
                "attempts": result.attempts,
            },
        )
        if age > self.config.max_feed_age_s:
            # The data is still archived (it is correct as of feed_ts); the staleness is surfaced.
            raise StaleFeedError(f"feed is {age:.0f}s old (budget {self.config.max_feed_age_s}s)")
        return "new"

    def run(self, stop: threading.Event) -> RunSummary:
        """Poll until ``stop`` is set or ``duration_s`` elapses, then flush and summarise."""
        start = time.monotonic()
        polls = 0
        reason = "signal"
        while not stop.is_set():
            tick = time.monotonic()
            self.poll_once()
            polls += 1
            if polls % self.config.evict_every_polls == 0:
                self.tracker.evict(self._now())
            wait = self.config.poll_interval_s - (time.monotonic() - tick)
            if self.config.duration_s is not None:
                remaining = self.config.duration_s - (time.monotonic() - start)
                if remaining <= wait:
                    reason = "duration"
                    stop.wait(max(0.0, remaining))
                    break
            stop.wait(max(0.0, wait))
        self.sink.close()
        self.summary.stop_reason = reason
        self.summary.wall_s = round(time.monotonic() - start, 1)
        self.summary.ended_at = datetime.fromtimestamp(self._now(), UTC).isoformat(
            timespec="seconds"
        )
        self.summary.rows_written = self.sink.rows_written
        self.summary.files_written = len(self.sink.files_written)
        self._write_summary()
        log.info("collector stopped", extra={"reason": reason, "rows": self.sink.rows_written})
        return self.summary

    def _write_summary(self) -> Path:
        runs = self.config.out_dir / "_runs"
        runs.mkdir(parents=True, exist_ok=True)
        path = runs / f"{self.run_id}.json"
        path.write_text(json.dumps(self.summary.to_json(), indent=2) + "\n")
        return path


def install_signal_handlers(stop: threading.Event) -> None:
    """Make SIGINT and SIGTERM request a graceful stop instead of killing the process."""

    def _handler(signum: int, _frame: object) -> None:
        log.info("shutdown requested", extra={"signal": signal.Signals(signum).name})
        stop.set()

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)
