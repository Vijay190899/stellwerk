"""Static GTFS: download the gtfs.de rail feeds and build a ``trip_id -> rail trip`` index.

gtfs.de publishes the free static feed in three parts: ``fv_free`` (long-distance rail),
``rv_free`` (regional rail including S-Bahn) and ``nv_free`` (local transit). The realtime feed
covers all three. The collector keeps a GTFS-RT trip update only if its ``trip_id`` belongs to a
route whose ``route_type`` is rail (2, or extended types 100-117). Checked on 2026-12-17: the
``nv_free`` feed contains no rail route types, so the two rail feeds are sufficient (ADR-0010).
"""

from __future__ import annotations

import csv
import io
import logging
import zipfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import httpx

from stellwerk.categories import train_category
from stellwerk.errors import SchemaDriftError, UpstreamRejectedError, UpstreamUnavailableError

log = logging.getLogger(__name__)

STATIC_FEEDS: Final[dict[str, str]] = {
    "fv_free": "https://download.gtfs.de/germany/fv_free/latest.zip",
    "rv_free": "https://download.gtfs.de/germany/rv_free/latest.zip",
}
RAIL_ROUTE_TYPES: Final = frozenset({2, *range(100, 118)})
_REQUIRED: Final[dict[str, set[str]]] = {
    "routes.txt": {"route_id", "route_short_name", "route_type", "agency_id"},
    "trips.txt": {"route_id", "trip_id"},
}


@dataclass(frozen=True, slots=True)
class RailTrip:
    """Static attributes of one rail trip that the collector attaches to every update."""

    route_id: str
    route_short_name: str
    category: str
    feed: str


@dataclass(frozen=True)
class RailTripIndex:
    """Lookup from GTFS ``trip_id`` to :class:`RailTrip`, built from one or more static zips."""

    trips: Mapping[str, RailTrip]
    feed_version: str

    def get(self, trip_id: str) -> RailTrip | None:
        return self.trips.get(trip_id)

    def __len__(self) -> int:
        return len(self.trips)

    @classmethod
    def from_zips(cls, paths: Iterable[Path]) -> RailTripIndex:
        trips: dict[str, RailTrip] = {}
        versions: list[str] = []
        for path in sorted(paths):
            feed = path.stem
            with zipfile.ZipFile(path) as zf:
                versions.append(f"{feed}:{_feed_version(zf)}")
                routes = {
                    r["route_id"]: r
                    for r in _read_csv(zf, "routes.txt")
                    if _int_or_none(r["route_type"]) in RAIL_ROUTE_TYPES
                }
                for row in _read_csv(zf, "trips.txt"):
                    route = routes.get(row["route_id"])
                    if route is None:
                        continue
                    name = route["route_short_name"].strip()
                    trips[row["trip_id"]] = RailTrip(
                        route_id=route["route_id"],
                        route_short_name=name,
                        category=train_category(name),
                        feed=feed,
                    )
        if not trips:
            raise SchemaDriftError("static GTFS contained no rail trips")
        log.info("rail index built", extra={"rail_trips": len(trips), "feed_version": versions})
        return cls(trips=trips, feed_version="|".join(versions))


def _read_csv(zf: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    try:
        raw = zf.open(name)
    except KeyError as exc:
        raise SchemaDriftError(f"{name} missing from static GTFS") from exc
    with raw, io.TextIOWrapper(raw, encoding="utf-8-sig") as text:
        reader = csv.DictReader(text)
        missing = _REQUIRED.get(name, set()) - set(reader.fieldnames or [])
        if missing:
            raise SchemaDriftError(f"{name} lacks columns {sorted(missing)}")
        return list(reader)


def _feed_version(zf: zipfile.ZipFile) -> str:
    try:
        rows = _read_csv(zf, "feed_info.txt")
    except SchemaDriftError:
        return "unknown"
    return rows[0].get("feed_version", "unknown") if rows else "unknown"


def _int_or_none(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def ensure_static(
    static_dir: Path,
    client: httpx.Client,
    feeds: Mapping[str, str] | None = None,
) -> list[Path]:
    """Download each static feed if it changed (conditional GET on a stored ETag).

    Files are written to a temporary name and renamed, so a crash never leaves a truncated zip.
    Returns the local zip paths.
    """
    static_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for name, url in (feeds if feeds is not None else STATIC_FEEDS).items():
        target = static_dir / f"{name}.zip"
        etag_file = static_dir / f"{name}.etag"
        headers = {}
        if target.exists() and etag_file.exists():
            headers["If-None-Match"] = etag_file.read_text().strip()
        try:
            resp = client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            if target.exists():
                log.warning("static refresh failed, keeping cached copy", extra={"feed": name})
                paths.append(target)
                continue
            raise UpstreamUnavailableError(f"static feed {name}: {exc}") from exc
        if resp.status_code == 304:
            paths.append(target)
            continue
        if resp.status_code >= 400:
            if target.exists():
                paths.append(target)
                continue
            raise UpstreamRejectedError(f"static feed {name}: HTTP {resp.status_code}")
        tmp = target.with_suffix(".zip.tmp")
        tmp.write_bytes(resp.content)
        tmp.replace(target)
        if etag := resp.headers.get("ETag"):
            etag_file.write_text(etag)
        log.info("static feed updated", extra={"feed": name, "bytes": len(resp.content)})
        paths.append(target)
    return paths
