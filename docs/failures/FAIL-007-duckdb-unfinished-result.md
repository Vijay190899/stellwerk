# FAIL-007: DuckDB 2 refused new statements on a connection with an unconsumed result

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** bug (library behaviour change)
- **Severity:** would have broken a run

## Symptom

`ResourceInUseException: connection has an unfinished result from execute(); call complete() or abort(), or fetch until a fetch returns no rows, before other work on this connection` when registering a UDF after staging.

## How it was detected

First run of the dataset build against the real month.

## Root cause

`con.execute(sql).fetchone()` does not exhaust the result; DuckDB 2.0 enforces that a connection's previous result is complete before new work.

## Fix

A `scalar()` helper that uses `fetchall()`; all count queries use it, and the UDF is registered when the connection is opened (`stellwerk.history.tables.connect`). The progress bar, which flooded logs, is disabled there too.

## Prevention

`grep fetchone src/` is empty; every DuckDB code path runs in `tests/test_dataset.py` on synthetic data under the same DuckDB version as production.
