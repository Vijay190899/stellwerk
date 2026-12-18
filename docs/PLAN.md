# Plan

Stellwerk is built in six stages. A stage is done when its **gate** is met, measured and recorded; until then it is "in progress" however much code exists. Dates are targets, not promises. Status as of 2026-12-17.

## Stages and gates

| Stage | Weeks | Deliverable | Gate to move on | Status |
|---|---|---|---|---|
| 0 · Live collector | this week | Collector archiving rail updates from GTFS-RT to Parquet, running on a €5 VPS | 7 days on the VPS without gaps (no poll gap over 5 min in `archive-stats`) | 🔄 Collector built, tested and run locally for 30 min (60 polls, 0 failures). **Not yet deployed**, so the 7-day gate is open |
| 1 · Baselines and evaluation | 1–3 | Backfill, DB-forecast reconstruction, baselines (persistence, DB, LightGBM), evaluation harness with CIs | Baseline table with CIs; "How good is DB's own forecast?" published | 🔄 Harness, EXP-001 and EXP-002 done on 2026-11 ([results](results/README.md)); the public write-up is still to be published |
| 2 · Streaming and live LightGBM | 3–5 | Redpanda, stream processor, Feast/Redis, LightGBM serving live, station mapping | Online/offline parity test passes; live MAE on a status page | ⚪ ([ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md), [ADR-0013](adr/0013-streaming-feature-pipeline.md)) |
| 3 · GNN and conformal intervals | 5–8 | Spatio-temporal GNN, adaptive conformal intervals, connection probability | Beats LightGBM at ≥ 1 horizon with non-overlapping paired CIs, or a written negative result | ⚪ ([ADR-0016](adr/0016-gnn-and-conformal-intervals.md)) |
| 4 · MLOps loop | 8–10 | Dagster, MLflow registry, shadow and canary, drift alerts, automatic retraining, Terraform, k3s | One recorded drift incident (detection and recovery), e.g. the December 2026 timetable change | ⚪ ([ADR-0014](adr/0014-dagster-registry-and-promotion.md), [ADR-0015](adr/0015-hetzner-k3s-and-aws-spot.md)) |
| 5 · Disruption detection (optional) | — | Corridor-level residual anomaly scores | Lead time vs DB's disruption messages, with CIs | ⚪ |

Figures: there is no collector-health chart yet. One is added once the seven-day server run exists; a 30-minute local run is not worth a chart.

## Next steps, in order

1. Deploy the collector on a small VPS with the systemd unit and the runbook; start the 7-day gate clock. Every day of delay is archive that cannot be recovered.
2. Backfill 2026-09 and 2026-10 (and 2026-12 when complete) and rerun EXP-001/002 with week-level cross-validation; check whether the LightGBM gain holds outside November.
3. Ablation: LightGBM without DB's forecast as a feature (a model that does not depend on DB).
4. Publish "How good is DB's own forecast?" (German and English) from EXP-001.
5. Station and ride mapping EVA ↔ GTFS ([ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md)); then stage 2.

## Cut lines (what goes first if time runs short)

1. Stage 5 (disruption detection).
2. Weather features.
3. The MapLibre map (keep the connection-checker API).
4. AWS spot training (train the GNN on the local GPU instead).
5. Never cut: the DB comparison, cluster-bootstrap CIs, the leakage checks, the promotion gate, and the written negative result if the GNN does not win.

## Budget

| Item | Estimate | Spent so far |
|---|---|---|
| VPS for the collector (stage 0) | about €5 per month | €0 (not deployed) |
| k3s on 2–3 Hetzner nodes with object storage (stage 4) | €15–35 per month | €0 |
| GPU rental or AWS spot for GNN sweeps (stage 3) | €10–30 total | €0 |
| Data | free (CC BY 4.0, CC BY-SA 4.0) | €0 |

See [COMPUTE](COMPUTE.md) for where each job runs and the cost log.
