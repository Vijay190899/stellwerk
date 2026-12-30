"""Content digest of a table, independent of file layout, row order and chunking.

The golden test (ADR-0012) compares the feature table built by the source-neutral feature
module with the one built by the code it replaced. File fingerprints change when the Parquet
writer changes (row-group sizes, compression, statistics) even if every value is equal, so the
comparison uses a digest of the table's content instead:

* rows are sorted by the key columns (which must identify a row);
* each column contributes its name, Arrow type, validity bitmap and the raw bytes of its values
  (floats bit for bit, so ``0.0`` and ``-0.0`` differ; null slots are zero-filled);
* the table digest is SHA-256 over the per-column digests in schema order.

Two tables have the same digest exactly when they have the same column names and types in the
same order, the same rows, and bit-identical values.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from stellwerk.errors import DataContractError

DEFAULT_KEYS = ("t", "id")


def _update_values(h: Any, arr: pa.Array) -> None:
    """Feed the raw bytes of ``arr``'s values into ``h`` without building Python objects."""
    t = arr.type
    if pa.types.is_string(t) or pa.types.is_large_string(t):
        filled = pc.fill_null(arr, "")
        width = np.int64 if pa.types.is_large_string(t) else np.int32
        offsets = np.frombuffer(filled.buffers()[1], dtype=width)
        offsets = offsets[filled.offset : filled.offset + len(filled) + 1]
        h.update(np.diff(offsets).astype(np.int64).tobytes())
        data = filled.buffers()[2]
        if data is not None:
            h.update(memoryview(data)[int(offsets[0]) : int(offsets[-1])])
        return
    if pa.types.is_timestamp(t) or pa.types.is_date(t) or pa.types.is_duration(t):
        h.update(pc.fill_null(arr.cast(pa.int64()), 0).to_numpy().tobytes())
        return
    if pa.types.is_boolean(t):
        filled = pc.fill_null(arr, False).to_numpy(zero_copy_only=False)
        h.update(np.asarray(filled, dtype=np.uint8).tobytes())
        return
    if pa.types.is_integer(t) or pa.types.is_floating(t):
        h.update(pc.fill_null(arr, pa.scalar(0, type=t)).to_numpy().tobytes())
        return
    raise DataContractError(f"digest does not support column type {t}")


def column_digest(name: str, column: pa.ChunkedArray | pa.Array) -> str:
    """SHA-256 of one column: name, type, validity and values."""
    arr = column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column
    h = hashlib.sha256()
    h.update(name.encode("utf-8") + b"\x00" + str(arr.type).encode("utf-8") + b"\x00")
    valid = np.asarray(arr.is_valid().to_numpy(zero_copy_only=False), dtype=np.uint8)
    h.update(np.packbits(valid).tobytes())
    _update_values(h, arr)
    return h.hexdigest()


@dataclass(frozen=True)
class TableDigest:
    """Row count, whole-table digest and per-column digests (to name a differing column)."""

    rows: int
    digest: str
    columns: dict[str, str]

    def differing_columns(self, other: TableDigest) -> list[str]:
        """Columns whose digests differ, including columns present on one side only."""
        names = list(dict.fromkeys([*self.columns, *other.columns]))
        return [n for n in names if self.columns.get(n) != other.columns.get(n)]


def _row_order(keys_table: pa.Table, keys: Sequence[str]) -> pa.Array:
    """Indices that sort the rows by ``keys``; raise if two rows share all key values."""
    order = pc.sort_indices(keys_table, sort_keys=[(k, "ascending") for k in keys])
    n = keys_table.num_rows
    if n > 1:
        same = None
        for k in keys:
            col = keys_table.column(k).take(order)
            eq = pc.equal(col.slice(1), col.slice(0, n - 1))
            same = eq if same is None else pc.and_(same, eq)
        if pc.any(same).as_py():
            raise DataContractError(f"keys {list(keys)} do not identify rows uniquely")
    return order


def _digest(
    names: list[str], keys: Sequence[str], read: Callable[[list[str]], pa.Table]
) -> TableDigest:
    """Digest built one column at a time, so memory holds the keys and one column at most."""
    missing = [k for k in keys if k not in names]
    if missing:
        raise DataContractError(f"digest keys {missing} not in table")
    order = _row_order(read(list(keys)), keys)
    columns = {}
    for name in names:
        columns[name] = column_digest(name, read([name]).column(0).take(order))
    total = hashlib.sha256("\n".join(f"{n}:{d}" for n, d in columns.items()).encode("utf-8"))
    return TableDigest(len(order), f"sha256:{total.hexdigest()}", columns)


def table_digest(table: pa.Table, keys: Sequence[str] = DEFAULT_KEYS) -> TableDigest:
    """Digest of ``table`` after sorting by ``keys``, which must identify rows uniquely."""
    return _digest(table.column_names, keys, table.select)


def parquet_digest(path: Path, keys: Sequence[str] = DEFAULT_KEYS) -> TableDigest:
    """:func:`table_digest` of a Parquet file, reading one column at a time (FAIL-022)."""
    pf = pq.ParquetFile(path)
    return _digest(pf.schema_arrow.names, keys, lambda cols: pf.read(columns=cols))
