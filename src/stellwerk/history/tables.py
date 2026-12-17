"""Stage the piebro monthly tables into DuckDB with the columns this project uses.

Two staged tables come out of this module:

``stops``
    One row per planned or additional stop (from ``monthly_processed_data``), keyed by the DB
    stop ``id``. ``ride_key`` is the stop id without its trailing stop index. The column
    ``train_line_ride_id`` alone is *not* unique per day (FAIL-003).

``changes``
    One row per stop per API snapshot (from ``monthly_processed_data_change``), with DB's
    changed time ``ca``/``cd`` at snapshot time ``ts``. Change rows rarely carry planned times
    (FAIL-002), so planned times always come from ``stops``.

All timestamps are naive Europe/Berlin local time, exactly as published.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import duckdb

from stellwerk.categories import train_category
from stellwerk.errors import ConfigurationError, SchemaDriftError

STOP_COLUMNS = {
    "id",
    "eva",
    "station_name",
    "train_type",
    "train_number",
    "line_number",
    "train_line_station_num",
    "arrival_planned_time",
    "arrival_change_time",
    "departure_planned_time",
    "departure_change_time",
    "arrival_is_canceled",
    "departure_is_canceled",
    "is_additional_stop",
    "is_replacement_train",
}
CHANGE_COLUMNS = {
    "id",
    "eva",
    "snapshot_timestamp",
    "arrival_change_time",
    "departure_change_time",
    "arrival_cancellation_time",
}


def connect(
    db_path: Path | None = None, memory_limit: str = "4GB", threads: int = 4
) -> duckdb.DuckDBPyConnection:
    """Open DuckDB with the memory budget shared with other jobs on this machine."""
    if db_path is not None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path) if db_path else ":memory:")
    con.execute("SET enable_progress_bar=false")
    con.execute(f"SET memory_limit='{memory_limit}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    if db_path is not None:
        tmp = db_path.parent / "duckdb_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory='{tmp}'")
    con.create_function("train_category", train_category, ["VARCHAR"], "VARCHAR")
    return con


def scalar(con: duckdb.DuckDBPyConnection, sql: str) -> float:
    """Run a one-value query and return it as float (0.0 for NULL).

    ``fetchall`` (not ``fetchone``) so the result is fully consumed: DuckDB 2 refuses new work on
    a connection with an unfinished result.
    """
    rows = con.execute(sql).fetchall()
    if not rows or rows[0][0] is None:
        return 0.0
    return float(rows[0][0])


def month_files(raw_dir: Path, table: str, months: Iterable[str]) -> list[str]:
    """Return the Parquet paths for ``table`` and ``months``; raise if any is missing."""
    paths = [raw_dir / table / f"data-{m}.parquet" for m in sorted(months)]
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise ConfigurationError(f"missing input files (run `make data`): {missing}")
    return [str(p) for p in paths]


def _check_columns(con: duckdb.DuckDBPyConnection, files: list[str], required: set[str]) -> None:
    cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({files!r})").fetchall()}
    missing = required - cols
    if missing:
        raise SchemaDriftError(f"input lacks columns {sorted(missing)}: {files}")


def stage(con: duckdb.DuckDBPyConnection, raw_dir: Path, months: Iterable[str]) -> dict[str, int]:
    """Create ``stops`` and ``changes`` for the given months and return their row counts."""
    months = list(months)
    stop_files = month_files(raw_dir, "monthly_processed_data", months)
    change_files = month_files(raw_dir, "monthly_processed_data_change", months)
    _check_columns(con, stop_files, STOP_COLUMNS)
    _check_columns(con, change_files, CHANGE_COLUMNS)
    con.execute(
        f"""
        CREATE OR REPLACE TABLE stops AS
        SELECT DISTINCT ON (id)
            id, eva, station_name, train_type, train_number, line_number,
            -- Private operators report their brand (HLB, ODEG, NX, ...) as train_type; the
            -- product (RB90, RE1, S6) is in the line number (FAIL-014).
            coalesce(nullif(train_category(train_type), 'other'),
                     train_category(line_number), 'other') AS category,
            regexp_replace(id, '-[0-9]+$', '') AS ride_key,
            train_line_station_num AS seq,
            arrival_planned_time AS pa, arrival_change_time AS fa,
            departure_planned_time AS pd, departure_change_time AS fd,
            coalesce(arrival_is_canceled, false) AS arrival_canceled,
            coalesce(departure_is_canceled, false) AS departure_canceled,
            coalesce(is_additional_stop, false) AS additional_stop,
            coalesce(is_replacement_train, false) AS replacement_train
        FROM read_parquet({stop_files!r})
        """
    )
    # Adjacent monthly change files overlap on boundary days; DISTINCT ON removes the duplicates.
    con.execute(
        f"""
        CREATE OR REPLACE TABLE changes AS
        SELECT DISTINCT ON (c.id, c.snapshot_timestamp)
            c.id, c.eva, c.snapshot_timestamp AS ts,
            c.arrival_change_time AS ca, c.departure_change_time AS cd,
            c.arrival_cancellation_time AS ca_cancel
        FROM read_parquet({change_files!r}) c
        SEMI JOIN stops s ON s.id = c.id
        """
    )
    return {
        "stops": int(scalar(con, "SELECT count(*) FROM stops")),
        "changes": int(scalar(con, "SELECT count(*) FROM changes")),
    }
