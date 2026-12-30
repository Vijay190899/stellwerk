# Results index

Every number in the README, the experiment records and the cards comes from one of these files. Each file carries a `provenance` block: the exact command, the git SHA captured when the run started, data fingerprints, seed, hardware, package versions and wall time. Tables in documents are pasted from `make tables`, figures are rendered by `make figures`; neither is typed by hand.

| File | What it holds | Produced by | Code version |
|---|---|---|---|
| [COLLECTOR-2026-12-17.json](../../results/COLLECTOR-2026-12-17.json) | First 30-minute collector run: polls, failures, feed age, rows, files, archive gaps, rows per category | `make collect DURATION=1800`, then `uv run stellwerk archive-stats --out results/COLLECTOR-2026-12-17.json` | `e56ae33` |
| [INSPECT-2026-11.json](../../results/INSPECT-2026-11.json) | Snapshot semantics of the history: runs per day, horizon distribution, coverage, forecast revisions, label observability, ride IDs | `uv run stellwerk inspect --months 2026-11` | `c5e65b7` |
| [DATASET-2026-11.json](../../results/DATASET-2026-11.json) | Dataset build: row counts at every filter step, observation rates per cell, hubs, disrupted days, split, input and output fingerprints | `uv run stellwerk build-dataset --months 2026-11` | `72c8ddb` |
| [INSPECT-2026-09.json](../../results/INSPECT-2026-09.json), [INSPECT-2026-10.json](../../results/INSPECT-2026-10.json) | Snapshot semantics of September and October, as for November | `uv run stellwerk inspect --months 2026-09` (and `2026-10`) | `7752291` |
| [DATASET-2026-09.json](../../results/DATASET-2026-09.json), [DATASET-2026-10.json](../../results/DATASET-2026-10.json) | Dataset builds of September and October with the November split rule | `uv run stellwerk build-dataset --months 2026-09` (and `2026-10`) | `7752291` |
| [GOLDEN-FEATURES.json](../../results/GOLDEN-FEATURES.json) | Golden test of the feature module ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md)): 2026-09, 2026-10 and 2026-11 rebuilt with it, compared with the builds from `main` by file fingerprint and content digest; peak memory | `uv run stellwerk golden --months 2026-09 2026-10 2026-11 --reference data/work/golden-reference` (reference: `main` at `f5a259b`, each month built with `stellwerk.dataset.snapshots.build` at the same DuckDB settings) | `b568e09` |
| [PARITY-2026-12-17.json](../../results/PARITY-2026-12-17.json) | Adapter parity: the 30-minute live archive through the GTFS-RT adapter and, rendered in piebro's layout, through the piebro adapter; feature digests in both snapshot modes; id overlap between the two static feeds ([FAIL-021](../failures/FAIL-021-gtfs-feeds-reuse-route-ids.md)) | `uv run stellwerk parity` | `b568e09` |
| [EXP-005.json](../../results/EXP-005.json) | Station map EVA to GTFS: methods, coverage by stops, tier and dataset examples, precision per method against the timetable check of 2026-12-17, decision, unmapped stations worst first | `uv run stellwerk backfill-raw --days 2026-12-17`, `uv run stellwerk parse-raw --day 2026-12-17`, `uv run stellwerk exp005` | `9bdc674` |
| [EXP-005-FOLLOWUP-2026-12-18.json](../../results/EXP-005-FOLLOWUP-2026-12-18.json) | EXP-005 amendment 1: the served map (no name-only mappings), its cost in stops and examples, the check repeated on 2026-12-18 | `uv run stellwerk backfill-raw --days 2026-12-18`, `uv run stellwerk parse-raw --day 2026-12-18`, `uv run stellwerk exp005-followup` | `4e20537` |
| [EXP-006.json](../../results/EXP-006.json) | Ride mapping DB to gtfs.de: whole day 2026-12-17 and the 30-minute live overlap, precision on later stops, reported times, what the sources offer as identifiers | `uv run stellwerk exp006` | `71c68a5` |
| [EXP-001.json](../../results/EXP-001.json) | How good is DB's own forecast: timetable, persistence, DB on all weeks and on test weeks; slices; reweighting check | `uv run stellwerk exp001 --dataset data/work/snapshots-2026-11.parquet` | `72c8ddb` |
| [EXP-002.json](../../results/EXP-002.json) | Can LightGBM beat DB: selection on validation, three seeds on test, paired differences, slices, 80 % intervals, feature importance | `uv run stellwerk exp002 --dataset data/work/snapshots-2026-11.parquet` | `72c8ddb` |
| [EXP-003.json](../../results/EXP-003.json) | Week-level blocked CV, Sep–Nov: folds, DB and baselines on all rows per month, LightGBM vs DB per week, per month and pooled (equal-weight and row-weighted), the pre-registered decision | `uv run stellwerk exp003` | `2029928` |
| [EXP-003-REPRO.json](../../results/EXP-003-REPRO.json) | Pass/fail: EXP-003's last fold reproduces EXP-002's seed-0 model on EXP-002's test rows | `uv run stellwerk exp003-repro` | `f7d0219` |
| [CHECK-DB-EXACT.json](../../results/CHECK-DB-EXACT.json) | How often DB's forecast already equals its later reported delay, by month, horizon and ride state (FAIL-025) | `uv run stellwerk check-db-exact` | `786c57b` |
| [EXP-004.json](../../results/EXP-004.json) | LightGBM without DB's forecast on EXP-003's folds: paired differences to DB, persistence and the full model per week, month and pooled; share of the gain over persistence that needs no DB forecast; the pre-registered decision | `uv run stellwerk exp004` | `f7d0219` |

Commits `c5e65b7` and `72c8ddb` differ only in documentation; `make dataset eval` ran as one pipeline across them.

## Figures

All figures are rendered by `make figures` (`stellwerk.reporting.figures`) from the results files only, never from raw data. CI re-renders them and fails if `assets/` differs, and `tests/test_figures.py` checks every figure for text overlap, bounds, font size, palette and byte-identical output.

| Figure | Shown in | Claim | Source |
|---|---|---|---|
| [results-exp002-horizon.svg](../../assets/results-exp002-horizon.svg) | README | Errors grow with the horizon; beyond one hour LightGBM beats DB | `EXP-002.json`, `test_weeks` horizon slices |
| [results-exp002-delta.svg](../../assets/results-exp002-delta.svg) | README | LightGBM beats DB beyond one hour and loses slightly within it (paired ΔMAE by horizon and train category) | `EXP-002.json`, `lightgbm_seed0 - db_forecast` |
| [results-exp002-coverage.svg](../../assets/results-exp002-coverage.svg) | README | 80 % intervals: calibrated overall, too narrow at long horizons | `EXP-002.json`, `intervals_80` |
| [data-label-funnel.svg](../../assets/data-label-funnel.svg) | README; linked from DATA_CARD | Only a third of forecasts can be scored against an observed arrival (FAIL-002) | `DATASET-2026-11.json` `counts`, `INSPECT-2026-11.json` `checks` |
| [results-exp001-slices.svg](../../assets/results-exp001-slices.svg) | EXP-001 | DB's forecast is worst for long-distance trains and at their hubs | `EXP-001.json`, `all_weeks` category and hub slices |
| [model-feature-importance.svg](../../assets/model-feature-importance.svg) | MODEL_CARD | Station, horizon and train type carry most of the model's gain | `EXP-002.json`, `feature_importance_seed0` |
| [results-exp003-weeks.svg](../../assets/results-exp003-weeks.svg) | README; EXP-003 | LightGBM beats DB's forecast in all nine test weeks, September to November (paired ΔMAE per month and week; FAIL-025 caveat in the footnote) | `EXP-003.json`, `by_month`, `by_week`, `pooled_equal_weight` |

House style: 960-wide canvas with its own dark background; title states the finding, subtitle gives the measure, n and the CI method, footer names the source file, code version and data month; one type scale (20/14/13/12); estimates are points with capped 95 % CI whiskers (hidden, and said so, when narrower than the marker); each predictor keeps one colour and marker shape in every figure (DB green diamond, LightGBM amber triangle, timetable blue circle, persistence orange square).

## MLflow

Runs are mirrored to a local MLflow store (`sqlite:///mlflow.db`, not committed): experiment `stellwerk-EXP-001` (run `3aab850f115a400582354d197a54d9bc`) and `stellwerk-EXP-002` (one run per seed; IDs in `EXP-002.json` under `mlflow_run_ids`). The project depends only on `mlflow-skinny`, which has no web UI; the store can be opened with a full MLflow 3 installation (`mlflow ui --backend-store-uri sqlite:///mlflow.db`), which has not been done in this repository.
