"""Fetch and decode the gtfs.de GTFS-RT feed.

Politeness and robustness rules (ADR-0010):

* Conditional GET with ``If-None-Match`` / ``If-Modified-Since``: an unchanged feed costs a 304.
* ``Accept-Encoding: gzip`` (httpx default): about 2.7 MB per fetch instead of 7.3 MB.
* Retries on transport errors, HTTP 429 and 5xx with exponential backoff and full jitter,
  honouring ``Retry-After``. Other 4xx answers are not retried.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Final, Literal

import httpx
from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2

from stellwerk.errors import SchemaDriftError, UpstreamRejectedError, UpstreamUnavailableError

log = logging.getLogger(__name__)

FEED_URL: Final = "https://realtime.gtfs.de/realtime-free.pb"
USER_AGENT: Final = "stellwerk-collector/0.1 (+https://github.com/Vijay190899/stellwerk)"
_RETRYABLE_STATUS: Final = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True)
class FetchResult:
    """Outcome of one successful HTTP exchange."""

    status: Literal["new", "not_modified"]
    body: bytes | None
    attempts: int
    elapsed_s: float


@dataclass
class RetryPolicy:
    """Exponential backoff with full jitter: ``sleep = U(0, min(cap, base * 2**attempt))``."""

    max_attempts: int = 5
    base_s: float = 1.0
    cap_s: float = 60.0

    def delay(self, attempt: int, rng: Callable[[], float] = random.random) -> float:
        return float(rng() * min(self.cap_s, self.base_s * (2**attempt)))


class FeedClient:
    """HTTP client for the GTFS-RT endpoint that remembers validators between polls."""

    def __init__(
        self,
        client: httpx.Client,
        url: str = FEED_URL,
        retry: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self._client = client
        self.url = url
        self.retry = retry or RetryPolicy()
        self._sleep = sleep
        self._rng = rng
        self._etag: str | None = None
        self._last_modified: str | None = None

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT}
        if self._etag:
            headers["If-None-Match"] = self._etag
        if self._last_modified:
            headers["If-Modified-Since"] = self._last_modified
        return headers

    def fetch(self) -> FetchResult:
        """Fetch the feed once, retrying transient failures."""
        start = time.monotonic()
        last_error = "no attempt made"
        for attempt in range(self.retry.max_attempts):
            wait: float | None = None
            try:
                resp = self._client.get(self.url, headers=self._headers())
            except httpx.TransportError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                if resp.status_code == 304:
                    return FetchResult("not_modified", None, attempt + 1, time.monotonic() - start)
                if resp.status_code == 200:
                    self._etag = resp.headers.get("ETag")
                    self._last_modified = resp.headers.get("Last-Modified")
                    return FetchResult("new", resp.content, attempt + 1, time.monotonic() - start)
                if resp.status_code not in _RETRYABLE_STATUS:
                    raise UpstreamRejectedError(f"HTTP {resp.status_code} from {self.url}")
                last_error = f"HTTP {resp.status_code}"
                wait = _retry_after_seconds(resp.headers.get("Retry-After"))
            if attempt + 1 < self.retry.max_attempts:
                delay = wait if wait is not None else self.retry.delay(attempt, self._rng)
                log.warning(
                    "fetch failed, retrying",
                    extra={"attempt": attempt + 1, "error": last_error, "sleep_s": round(delay, 2)},
                )
                self._sleep(delay)
        raise UpstreamUnavailableError(
            f"{self.url} unavailable after {self.retry.max_attempts} attempts: {last_error}"
        )


def _retry_after_seconds(value: str | None) -> float | None:
    """Parse a ``Retry-After`` header (seconds or HTTP date); ``None`` if absent or invalid."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


def parse_feed(body: bytes) -> Any:
    """Decode a ``FeedMessage``; raise :class:`SchemaDriftError` if it is not one we understand."""
    feed = gtfs_realtime_pb2.FeedMessage()
    try:
        feed.ParseFromString(body)
    except DecodeError as exc:
        raise SchemaDriftError(f"GTFS-RT payload is not a FeedMessage: {exc}") from exc
    if not feed.HasField("header") or not feed.header.gtfs_realtime_version:
        raise SchemaDriftError("GTFS-RT payload has no header")
    if not feed.header.gtfs_realtime_version.startswith("2."):
        raise SchemaDriftError(f"unsupported GTFS-RT version {feed.header.gtfs_realtime_version}")
    if feed.header.incrementality != gtfs_realtime_pb2.FeedHeader.FULL_DATASET:
        raise SchemaDriftError("expected a FULL_DATASET feed")
    return feed
