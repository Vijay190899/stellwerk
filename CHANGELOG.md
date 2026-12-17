# Changelog

All notable changes. Dates are UTC. The project follows stages ([PLAN](docs/PLAN.md)) rather than semantic versions until the first release.

## [0.1.0] - 2026-12-17

### Added
- Stage 0: `stellwerk collect`, a GTFS-RT collector for the German rail network (conditional GET, retries with backoff, rail filter from static GTFS, change-only writes, hourly Parquet with atomic writes, JSON logs, Prometheus metrics, graceful shutdown), a hardened systemd unit and a runbook. Run locally for 30 minutes; not yet deployed.
- `stellwerk archive-stats` for archive health and poll gaps.
- Stage 1: pinned backfill of `piebro/deutsche-bahn-data` (2026-11), snapshot-semantics inspection, a leakage-safe forecast-snapshot dataset that reconstructs DB's own forecast, baselines (schedule, persistence, DB), LightGBM point and quantile models, cluster-bootstrap evaluation by slice, results JSON with provenance and MLflow tracking.
- EXP-001 (how good is DB's forecast) and EXP-002 (can LightGBM beat it).
- Documentation: architecture with C4, data-flow, sequence and deployment diagrams; 16 ADRs; 14 failure records; evaluation protocol; data card; model card; plan; compute; risks; prior art; glossary; build log.
- CI: ruff, strict mypy, pytest with an 85 % coverage floor, figure freshness check.
