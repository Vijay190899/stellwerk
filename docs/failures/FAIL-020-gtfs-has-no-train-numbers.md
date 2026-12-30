# FAIL-020: The free gtfs.de feeds have no train numbers, so ADR-0012's ride key cannot be formed

- **Date:** 2026-12-30
- **Stage:** 2
- **Type:** wrong assumption about a source
- **Severity:** would have blocked ride matching; no number affected

## Symptom

[ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md) proposed to match DB rides to gtfs.de trips on (train category, train number, service date, first planned departure ± 2 min). Neither gtfs.de source carries a train number:

- `trips.txt` of `fv_free` and `rv_free` (feed version `latest-free-20261214`) has exactly the columns `route_id`, `service_id` and `trip_id`: no `trip_short_name`, no `trip_headsign`;
- `route_short_name` is the line (`RE1`, `S6`, `ICE 23`), shared by every train on it;
- the GTFS-RT trip descriptor sets only `trip_id`, `start_date` and the schedule relationship.

## How it was detected

While designing [EXP-006](../experiments/EXP-006-ride-mapping.md), before anything was matched, by reading the feed files and a sample of the realtime feed. The ADR had been written from the GTFS reference, which allows `trip_short_name`, not from the files.

## Root cause

The assumption came from the specification and from DB's own data, where the train number is the natural key. The free gtfs.de exports omit the optional fields that carry it.

## Fix

EXP-006 was designed with the origin station in place of the train number: (category, origin station through the EXP-005 station map, first planned departure ± 2 min), matched one to one, and checked on the stops the key does not use. ADR-0012 records the change. The columns of `trips.txt` are recorded in `results/EXP-006.json`, so a feed that starts to carry train numbers will show up there.

## Prevention

- Source assumptions in ADRs are checked against a downloaded file before an experiment is designed on them; the data card lists the fields each source actually has.
- `stellwerk.gtfs_tables` validates the columns it needs at load time and raises `SchemaDriftError` if one disappears.
