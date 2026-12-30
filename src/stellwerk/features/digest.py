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
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from stellwerk.errors import DataContractError

DEFAULT_KEYS = ("t", "id")


def _values_bytes(arr: pa.Array) -> bytes:
    t = arr.type
    if pa.types.is_string(t) or pa.types.is_large_string(t):
        filled = pc.fill_null(arr, "")
        lengths = np.asarray(pc.binary_length(filled).to_numpy(zero_copy_only=False), np.int64)
        return lengths.tobytes() + "".join(filled.to_pylist()).encode("utf-8")
    if pa.types.is_timestamp(t) or pa.types.is_date(t) or pa.types.is_duration(t):
        return bytes(pc.fill_null(arr.cast(pa.int64()), 0).to_numpy().tobytes())
    if pa.types.is_boolean(t):
        filled = pc.fill_null(arr, False).to_numpy(zero_copy_only=False)
        return np.asarray(filled, dtype=np.uint8).tobytes()
    if pa.types.is_integer(t) or pa.types.is_floating(t):
        zero = pa.scalar(0, type=t)
        return bytes(pc.fill_null(arr, zero).to_numpy().tobytes())
    raise DataContractError(f"digest does not support column type {t}")


def column_digest(name: str, column: pa.ChunkedArray | pa.Array) -> str:
    """SHA-256 of one column: name, type, validity and values."""
    arr = column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column
    h = hashlib.sha256()
    h.update(name.encode("utf-8") + b"\x00" + str(arr.type).encode("utf-8") + b"\x00")
    valid = np.asarray(arr.is_valid().to_numpy(zero_copy_only=False), dtype=np.uint8)
    h.update(np.packbits(valid).tobytes())
    h.update(_values_bytes(arr))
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


def table_digest(table: pa.Table, keys: Sequence[str] = DEFAULT_KEYS) -> TableDigest:
    """Digest of ``table`` after sorting by ``keys``, which must identify rows uniquely."""
    missing = [k for k in keys if k not in table.column_names]
    if missing:
        raise DataContractError(f"digest keys {missing} not in table")
    ordered = table.sort_by([(k, "ascending") for k in keys])
    n_keys = ordered.select(list(keys)).group_by(list(keys)).aggregate([]).num_rows
    if n_keys != ordered.num_rows:
        raise DataContractError(f"keys {list(keys)} do not identify rows uniquely")
    columns = {name: column_digest(name, ordered.column(name)) for name in ordered.column_names}
    total = hashlib.sha256("\n".join(f"{n}:{d}" for n, d in columns.items()).encode("utf-8"))
    return TableDigest(ordered.num_rows, f"sha256:{total.hexdigest()}", columns)


def parquet_digest(path: Path, keys: Sequence[str] = DEFAULT_KEYS) -> TableDigest:
    """:func:`table_digest` of a Parquet file."""
    return table_digest(pq.read_table(path), keys)
