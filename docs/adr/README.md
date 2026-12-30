# Architecture decision records

Each record states the context, the decision, the alternatives that were rejected and why, and the consequences. Process: [ADR-0001](0001-record-architecture-decisions.md). **Accepted** records describe code that exists and is tested; **Proposed** records describe later stages and are not implemented yet.

| ADR | Title | Status | Stage |
|---|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted | all |
| [0002](0002-target-and-horizon.md) | Target, examples and forecast horizon | Accepted | 1 |
| [0003](0003-historical-source-piebro.md) | Historical source: piebro/deutsche-bahn-data | Accepted | 1 |
| [0004](0004-live-source-gtfs-rt.md) | Live source: gtfs.de GTFS-RT | Accepted | 0 |
| [0005](0005-db-forecast-reconstruction-and-leakage.md) | Reconstructing DB's forecast, and the leakage rules | Accepted | 1 |
| [0006](0006-parquet-and-duckdb.md) | Storage and batch compute: Parquet and DuckDB | Accepted | 0–1 |
| [0007](0007-tooling.md) | Tooling: uv, ruff, strict mypy, pytest, LightGBM without OpenMP | Accepted | all |
| [0008](0008-mlflow-and-results-json.md) | Experiment tracking: results JSON plus local MLflow | Accepted | 1 |
| [0009](0009-cluster-bootstrap.md) | Confidence intervals by cluster bootstrap over train rides | Accepted | 1 |
| [0010](0010-collector-design.md) | Collector design | Accepted | 0 |
| [0011](0011-baselines-and-model-selection.md) | Baselines first, model selection on validation only | Accepted | 1 |
| [0012](0012-train-serve-skew-and-station-mapping.md) | Train/serve skew and EVA ↔ GTFS station mapping | Accepted (decisions 1–3; 4–5 proposed) | 2 |
| [0013](0013-streaming-feature-pipeline.md) | Streaming feature pipeline: Redpanda, Quix Streams, Feast | Proposed | 2 |
| [0014](0014-dagster-registry-and-promotion.md) | Dagster, MLflow registry and the promotion gate | Proposed | 4 |
| [0015](0015-hetzner-k3s-and-aws-spot.md) | k3s at Hetzner with Terraform; AWS spot training | Proposed | 0, 4 |
| [0016](0016-gnn-and-conformal-intervals.md) | Spatio-temporal GNN with adaptive conformal intervals | Proposed | 3 |
