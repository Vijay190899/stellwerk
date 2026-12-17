# ADR-0013: Streaming feature pipeline: Redpanda, Quix Streams and Feast with Redis

- **Status:** Proposed (stage 2)
- **Date:** 2026-12-17

## Context

Stage 2 serves LightGBM live: every 60 s, features for every running train must be fresh, the same features must be reproducible offline for training and backtests, and predictions must be logged so they can be scored when trains arrive. The collector already decodes the feed; it should not also compute features and serve.

## Decision (proposed)

- **Redpanda** (Kafka API, single binary) as the log. The collector publishes changed stop events to `rail.stop_updates` (keyed by `trip_id`), alongside the Parquet archive, which remains the system of record.
- **Quix Streams** (Python, Kafka-native, stateful with RocksDB) keeps per-train state (last observed delay, last stop, dwell) and emits feature rows every 60 s. Python keeps the feature code shared with training ([ADR-0012](0012-train-serve-skew-and-station-mapping.md)).
- **Feast** with a **Redis** online store and the Parquet archive as offline store. Training uses point-in-time joins from the offline store; serving reads the online store. A test checks online = offline for the same entity and timestamp.
- Pandera contracts at the topic boundaries, reusing the collector's row contract.

## Alternatives considered

- **Kafka (Apache) or managed Confluent.** Rejected: heavier to run on a two-node cluster; Redpanda speaks the same API.
- **Bytewax.** Close alternative; Quix Streams chosen for its simpler state API and active maintenance.
- **Flink.** Rejected: JVM operations overhead for a single-developer project.
- **No feature store, Redis directly.** Rejected: loses point-in-time-correct training joins, which is the main reason for Feast here.

## Consequences

- Positive: a clean split between ingest, features and serving; replay from the log reproduces any incident.
- Negative: three more moving parts (Redpanda, Redis, Feast registry); each needs monitoring.
- Negative: Feast adds a learning curve and its own version pinning.

## Links

- [ARCHITECTURE](../ARCHITECTURE.md) (containers and sequence "live prediction")
