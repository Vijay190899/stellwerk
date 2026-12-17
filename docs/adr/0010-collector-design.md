# ADR-0010: Collector design

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Stage 0's job is to start an archive that can only grow forward in time: every day it does not run is training and evaluation data lost. It must run unattended for weeks on a small VPS, be polite to a free feed, and never leave corrupt files.

## Decision

`stellwerk collect` is a single Python process:

- **Fetch:** `httpx` with gzip and conditional GET (`If-None-Match`, `If-Modified-Since`), a descriptive User-Agent, every 30 s by default (minimum 10 s); retries on transport errors, 429 and 5xx with exponential backoff and full jitter (cap 60 s), honouring `Retry-After`; other 4xx fail fast.
- **Decode:** protobuf `FeedMessage`; anything that is not GTFS-RT 2.x `FULL_DATASET` is a `SchemaDriftError`. A feed with the same header timestamp as the last one is skipped.
- **Filter:** keep trip updates whose `trip_id` is a rail trip in the static `fv_free` + `rv_free` feeds (route type 2 or 100–117). The local-transit feed `nv_free` has no rail route types (checked 2026-12-17).
- **Contract:** each stop-time update needs a stop reference and delays within −60 min … +24 h; invalid rows are dropped and counted; more than 5 % invalid rejects the feed.
- **Dedupe:** write a row only when the stop event's value (stop, delays, times, relationships) changed since the last poll; state is evicted after 6 h unseen. The state at any poll is the latest row at or before it.
- **Sink:** Parquet (zstd) under `date=YYYY-MM-DD/hour=HH/part-<run_id>-<seq>.parquet`, flushed every 5 min, at hour change and on shutdown; written to a dot-temp file, fsynced and renamed.
- **Operate:** JSON logs with `run_id`; Prometheus metrics on `127.0.0.1:9108`; SIGTERM/SIGINT finish the poll, flush and write `_runs/<run_id>.json`; a systemd unit with restart and hardening.

## Alternatives considered

- **Write every poll in full.** Rejected: about 37,000 rail stop updates per poll, 95 % unchanged; changes-only stored 87,512 rows in 30 min instead of 1.88 M.
- **Append to one Parquet file per hour.** Rejected: Parquet cannot be appended safely; a crash would corrupt the hour.
- **SQLite or Postgres as the archive.** Rejected for stage 0: Parquet is what DuckDB, Feast and object storage read directly.
- **Poll every 10 s.** Rejected: the feed changed only every 30 s in practice ([FAIL-010](../failures/FAIL-010-feed-refresh-is-30-seconds.md)); 10 s would triple traffic for nothing.
- **Publish to Redpanda now.** Deferred to stage 2 ([ADR-0013](0013-streaming-feature-pipeline.md)); the archive is needed first.

## Consequences

- Positive: a 30-minute local run on 2026-12-17 had 60 polls, 0 failures, median feed age 5.6 s, and wrote 87,512 rows in 6 files (736 KB). Extrapolated, about 35 MB per day.
- Negative: deletions are not recorded (a stop that disappears from the feed keeps its last value).
- Negative: a single process is a single point of failure; the systemd restart and the gap metric are the mitigation until stage 4.

## Links

- Code: `stellwerk.collector` · [runbook](../runbooks/collector.md) · [systemd unit](../../deploy/systemd/stellwerk-collector.service)
