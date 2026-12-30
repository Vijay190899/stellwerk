# Data card

## Sources

| Source | What | Licence | Access | Used for |
|---|---|---|---|---|
| [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data) | DB Timetables API archived about three times a day for all stations (top ~100 stations before 2025-11): processed stops, parsed change snapshots, parsed plan snapshots | CC BY 4.0, Deutsche Bahn AG | Hugging Face, revision `c1d8050dfc36a6ab6651de4a9704f193134f4328` | Training, evaluation, DB-forecast baseline |
| piebro raw API archive, single days | DB's raw API responses as archived by piebro: StaDa station data (`station-data/v2/stations`: EVA numbers, names, coordinates), Timetables plan and full changes (`fchg`) | CC BY 4.0, Deutsche Bahn AG: piebro's dataset card and README state this for everything the job collects, station data included (checked 2026-12-30; DB's own StaDa product page answered HTTP 503 that day) | Hugging Face, revision `c974f36764d2fd2c65b40c1e3778355278b9a122`, `stellwerk backfill-raw` | Station map coordinates and names; DB's timetable and changes for 2026-12-17 and 2026-12-18 (EXP-005, EXP-006) |
| gtfs.de static GTFS `fv_free`, `rv_free` | Long-distance and regional rail timetable (routes, trips, stops, calendars); feed version `latest-free-20261214` | CC BY 4.0 (feed pages, checked 2026-12-17 and again 2026-12-30); data by DELFI e.V. | `https://download.gtfs.de/germany/{fv,rv}_free/latest.zip` | Rail trip index for the collector; GTFS-RT feature adapter; station and ride mapping |
| gtfs.de GTFS-RT | TripUpdates and ServiceAlerts for all of Germany, full dataset | CC BY-SA 4.0 (checked 2026-12-17); some agencies have own terms | `https://realtime.gtfs.de/realtime-free.pb` | Live archive (stage 0), serving (stage 2) |

Attribution text: see [NOTICE](../NOTICE).

## Files and fingerprints (2026-11)

| File | Rows | Bytes | SHA-256 |
|---|---|---|---|
| `monthly_processed_data/data-2026-11.parquet` | 14,423,067 | 347,972,668 | `d53abf769fa7e7f53a7bf639e3b5bbfc06441fc3a958a87509bc9cef26737d93` |
| `monthly_processed_data_change/data-2026-11.parquet` | 22,632,586 | 431,868,391 | `5e2863a6dac753c2f052e4ca09a91a30afd1ebf3ebee7fe46dbc26e903d0c16e` |
| `monthly_processed_data_plan/data-2026-11.parquet` | 15,076,036 | 576,059,135 | `42c769203413aff4836ace701a97049d3aef8944e86a9867af274533f428e65a` |
| Built dataset `snapshots-2026-11.parquet` | 923,539 | about 36 MB | `2bdc751e9333eeeadca2f4660610870e5ef0a5d337559118ace38d51068cf948` |

## Files and fingerprints (2026-09 and 2026-10)

Backfilled on 2026-12-30 at the same revision. Row counts come from [INSPECT-2026-09](../results/INSPECT-2026-09.json) and [INSPECT-2026-10](../results/INSPECT-2026-10.json); the plan files are downloaded and fingerprinted but not read by any step.

| File | Rows | SHA-256 |
|---|---|---|
| `monthly_processed_data/data-2026-09.parquet` | 14,765,419 | `sha256:1e9d6852…` |
| `monthly_processed_data_change/data-2026-09.parquet` | 32,952,148 | `sha256:8845f27c…` |
| `monthly_processed_data_plan/data-2026-09.parquet` | — | `sha256:ff3332c3…` |
| Built dataset `snapshots-2026-09.parquet` | 5,878,617 | `sha256:4e17e891…` |
| `monthly_processed_data/data-2026-10.parquet` | 15,211,477 | `sha256:da907a23…` |
| `monthly_processed_data_change/data-2026-10.parquet` | 28,791,350 | `sha256:a57c95cc…` |
| `monthly_processed_data_plan/data-2026-10.parquet` | — | `sha256:c43fbba9…` |
| Built dataset `snapshots-2026-10.parquet` | 3,953,083 | `sha256:d032fa16…` |

Full hashes are in [DATASET-2026-09.json](../results/DATASET-2026-09.json) and [DATASET-2026-10.json](../results/DATASET-2026-10.json). Each month is built on its own (`stellwerk build-dataset --months 2026-09`) with the November split rule: days 1–14 train, 15–21 validation, 22 to the end test, with the same embargo.

Fingerprints are recomputed on every download (`data/raw/piebro/manifest.json`) and recorded in [DATASET-2026-11.json](../results/DATASET-2026-11.json) and every results file.

## Raw days for the mappings (2026-12-17 and 2026-12-18)

| File (`raw_data/...`) | Bytes | SHA-256 |
|---|---|---|
| `day=17/date_2026-12-17_hour_02_..._12.parquet` | 59,825,340 | `a001ee2f3df46137edfcb8bd893ff5ccf2bb665877a86adff200d94c1d0f183b` |
| `day=17/date_2026-12-17_hour_13_..._22.parquet` | 67,339,280 | `d93ad1cf06109ae67af8295be22ae720bbb8c8720f4f8564166526957965464c` |
| `day=18/date_2026-12-17_hour_23.parquet` | 23,930,022 | `50a87c566a9b20e3a8de4a5cb6c59c333966daf56b010952d998355c5f2af54e` |
| `day=18/date_2026-12-18_hour_00_01_02_03.parquet` | 24,041,692 | `a1f6d48adf1b32e011de7892bb6ef7ff104561f64491eeb6f7fdc1cf543dd259` |
| `day=18/date_2026-12-18_hour_04_..._12.parquet` | 56,279,301 | `c8cec73bc7898bb08a27dddc9f4a3cb6e253d5360b5f95b316452d978749dd33` |
| `day=18/date_2026-12-18_hour_13_..._22.parquet` | 68,403,010 | `7a726a663071a463587f038021b77717e119a2ee3bfbf317699bb9b27b9c3d9d` |
| `day=19/date_2026-12-18_hour_23.parquet` | 24,766,670 | `effa9d6932c0f0de888dc6c5dcb6caf8452f60d2e2106f25889476a263d9d252` |

Request times in these files are UTC; times inside the XML are local. A day's evening run lands in the next day's folder. On 2026-12-17 piebro queried the plan of 5,466 stations for hours 02–23 (471 of 120,252 requests failed) and ran `fchg` three times; StaDa lists 5,416 stations with 5,467 EVA numbers.

**What gtfs.de offers to identify a train** (recorded in [EXP-006.json](../results/EXP-006.json)): `trips.txt` has only `route_id`, `service_id` and `trip_id`; `route_short_name` is the line; the realtime trip descriptor sets `trip_id`, `start_date` and `schedule_relationship`. There is no train number ([FAIL-020](failures/FAIL-020-gtfs-has-no-train-numbers.md)). Route and service ids are local to each feed ([FAIL-021](failures/FAIL-021-gtfs-feeds-reuse-route-ids.md)).

**What the gtfs.de rail feeds do not carry** (found by the EXP-005 check): tram-trains such as the RegioTram around Kassel, some private operators' trains on lines such as the Murrbahn, and on some lines a timetable at other minutes than DB's plan; lines without rail service in the timetable of 14 December (the Sieg line around Wissen and Eitorf, Halle–Eisleben) have no gtfs.de station at all.

## Schema used

From `monthly_processed_data` (one row per stop, unique `id`): `id`, `eva`, `station_name`, `train_type`, `train_number`, `line_number` (product fallback for private operators, [FAIL-014](failures/FAIL-014-operator-brand-as-train-type.md)), `train_line_station_num`, `arrival_planned_time`, `arrival_change_time`, `departure_planned_time`, `departure_change_time`, `arrival_is_canceled`, `departure_is_canceled`, `is_additional_stop`, `is_replacement_train`.

From `monthly_processed_data_change` (one row per stop per snapshot): `id`, `eva`, `snapshot_timestamp`, `arrival_change_time`, `departure_change_time`, `arrival_cancellation_time`. Planned times are present in only 3.3 % of these rows and are taken from the processed table instead.

All timestamps are naive Europe/Berlin local time as published. November has no daylight-saving change.

Derived keys: `ride_key` = stop `id` without its trailing stop index (one train on one day; `train_line_ride_id` alone repeats daily, [FAIL-003](failures/FAIL-003-ride-id-not-unique.md)).

Live archive schema (`LIVE_SCHEMA` in `stellwerk.collector.records`): `poll_ts`, `feed_ts`, `trip_id`, `start_date`, `route_id`, `route_short_name`, `category`, `trip_relationship`, `stop_sequence`, `stop_id`, `stop_relationship`, `arrival_delay_s`, `arrival_time`, `departure_delay_s`, `departure_time`, `static_feed_version`, `run_id`; timestamps UTC.

## Coverage by month

From the INSPECT results of each month ([09](../results/INSPECT-2026-09.json), [10](../results/INSPECT-2026-10.json), [11](../results/INSPECT-2026-11.json)) and the dataset builds ([09](../results/DATASET-2026-09.json), [10](../results/DATASET-2026-10.json), [11](../results/DATASET-2026-11.json)):

| Month | Ride-days | Snapshot runs per day | Median gap between runs | Longest gap | Stops with a pending forecast | … seen again after the arrival | Examples built |
|---|---|---|---|---|---|---|---|
| 2026-09 | 1,278,139 | 3.88 | 5.3 h | 11.5 h | 7,954,240 | 86.0 % | 5,878,617 |
| 2026-10 | 1,312,807 | 3.58 | 5.9 h | 11.7 h | 6,423,992 | 73.0 % | 3,953,083 |
| 2026-11 | 1,232,699 | 2.97 | 10.1 h | 16.2 h | 3,456,588 | 41.1 % | 923,539 |

The archive was snapshotted more often in September and October than in November. The timetable is about the same size every month, but more forecasts are followed by a snapshot after the arrival. September therefore has 6.4 times as many examples as November. Features that depend on the cadence, such as the age of the last observed delay, are fresher in September. Any comparison between months mixes the season with this change in cadence.

### 2026-11 in detail ( from [INSPECT-2026-11](../results/INSPECT-2026-11.json))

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
7. **Three months, one timetable period.** Stage-1 results use September to November 2026, all before the timetable change of 13/14 December 2026. December 2026 is not complete yet and has not been backfilled.
8. **Snapshot cadence changes between months** (see above). Label observability ranges from 41.1 % of forecast stops in November to 86.0 % in September.
9. **Daylight-saving time.** Clocks went back on 25 October 2026 (03:00 CEST to 02:00 CET). Timestamps are naive local time, so a horizon or delay that spans the ambiguous hour is off by up to 60 minutes. This is not corrected: 268 of October's 3,953,083 examples touch the repeated hour ([EXP-003](../results/EXP-003.json), `dst_rows_by_month`).
10. **Hubs are computed per month** from that month's timetable. The 20 stations with most long-distance arrivals per day change slightly between months.
11. **The "actual" arrival is DB's forecast more often in September and October.** For delayed trains that had not yet departed, DB's forecast one to two hours ahead equals the delay DB later reported for 90.1 % (September) and 78.2 % (October) of forecasts, against 7.3 % in November ([CHECK-DB-EXACT](../results/CHECK-DB-EXACT.json), [FAIL-025](failures/FAIL-025-db-forecast-equals-reported-delay.md)). DB's accuracy is therefore not comparable between months.

## Built datasets ([09](../results/DATASET-2026-09.json), [10](../results/DATASET-2026-10.json), [11](../results/DATASET-2026-11.json))

The same steps for November as a figure: [data-label-funnel.svg](../assets/data-label-funnel.svg) (shown in the README).

| Step | 2026-09 | 2026-10 | 2026-11 |
|---|---|---|---|
| Stops with an arrival label (not cancelled) | 12,928,431 | 12,977,139 | 11,531,733 |
| Candidate examples (pending at *t*, horizon ≤ 240 min, within the month) | 7,450,631 | 5,880,560 | 3,242,541 |
| Excluded implausible DB times | 55 | 103 | 68 |
| With a label row and consistent observations | 7,444,906 | 5,876,333 | 3,238,090 |
| Label observed | 5,966,224 | 4,033,786 | 1,013,879 |
| After the train/validation embargo | 5,878,617 | 3,953,083 | 923,539 |
| Share of candidates with an observed label | 80.1 % | 68.6 % | 31.3 % |

## Personal data

None. Records describe trains and stations, not passengers.
