"""Adapter: staged piebro history (``stops``, ``changes``) to the event schema.

:func:`stellwerk.history.tables.stage` already reduces the piebro tables to one row per stop and
one row per stop per snapshot, with naive local timestamps. This adapter only renames columns,
as views, so nothing is copied and the history keeps its exact values and types.

* ``stop_key`` is DB's stop ``id``; ``ride_key`` the id without its stop index (FAIL-003).
* ``station`` is the EVA number; ``seq`` is DB's ``train_line_station_num``.
* ``events`` are the change snapshots: DB's changed arrival/departure time at ``snapshot_ts``.
* ``outcomes.final_arr`` is the processed final arrival time. It is DB's last reported value,
  often its own last forecast (FAIL-002); it is used for labels only.
"""

from __future__ import annotations

import duckdb

from stellwerk.features import schema


def create_views(con: duckdb.DuckDBPyConnection, check: bool = True) -> None:
    """Create ``plan``, ``events`` and ``outcomes`` views over the staged history tables."""
    con.execute(
        """
        CREATE OR REPLACE TEMP VIEW plan AS
        SELECT id AS stop_key, ride_key, eva AS station, station_name, train_type, category,
               seq, pa AS planned_arr, pd AS planned_dep,
               arrival_canceled, additional_stop, replacement_train
        FROM stops
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP VIEW events AS
        SELECT id AS stop_key, ts AS snapshot_ts, ca AS arr_time, cd AS dep_time
        FROM changes
        """
    )
    con.execute(
        "CREATE OR REPLACE TEMP VIEW outcomes AS SELECT id AS stop_key, fa AS final_arr FROM stops"
    )
    if check:
        schema.check(con, ("plan", "events", "outcomes"))
