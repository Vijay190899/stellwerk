# Results index

Every number in the README, the experiment records and the cards comes from one of these files. Each file carries a `provenance` block: the exact command, the git SHA captured when the run started, data fingerprints, seed, hardware, package versions and wall time. Tables in documents are pasted from `make tables`, figures are rendered by `make figures`; neither is typed by hand.

| File | What it holds | Produced by | Code version |
|---|---|---|---|
| [COLLECTOR-2026-12-17.json](../../results/COLLECTOR-2026-12-17.json) | First 30-minute collector run: polls, failures, feed age, rows, files, archive gaps, rows per category | `make collect DURATION=1800`, then `uv run stellwerk archive-stats --out results/COLLECTOR-2026-12-17.json` | `e56ae33` |
| [INSPECT-2026-11.json](../../results/INSPECT-2026-11.json) | Snapshot semantics of the history: runs per day, horizon distribution, coverage, forecast revisions, label observability, ride IDs | `uv run stellwerk inspect --months 2026-11` | `c5e65b7` |
| [DATASET-2026-11.json](../../results/DATASET-2026-11.json) | Dataset build: row counts at every filter step, observation rates per cell, hubs, disrupted days, split, input and output fingerprints | `uv run stellwerk build-dataset --months 2026-11` | `72c8ddb` |
| [EXP-001.json](../../results/EXP-001.json) | How good is DB's own forecast: timetable, persistence, DB on all weeks and on test weeks; slices; reweighting check | `uv run stellwerk exp001 --dataset data/work/snapshots-2026-11.parquet` | `72c8ddb` |
| [EXP-002.json](../../results/EXP-002.json) | Can LightGBM beat DB: selection on validation, three seeds on test, paired differences, slices, 80 % intervals, feature importance | `uv run stellwerk exp002 --dataset data/work/snapshots-2026-11.parquet` | `72c8ddb` |

Commits `c5e65b7` and `72c8ddb` differ only in documentation; `make dataset eval` ran as one pipeline across them.

## Figures

| Figure | Source |
|---|---|
| [results-exp002-horizon.svg](../../assets/results-exp002-horizon.svg) | `EXP-002.json`, test weeks, MAE by horizon with 95 % CIs for timetable, persistence, DB and LightGBM (seed 0); `make figures` |

## MLflow

Runs are mirrored to a local MLflow store (`sqlite:///mlflow.db`, not committed): experiment `stellwerk-EXP-001` (run `3aab850f115a400582354d197a54d9bc`) and `stellwerk-EXP-002` (one run per seed; IDs in `EXP-002.json` under `mlflow_run_ids`). The project depends only on `mlflow-skinny`, which has no web UI; the store can be opened with a full MLflow 3 installation (`mlflow ui --backend-store-uri sqlite:///mlflow.db`), which has not been done in this repository.
