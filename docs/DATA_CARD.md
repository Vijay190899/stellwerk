# Data card

## Sources

| Source | What | Licence | Access | Used for |
|---|---|---|---|---|
| [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data) | DB Timetables API archived about three times a day for all stations (top ~100 stations before 2025-11): processed stops, parsed change snapshots, parsed plan snapshots | CC BY 4.0, Deutsche Bahn AG | Hugging Face, revision `c1d8050dfc36a6ab6651de4a9704f193134f4328` | Training, evaluation, DB-forecast baseline |
| gtfs.de static GTFS `fv_free`, `rv_free` | Long-distance and regional rail timetable (routes, trips, stops); feed version `latest-free-20261214` | CC BY 4.0 (feed pages, checked 2026-12-17); data by DELFI e.V. | `https://download.gtfs.de/germany/{fv,rv}_free/latest.zip` | Rail trip index for the collector |
| gtfs.de GTFS-RT | TripUpdates and ServiceAlerts for all of Germany, full dataset | CC BY-SA 4.0 (checked 2026-12-17); some agencies have own terms | `https://realtime.gtfs.de/realtime-free.pb` | Live archive (stage 0), serving (stage 2) |

Attribution text: see [NOTICE](../NOTICE).

## Files and fingerprints (2026-11)

| File | Rows | Bytes | SHA-256 |
|---|---|---|---|
| `monthly_processed_data/data-2026-11.parquet` | 14,423,067 | 347,972,668 | `d53abf769fa7e7f53a7bf639e3b5bbfc06441fc3a958a87509bc9cef26737d93` |
| `monthly_processed_data_change/data-2026-11.parquet` | 22,632,586 | 431,868,391 | `5e2863a6dac753c2f052e4ca09a91a30afd1ebf3ebee7fe46dbc26e903d0c16e` |
| `monthly_processed_data_plan/data-2026-11.parquet` | 15,076,036 | 576,059,135 | `42c769203413aff4836ace701a97049d3aef8944e86a9867af274533f428e65a` |
| Built dataset `snapshots-2026-11.parquet` | 923,539 | about 36 MB | `2bdc751e9333eeeadca2f4660610870e5ef0a5d337559118ace38d51068cf948` |

Fingerprints are recomputed on every download (`data/raw/piebro/manifest.json`) and recorded in [DATASET-2026-11.json](../results/DATASET-2026-11.json) and every results file.

## Schema used

From `monthly_processed_data` (one row per stop, unique `id`): `id`, `eva`, `station_name`, `train_type`, `train_number`, `line_number` (product fallback for private operators, [FAIL-014](failures/FAIL-014-operator-brand-as-train-type.md)), `train_line_station_num`, `arrival_planned_time`, `arrival_change_time`, `departure_planned_time`, `departure_change_time`, `arrival_is_canceled`, `departure_is_canceled`, `is_additional_stop`, `is_replacement_train`.

From `monthly_processed_data_change` (one row per stop per snapshot): `id`, `eva`, `snapshot_timestamp`, `arrival_change_time`, `departure_change_time`, `arrival_cancellation_time`. Planned times are present in only 3.3 % of these rows and are taken from the processed table instead.

All timestamps are naive Europe/Berlin local time as published. November has no daylight-saving change.

Derived keys: `ride_key` = stop `id` without its trailing stop index (one train on one day; `train_line_ride_id` alone repeats daily, [FAIL-003](failures/FAIL-003-ride-id-not-unique.md)).

Live archive schema (`LIVE_SCHEMA` in `stellwerk.collector.records`): `poll_ts`, `feed_ts`, `trip_id`, `start_date`, `route_id`, `route_short_name`, `category`, `trip_relationship`, `stop_sequence`, `stop_id`, `stop_relationship`, `arrival_delay_s`, `arrival_time`, `departure_delay_s`, `departure_time`, `static_feed_version`, `run_id`; timestamps UTC.

## Coverage (2026-11, from [INSPECT-2026-11](../results/INSPECT-2026-11.json))

- 1,232,699 ride-days; 14,423,067 stops, of which 13,264,580 have a planned arrival.
- 95 snapshot runs (2.97 per day), median duration 4.5 min, median gap 10.1 h, longest gap 16.2 h.
- A stop appears in a median of 1 change snapshot (90th percentile 3).
- 3,456,588 stops (26 %) have a forecast made while the arrival was pending.

## Known gaps and biases

1. **Labels are often unobserved.** Only 41.1 % of stops with a pending forecast were seen after the event; the rest are excluded ([FAIL-002](failures/FAIL-002-final-time-is-not-an-observation.md)). Observability depends on DB's predicted delay: 45 % when DB predicts < 1 min, 32 % for 1–15 min, 38 % for > 30 min.
2. **"Actual" means DB-reported.** Where stations lack automatic train detection, DB's reported time can be its last forecast; this makes DB look better at short horizons.
3. **Sparse snapshots.** About three a day; forecasts at horizons of minutes exist only when a run happens to fall just before an arrival, so the number of examples varies strongly from day to day.
4. **Missing hours.** The source lists missing hours for 2025-11 to 2026-07 (e.g. 102 h in 2026-07); 2026-11 is not listed.
5. **Implausible times.** 68 candidate forecasts with shifts ≥ 12 h around midnight were excluded ([FAIL-004](failures/FAIL-004-implausible-db-times.md)).
6. **Cancellations** are excluded from the regression target.
7. **One month.** All stage-1 results use November 2026, before the timetable change of 13/14 December 2026.

## Built dataset ([DATASET-2026-11](../results/DATASET-2026-11.json))

The same steps as a figure: [data-label-funnel.svg](../assets/data-label-funnel.svg) (shown in the README).

| Step | Rows |
|---|---|
| Stops with an arrival label (not cancelled) | 11,531,733 |
| Candidate examples (pending at *t*, horizon ≤ 240 min, Nov 1–30) | 3,242,541 |
| Excluded implausible DB times | 68 |
| With a label row and consistent observations | 3,238,090 |
| Label observed | 1,013,879 |
| After the train/validation embargo | 923,539 |

## Personal data

None. Records describe trains and stations, not passengers.
