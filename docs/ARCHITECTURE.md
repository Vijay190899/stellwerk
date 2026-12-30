# Architecture

Stellwerk is designed as three loops at three speeds: a **live lane** that predicts for every running train every 60 s, a **feedback lane** that scores each prediction when the train arrives and triggers retraining, and a **batch lane** that builds datasets from history, trains, and promotes only models that beat the current one. This document describes the full target system and marks what exists.

**Built (stages 0–1):** live collector, Parquet archive, history backfill, snapshot inspection, leakage-safe dataset builder, baselines, LightGBM, evaluation harness with cluster-bootstrap CIs, results JSON and local MLflow tracking.
**Planned (stages 2–5):** stream, feature store, online serving, GNN, conformal intervals, orchestration, registry and promotion gate, monitoring stack, cluster deployment. Each planned part has a Proposed ADR.

In the diagrams, built elements are green and planned elements grey.

## 1. System context (C4 level 1)

```mermaid
C4Context
  title System context: Stellwerk
  Person(passenger, "Passenger", "Asks: will I make my connection in Köln Hbf?")
  Person(operator, "Operator (the author)", "Runs the pipelines, reads metrics and experiment records")
  System(stellwerk, "Stellwerk", "Archives live rail data, builds leakage-safe datasets, trains and evaluates delay forecasts against DB's own forecast, later serves them live")
  System_Ext(gtfsrt, "gtfs.de GTFS-RT", "TripUpdates for Germany, CC BY-SA 4.0")
  System_Ext(gtfsstatic, "gtfs.de static GTFS", "fv/rv rail timetables, CC BY 4.0")
  System_Ext(hf, "Hugging Face: piebro/deutsche-bahn-data", "DB Timetables history with forecast snapshots, CC BY 4.0")
  System_Ext(weather, "Open-Meteo / DWD", "Weather features (planned)")
  Rel(stellwerk, gtfsrt, "Polls every 30 s", "HTTPS, protobuf, conditional GET")
  Rel(stellwerk, gtfsstatic, "Refreshes on start", "HTTPS, zip")
  Rel(stellwerk, hf, "Downloads monthly Parquet", "huggingface_hub, pinned revision")
  Rel(stellwerk, weather, "Hourly corridor weather (planned)", "HTTPS")
  Rel(passenger, stellwerk, "Connection checker and live map (planned)", "HTTPS")
  Rel(operator, stellwerk, "make targets, Grafana, MLflow UI")
  UpdateElementStyle(weather, $bgColor="#6b7280", $borderColor="#6b7280")
  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

## 2. Containers (C4 level 2)

```mermaid
C4Container
  title Containers: built (green) and planned (grey)
  Person(passenger, "Passenger")
  System_Ext(gtfsrt, "gtfs.de GTFS-RT")
  System_Ext(hf, "piebro dataset on Hugging Face")

  Container_Boundary(live, "Live lane") {
    Container(collector, "Collector", "Python, httpx, protobuf", "stellwerk collect: polls, filters rail, dedupes, writes hourly Parquet, Prometheus metrics")
    Container(redpanda, "Redpanda", "Kafka API", "rail.stop_updates topic (ADR-0013)")
    Container(stream, "Stream processor", "Quix Streams", "Per-train state, feature rows every 60 s")
    ContainerDb(redis, "Feast online store", "Redis", "Latest features per train and station")
    Container(api, "Prediction API and map", "FastAPI, MapLibre", "Network refresh every 60 s, connection checker")
  }
  Container_Boundary(batch, "Batch lane") {
    ContainerDb(lake, "Parquet lake", "Local disk, object storage later", "Live archive, history, built datasets")
    Container(pipeline, "Batch pipeline", "Python, DuckDB, Polars", "backfill, inspect, build-dataset, exp001, exp002")
    Container(trainer, "Trainer", "LightGBM, PyTorch Geometric later", "Baselines, LightGBM, quantiles, GNN (ADR-0016)")
    ContainerDb(mlflow, "MLflow", "SQLite now, Postgres + S3 later", "Runs, metrics, artefacts, registry later")
    Container(dagster, "Orchestrator", "Dagster", "Partitioned assets, schedules (ADR-0014)")
    Container(gate, "Promotion gate", "Python", "Champion vs challenger, 48 h shadow (ADR-0014)")
  }
  Container_Boundary(feedback, "Feedback lane") {
    Container(scorer, "Scorer", "Python", "Joins logged predictions with arrivals")
    Container(monitor, "Monitoring", "Prometheus, Grafana", "MAE, coverage, PSI drift, freshness")
  }

  Rel(collector, gtfsrt, "GET every 30 s")
  Rel(collector, lake, "Hourly Parquet, atomic writes")
  Rel(collector, redpanda, "Changed stop events (planned)")
  Rel(redpanda, stream, "consume")
  Rel(stream, redis, "write features")
  Rel(api, redis, "read features")
  Rel(passenger, api, "HTTPS")
  Rel(pipeline, hf, "download pinned months")
  Rel(pipeline, lake, "read/write Parquet")
  Rel(trainer, lake, "read datasets")
  Rel(trainer, mlflow, "log runs")
  Rel(dagster, pipeline, "schedules")
  Rel(gate, mlflow, "promote alias")
  Rel(api, scorer, "prediction log")
  Rel(scorer, monitor, "metrics")
  Rel(monitor, dagster, "drift triggers retrain")

  UpdateElementStyle(collector, $bgColor="#1f7a5a", $borderColor="#3fb68b")
  UpdateElementStyle(lake, $bgColor="#1f7a5a", $borderColor="#3fb68b")
  UpdateElementStyle(pipeline, $bgColor="#1f7a5a", $borderColor="#3fb68b")
  UpdateElementStyle(trainer, $bgColor="#1f7a5a", $borderColor="#3fb68b")
  UpdateElementStyle(mlflow, $bgColor="#1f7a5a", $borderColor="#3fb68b")
  UpdateElementStyle(redpanda, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(stream, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(redis, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(api, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(dagster, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(gate, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(scorer, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateElementStyle(monitor, $bgColor="#6b7280", $borderColor="#9ca3af")
  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

## 3. Components of the built parts (C4 level 3)

### Collector (`stellwerk.collector`)

```mermaid
C4Component
  title Components: collector (built)
  System_Ext(gtfsrt, "gtfs.de GTFS-RT")
  System_Ext(gtfsstatic, "gtfs.de static GTFS")
  ContainerDb(lake, "Parquet archive", "date=/hour= partitions")
  Container_Boundary(c, "stellwerk collect") {
    Component(static, "static_gtfs", "RailTripIndex, ensure_static", "trip_id to route, category, route types 2 and 100-117")
    Component(feed, "feed", "FeedClient, parse_feed", "Conditional GET, gzip, retries with full jitter, Retry-After, schema checks")
    Component(records, "records", "flatten, LIVE_SCHEMA", "Rail filter, row contract, invalid-row counters")
    Component(dedupe, "dedupe", "ChangeTracker", "Write only changed stop events, TTL eviction")
    Component(sink, "sink", "HourlyParquetSink", "Buffer, flush on size, interval, hour change, shutdown, fsync and rename")
    Component(service, "service", "Collector, signal handlers", "Poll loop, stale-feed check, run summary JSON")
    Component(metrics, "metrics", "CollectorMetrics", "Prometheus on 127.0.0.1:9108")
  }
  Rel(static, gtfsstatic, "ETag-conditional download")
  Rel(feed, gtfsrt, "GET")
  Rel(service, feed, "fetch, decode")
  Rel(service, records, "flatten")
  Rel(service, dedupe, "changed?")
  Rel(service, sink, "add rows")
  Rel(sink, lake, "write part files")
  Rel(service, metrics, "update")
  Rel(records, static, "lookup trip_id")
```

### Batch pipeline (`stellwerk.history`, `stellwerk.features`, `stellwerk.dataset`, `stellwerk.evaluation`, `stellwerk.models`, `stellwerk.experiments`)

```mermaid
C4Component
  title Components: batch pipeline (built)
  System_Ext(hf, "Hugging Face dataset")
  ContainerDb(raw, "data/raw/piebro", "Parquet + manifest.json")
  ContainerDb(work, "data/work", "DuckDB file, snapshots-YYYY-MM.parquet")
  ContainerDb(results, "results/", "INSPECT, DATASET, EXP-xxx JSON (committed)")
  ContainerDb(mlflow, "mlflow.db", "SQLite (local)")
  Container_Boundary(p, "stellwerk CLI") {
    Component(backfill, "history.backfill", "huggingface_hub", "Pinned revision, SHA-256 manifest")
    Component(tables, "history.tables", "DuckDB", "Stage stops and changes, column contract")
    Component(inspect, "history.inspect", "DuckDB SQL", "Snapshot-semantics checks")
    Component(piebroad, "features.piebro", "DuckDB views", "History to the event schema (plan, events, outcomes)")
    Component(rtad, "features.gtfs_rt", "DuckDB SQL", "Live archive and static GTFS to the event schema")
    Component(feats, "features.compute", "DuckDB SQL", "Every feature, from the event schema only")
    Component(build, "dataset.snapshots", "DuckDB SQL", "Observed labels, slices, embargo, check_leakage, check_contract")
    Component(rawdays, "history.raw", "huggingface_hub, XML", "piebro raw API days: StaDa stations, plan, changes")
    Component(mapping, "mapping", "Python, DuckDB SQL", "Station map EVA to GTFS, ride map, timetable checks (EXP-005, EXP-006)")
    Component(baselines, "models.baselines", "NumPy", "Schedule, persistence, DB forecast")
    Component(gbm, "models.gbm", "LightGBM", "Encoder, point and quantile models")
    Component(evalr, "evaluation", "NumPy, Polars", "Metrics, cluster bootstrap, slices worst-first")
    Component(exps, "experiments", "exp001, exp002", "Runners writing results JSON and MLflow")
    Component(track, "tracking", "MLflow", "Provenance: git SHA, fingerprints, hardware, seed, wall time")
  }
  Rel(backfill, hf, "download")
  Rel(backfill, raw, "write")
  Rel(tables, raw, "read")
  Rel(inspect, tables, "uses")
  Rel(piebroad, tables, "views over")
  Rel(build, piebroad, "uses")
  Rel(build, feats, "features")
  Rel(feats, rtad, "same code, live input")
  Rel(build, work, "write dataset")
  Rel(rawdays, hf, "download")
  Rel(mapping, rawdays, "uses")
  Rel(rtad, mapping, "EVA numbers via station map")
  Rel(exps, work, "read dataset")
  Rel(exps, baselines, "predict")
  Rel(exps, gbm, "train, predict")
  Rel(exps, evalr, "evaluate")
  Rel(exps, track, "provenance")
  Rel(track, results, "write JSON")
  Rel(track, mlflow, "log runs")
```

## 4. Data flow

```mermaid
flowchart LR
  subgraph Sources
    RT[gtfs.de GTFS-RT<br/>every 30 s]
    ST[gtfs.de static GTFS<br/>fv + rv]
    HF[piebro history<br/>~3 snapshots/day]
  end
  subgraph Built["Built: stages 0-1"]
    C[Collector<br/>rail filter, dedupe]
    A[(Live archive<br/>hourly Parquet)]
    B[Backfill<br/>pinned, fingerprinted]
    R[(Raw history<br/>Parquet)]
    I[Inspect<br/>snapshot semantics]
    D[Dataset builder<br/>pending at t, observed labels,<br/>as-of features, embargo]
    S[(Snapshot dataset)]
    E[Baselines, LightGBM,<br/>cluster bootstrap]
    J[(results/*.json<br/>MLflow)]
  end
  subgraph Planned["Planned: stages 2-5"]
    K[Redpanda]
    Q[Stream processor]
    F[(Feast: Redis online,<br/>Parquet offline)]
    P[Predictor<br/>LightGBM, then GNN<br/>+ conformal]
    L[(Prediction log)]
    SC[Scorer<br/>prediction joins arrival]
    M[Monitoring<br/>MAE, coverage, PSI]
    G[Promotion gate]
  end
  RT --> C --> A
  ST --> C
  HF --> B --> R --> I
  R --> D --> S --> E --> J
  A -. stage 2 .-> D
  C -. stage 2 .-> K --> Q --> F --> P --> L --> SC --> M
  A -. arrivals .-> SC
  M -. drift .-> G
  J -. registry .-> G -. deploy .-> P
  classDef built fill:#1f7a5a,stroke:#3fb68b,color:#fff
  classDef planned fill:#6b7280,stroke:#9ca3af,color:#fff
  class C,A,B,R,I,D,S,E,J built
  class K,Q,F,P,L,SC,M,G planned
```

## 5. Key flows

### 5.1 Collector poll (built)

```mermaid
sequenceDiagram
  autonumber
  participant L as Loop (service)
  participant F as FeedClient
  participant G as gtfs.de
  participant R as records.flatten
  participant D as ChangeTracker
  participant S as HourlyParquetSink
  participant M as Metrics
  L->>F: fetch()
  F->>G: GET realtime-free.pb (If-None-Match, gzip)
  alt 304 Not Modified
    G-->>F: 304
    F-->>L: not_modified
  else 200
    G-->>F: FeedMessage (2.7 MB gzip)
    F-->>L: body
    L->>L: parse_feed (schema checks), skip if header timestamp unchanged
    L->>R: flatten(feed, rail index)
    R-->>L: valid rail rows, invalid counts
    L->>D: changed(key, value)?
    D-->>L: changed rows only (~5 %)
    L->>S: add(rows, poll time)
    S->>S: flush every 5 min, at hour change or shutdown via tmp file, fsync, rename
  else 429 / 5xx / network error
    F->>F: backoff with full jitter or Retry-After, retry up to 5 times
  end
  L->>M: polls, failures by kind, feed age, rows written
```

### 5.2 Offline evaluation (built)

```mermaid
sequenceDiagram
  autonumber
  participant U as make dataset eval
  participant T as history.tables
  participant B as dataset.snapshots
  participant X as experiments
  participant E as evaluation
  participant K as tracking
  U->>T: stage months into stops and changes (column contract)
  U->>B: build(split)
  B->>B: labels observed after the event (FAIL-002)
  B->>B: as-of join of observations taken at or before t
  B->>B: examples pending at t, embargo, check_leakage, check_contract
  B-->>U: snapshots-YYYY-MM.parquet + report JSON
  U->>X: exp001: baselines on all weeks and test weeks
  U->>X: exp002: select on validation, 3 seeds, quantiles, test once
  X->>E: evaluate(frame, predictions)
  E-->>X: metrics, cluster-bootstrap CIs, paired diffs, slices worst-first
  X->>K: provenance (git SHA, fingerprints, hardware, seeds, wall time)
  K-->>U: results/EXP-xxx.json, MLflow run IDs
```

### 5.3 Live prediction (planned, stage 2)

```mermaid
sequenceDiagram
  autonumber
  participant C as Collector
  participant K as Redpanda
  participant Q as Stream processor
  participant F as Feast/Redis
  participant P as Predictor
  participant A as API
  participant U as Passenger
  participant L as Prediction log
  C->>K: changed stop events (every 30 s)
  K->>Q: consume
  Q->>Q: update per-train state (last observed delay, position)
  Q->>F: write feature rows (every 60 s)
  P->>F: read features for all running trains
  P->>P: one micro-batch for the network
  P->>L: log (prediction, model version, feature hash)
  P->>A: cache predictions in Redis
  U->>A: Will I make my connection in Köln Hbf?
  A-->>U: probability that arrival plus transfer time is before the departure, 80 % interval
```

### 5.4 Retrain and promotion (planned, stage 4)

```mermaid
sequenceDiagram
  autonumber
  participant S as Scorer
  participant M as Monitoring
  participant D as Dagster
  participant T as Trainer
  participant R as MLflow registry
  participant G as Promotion gate
  participant P as Predictor
  S->>S: join predictions with observed arrivals (labels arrive late)
  S->>M: rolling MAE and coverage per horizon, PSI per feature
  alt weekly, or MAE 20 % above the 14-day baseline, or PSI above 0.2
    M->>D: trigger retrain
    D->>T: build dataset, train challenger
    T->>R: register challenger with metrics and data fingerprint
    D->>G: evaluate challenger vs champion on last 14 days
    G->>G: paired cluster-bootstrap CI excludes 0, no slice worse by more than 0.25 min, coverage 0.75-0.85
    alt passes
      G->>P: deploy challenger in shadow for 48 h
      P->>S: shadow predictions are scored too
      G->>R: promote alias champion if shadow passes
    else fails
      G->>R: keep champion, record decision and inputs
    end
  end
```

## 6. Deployment

### Today (built and run)

Everything runs on the development laptop (Apple M5, 10 cores, 16 GB, shared with other work): `stellwerk collect` for 30-minute runs, the batch pipeline with DuckDB capped at 4 GB, MLflow on a local SQLite file. CI on GitHub Actions (Ubuntu) runs lint, types, tests and figure rendering. A systemd unit for a small VPS is provided ([runbook](runbooks/collector.md)) but **has not been deployed**.

### Target (planned, stages 0 and 4)

```mermaid
C4Deployment
  title Deployment: target (planned, nothing below is provisioned yet)
  Deployment_Node(gh, "GitHub", "Actions") {
    Container(ci, "CI/CD", "GitHub Actions", "lint, test, build images, helm upgrade on tag")
  }
  Deployment_Node(hz, "Hetzner Cloud, Nuremberg", "Terraform hcloud provider") {
    Deployment_Node(vm0, "Stage 0 VM", "CX22, Ubuntu 24.04, systemd") {
      Container(col0, "Collector", "systemd unit", "writes /var/lib/stellwerk")
    }
    Deployment_Node(k3s, "k3s cluster", "2-3 nodes, Helm") {
      Container(rp, "Redpanda", "StatefulSet")
      Container(qs, "Stream processor", "Deployment")
      Container(rd, "Redis + Feast", "StatefulSet")
      Container(api2, "API + predictor", "Deployment, HPA")
      Container(dg, "Dagster", "Deployment")
      Container(ml, "MLflow", "Deployment, Postgres")
      Container(pg, "Prometheus + Grafana", "Deployment")
    }
    ContainerDb(os, "Object Storage", "S3 API", "Parquet lake, MLflow artefacts")
  }
  Deployment_Node(aws, "AWS eu-central-1", "Terraform aws provider") {
    Container(batchjob, "Training jobs", "AWS Batch on EC2 spot GPU", "GNN sweeps")
    ContainerDb(s3, "S3", "training data, models")
  }
  Rel(ci, api2, "helm upgrade")
  Rel(col0, os, "nightly rclone")
  Rel(dg, batchjob, "submit job")
  Rel(batchjob, ml, "register model")
  Rel(batchjob, s3, "read/write")
```

## 7. Cross-cutting concerns

| Concern | Now (built) | Later (planned) |
|---|---|---|
| Data contracts | Column checks at staging; row contract in the collector; dataset `check_contract` | Pandera at topic boundaries |
| Leakage | `check_leakage` on every build; synthetic rides for each rule | Online/offline parity test (Feast) |
| Train/serve skew | One feature module over a source-neutral event schema with a piebro and a GTFS-RT adapter ([ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md)); golden test (`stellwerk golden`, every month rebuilt bit for bit) and adapter parity test (`stellwerk parity`, synthetic and live-archive replay); station map EVA to GTFS and ride map without train numbers, each checked against timetables ([EXP-005](experiments/EXP-005-station-mapping.md), [EXP-006](experiments/EXP-006-ride-mapping.md)) | Online/offline parity of the stream processor against the same module; PSI skew monitor |
| Observability | JSON logs with `run_id`; collector metrics on :9108; run summaries | Prometheus, Grafana, alert rules from the runbook, public status page |
| Error taxonomy | `stellwerk.errors`: upstream unavailable/rejected, schema drift, contract violation, stale feed, leakage, configuration | Same kinds as alert labels |
| Reproducibility | Pinned data revision, SHA-256 fingerprints, git SHA, seeds, hardware in every results JSON; deterministic LightGBM | Dagster asset lineage, MLflow registry |
| Licensing | NOTICE; archive kept private (CC BY-SA) | Published predictions under CC BY-SA 4.0 |
