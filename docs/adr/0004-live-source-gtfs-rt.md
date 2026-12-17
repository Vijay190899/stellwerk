# ADR-0004: Live source: gtfs.de GTFS-RT

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

The system must predict for trains that are running now, so it needs a live feed of the whole German rail network. DB's Timetables API, the source of the history, has dropped out of the DB API Marketplace for new sign-ups. The successor RIS APIs are commercial.

## Decision

Use the free GTFS-RT feed of gtfs.de, `https://realtime.gtfs.de/realtime-free.pb` (checked 2026-12-17): a full-dataset `FeedMessage` with TripUpdates and ServiceAlerts for all of Germany, no key, licence CC BY-SA 4.0. Its trip IDs match gtfs.de's static feeds; rail trips are identified with the static `fv_free` (long-distance) and `rv_free` (regional and S-Bahn) feeds, which are CC BY 4.0. The archive this produces is kept private; anything published from it carries CC BY-SA 4.0 ([NOTICE](../../NOTICE)).

Measured on 2026-12-17: the advertised refresh is 10 s, but the header timestamp advanced every 30 s in our runs ([FAIL-010](../failures/FAIL-010-feed-refresh-is-30-seconds.md)); the response supports gzip (2.7 MB instead of 7.3 MB) and conditional GET (HTTP 304).

## Alternatives considered

- **DB Timetables API.** Rejected: not available to new accounts.
- **DB RIS::Journeys / RIS::Stations (commercial).** Rejected: cost and contract terms for a portfolio project.
- **Scraping bahn.de or HAFAS endpoints.** Rejected: against terms of use and brittle.
- **Regional GTFS-RT feeds (VBB, MVV, …).** Rejected: partial coverage; the national feed is a superset.

## Consequences

- Positive: free, documented standard, national coverage, licence allows reuse with share-alike.
- Negative: train/serve skew. History is DB Timetables (EVA station numbers, DB train numbers); live is GTFS (gtfs.de stop and trip IDs). Mapping between them is planned work ([ADR-0012](0012-train-serve-skew-and-station-mapping.md)).
- Negative: GTFS-RT carries delays per stop but no DB-style forecast history; the live comparison against DB must use the feed's own predicted delays.
- Negative: no availability guarantee; the collector must tolerate outages ([ADR-0010](0010-collector-design.md)).

## Links

- [gtfs.de realtime page](https://gtfs.de/en/realtime/) · [gtfs.de feeds](https://gtfs.de/en/feeds/) · Code: `stellwerk.collector`
