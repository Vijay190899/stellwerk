"""Hourly-partitioned Parquet sink with atomic file writes.

Layout (Hive-style, readable by DuckDB ``read_parquet('.../**/*.parquet', hive_partitioning=1)``)::

    <root>/date=YYYY-MM-DD/hour=HH/part-<run_id>-<seq>.parquet

Each flush writes new part files; nothing is ever appended to or rewritten in place. A file is
written under a dot-prefixed temporary name, fsynced and then renamed, so readers never see a
partial file and a crash leaves at most an ignorable ``.tmp`` behind.
"""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

log = logging.getLogger(__name__)


def partition_dir(root: Path, ts: datetime) -> Path:
    """Return the hour partition directory for a UTC timestamp."""
    ts = ts.astimezone(UTC)
    return root / f"date={ts:%Y-%m-%d}" / f"hour={ts:%H}"


def write_atomic(table: pa.Table, target: Path) -> None:
    """Write ``table`` to ``target`` via a fsynced temporary file and an atomic rename."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp"
    pq.write_table(table, tmp, compression="zstd")
    fd = os.open(tmp, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    tmp.replace(target)


class HourlyParquetSink:
    """Buffer rows in memory and flush them into hour partitions.

    A flush happens when the buffer reaches ``flush_rows``, when ``flush_interval_s`` has passed
    since the last flush, when the poll moves into a new UTC hour, and on :meth:`close`.
    """

    def __init__(
        self,
        root: Path,
        schema: pa.Schema,
        run_id: str,
        flush_rows: int = 200_000,
        flush_interval_s: float = 300.0,
        clock: Callable[[], float] | None = None,
        on_write: Callable[[Path, int], None] | None = None,
    ) -> None:
        self.root = root
        self.schema = schema
        self.run_id = run_id
        self.flush_rows = flush_rows
        self.flush_interval_s = flush_interval_s
        self._clock = clock or time.monotonic
        self._on_write = on_write
        self._buffer: dict[Path, list[dict[str, object]]] = defaultdict(list)
        self._buffered = 0
        self._seq = 0
        self._last_flush = self._clock()
        self._current_hour: Path | None = None
        self.files_written: list[Path] = []
        self.rows_written = 0

    def add(self, rows: list[dict[str, object]], poll_ts: datetime) -> None:
        """Buffer rows that belong to the poll at ``poll_ts``; flush if a trigger fires."""
        part = partition_dir(self.root, poll_ts)
        if self._current_hour is not None and part != self._current_hour and self._buffered:
            self.flush()
        self._current_hour = part
        if rows:
            self._buffer[part].extend(rows)
            self._buffered += len(rows)
        due = self._clock() - self._last_flush >= self.flush_interval_s
        if self._buffered >= self.flush_rows or (due and self._buffered):
            self.flush()

    def flush(self) -> list[Path]:
        """Write every buffered partition to its own part file."""
        written: list[Path] = []
        for part, rows in self._buffer.items():
            if not rows:
                continue
            self._seq += 1
            target = part / f"part-{self.run_id}-{self._seq:05d}.parquet"
            table = pa.Table.from_pylist(rows, schema=self.schema)
            write_atomic(table, target)
            written.append(target)
            self.rows_written += table.num_rows
            if self._on_write is not None:
                self._on_write(target, table.num_rows)
            log.info("parquet written", extra={"path": str(target), "rows": table.num_rows})
        self._buffer.clear()
        self._buffered = 0
        self._last_flush = self._clock()
        self.files_written.extend(written)
        return written

    @property
    def buffered_rows(self) -> int:
        return self._buffered

    def close(self) -> list[Path]:
        """Flush whatever is left. Safe to call more than once."""
        return self.flush()
