# Compute

## Where each job runs

| Job | Where | Hardware | Notes |
|---|---|---|---|
| Collector (stage 0) | Development laptop for test runs; small VPS planned | Apple M5, 10 cores, 16 GB (shared) | About 46 MB RSS; mean fetch 0.39 s (57 fetches, from `stellwerk_collector_fetch_seconds`); 30 s poll interval |
| Backfill | Laptop | network bound | 1.36 GB per month; the change and plan files (1.0 GB) took 78 s on 2026-12-17 |
| Inspect + build dataset (2026-11) | Laptop | DuckDB `memory_limit=4GB`, 4 threads | Each step about 10–25 s when the machine is idle, several minutes when another job shares it; peak RSS observed 5.3 GB (DuckDB limit plus Python and Arrow overhead) |
| EXP-001 | Laptop | NumPy | About 12 s including 1,000 bootstrap replicates |
| EXP-002 | Laptop | LightGBM single-threaded (built without OpenMP, [ADR-0007](adr/0007-tooling.md)) | 11 LightGBM fits; wall time in `results/EXP-002.json` |
| CI | GitHub Actions `ubuntu-latest` | 4 vCPU | About 4.5 min including the LightGBM source build |
| GNN training (stage 3) | Planned: local GPU, sweeps on AWS spot | — | Not yet run |

Every results file records the hardware and wall time of its run under `provenance`.

## Memory discipline

Another heavy job shares the development machine, so every batch step is bounded: DuckDB runs with a 4 GB limit and spills to `data/work/duckdb_tmp`; model code loads only the built dataset (about 36 MB on disk, under 1 GB in memory). The first inspection with a 5 GB limit peaked at 5.4 GB RSS, which led to lowering the limit.

## Cost log

| Date | Item | Cost |
|---|---|---|
| 2026-12-17 | All work so far on the development laptop and free CI | €0 |
