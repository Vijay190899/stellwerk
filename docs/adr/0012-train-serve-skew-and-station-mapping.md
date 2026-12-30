# ADR-0012: Train/serve skew: one feature definition over two sources, and EVA ↔ GTFS station mapping

- **Status:** Accepted (decisions 1–3 built and measured, 2026-12-30); decisions 4 and 5 remain proposed for stage 2
- **Date:** 2026-12-17 (proposed) · 2026-12-30 (accepted, with the measured outcome below)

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

## Measured outcome (2026-12-30)

1. **Station map** ([EXP-005](../experiments/EXP-005-station-mapping.md)): names and StaDa coordinates map stations with 99.30 % of 2026-11's planned stops, all 20 hubs included. Against an independent timetable check on 2026-12-17, 99.49 % [99.26, 99.66] of checked mappings are confirmed; the refuted ones are lines on which the two timetables describe different trains. **Under its pre-registered rule the map was not accepted**: the 32 name-only mappings, all confirmed, could not reach the required confidence bound at that sample size ([FAIL-023](../failures/FAIL-023-wilson-bound-without-minimum-n.md)). By a decision taken after that result, live serving uses the map without them (98.95 % of stops), and that served map passed the unchanged rule on a second day, 2026-12-18 (99.49 % [99.26, 99.65]). GTFS stations are clusters of stops (platforms published as stations, duplicate stations); "(tief)" levels stay separate.
2. **Ride map** ([EXP-006](../experiments/EXP-006-ride-mapping.md)): with the origin station in place of the train number (amended above), 88.7 % of keyed DB rides on 2026-12-17 are matched one to one, and 99.96 % [99.93, 99.98] of checked matches agree on their later stops. Coupled portions are left unmatched (about 9 % of keyed rides), and about 10 % of rides have no key because their origin is outside DB's plan. On the only live overlap, 30 minutes on one evening, 82.9 % of evaluable archived trains are matched, all 3,545 checked matches are confirmed, and 89.1 % of reported times agree within a minute.
3. **One feature module**: built (`stellwerk.features`). The 2026-09, 2026-10 and 2026-11 datasets rebuild bit for bit through it ([GOLDEN-FEATURES.json](../../results/GOLDEN-FEATURES.json)), and the 30-minute live archive gives identical features through the piebro and the GTFS-RT adapter ([PARITY-2026-12-17.json](../../results/PARITY-2026-12-17.json)). The parity replay found one order-dependent feature, now fixed ([FAIL-019](../failures/FAIL-019-station-mean-depended-on-row-order.md)).
4. **Online/offline parity** is not built: it needs the stream processor and feature store of [ADR-0013](0013-streaming-feature-pipeline.md), which wait for a container runtime. The adapter parity test above is its offline half.
5. **Skew monitor (PSI)**: not built.

Skews that remain by design and are documented in the adapters: DB's raw `train_type` (operator brands) in history against the line prefix live; cancellations known finally in history but only up to now live; several EVA numbers of one station (main level and underground) separate in history but one gtfs.de station live, which receives the busier EVA; stations and operators that the gtfs.de rail feeds lack (tram-trains such as the RegioTram Kassel, some private operators), whose trains live serving does not see.

## Alternatives considered

- **Train only on our own GTFS-RT archive.** Rejected for now: it started on 2026-12-17; it becomes the main training source once it holds several months.
- **Serve on DB data.** Rejected: no live DB access for new accounts ([ADR-0004](0004-live-source-gtfs-rt.md)).
- **Fuzzy matching only.** Rejected: silent mismatches at the busiest stations would bias the hub slices.

## Consequences

- Positive: skew becomes a measured quantity with a test and an alert, not a surprise.
- Negative: the plan budgets about a week for the mapping; some regional stations will stay unmapped.

## Links

- [ARCHITECTURE](../ARCHITECTURE.md) · [RISKS](../RISKS.md) · [PLAN](../PLAN.md) stage 2
