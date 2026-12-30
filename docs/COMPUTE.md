# Compute

## Where each job runs

| Job | Where | Hardware | Notes |
|---|---|---|---|
| Collector (stage 0) | Development laptop for test runs; small VPS planned | Apple M5, 10 cores, 16 GB (shared) | About 46 MB RSS; mean fetch 0.39 s (57 fetches, from `stellwerk_collector_fetch_seconds`); 30 s poll interval |
| Backfill | Laptop | network bound | 1.36 GB per month; the change and plan files (1.0 GB) took 78 s on 2026-12-17 |
| Inspect + build dataset (2026-11) | Laptop | DuckDB `memory_limit=4GB`, 4 threads | Each step about 10–25 s when the machine is idle, several minutes when another job shares it; peak RSS observed 5.3 GB (DuckDB limit plus Python and Arrow overhead) |
| Backfill, inspect + build dataset (2026-09, 2026-10) | Laptop | DuckDB `memory_limit=4GB`, 4 threads | Download of both months (6 files, 3.1 GB) 103 s. Inspect 30–32 s, build 41–59 s per month; peak RSS measured with `/usr/bin/time -l`: inspect 5.20 GB (Sep) and 5.98 GB (Oct), build 5.00 GB (Sep) and 5.21 GB (Oct). No spill to `duckdb_tmp` |
| Golden test of the feature module (3 months) | Laptop | DuckDB `memory_limit=1500MB`, 2 threads; each build and digest in its own process | 295 s; peak 2.5 GB in the largest step, 76 MB in the coordinator ([GOLDEN-FEATURES.json](../results/GOLDEN-FEATURES.json)) |
| Raw DB days for the mappings (download and parse, per day) | Laptop | network bound; standard-library XML parser | About 150 MB per day; parsing about 11 s and 1.0 GB peak |
| EXP-005 (station map and timetable check) and its follow-up | Laptop | DuckDB `memory_limit=1500MB`, 2 threads | Wall time in [EXP-005.json](../results/EXP-005.json) and [the follow-up](../results/EXP-005-FOLLOWUP-2026-12-18.json); under 1 GB peak |
| EXP-006 (ride mapping) | Laptop | DuckDB `memory_limit=1500MB`, 2 threads | Wall time in [EXP-006.json](../results/EXP-006.json); under 1 GB peak |
| Adapter parity replay (30-minute archive) | Laptop | DuckDB `memory_limit=1500MB`, 2 threads | Wall time in [PARITY-2026-12-17.json](../results/PARITY-2026-12-17.json) |
| EXP-001 | Laptop | NumPy | About 12 s including 1,000 bootstrap replicates |
| EXP-002 | Laptop | LightGBM single-threaded (built without OpenMP, [ADR-0007](adr/0007-tooling.md)) | 11 LightGBM fits; wall time in `results/EXP-002.json` |
| EXP-003 | Laptop | LightGBM single-threaded | 9 folds on 0.5–3.0 million training rows, 77–512 s per fold; wall time 3,076 s. Peak RSS 6.84 GB, over the 6 GB budget ([FAIL-024](failures/FAIL-024-exp003-over-memory-budget.md)); evaluation frames narrowed afterwards |
| EXP-003 reproduction check | Laptop | LightGBM single-threaded | 76 s, peak RSS 0.89 GB |
| EXP-004 | Laptop | LightGBM single-threaded | 9 folds, 55–485 s per fold; wall time 1,995 s. Training stayed at about 3.4 GB, but evaluation peaked at 6.82 GB, again over budget ([FAIL-024](failures/FAIL-024-exp003-over-memory-budget.md)); a streamed bootstrap is proposed, not measured |
| DB-exactness check | Laptop | Polars | 0.5 s, peak RSS 1.06 GB |
| CI | GitHub Actions `ubuntu-latest` | 4 vCPU | About 4.5 min including the LightGBM source build |
| GNN training (stage 3) | Planned: local GPU, sweeps on AWS spot | — | Not yet run |

Every results file records the hardware and wall time of its run under `provenance`.

## Memory discipline

Another heavy job shares the development machine, so every batch step is bounded: DuckDB runs with a 4 GB limit and spills to `data/work/duckdb_tmp`; model code loads only the built dataset (about 36 MB on disk, under 1 GB in memory). The first inspection with a 5 GB limit peaked at 5.4 GB RSS, which led to lowering the limit.

## Cost log

| Date | Item | Cost |
|---|---|---|
| 2026-12-17 | All work so far on the development laptop and free CI | €0 |
