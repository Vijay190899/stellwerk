"""Backfill monthly history from the Hugging Face dataset ``piebro/deutsche-bahn-data``.

Three tables are downloaded per month (see docs/data-card.md):

* ``monthly_processed_data``: one row per stop, final actual times (labels).
* ``monthly_processed_data_change``: one row per stop per API snapshot with DB's changed
  (predicted or actual) times at that snapshot (DB's own forecast).
* ``monthly_processed_data_plan``: one row per stop per plan snapshot (planned times).

Downloads are pinned to a dataset revision and fingerprinted with SHA-256 so that every result
can name the exact bytes it was computed from.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from stellwerk.errors import ConfigurationError, UpstreamUnavailableError

log = logging.getLogger(__name__)

REPO_ID = "piebro/deutsche-bahn-data"
# Revision used for every result in this repository. Bump deliberately and re-run `make eval`.
DEFAULT_REVISION = "c1d8050dfc36a6ab6651de4a9704f193134f4328"
TABLES = ("monthly_processed_data", "monthly_processed_data_change", "monthly_processed_data_plan")
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class Downloader(Protocol):
    """The subset of ``huggingface_hub.hf_hub_download`` used here (injectable for tests)."""

    def __call__(
        self,
        *,
        repo_id: str,
        filename: str,
        repo_type: str,
        revision: str,
        local_dir: str,
    ) -> str: ...


@dataclass(frozen=True)
class FileRecord:
    """One downloaded file and its fingerprint."""

    table: str
    month: str
    path: str
    bytes: int
    sha256: str


def validate_months(months: Iterable[str]) -> list[str]:
    """Return months sorted, raising on anything that is not ``YYYY-MM``."""
    out = sorted(set(months))
    bad = [m for m in out if not _MONTH.match(m)]
    if bad or not out:
        raise ConfigurationError(f"months must be YYYY-MM, got {bad or 'nothing'}")
    return out


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    """Stream a file through SHA-256."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def _default_downloader() -> Downloader:
    from huggingface_hub import hf_hub_download

    fn: Downloader = hf_hub_download
    return fn


def backfill(
    months: Iterable[str],
    out_dir: Path,
    revision: str = DEFAULT_REVISION,
    tables: Iterable[str] = TABLES,
    downloader: Downloader | None = None,
    hasher: Callable[[Path], str] = sha256_file,
) -> list[FileRecord]:
    """Download the requested months and write ``manifest.json`` next to them."""
    download = downloader or _default_downloader()
    records: list[FileRecord] = []
    # hf_hub_download returns absolute paths; resolve so relative_to() works for any caller
    # input (FAIL-001).
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    local: Path
    for month in validate_months(months):
        for table in tables:
            if table not in TABLES:
                raise ConfigurationError(f"unknown table {table!r}")
            filename = f"{table}/data-{month}.parquet"
            log.info("downloading", extra={"file": filename, "revision": revision})
            try:
                local = Path(
                    download(
                        repo_id=REPO_ID,
                        filename=filename,
                        repo_type="dataset",
                        revision=revision,
                        local_dir=str(out_dir),
                    )
                )
            except (OSError, ConnectionError) as exc:  # network errors surface as OSError
                raise UpstreamUnavailableError(f"download of {filename} failed: {exc}") from exc
            rec = FileRecord(
                table=table,
                month=month,
                path=str(local.relative_to(out_dir)),
                bytes=local.stat().st_size,
                sha256=hasher(local),
            )
            log.info("downloaded", extra=asdict(rec))
            records.append(rec)
    write_manifest(out_dir, revision, records)
    return records


def write_manifest(out_dir: Path, revision: str, records: list[FileRecord]) -> Path:
    """Merge ``records`` into ``out_dir/manifest.json`` (keyed by path) and return its path."""
    path = out_dir / "manifest.json"
    existing: dict[str, dict[str, object]] = {}
    if path.exists():
        existing = {r["path"]: r for r in json.loads(path.read_text())["files"]}
    for rec in records:
        existing[rec.path] = asdict(rec)
    manifest = {
        "repo_id": REPO_ID,
        "revision": revision,
        "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": sorted(existing.values(), key=lambda r: str(r["path"])),
    }
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    return path
