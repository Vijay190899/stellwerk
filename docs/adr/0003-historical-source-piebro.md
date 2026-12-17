# ADR-0003: Historical source: piebro/deutsche-bahn-data

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Training and evaluation need months of stop-level history with planned times, final times and, for the headline comparison, DB's own forecast as it stood before each arrival. DB's Timetables API returns only the present (plus a few hours back); nobody can query last month's forecasts from it.

## Decision

Use the Hugging Face dataset [`piebro/deutsche-bahn-data`](https://huggingface.co/datasets/piebro/deutsche-bahn-data), which archives the DB Timetables API about three times a day for every station (top ~100 stations until 2025-11, all stations since). Three monthly tables are used: `monthly_processed_data` (one row per stop, final times), `monthly_processed_data_change` (one row per stop per snapshot, DB's changed times), and `monthly_processed_data_plan` (downloaded for completeness, not yet used). Downloads use `huggingface_hub`, are pinned to revision `c1d8050dfc36a6ab6651de4a9704f193134f4328`, and are fingerprinted with SHA-256 in `data/raw/piebro/manifest.json`. The first month is 2026-11, the latest complete month that covers all stations.

## Alternatives considered

- **Collect the DB Timetables API ourselves.** Rejected: the API is closed to new sign-ups ([ADR-0004](0004-live-source-gtfs-rt.md)) and a self-collected history would start today.
- **Our own GTFS-RT archive only.** Rejected for stage 1: it starts on 2026-12-17; it becomes the serving-side source and a second evaluation set later.
- **Third-party statistics sites (zugfinder, bahn.expert, delaybahn).** Rejected: aggregated or scraped, no licence for reuse, no stored forecasts.
- **Kaggle extracts of older DB data.** Rejected: short windows, unclear licences, no forecast snapshots.

## Consequences

- Positive: DB's own forecast can be reconstructed, so the baseline is the operator's model rather than one the author picked. The data is CC BY 4.0 (Deutsche Bahn), so derived results can be published with attribution.
- Negative: about three snapshot runs per day with gaps up to 16 hours. Most stops are seen once; many "final" times are themselves forecasts ([FAIL-002](../failures/FAIL-002-final-time-is-not-an-observation.md)).
- Negative: known missing hours in some months (README of the dataset); a few implausible parsed times ([FAIL-004](../failures/FAIL-004-implausible-db-times.md)).
- Negative: station IDs are EVA numbers, while the live feed uses GTFS stop IDs ([ADR-0012](0012-train-serve-skew-and-station-mapping.md)).

## Links

- Code: `stellwerk.history.backfill`, `stellwerk.history.tables` · [DATA_CARD](../DATA_CARD.md) · [NOTICE](../../NOTICE)
