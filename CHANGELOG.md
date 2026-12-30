# Changelog

All notable changes. Dates are UTC. The project follows stages ([PLAN](docs/PLAN.md)) rather than semantic versions until the first release.

## [Unreleased] - 2026-12-30: stage 1 done, stage 2 begun

### Added
- History for 2026-09 and 2026-10, built one month at a time with the November split rule (`split_for`, `make cv-data`); the data card covers all three months ([FAIL-017](docs/failures/FAIL-017-november-split-for-every-month.md)).
- EXP-003: a pre-registered, week-level blocked cross-validation from September to November (`stellwerk exp003`, `stellwerk.experiments.cv`). LightGBM beats DB's forecast in every month and in all nine test weeks, but only beyond one hour. Two checks run with it: `exp003-repro`, which reproduces EXP-002 exactly, and `check-db-exact`, which looks for label circularity.
- EXP-004: LightGBM without DB's forecast (`stellwerk exp004`). It is worse than DB in every month, better than persistence, and reaches 21.6 % of the full model's gain over persistence.
- The stage-1 write-up "How good is Deutsche Bahn's own forecast?" in English and German (`docs/writeups/`).
- Figure `results-exp003-weeks.svg`; `make tables` renders the EXP-003/004 tables.
- Stage 2 without containers:
  - a source-neutral feature module (`stellwerk.features`, `make golden`, `make parity`);
  - station and ride mapping to gtfs.de (EXP-005, EXP-006);
  - ADR-0012 accepted for its decisions 1–3.
- Failure records FAIL-017 to FAIL-025.

### Changed
- Stage 1 is marked done: its gate (baseline table with CIs, write-up published in the repository) is met.
- The README, the German README and the plan describe three months, the cross-validation, the ablation and stage 2's first results.

## [0.1.0] - 2026-12-17

### Added
- Stage 0: `stellwerk collect`, a GTFS-RT collector for the German rail network (conditional GET, retries with backoff, rail filter from static GTFS, change-only writes, hourly Parquet with atomic writes, JSON logs, Prometheus metrics, graceful shutdown), a hardened systemd unit and a runbook. Run locally for 30 minutes; not yet deployed.
- `stellwerk archive-stats` for archive health and poll gaps.
- Stage 1: pinned backfill of `piebro/deutsche-bahn-data` (2026-11), snapshot-semantics inspection, a leakage-safe forecast-snapshot dataset that reconstructs DB's own forecast, baselines (schedule, persistence, DB), LightGBM point and quantile models, cluster-bootstrap evaluation by slice, results JSON with provenance and MLflow tracking.
- EXP-001 (how good is DB's forecast) and EXP-002 (can LightGBM beat it).
- Documentation: architecture with C4, data-flow, sequence and deployment diagrams; 16 ADRs; 14 failure records; evaluation protocol; data card; model card; plan; compute; risks; prior art; glossary; build log.
- CI: ruff, strict mypy, pytest with an 85 % coverage floor, figure freshness check.
