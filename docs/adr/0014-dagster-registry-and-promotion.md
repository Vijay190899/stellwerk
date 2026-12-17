# ADR-0014: Dagster assets, MLflow registry and an explicit promotion gate

- **Status:** Proposed (stage 4)
- **Date:** 2026-12-17

## Context

Backfills, dataset builds, nightly scoring of logged predictions and weekly retraining must run on a schedule, be re-runnable for a given date, and leave an audit trail. A retrained model must never replace the serving model unless it is measurably better; the December 2026 timetable change (Fahrplanwechsel, 13/14 Dec) is the first real drift event to test this on.

## Decision (proposed)

- **Dagster** software-defined assets: `piebro_month`, `live_archive_hour`, `snapshot_dataset`, `scored_predictions_day`, `model_candidate`, partitioned by month or day, with sensors on new partitions.
- **MLflow** tracking and **model registry** on PostgreSQL with artefacts in S3-compatible object storage (replacing the local SQLite store of [ADR-0008](0008-mlflow-and-results-json.md)). Aliases `champion` and `challenger`.
- **Promotion gate in code** ("the model proposes, code decides"): a challenger is promoted only if (1) on the last 14 days of scored live predictions its MAE is lower than the champion's and the 95 % cluster-bootstrap interval of the paired difference excludes zero, (2) no horizon bucket or train category is worse by more than 0.25 min, (3) 80 % interval coverage is within 0.75–0.85, and (4) it then runs 48 h in shadow without breaching (1)–(3). The gate is a pure function with unit tests; its decision and inputs are logged to MLflow.
- Retraining triggers: weekly, or when rolling 24 h MAE exceeds the 14-day baseline by 20 %, or when feature PSI > 0.2.

## Alternatives considered

- **Airflow.** Rejected: task-centric; Dagster's asset partitions map directly onto months and hours of data.
- **Prefect.** Viable; Dagster chosen for lineage and partition backfills.
- **Promote on offline backtest alone.** Rejected: the timetable change shows offline and live can diverge; shadow is the test that matters.

## Consequences

- Positive: retraining and promotion are reproducible and auditable; the drift story becomes a measured incident.
- Negative: PostgreSQL and object storage must be operated and backed up.

## Links

- [ARCHITECTURE](../ARCHITECTURE.md) (sequence "retrain and promotion") · [EVAL_PROTOCOL](../EVAL_PROTOCOL.md)
