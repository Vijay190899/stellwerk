# FAIL-021: The two rail feeds reuse route and service ids for different things

- **Date:** 2026-12-30
- **Stage:** 2
- **Type:** wrong assumption about data
- **Severity:** would have mislabelled train categories and running days in the live features and the mappings

## Symptom

The first version of the static-timetable loader (`stellwerk.gtfs_tables`) merged `fv_free` and `rv_free` and kept one row per `route_id` and per `service_id`. In the feeds of 2026-12-14, all 128 route ids of `fv_free` also occur in `rv_free`, and every one of them describes a different route there (`fv_free` route `29` is a long-distance line, `rv_free` route `29` a regional one). Of 1,177 service ids in both feeds, 1,170 have different calendars.

## How it was detected

Before the loader was used for anything, a check compared the rows of every file that share an id across the two feeds. Stop ids are shared and identical in both feeds (1,284 common stops, none different), and trip ids do not overlap, which had suggested a common id space.

## Root cause

gtfs.de builds each feed separately; route and service ids are short sequential codes local to one feed. Stops and trips only look global. The collector was never affected: it builds its `trip_id → route` index one zip at a time ([ADR-0010](../adr/0010-collector-design.md)).

## Fix

`gtfs_routes`, `gtfs_trips`, `gtfs_calendar` and `gtfs_calendar_dates` carry the feed name, and routes and calendars are joined on `(feed, id)`. `active_services(day)` returns `(feed, service_id)` pairs.

## Prevention

`tests/synthetic_live.py` reuses route `r1` and service `s1` across its two feeds with different meanings, and `tests/test_features.py::test_static_tables_keep_feeds_apart` checks that both routes survive and that each feed's calendar and exceptions decide which trips run.
