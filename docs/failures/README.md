# Failure records

Every real failure met while building Stellwerk: bugs, wrong assumptions about the data, leakage risks, CI and environment breakages, performance problems. Each record names the symptom, how it was found, the root cause, the fix, and the test, contract or monitor that prevents it from coming back. Template: [TEMPLATE.md](TEMPLATE.md).

| FAIL | Title | Type | Would have changed a number? |
|---|---|---|---|
| [001](FAIL-001-backfill-relative-path.md) | Backfill crashed after the first download on a relative path | bug | no (crash) |
| [002](FAIL-002-final-time-is-not-an-observation.md) | The "final" arrival time is often DB's last forecast | wrong data assumption, leakage risk | **yes** |
| [003](FAIL-003-ride-id-not-unique.md) | `train_line_ride_id` is not unique per day | wrong data assumption | **yes** (CIs) |
| [004](FAIL-004-implausible-db-times.md) | Implausible change times around midnight dominated DB's RMSE | wrong data assumption | **yes** |
| [005](FAIL-005-lightgbm-libomp.md) | LightGBM wheel could not load on macOS (missing libomp) | environment | no (crash) |
| [006](FAIL-006-gitignore-hid-models-package.md) | An ignore rule hid the `stellwerk.models` package | CI breakage | no (caught before push) |
| [007](FAIL-007-duckdb-unfinished-result.md) | DuckDB 2 refused work on a connection with an open result | bug | no (crash) |
| [008](FAIL-008-hubs-by-stop-count.md) | "Busiest hubs" by stop count picked S-Bahn trunk stations | wrong slice definition | **yes** (hub slice) |
| [009](FAIL-009-work-dir-not-created.md) | Pipeline failed on a fresh checkout without `data/work/` | bug | no (crash) |
| [010](FAIL-010-feed-refresh-is-30-seconds.md) | The feed refreshes every 30 s, not 10 s | wrong source assumption | no |
| [011](FAIL-011-collector-overran-duration.md) | `--duration` overran by one poll interval | bug | no |
| [012](FAIL-012-parquet-seconds-timestamps.md) | Second-resolution timestamps did not round-trip through Parquet | schema contract | no |
| [013](FAIL-013-results-file-too-large.md) | The first results file was 508 KB | repository hygiene | no |
| [014](FAIL-014-operator-brand-as-train-type.md) | 43 % of examples fell into the train category "other" | wrong data assumption | **yes** (train-type slices) |
| [015](FAIL-015-provenance-read-at-end-of-run.md) | Provenance read the git SHA at the end of a run | reproducibility bug | no (would have mislabelled results) |
| [016](FAIL-016-stale-dataset-fingerprint.md) | Four documents quoted the fingerprint of a superseded dataset | documentation error | no (numbers unchanged) |
| [017](FAIL-017-november-split-for-every-month.md) | `build-dataset` used November's split for every month | bug | no (caught before the run; would have given empty datasets) |
| [018](FAIL-018-months-differ-in-snapshot-cadence.md) | The pre-registered cross-validation assumed months of similar size | wrong data assumption | **yes** (November folds; caught before any training) |
| [019](FAIL-019-station-mean-depended-on-row-order.md) | The station mean of predicted delay depended on row order (floating-point sum) | bug (determinism, train/serve skew) | no (caught by the parity test; the datasets are unchanged) |
| [020](FAIL-020-gtfs-has-no-train-numbers.md) | The free gtfs.de feeds have no train numbers, so ADR-0012's ride key cannot be formed | wrong source assumption | no (found while designing EXP-006) |
| [021](FAIL-021-gtfs-feeds-reuse-route-ids.md) | The two rail feeds reuse route and service ids for different routes and calendars | wrong data assumption | no (caught before first use) |
| [022](FAIL-022-digest-held-whole-table.md) | The content digest of one month held 7.8 GB of memory | performance (memory) | no (run stopped by hand) |
| [023](FAIL-023-wilson-bound-without-minimum-n.md) | EXP-005's rule demanded a confidence bound a small method could never reach | experiment design | **yes** (EXP-005 decision) |
| [024](FAIL-024-exp003-over-memory-budget.md) | EXP-003 and EXP-004 peaked at about 6.8 GB, over the 6 GB memory budget | performance | no |
| [025](FAIL-025-db-forecast-equals-reported-delay.md) | In September and October, DB's forecast 1–2 h ahead equals its later reported delay | wrong data assumption (label circularity) | **yes** (month comparisons; caught before publishing) |
