# FAIL-019: The station mean of DB's predicted delay depended on row order

- **Date:** 2026-12-30
- **Stage:** 2
- **Type:** bug (numerical determinism, train/serve skew)
- **Severity:** would have broken the adapter parity gate; no reported number changed

## Symptom

The first replay of the 30-minute live archive through both feature adapters ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md)) produced identical features in every column but one: `station_mean_db_delay_min` differed in 1,713 of 33,302 rows, by at most 1.8 × 10⁻¹⁵ minutes.

## How it was detected

`stellwerk parity` compares the content digests of the feature tables built from the same events through the piebro adapter and through the GTFS-RT adapter (`stellwerk.features.digest`, which compares floats bit for bit). The digest named the one differing column.

## Root cause

The feature was `avg(db_pred_delay_min) OVER (PARTITION BY station, t)`, a floating-point sum. Floating-point addition is not associative, so the result depends on the order in which DuckDB feeds rows into the window, and that order depends on the query plan, not on the data. In DB's history every time has minute resolution, so every predicted delay is a whole number of minutes, the sum is exact and the order never mattered: two November builds with 2 and 4 threads gave byte-identical files. Some agencies in the static gtfs.de timetable publish planned times with seconds (`24:20:30`), which gives fractional-minute delays, and the two adapters' plans reach the window in different orders.

## Fix

- `stellwerk.features.compute` sums predicted delays as whole seconds in 64-bit integers and divides once: `sum(round(x · 60)) / 60 / n`. Both sources resolve times to the second or coarser, so the sum is exact and independent of order. For minute-resolution data it equals the old average exactly: rebuilding September, October and November gives the same dataset files bit for bit ([GOLDEN-FEATURES.json](../../results/GOLDEN-FEATURES.json)).
- The GTFS-RT adapter truncates planned and reported times to the minute, the resolution of DB's history, so live features have the same resolution as the training data.

## Prevention

- `tests/test_features.py::test_station_mean_does_not_depend_on_row_order` builds 60 trains pending at one station with fractional-minute delays in five shuffled orders and requires one digest. With the old `avg()` it fails.
- The parity test (`tests/test_features.py::test_adapter_parity_on_synthetic_archive` in CI, `stellwerk parity` on the live archive) compares every feature bit for bit.
