# FAIL-012: Second-resolution timestamps did not round-trip through Parquet

- **Date:** 2026-12-17
- **Stage:** 0
- **Type:** bug (schema contract)
- **Severity:** would have broken a downstream schema check

## Symptom

`test_sink_partitions_by_hour_and_writes_atomically` failed: the schema read back had `timestamp[ms]` where the contract declared `timestamp[s]` for `feed_ts`, `arrival_time` and `departure_time`.

## How it was detected

The sink test compares the written file's schema with `LIVE_SCHEMA`.

## Root cause

Parquet has no seconds unit; pyarrow stores second timestamps as milliseconds, so the declared contract could never match a file.

## Fix

All live timestamps are declared as `timestamp[ms, UTC]`. Files from the first 30-minute run were written with the old declaration and read back identically as milliseconds.

## Prevention

The schema round-trip assertion stays in the sink test.
