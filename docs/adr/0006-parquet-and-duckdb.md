# ADR-0006: Storage and batch compute: Parquet files queried with DuckDB

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

One month of history is 1.36 GB of Parquet (14.4 M stops, 22.6 M change rows). Building the dataset needs window functions, as-of joins and group-bys over tens of millions of rows, on a shared 16 GB laptop where another heavy job runs, with a budget of about 5 GB. The live archive grows by about 35 MB of Parquet per day.

## Decision

All data at rest is Parquet: downloaded history under `data/raw/piebro/`, the live archive under `data/live/` (Hive-partitioned by UTC date and hour), and the built dataset under `data/work/`. Batch transforms are SQL in DuckDB with `memory_limit='4GB'`, four threads and a spill directory. Model code reads the built dataset with Polars. Nothing in `data/` is committed.

## Alternatives considered

- **Pandas.** Rejected: eager, single-threaded for most operations, and a 22 M-row join does not fit the memory budget.
- **PostgreSQL / TimescaleDB.** Rejected for stage 1: a server to run for what is a batch job; it returns as the MLflow backend in stage 4 ([ADR-0014](0014-dagster-registry-and-promotion.md)).
- **Spark.** Rejected: cluster overhead for single-machine data volumes.
- **Polars for the SQL-heavy steps.** Considered and close; DuckDB's `ASOF JOIN`, framed windows and spilling made the leakage-safe joins simpler to write and review.

## Consequences

- Positive: building the 2026-11 dataset takes about 25 s locally with peak RSS around 4.6 GB; the whole pipeline is reproducible from files with fingerprints.
- Positive: the same Parquet layout is what an object store (stage 4) and a Feast offline store (stage 2) read.
- Negative: DuckDB 2 is strict about unconsumed results on a connection ([FAIL-007](../failures/FAIL-007-duckdb-unfinished-result.md)); a helper wraps one-value queries.
- Negative: SQL inside Python strings is not type-checked; it is covered by end-to-end tests on synthetic data instead.

## Links

- Code: `stellwerk.history.tables`, `stellwerk.dataset.snapshots`, `stellwerk.collector.sink`
