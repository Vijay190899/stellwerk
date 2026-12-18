<p align="center">
  <img src="assets/banner.svg" alt="Stellwerk: real-time delay forecasting for the German rail network, measured against Deutsche Bahn's own forecast" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Vijay190899/stellwerk/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Vijay190899/stellwerk/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3fb68b"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-0f3a45">
  <img alt="Status: building in public" src="https://img.shields.io/badge/status-building%20in%20public-F08A34">
  <img alt="Stage 1 of 6: baselines" src="https://img.shields.io/badge/stage-1%20of%206%20·%20baselines-0b161c">
  <img alt="Data: DB history and GTFS-RT" src="https://img.shields.io/badge/data-DB%20history%20·%20GTFS--RT-2c4752">
  <img alt="Network: Germany" src="https://img.shields.io/badge/network-Germany%20·%20rail-2c4752">
  <a href="https://github.com/Vijay190899/stellwerk/commits/main"><img alt="Last commit" src="https://img.shields.io/github/last-commit/Vijay190899/stellwerk"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.de.md">Deutsch</a>
</p>

**Stellwerk** forecasts how late each train on the German rail network will arrive at its next stops, and measures every forecast against the one Deutsche Bahn itself published at the same moment for the same stop. The question behind it is the one every passenger asks: will I make my connection? An example from the test weeks: at 00:36 on 27 November 2026, DB's live forecast said the ICE due at Köln Hbf at 02:05 would arrive on time. The same train had already been reported 9 minutes late at an earlier stop. It arrived 16 minutes late. Across 923,539 such forecasts in November 2026, DB's forecast was off by 1.90 minutes on average, but by 4.76 minutes when made two to four hours ahead.

> [!NOTE]
> **Building in public.** Stage 0 (live collector) is built, tested and has run locally for 30 minutes without a failure; it is **not yet deployed** on a server, so its seven-day gate is open. Stage 1 (backfill, baselines, evaluation) has its first results: Deutsche Bahn's own forecast misses observed arrivals by **1.90 min [1.86, 1.94]** (n = 923,539, 119,261 rides), and on the test weeks LightGBM that corrects DB's forecast lowers the error from 1.98 to **1.77 min [1.68, 1.86]** (paired −0.21 [−0.23, −0.19], n = 203,019, three seeds agree), gaining at horizons beyond one hour and losing slightly within it. Every number here comes from a committed result file that names the code version, data version, hardware and seed. The [build log](docs/BUILD_LOG.md) records progress, and every decision is an [ADR](docs/adr/README.md).

**Kurzfassung.** Stellwerk sagt die Ankunftsverspätung jedes Zuges im deutschen Schienennetz voraus und misst jede Prognose an der Prognose, die die Deutsche Bahn im selben Moment für denselben Halt veröffentlicht hat. Im November 2026 lag die DB-Prognose im Mittel 1,90 Minuten neben der beobachteten Ankunft, zwei bis vier Stunden im Voraus 4,76 Minuten. Ein LightGBM-Modell, das die DB-Prognose korrigiert, senkt den Fehler in den Testwochen von 1,98 auf 1,77 Minuten, vor allem bei mehr als einer Stunde Vorlauf und im Fernverkehr; in der ersten Stunde ist es geringfügig schlechter als die DB. Der Live-Collector ist gebaut und getestet, läuft aber noch nicht auf einem Server. Ausführlich: [README.de.md](README.de.md).

## Why

- **Delay forecasts decide connections, and nobody publishes how good DB's are.** DB's apps show a predicted time for every running train. How far those predictions are from what happens, by horizon, train type and station, is not published. Stellwerk measures it ([EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md)).
- **The baseline is the operator's own model.** The public history ([piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data)) stores DB's predicted times at each snapshot, so every model is compared with DB's forecast on identical stops and moments, not with a baseline chosen by the author. Graph-neural-network delay work so far uses Dutch, British and Indian networks; the best-known German project scores connection reliability with tree models ([prior art](docs/PRIOR_ART.md)).
- **An evaluation that cannot flatter itself.** Before anything was built, the data was checked: most "final" times in the history are DB's last forecast, not an observation ([FAIL-002](docs/failures/FAIL-002-final-time-is-not-an-observation.md)). Labels are therefore used only when a later snapshot saw the train arrive; features come only from snapshots at or before the forecast time, enforced by code; intervals come from a bootstrap over whole train rides.
- **One open question.** Can a learned model add anything to DB's forecast, and does a model that sees the whole network (a spatio-temporal GNN, stage 3) beat one that sees one train at a time? The answer is reported either way.

## What it contains

| Part | Name | What it is | Status |
|---|---|---|---|
| Live collector | `stellwerk collect` | Polls gtfs.de GTFS-RT every 30 s, keeps rail trips, writes changed stop updates to hourly Parquet; retries, atomic writes, JSON logs, Prometheus metrics, systemd unit ([ADR-0010](docs/adr/0010-collector-design.md), [runbook](docs/runbooks/collector.md)) | Built; 30-minute local run, 0 failures; not yet deployed |
| History | `stellwerk backfill`, `inspect` | Pinned, fingerprinted download of the DB history; checks of what the snapshots really contain ([ADR-0003](docs/adr/0003-historical-source-piebro.md)) | Built for 2026-11 |
| Dataset | `stellwerk build-dataset` | Leakage-safe forecast snapshots: DB's forecast at *t*, last observed delay before *t*, observed labels, temporal split with embargo ([ADR-0005](docs/adr/0005-db-forecast-reconstruction-and-leakage.md)) | Built; 923,539 examples |
| Baselines and models | `exp001`, `exp002` | Timetable, persistence, DB forecast, LightGBM point and quantile models ([ADR-0011](docs/adr/0011-baselines-and-model-selection.md)) | Built; [EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md), [EXP-002](docs/experiments/EXP-002-can-a-tabular-model-beat-db.md) |
| Evaluation | `stellwerk.evaluation` | Metrics by horizon, train type, hub and day type, worst first; cluster bootstrap over rides; paired differences to DB ([ADR-0009](docs/adr/0009-cluster-bootstrap.md)) | Built |
| Streaming and serving | — | Redpanda, Quix Streams, Feast/Redis, live LightGBM, EVA ↔ GTFS mapping ([ADR-0012](docs/adr/0012-train-serve-skew-and-station-mapping.md), [ADR-0013](docs/adr/0013-streaming-feature-pipeline.md)) | Planned (stage 2) |
| Graph model | — | Spatio-temporal GNN with adaptive conformal intervals and connection probability ([ADR-0016](docs/adr/0016-gnn-and-conformal-intervals.md)) | Planned (stage 3) |
| MLOps loop | — | Dagster, MLflow registry, promotion gate with 48 h shadow, drift alerts, k3s and Terraform ([ADR-0014](docs/adr/0014-dagster-registry-and-promotion.md), [ADR-0015](docs/adr/0015-hetzner-k3s-and-aws-spot.md)) | Planned (stage 4) |

## How it works

```mermaid
flowchart LR
    subgraph Live["Live lane"]
        RT[gtfs.de GTFS-RT<br/>every 30 s] --> C[Collector<br/>rail filter, changes only]
        C --> A[(Hourly Parquet<br/>archive)]
        C -.-> S[Stream + features<br/>stage 2]
        S -.-> P[Predictor<br/>LightGBM, then GNN]
    end
    subgraph Batch["Batch lane"]
        H[DB history<br/>~3 snapshots a day] --> D[Dataset builder<br/>DB forecast at t,<br/>observed labels]
        D --> E[Baselines, LightGBM,<br/>ride-level bootstrap]
        E --> R[(results/*.json<br/>+ MLflow)]
    end
    subgraph Feedback["Feedback lane (planned)"]
        P -.-> L[(Prediction log)] -.-> SC[Score on arrival] -.-> G{Promotion gate}
        G -.-> P
    end
    A -.-> SC
    classDef built fill:#1f7a5a,stroke:#3fb68b,color:#fff
    classDef planned fill:#6b7280,stroke:#9ca3af,color:#fff
    class RT,C,A,H,D,E,R built
    class S,P,L,SC,G planned
```

A **forecast example** is a stop of a train ride together with a moment *t* at which DB's API was asked about that station and the train had not yet arrived by DB's own reckoning. Everything a model may use was known at *t*: DB's predicted delay for that stop, the delay last observed at a stop the train had already left, and the timetable. The label is the arrival delay DB reported afterwards, used only if a later snapshot actually saw the train arrive. Models are trained on the first two weeks of November, tuned on the third, and scored once on the last nine days.

Only a third of the forecasts pass that test. For the rest no snapshot was taken after the arrival, so their "final" time is DB's own forecast ([FAIL-002](docs/failures/FAIL-002-final-time-is-not-an-observation.md)):

<p align="center"><img src="assets/data-label-funnel.svg" alt="Only a third of forecasts can be scored against an observed arrival: of 3,242,541 pending forecasts, 1,013,879 (31.3 %) had a snapshot after the arrival, and 923,539 remain after the train/validation embargo" width="100%"></p>

Details: [architecture](docs/ARCHITECTURE.md) · [evaluation protocol](docs/EVAL_PROTOCOL.md) · [data card](docs/DATA_CARD.md) · [model card](docs/MODEL_CARD.md) · [collector runbook](docs/runbooks/collector.md)

## Roadmap

| Stage | Goal | Gate to pass | Status |
|---|---|---|---|
| 0 · Live collector | Archive rail updates from GTFS-RT to Parquet on a small VPS | 7 days without gaps | 🔄 built and run locally (30 min, 0 failures); not yet deployed |
| 1 · Baselines | Backfill, DB-forecast reconstruction, baselines, LightGBM, evaluation harness | Baseline table with CIs; write-up "How good is DB's own forecast?" | 🔄 tables done ([EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md), [EXP-002](docs/experiments/EXP-002-can-a-tabular-model-beat-db.md)); write-up not yet published |
| 2 · Streaming | Redpanda, stream processor, Feast/Redis, live LightGBM, station mapping | Online/offline parity test passes; live MAE on a status page | ⚪ |
| 3 · GNN | Spatio-temporal GNN, conformal intervals, connection probability | Beats LightGBM at ≥ 1 horizon, or a written negative result | ⚪ |
| 4 · MLOps | Dagster, registry, shadow and canary, drift alerts, retraining, Terraform, k3s | One recorded drift incident with detection and recovery | ⚪ |
| 5 · Disruptions (optional) | Corridor-level anomaly scores | Lead time vs DB's disruption messages, with CIs | ⚪ |

The full plan, with schedule, cut lines and budget, is in [docs/PLAN.md](docs/PLAN.md).

## Results

November 2026, 95 % intervals from 1,000 bootstrap resamples of whole train rides; all predictors scored on identical rows. Delays in minutes; negative bias means the predictor expects the train earlier than it arrives.

**How good is Deutsche Bahn's own forecast?** ([EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md), all weeks, n = 923,539 forecasts from 119,261 rides)

| Predictor | MAE (min) | RMSE (min) | Within ±2 min | Within ±5 min |
|---|---|---|---|---|
| Timetable (delay 0) | 4.67 [4.60, 4.75] | 12.23 [11.91, 12.55] | 65.0 % [64.7, 65.3] | 79.6 % [79.3, 79.8] |
| Persistence (last observed delay) | 3.86 [3.79, 3.92] | 10.43 [10.11, 10.75] | 68.8 % [68.6, 69.2] | 83.1 % [82.8, 83.3] |
| **DB forecast** | **1.90 [1.86, 1.94]** | 6.86 [6.61, 7.12] | 84.2 % [84.0, 84.5] | 91.3 % [91.1, 91.4] |

**DB is near-perfect in the first hour and ordinary beyond it.** Its MAE is 0.05 min at 0–15 min ahead, 0.28 at 30–60 min, 2.45 at 60–120 min and 4.76 at 120–240 min, where the timetable alone scores 5.35. In the first hour DB's forecast and DB's reported arrival come from the same system, so that part flatters DB; the longer horizons show its real forecasting skill. DB predicts trains that are already running well (MAE 0.95) and trains that have not yet started barely better than the timetable (2.43 vs 3.40).

**The worst cases are long-distance trains.** ICE 6.44 [6.13, 6.76] and IC 7.05 [6.18, 7.94] against S-Bahn 0.89 [0.84, 0.93]; the worst hubs are Frankfurt Flughafen Fernbahnhof (7.40), Dortmund (6.72) and Fulda (6.58). DB's bias is negative in all 40 slices: it is consistently too optimistic.

**Can a tabular model beat it?** ([EXP-002](docs/experiments/EXP-002-can-a-tabular-model-beat-db.md), test weeks 22–30 Nov, n = 203,019 forecasts from 25,573 rides; LightGBM chosen on the validation week, three seeds)

| Predictor | MAE (min) | RMSE (min) | Bias (min) | Within ±2 min | vs DB: Δ MAE (paired) |
|---|---|---|---|---|---|
| Timetable (delay 0) | 4.50 [4.33, 4.67] | 12.24 [11.41, 13.18] | -4.42 [-4.58, -4.25] | 66.3 % [65.6, 67.0] | +2.53 [+2.41, +2.65] |
| Persistence | 3.72 [3.58, 3.86] | 10.48 [9.66, 11.35] | -3.25 [-3.39, -3.12] | 70.0 % [69.3, 70.6] | +1.75 [+1.66, +1.83] |
| DB forecast | 1.98 [1.88, 2.07] | 6.87 [6.34, 7.51] | -1.79 [-1.89, -1.70] | 83.2 % [82.7, 83.8] | — |
| **LightGBM** (seed 0; seeds 1, 2: 1.77) | **1.77 [1.68, 1.86]** | 6.24 [5.72, 6.87] | -1.02 [-1.10, -0.93] | 82.7 % [82.2, 83.2] | **−0.21 [−0.23, −0.19]** |

<p align="center"><img src="assets/results-exp002-horizon.svg" alt="Errors grow with the horizon; beyond one hour LightGBM has the lowest MAE, 4.18 against DB's 4.80 minutes at 2–4 hours" width="100%"></p>

**LightGBM corrects DB where DB is weak, and only there.** Two to four hours ahead it lowers the error from 4.80 to 4.18 min (−0.62 [−0.67, −0.56]); for ICE trains from 6.63 to 5.58; on disrupted days by 0.38. Most of the gain is DB's optimism being corrected (bias −1.79 → −1.02). **Within the first hour it is slightly worse than DB** (+0.02 to +0.04 min, intervals exclude zero), which is why its share within ±2 min is 0.5 points lower: there, DB's forecast and DB's reported arrival are largely the same number. A horizon gate that keeps DB's forecast below 60 minutes is the next experiment; it has not been run.

<p align="center"><img src="assets/results-exp002-delta.svg" alt="LightGBM beats DB beyond one hour and loses slightly within it: the paired MAE difference is −0.62 minutes at 2–4 hours, +0.02 to +0.04 minutes in the first hour and −0.21 [−0.23, −0.19] over all test forecasts" width="100%"></p>

**The 80 % intervals are calibrated on average, not by horizon:** quantile LightGBM covers 79.8 % overall, but 82–84 % in the first hour and 74.9 % at 2–4 hours.

<p align="center"><img src="assets/results-exp002-coverage.svg" alt="80 % intervals are calibrated overall and too narrow at long horizons: quantile LightGBM covers 79.8 % of all test arrivals but 74.9 % at 2–4 hours, while the DB-based interval over-covers" width="100%"></p>

**What this does not show:** the label is DB's own reported arrival, seen in a later snapshot, not an independent measurement, which flatters DB most at short horizons. Only examples with an observed label are scored (31 % of candidates; a reweighting check moves DB's MAE from 1.90 to 1.88). One month only, before the December 2026 timetable change. Rides on the same day share weather and disruptions, so the intervals are somewhat optimistic. Nothing here has run live yet: serving, the GNN and the MLOps loop are planned.

## Documentation

| Document | Contents |
|---|---|
| [PLAN](docs/PLAN.md) | Stages, gates, next steps, cut lines, budget |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | C4 context, containers and components, data flow, sequence diagrams, deployment |
| [EVAL_PROTOCOL](docs/EVAL_PROTOCOL.md) | Examples, labels, leakage rules, splits, metrics, bootstrap, slices |
| [DATA_CARD](docs/DATA_CARD.md) | Sources, licences, schema, coverage, fingerprints, known gaps |
| [MODEL_CARD](docs/MODEL_CARD.md) | The LightGBM model: intended use, data, metrics, limits |
| [COMPUTE](docs/COMPUTE.md) | Where each job runs, memory, cost log |
| [RISKS](docs/RISKS.md) | Risk register |
| [ADRs](docs/adr/README.md) | 16 architecture decisions (11 accepted, 5 proposed) |
| [Experiments](docs/experiments/README.md) · [Failures](docs/failures/README.md) · [Results](docs/results/README.md) | Experiment records, failure post-mortems, results index |
| [Runbook](docs/runbooks/collector.md) | Running the collector on a VPS, alerts, triage |
| [BUILD_LOG](docs/BUILD_LOG.md) · [CHANGELOG](CHANGELOG.md) | Dated progress, releases |
| [PRIOR_ART](docs/PRIOR_ART.md) · [GLOSSARY](docs/GLOSSARY.md) | Related work; German–English rail terms |

## Repository layout

```text
stellwerk/
├── src/stellwerk/
│   ├── collector/        # stage 0: GTFS-RT client, rail index, flatten, dedupe, Parquet sink, metrics
│   ├── history/          # backfill from Hugging Face, DuckDB staging, snapshot inspection
│   ├── dataset/          # leakage-safe forecast-snapshot builder, pipeline steps
│   ├── models/           # baselines and LightGBM
│   ├── evaluation/       # metrics, cluster bootstrap, slice reports
│   ├── experiments/      # EXP-001 and EXP-002 runners
│   ├── reporting/        # figures and tables rendered from results JSON
│   ├── tracking.py       # provenance, results JSON, MLflow
│   └── cli.py            # `stellwerk` command
├── tests/                # unit and end-to-end tests on synthetic data (no downloads)
├── results/              # committed results JSON (source of every number)
├── assets/               # banner and results figure
├── deploy/systemd/       # collector unit
├── docs/                 # plan, architecture, protocol, cards, ADRs, experiments, failures, runbook
└── .github/              # CI, issue and pull-request templates
```

## Development

```bash
make setup      # uv python install 3.12 && uv sync --locked (LightGBM is built without OpenMP)
make lint       # ruff check, ruff format --check, mypy --strict
make test       # pytest with an 85 % coverage floor, synthetic fixtures only
make data       # download the pinned 2026-11 history (~1.4 GB)
make dataset    # inspect snapshot semantics, build the dataset
make eval       # EXP-001 and EXP-002 -> results/*.json and MLflow (sqlite:///mlflow.db)
make figures    # the six result figures in assets/, from results JSON
make tables     # Markdown tables used in this README, from results JSON
make collect    # run the live collector (DURATION=1800 by default; metrics on 127.0.0.1:9108)
```

Python 3.12 via uv. Developed on an Apple M5 laptop (16 GB, shared with other jobs, so DuckDB is capped at 4 GB); CI runs on Ubuntu. See [COMPUTE](docs/COMPUTE.md).

## Data and legal

- **History:** [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data), data by Deutsche Bahn AG under **CC BY 4.0**, revision `c1d8050d…`.
- **Live:** gtfs.de GTFS-RT under **CC BY-SA 4.0**; static rail GTFS (DELFI e.V.) under **CC BY 4.0** (checked 2026-12-17). The live archive is not published; anything derived from it and published carries CC BY-SA 4.0.
- No raw data, archives or models are committed, only small result summaries. Attribution and details: [NOTICE](NOTICE) and the [data card](docs/DATA_CARD.md).
- Stellwerk is not affiliated with Deutsche Bahn, DELFI or gtfs.de.

## Citation

If you use Stellwerk, please cite it with the metadata in [CITATION.cff](CITATION.cff).

## Licence

Code: [MIT](LICENSE). Data: see [NOTICE](NOTICE).
