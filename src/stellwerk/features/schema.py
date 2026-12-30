"""The source-neutral event schema that every feature is computed from (ADR-0012, decision 3).

History (DB Timetables via piebro) and live data (gtfs.de GTFS-RT) disagree on identifiers,
cadence and time zones. Each source has an adapter that writes three DuckDB relations in this
schema; the feature module (:mod:`stellwerk.features.compute`) reads only these.

``plan`` — one row per planned stop of a ride
    ``stop_key`` (unique), ``ride_key`` (one train on one service day), ``station``,
    ``station_name``, ``train_type`` (the source's raw product label), ``category``
    (``stellwerk.categories``), ``seq`` (1-based position along the ride), ``planned_arr`` and
    ``planned_dep`` (NULL at the origin and the terminus), ``arrival_canceled``,
    ``additional_stop``, ``replacement_train``.

``events`` — one row per stop per snapshot
    ``stop_key``, ``snapshot_ts`` (when the source was read), ``arr_time`` / ``dep_time``: the
    source's arrival and departure time for the stop *as of* ``snapshot_ts``. A time after
    ``snapshot_ts`` is a forecast; a time at or before it is an observation.

``outcomes`` — history only: the final reported arrival per stop, used for labels, never for
    features: ``stop_key``, ``final_arr``.

All timestamps are naive Europe/Berlin local time, as DB publishes them; adapters for UTC sources
convert. piebro's files carry nanosecond timestamps (``TIMESTAMP_NS``) and 32-bit stop indices;
the live adapter writes the same. Microsecond timestamps and 64-bit integers are accepted too:
adapters pass the source's own types through unchanged rather than cast them.

Station identifiers are DB EVA numbers where the station is mapped; an unmapped GTFS station
keeps a ``gtfs:<parent_stop_id>`` identifier so it can never collide with an EVA number.
"""

from __future__ import annotations

from typing import Final

import duckdb

from stellwerk.errors import DataContractError, SchemaDriftError

TS: Final = "TIMESTAMP_NS"
_SAME_TYPES: Final[dict[str, frozenset[str]]] = {
    TS: frozenset({TS, "TIMESTAMP"}),
    "INTEGER": frozenset({"INTEGER", "BIGINT"}),
}

PLAN: Final[dict[str, str]] = {
    "stop_key": "VARCHAR",
    "ride_key": "VARCHAR",
    "station": "VARCHAR",
    "station_name": "VARCHAR",
    "train_type": "VARCHAR",
    "category": "VARCHAR",
    "seq": "INTEGER",
    "planned_arr": TS,
    "planned_dep": TS,
    "arrival_canceled": "BOOLEAN",
    "additional_stop": "BOOLEAN",
    "replacement_train": "BOOLEAN",
}
EVENTS: Final[dict[str, str]] = {
    "stop_key": "VARCHAR",
    "snapshot_ts": TS,
    "arr_time": TS,
    "dep_time": TS,
}
OUTCOMES: Final[dict[str, str]] = {"stop_key": "VARCHAR", "final_arr": TS}
RELATIONS: Final[dict[str, dict[str, str]]] = {
    "plan": PLAN,
    "events": EVENTS,
    "outcomes": OUTCOMES,
}


def describe(con: duckdb.DuckDBPyConnection, relation: str) -> dict[str, str]:
    """Column name to DuckDB type of a table or view."""
    return {r[0]: r[1] for r in con.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()}


def check(con: duckdb.DuckDBPyConnection, relations: tuple[str, ...] = ("plan", "events")) -> None:
    """Raise if an adapter's output does not have exactly the schema's columns and types.

    Also checks the keys: ``stop_key`` unique in ``plan``, ``(stop_key, snapshot_ts)`` unique in
    ``events``, and every event refers to a planned stop.
    """
    for name in relations:
        expected = RELATIONS[name]
        actual = describe(con, name)
        ok = list(actual) == list(expected) and all(
            actual[c] in _SAME_TYPES.get(t, frozenset({t})) for c, t in expected.items()
        )
        if not ok:
            raise SchemaDriftError(f"{name} has columns {actual}, expected {expected}")
    rules = {
        "plan: duplicate stop_key": "SELECT count(*) - count(DISTINCT stop_key) FROM plan",
        "plan: null key": "SELECT count(*) FROM plan WHERE stop_key IS NULL OR ride_key IS NULL "
        "OR station IS NULL OR seq IS NULL",
    }
    if "events" in relations:
        rules["events: duplicate (stop_key, snapshot_ts)"] = (
            "SELECT count(*) - count(DISTINCT (stop_key, snapshot_ts)) FROM events"
        )
        rules["events: no planned stop"] = (
            "SELECT count(*) FROM events e ANTI JOIN plan p USING (stop_key)"
        )
    bad = {name: int(con.execute(sql).fetchall()[0][0]) for name, sql in rules.items()}
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        raise DataContractError(f"event schema violated: {bad}")
