"""Prometheus metrics for the collector (scraped from ``:9108/metrics`` by default).

Alerting rules that use these live in docs/runbooks/collector.md.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server


class CollectorMetrics:
    """All collector metrics on one (injectable) registry."""

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()
        r = self.registry
        self.polls = Counter(
            "stellwerk_collector_polls",
            "Feed polls by outcome (new, not_modified, unchanged, failed).",
            ["outcome"],
            registry=r,
        )
        self.failures = Counter(
            "stellwerk_collector_failures",
            "Failures by error kind (see stellwerk.errors).",
            ["kind"],
            registry=r,
        )
        self.rows_written = Counter(
            "stellwerk_collector_rows_written", "Rows written to Parquet.", registry=r
        )
        self.files_written = Counter(
            "stellwerk_collector_files_written", "Parquet part files written.", registry=r
        )
        self.updates_seen = Counter(
            "stellwerk_collector_stop_updates_seen",
            "Rail stop-time updates seen in the feed.",
            registry=r,
        )
        self.updates_changed = Counter(
            "stellwerk_collector_stop_updates_changed",
            "Rail stop-time updates that changed since the previous poll.",
            registry=r,
        )
        self.invalid_rows = Counter(
            "stellwerk_collector_invalid_rows",
            "Rail stop-time updates dropped by the row contract.",
            ["reason"],
            registry=r,
        )
        self.feed_age = Gauge(
            "stellwerk_collector_feed_age_seconds",
            "Poll time minus the feed header timestamp of the last decoded feed.",
            registry=r,
        )
        self.last_success = Gauge(
            "stellwerk_collector_last_success_timestamp_seconds",
            "Unix time of the last successful poll.",
            registry=r,
        )
        self.rail_trips = Gauge(
            "stellwerk_collector_rail_trip_updates",
            "Rail trip updates in the last decoded feed.",
            registry=r,
        )
        self.unmatched_trips = Gauge(
            "stellwerk_collector_unmatched_trip_updates",
            "Trip updates in the last feed whose trip_id is not a rail trip in the static index.",
            registry=r,
        )
        self.tracked_keys = Gauge(
            "stellwerk_collector_tracked_stop_events",
            "Stop events held in the change tracker.",
            registry=r,
        )
        self.feed_bytes = Gauge(
            "stellwerk_collector_feed_bytes", "Decoded size of the last feed body.", registry=r
        )
        self.fetch_seconds = Histogram(
            "stellwerk_collector_fetch_seconds",
            "Wall time of a fetch including retries.",
            buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120),
            registry=r,
        )

    def serve(self, port: int, addr: str = "127.0.0.1") -> None:
        """Expose ``/metrics`` on ``addr:port`` in a daemon thread."""
        start_http_server(port, addr=addr, registry=self.registry)
