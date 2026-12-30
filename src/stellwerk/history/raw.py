"""piebro's raw API archive: DB's timetable, changes and station data for single days.

piebro publishes monthly processed tables only for complete months. For days after the last
complete month the raw API responses are the only DB history: ``raw_data/year=Y/month=M/day=D``
holds hourly Parquet files with one row per request (``timestamp`` in UTC, ``url``,
``api_name``, ``response_data``). A day's requests can spill into the next day's folder (the
evening run), so both folders are listed and files are selected by their ``date_<day>_`` prefix.

Three APIs are parsed here (all CC BY 4.0, Deutsche Bahn, via piebro):

* ``timetables/v1/plan/<eva>/<yymmdd>/<HH>``: planned stops (XML);
* ``timetables/v1/fchg/<eva>``: DB's changed times at request time (XML);
* ``station-data/v2/stations?category=N``: StaDa stations with EVA numbers and coordinates (JSON).

Response bodies are untrusted input: they are parsed as data with the standard library's
expat-based parser (no external entities) and never executed.
"""

from __future__ import annotations

import json
import logging
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Final, Protocol
from zoneinfo import ZoneInfo

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from stellwerk.errors import ConfigurationError, SchemaDriftError, UpstreamUnavailableError
from stellwerk.history.backfill import REPO_ID, Downloader, sha256_file

log = logging.getLogger(__name__)

# Revision of the Hugging Face dataset used for the raw days (2026-12-30). Bump deliberately.
RAW_REVISION: Final = "c974f36764d2fd2c65b40c1e3778355278b9a122"
BERLIN: Final = ZoneInfo("Europe/Berlin")
RAW_COLUMNS: Final = {"timestamp", "url", "api_name", "response_data", "status_code"}


class Lister(Protocol):
    """Return the file paths under one folder of the dataset at a revision."""

    def __call__(self, folder: str, revision: str) -> list[str]: ...


def _default_lister() -> Lister:
    from huggingface_hub import HfApi

    api = HfApi()

    def list_folder(folder: str, revision: str) -> list[str]:
        try:
            entries = api.list_repo_tree(
                REPO_ID, path_in_repo=folder, revision=revision, repo_type="dataset"
            )
            return [e.path for e in entries]
        except Exception as exc:  # huggingface_hub raises its own HTTP error types
            raise UpstreamUnavailableError(f"listing {folder} failed: {exc}") from exc

    return list_folder


def _default_downloader() -> Downloader:
    from huggingface_hub import hf_hub_download

    fn: Downloader = hf_hub_download
    return fn


@dataclass(frozen=True)
class RawFile:
    """One downloaded raw file and its fingerprint."""

    day: str
    path: str
    bytes: int
    sha256: str


def day_files(day: date, lister: Lister, revision: str) -> list[str]:
    """Raw files whose requests started on ``day`` (UTC), from its folder and the next."""
    prefix = f"date_{day.isoformat()}_"
    found: list[str] = []
    for d in (day, day + timedelta(days=1)):
        folder = f"raw_data/year={d.year}/month={d.month}/day={d.day}"
        found += [p for p in lister(folder, revision) if Path(p).name.startswith(prefix)]
    return sorted(found)


def backfill_days(
    days: Iterable[date],
    out_dir: Path,
    revision: str = RAW_REVISION,
    lister: Lister | None = None,
    downloader: Downloader | None = None,
    hasher: Callable[[Path], str] = sha256_file,
) -> list[RawFile]:
    """Download the raw files of ``days`` and merge them into ``out_dir/raw_manifest.json``."""
    list_folder = lister or _default_lister()
    download = downloader or _default_downloader()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    records: list[RawFile] = []
    for day in sorted(set(days)):
        files = day_files(day, list_folder, revision)
        if not files:
            raise ConfigurationError(f"no raw files for {day} at revision {revision}")
        for name in files:
            try:
                local = Path(
                    download(
                        repo_id=REPO_ID,
                        filename=name,
                        repo_type="dataset",
                        revision=revision,
                        local_dir=str(out_dir),
                    )
                )
            except (OSError, ConnectionError) as exc:
                raise UpstreamUnavailableError(f"download of {name} failed: {exc}") from exc
            rec = RawFile(
                day=day.isoformat(),
                path=str(local.relative_to(out_dir)),
                bytes=local.stat().st_size,
                sha256=hasher(local),
            )
            log.info("downloaded", extra=asdict(rec))
            records.append(rec)
    manifest = out_dir / "raw_manifest.json"
    existing: dict[str, dict[str, Any]] = {}
    if manifest.exists():
        existing = {r["path"]: r for r in json.loads(manifest.read_text())["files"]}
    for rec in records:
        existing[rec.path] = asdict(rec)
    manifest.write_text(
        json.dumps(
            {
                "repo_id": REPO_ID,
                "revision": revision,
                "files": sorted(existing.values(), key=lambda r: str(r["path"])),
            },
            indent=2,
        )
        + "\n"
    )
    return records


def raw_files(raw_dir: Path, day: date) -> list[str]:
    """Local raw files of ``day`` (as downloaded by :func:`backfill_days`)."""
    prefix = f"date_{day.isoformat()}_"
    files = sorted(str(p) for p in raw_dir.rglob("*.parquet") if p.name.startswith(prefix))
    if not files:
        raise ConfigurationError(f"no raw files for {day} under {raw_dir} (run backfill-raw)")
    return files


def responses(
    con: duckdb.DuckDBPyConnection, files: list[str], api: str, batch: int = 500
) -> Iterator[tuple[datetime, str, str]]:
    """``(request time UTC, url, body)`` of successful responses of one API, in batches."""
    cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({files!r})").fetchall()}
    missing = RAW_COLUMNS - cols
    if missing:
        raise SchemaDriftError(f"raw files lack columns {sorted(missing)}")
    cur = con.execute(
        f"""
        SELECT timestamp, url, response_data FROM read_parquet({files!r})
        WHERE api_name = '{api}' AND status_code = '200' AND response_data IS NOT NULL
        ORDER BY timestamp, url
        """
    )
    while rows := cur.fetchmany(batch):
        for ts, url, body in rows:
            yield ts.replace(tzinfo=UTC), url, body


def eva8(value: object) -> str:
    """EVA number as piebro's processed tables write it: eight digits, zero-padded."""
    return f"{int(str(value)):08d}"


def db_time(value: str | None) -> datetime | None:
    """DB Timetables ``yymmddHHMM`` (local time) as a naive datetime."""
    if not value:
        return None
    return datetime.strptime(value, "%y%m%d%H%M")


PLAN_SCHEMA: Final = pa.schema(
    [
        ("stop_id", pa.string()),
        ("ride_key", pa.string()),
        ("idx", pa.int32()),
        ("eva", pa.string()),
        ("station_name", pa.string()),
        ("category_label", pa.string()),
        ("train_number", pa.string()),
        ("line", pa.string()),
        ("pa", pa.timestamp("us")),
        ("pd", pa.timestamp("us")),
    ]
)
STATIONS_SCHEMA: Final = pa.schema(
    [
        ("eva", pa.string()),
        ("name", pa.string()),
        ("lon", pa.float64()),
        ("lat", pa.float64()),
        ("is_main", pa.bool_()),
        ("stada_number", pa.int64()),
        ("stada_category", pa.int64()),
    ]
)
CHANGES_SCHEMA: Final = pa.schema(
    [
        ("stop_id", pa.string()),
        ("eva", pa.string()),
        ("snapshot_local", pa.timestamp("us")),
        ("ca", pa.timestamp("us")),
        ("cd", pa.timestamp("us")),
        ("arrival_cancelled", pa.bool_()),
    ]
)


def parse_plan(url: str, body: str) -> list[dict[str, Any]]:
    """Rows of one ``plan`` response: one per stop (``s`` element)."""
    eva = eva8(url.rstrip("/").split("/")[-3])
    root = ET.fromstring(body)
    out = []
    for s in root.findall("s"):
        sid = s.get("id") or ""
        ride, _, idx = sid.rpartition("-")
        tl, ar, dp = s.find("tl"), s.find("ar"), s.find("dp")
        if not ride or not idx.isdigit() or tl is None:
            continue
        event = ar if ar is not None else dp
        line = event.get("l") if event is not None else None
        out.append(
            {
                "stop_id": sid,
                "ride_key": ride,
                "idx": int(idx),
                "eva": eva,
                "station_name": root.get("station"),
                "category_label": tl.get("c"),
                "train_number": tl.get("n"),
                "line": line,
                "pa": db_time(ar.get("pt")) if ar is not None else None,
                "pd": db_time(dp.get("pt")) if dp is not None else None,
            }
        )
    return out


def parse_changes(requested: datetime, body: str) -> list[dict[str, Any]]:
    """Rows of one ``fchg`` response: DB's changed times per stop at request time."""
    root = ET.fromstring(body)
    local = requested.astimezone(BERLIN).replace(tzinfo=None)
    out = []
    for s in root.findall("s"):
        ar, dp = s.find("ar"), s.find("dp")
        if s.get("eva") is None:
            continue
        out.append(
            {
                "stop_id": s.get("id"),
                "eva": eva8(s.get("eva")),
                "snapshot_local": local,
                "ca": db_time(ar.get("ct")) if ar is not None else None,
                "cd": db_time(dp.get("ct")) if dp is not None else None,
                "arrival_cancelled": ar is not None and ar.get("cs") == "c",
            }
        )
    return out


def parse_stations(body: str) -> list[dict[str, Any]]:
    """One row per StaDa EVA number: station name, coordinates, main-EVA flag."""
    data = json.loads(body)
    out = []
    for st in data.get("result", []):
        for ev in st.get("evaNumbers", []):
            coords = (ev.get("geographicCoordinates") or {}).get("coordinates") or [None, None]
            out.append(
                {
                    "eva": eva8(ev["number"]),
                    "name": st.get("name"),
                    "lon": coords[0],
                    "lat": coords[1],
                    "is_main": bool(ev.get("isMain")),
                    "stada_number": st.get("number"),
                    "stada_category": st.get("category"),
                }
            )
    return out


@dataclass(frozen=True)
class ParsedDay:
    """Where the parsed tables of one raw day were written, and their sizes."""

    plan: Path
    changes: Path
    stations: Path
    counts: dict[str, int]


def _write_batches(
    path: Path, schema: pa.Schema, rows: Iterator[dict[str, Any]], batch: int = 50_000
) -> int:
    """Stream rows to Parquet in batches; return the row count."""
    n = 0
    with pq.ParquetWriter(path, schema) as writer:
        buf: list[dict[str, Any]] = []
        for row in rows:
            buf.append(row)
            if len(buf) >= batch:
                writer.write_table(pa.Table.from_pylist(buf, schema=schema))
                n += len(buf)
                buf = []
        if buf or n == 0:
            writer.write_table(pa.Table.from_pylist(buf, schema=schema))
            n += len(buf)
    return n


def parse_day(con: duckdb.DuckDBPyConnection, raw_dir: Path, day: date, out_dir: Path) -> ParsedDay:
    """Parse plan, changes and stations of ``day`` into three Parquet files under ``out_dir``."""
    files = raw_files(raw_dir, day)
    out_dir.mkdir(parents=True, exist_ok=True)

    def plan_rows() -> Iterator[dict[str, Any]]:
        seen: set[str] = set()  # a stop can appear in two hourly slices
        for _, url, body in responses(con, files, "timetables/v1/plan"):
            if f"/{day:%y%m%d}/" not in url:
                continue
            for row in parse_plan(url, body):
                if row["stop_id"] not in seen:
                    seen.add(row["stop_id"])
                    yield row

    def change_rows() -> Iterator[dict[str, Any]]:
        for ts, _, body in responses(con, files, "timetables/v1/fchg"):
            yield from parse_changes(ts, body)

    stations: dict[str, dict[str, Any]] = {}
    for _, _, body in responses(con, files, "station-data/v2/stations"):
        for row in parse_stations(body):
            stations[row["eva"]] = row  # the last run of the day wins
    plan_path = out_dir / f"db-plan-{day}.parquet"
    changes_path = out_dir / f"db-changes-{day}.parquet"
    stations_path = out_dir / f"stada-{day}.parquet"
    counts = {
        "plan_stops": _write_batches(plan_path, PLAN_SCHEMA, plan_rows()),
        "change_rows": _write_batches(changes_path, CHANGES_SCHEMA, change_rows()),
        "stada_eva": len(stations),
    }
    pq.write_table(
        pa.Table.from_pylist(list(stations.values()), schema=STATIONS_SCHEMA), stations_path
    )
    return ParsedDay(plan=plan_path, changes=changes_path, stations=stations_path, counts=counts)


def request_stats(con: duckdb.DuckDBPyConnection, files: list[str], day: date) -> dict[str, Any]:
    """How complete the day's plan requests are: stations, hours, failed requests."""
    row = con.execute(
        f"""
        SELECT count(DISTINCT split_part(url, '/', -3)), count(DISTINCT split_part(url, '/', -1)),
               count(*), sum((status_code IS DISTINCT FROM '200')::INT),
               min(split_part(url, '/', -1)), max(split_part(url, '/', -1))
        FROM read_parquet({files!r})
        WHERE api_name = 'timetables/v1/plan' AND split_part(url, '/', -2) = '{day:%y%m%d}'
        """
    ).fetchall()[0]
    stamps = [
        r[0]
        for r in con.execute(
            f"SELECT timestamp FROM read_parquet({files!r}) "
            "WHERE api_name = 'timetables/v1/fchg' ORDER BY 1"
        ).fetchall()
    ]
    runs: list[list[datetime]] = []
    for ts in stamps:  # a run is a burst of requests; runs are hours apart
        if runs and ts - runs[-1][-1] < timedelta(minutes=30):
            runs[-1].append(ts)
        else:
            runs.append([ts])
    return {
        "plan_stations": row[0],
        "plan_hours": row[1],
        "plan_requests": row[2],
        "plan_requests_failed": int(row[3]),
        "plan_first_hour": row[4],
        "plan_last_hour": row[5],
        "fchg_runs_utc": [
            {"first": str(r[0]), "last": str(r[-1]), "requests": len(r)} for r in runs
        ],
    }
