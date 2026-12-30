# ADR-0012: Train/serve skew: one feature definition over two sources, and EVA ↔ GTFS station mapping

- **Status:** Proposed (stage 2)
- **Date:** 2026-12-17

## Context

Models are trained on DB Timetables history (EVA station numbers, DB train numbers, snapshots about three times a day) and will serve on gtfs.de GTFS-RT (gtfs.de stop IDs and trip IDs, a full feed every 30 s). The two disagree on identifiers, cadence and semantics:

- stations: EVA numbers (`08000207` Köln Hbf) vs GTFS `stop_id`s, often one per platform or per sub-station;
- trains: DB `train_number` + ride hash vs GTFS `trip_id` + `start_date`;
- delays: DB "changed time" vs GTFS-RT `delay` seconds; both showed a ±24 h rollover artefact around midnight ([FAIL-004](../failures/FAIL-004-implausible-db-times.md));
- the "last observed delay" in history can be hours old; live it is seconds old.

A model that silently sees different feature distributions live than in training will look worse in production than in the backtest, and the cause will be hard to find.

## Decision (proposed)

1. **Station mapping table** `station_map(eva, gtfs_parent_stop_id, method, confidence)` built by (a) exact name match after normalisation, (b) DB's public station list (StaDa, `CC BY 4.0`) coordinates against GTFS `stops.txt` parent stations within 300 m, (c) manual review for the 200 busiest stations. Unmapped stations are reported, not guessed.
2. **Ride mapping** by (train category, train number, service date, first planned departure ± 2 min) between DB rides and GTFS trips, evaluated on the overlap period of both archives.
   > **Amended 2026-12-30, before any ride was matched ([FAIL-020](../failures/FAIL-020-gtfs-has-no-train-numbers.md)).** The free gtfs.de feeds publish no train number: `trips.txt` has only `route_id`, `service_id` and `trip_id`, `route_short_name` is the line, and the GTFS-RT trip descriptor has only `trip_id` and `start_date`. The key is therefore (train category, **origin station** through the station map, first planned departure ± 2 min), one to one (each side the other's nearest candidate, ties left unmatched), and it is checked on the planned times at the later stops, which the key does not use. Expected failure modes and how the pre-registered criterion treats them: [EXP-006](../experiments/EXP-006-ride-mapping.md), amendment 1. Live serving in stage 2 joins gtfs.de trips to DB's forecasts and history through this key, so its precision bounds every live comparison with DB.
3. **One feature module** computing every feature from a source-neutral event schema (`ride_key`, `station`, `seq`, `planned`, `observed_or_predicted`, `snapshot_ts`), with two adapters (piebro, GTFS-RT). Training and serving call the same function.
4. **Parity test:** for the same timestamp, features computed offline from the archive and online from the stream must match exactly (stage-2 gate, together with Feast, [ADR-0013](0013-streaming-feature-pipeline.md)).
5. **Skew monitor:** PSI per feature between the training window and the last 24 h live, alerting above 0.2.

## Alternatives considered

- **Train only on our own GTFS-RT archive.** Rejected for now: it started on 2026-12-17; it becomes the main training source once it holds several months.
- **Serve on DB data.** Rejected: no live DB access for new accounts ([ADR-0004](0004-live-source-gtfs-rt.md)).
- **Fuzzy matching only.** Rejected: silent mismatches at the busiest stations would bias the hub slices.

## Consequences

- Positive: skew becomes a measured quantity with a test and an alert, not a surprise.
- Negative: the plan budgets about a week for the mapping; some regional stations will stay unmapped.

## Links

- [ARCHITECTURE](../ARCHITECTURE.md) · [RISKS](../RISKS.md) · [PLAN](../PLAN.md) stage 2
