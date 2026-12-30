# Build log

Dated entries, newest last. Times are UTC. Every number here is in a committed results file or a log named in the entry.

## 2026-12-17

**21:45 · Sources checked.** gtfs.de's realtime feed is `https://realtime.gtfs.de/realtime-free.pb` (TripUpdates and ServiceAlerts, CC BY-SA 4.0, advertised refresh 10 s, no key, no stated rate limit). Static rail feeds `fv_free` (0.5 MB) and `rv_free` (9.3 MB) are CC BY 4.0 by DELFI e.V. The realtime response supports gzip (2.7 MB instead of 7.3 MB) and returns 304 on `If-None-Match`. A sample feed had 33,524 trip updates; 5,885 had a `trip_id` from the rail feeds. The local-transit feed `nv_free` has no rail route types, so fv + rv define "rail" ([ADR-0004](adr/0004-live-source-gtfs-rt.md), [ADR-0010](adr/0010-collector-design.md)).

**21:53 · Backfill.** 2026-11 downloaded from `piebro/deutsche-bahn-data` at revision `c1d8050d…`: 1.36 GB in three files, fingerprinted. The first attempt crashed after one file on a relative path ([FAIL-001](failures/FAIL-001-backfill-relative-path.md)).

**21:56 · Collector smoke test.** 50 s with a 15 s interval: three new feeds, two 304s; header timestamps advance every 30 s, not 10 s ([FAIL-010](failures/FAIL-010-feed-refresh-is-30-seconds.md)). The run overran its duration by one interval ([FAIL-011](failures/FAIL-011-collector-overran-duration.md)).

**21:57–22:27 · Collector run 1 (30 min, local).** 60 polls (52 new feeds, 8 × 304), 0 failures, median feed age 5.6 s (max 35.5 s), 1,877,766 rail stop-time updates seen, 87,512 changed rows written in 6 files (736 KB), 6,005 distinct trips, largest gap between polls with changes 60 s. 111 updates dropped by the row contract, all more than an hour early ([FAIL-004](failures/FAIL-004-implausible-db-times.md)). Resident memory about 46 MB. Source: [COLLECTOR-2026-12-17.json](../results/COLLECTOR-2026-12-17.json), reproduce with `make collect DURATION=1800` and `uv run stellwerk archive-stats`.

**22:00 · Snapshot semantics inspected before designing the dataset.** The plan's assumption holds for forecasts and fails for labels ([INSPECT-2026-11](../results/INSPECT-2026-11.json), [ADR-0005](adr/0005-db-forecast-reconstruction-and-leakage.md)):
- 22.1 % of change rows with a predicted arrival are for a future event; 26 % of stops get at least one pending forecast;
- 2.97 snapshot runs per day (not 4), each about 4.5 min, median gap 10.1 h;
- the processed "final" time equals the last snapshot's value for 99.98 % of stops, and only 41.1 % of forecast stops are seen after the event, so for the rest the "actual" is DB's own forecast ([FAIL-002](failures/FAIL-002-final-time-is-not-an-observation.md));
- change rows carry planned times in only 3.3 % of cases; `train_line_ride_id` repeats every day ([FAIL-003](failures/FAIL-003-ride-id-not-unique.md)).

Design consequences: examples are selected by DB's predicted time after *t* (keeps overdue trains); labels need a later snapshot; features come from an as-of join on snapshot time; the ride key includes the date.

**22:09 · Dataset built.** 923,539 leakage-checked examples from 119,261 rides (train 544,342, validation 176,178, test 203,019) out of 3,242,541 candidates; peak RSS 5.4 GB at a 5 GB DuckDB limit, lowered to 4 GB. DuckDB 2 rejected work on a connection with an open result ([FAIL-007](failures/FAIL-007-duckdb-unfinished-result.md)). Hubs ranked by all stops were S-Bahn stations; changed to long-distance arrivals ([FAIL-008](failures/FAIL-008-hubs-by-stop-count.md)).

**22:13 · First EXP-001 table rejected.** DB's RMSE was 12.4 with an interval of 8.0–15.1: 62 rows with shifts of about +18 h and +24 h around midnight carried 69 % of the squared error. Excluded as implausible (≥ 12 h, 68 candidates) ([FAIL-004](failures/FAIL-004-implausible-db-times.md)). DB's RMSE is then 6.86.

**22:15 · Why DB looks perfect at short horizons.** DB is within ±2 min for 99.8 % of arrivals 0–15 min ahead and 98 % at 30–60 min, then 77 % at 60–120 min. The share of non-zero DB forecasts falls from about 63 % below 50 min to under 10 % beyond three hours: DB propagates the delay of running trains and predicts "on time" for trains that have not started. At short horizons DB's forecast and its reported "actual" come from the same system. Added the slice "ride already departed at *t*" and the feature "minutes since planned origin departure".

**22:16 · LightGBM would not load** on macOS without Homebrew's libomp; built from source without OpenMP instead, which also makes training deterministic ([FAIL-005](failures/FAIL-005-lightgbm-libomp.md)).

**22:26 · First push; CI green** in 4 min 31 s on the first run (LightGBM built from source on Ubuntu). A `.gitignore` rule had hidden `src/stellwerk/models` and was caught before the push ([FAIL-006](failures/FAIL-006-gitignore-hid-models-package.md)).

**22:35 · 43 % of examples in category "other".** Private operators report their brand (HLB, ODEG, NX) as train type; the line number carries the product. Fallback added; "other" drops from 4.41 M to 0.12 M stops ([FAIL-014](failures/FAIL-014-operator-brand-as-train-type.md)).

**22:44 · Results marked dirty.** Provenance read the git SHA at the end of a run while a file had been edited; now captured at the start ([FAIL-015](failures/FAIL-015-provenance-read-at-end-of-run.md)). Pipeline rerun from a clean commit.

**22:45 · EXP-001 final** (git `72c8ddb`, [EXP-001](experiments/EXP-001-how-good-is-db-forecast.md)). DB's forecast: MAE 1.90 [1.86, 1.94] over 923,539 pending arrivals from 119,261 rides; timetable 4.67, persistence 3.86. By horizon: 0.05 at 0–15 min, 2.45 at 60–120 min, 4.76 at 120–240 min. Worst: IC 7.05, ICE 6.44, Frankfurt Flughafen Fernbahnhof 7.40. DB's bias is negative in all 40 slices.

**22:58 · EXP-002 final** (git `72c8ddb`, 809 s, [EXP-002](experiments/EXP-002-can-a-tabular-model-beat-db.md)). Validation chose L1 on the correction to DB's forecast (validation MAE 1.750 against DB's 1.991). Test weeks: LightGBM 1.77 [1.68, 1.86] against DB 1.98 [1.88, 2.07], paired −0.21 [−0.23, −0.19], seeds 1.7657–1.7686. Better beyond one hour (−0.62 at 120–240 min) and for ICE (−1.05); slightly worse in the first hour (+0.02 to +0.04). 80 % quantile intervals cover 79.8 % overall but 74.9 % at 120–240 min.

**23:05 · Results figure rescaled.** The timetable's 23-minute error on overdue trains flattened every other bucket; the axis now covers the other horizons and labels clipped values.

**Next:** deploy the collector on a VPS and start the seven-day gate; horizon-gate experiment (DB below 60 min); LightGBM without DB's forecast; backfill 2026-09 and 2026-10; publish the EXP-001 write-up in German and English ([PLAN](PLAN.md)).

## 2026-12-18

**00:00 · Stale fingerprint in four documents** ([FAIL-016](failures/FAIL-016-stale-dataset-fingerprint.md)). EXP-001, EXP-002, the model card and the data card quoted the hash of the dataset built before the category fix; they now quote `sha256:2bdc751e…` from the results files, and `tests/test_docs.py` fails if a document quotes a fingerprint that `results/*.json` does not hold.

**00:10 · Figures in one house style.** Six SVGs rendered by `make figures` from the results JSON: MAE by horizon (reworked), paired ΔMAE against DB by horizon and train type, 80 % interval coverage with width, the label funnel, DB's worst slices and LightGBM feature importance ([results index](results/README.md)). `tests/test_figures.py` checks text overlap, bounds, font size, palette and byte-identical renders; its first runs caught an axis title colliding with an off-scale label, a reference label running into a column header, and a floating-point tick at 60 % outside the coverage panel. Two numbers needed for requested variants are not in the results files and were not invented: coverage CIs (EXP-002 did not bootstrap coverage) and merged IC/EC and RE/RB intervals (would need per-row predictions, which are not stored).

## 2026-12-30

**19:17 · Backfill 2026-09 and 2026-10.** Both months were downloaded at the pinned revision `c1d8050d…` in 103 s, 3.1 GB in six files, fingerprinted in the manifest. December 2026 is not complete yet and was skipped. `build-dataset` used the November split for every month, which would have given empty datasets for other months. `split_for()` now applies the November rule to any month (days 1–14 train, 15–21 validation, 22 to the end test) and reproduces November's split exactly.

**19:20–19:23 · Inspect and build, one month at a time** (git `7752291`; [INSPECT-2026-09](../results/INSPECT-2026-09.json), [INSPECT-2026-10](../results/INSPECT-2026-10.json), [DATASET-2026-09](../results/DATASET-2026-09.json), [DATASET-2026-10](../results/DATASET-2026-10.json)). The archive was snapshotted more often before November:

| Month | Snapshot runs per day | Median gap | Labelled examples |
|---|---|---|---|
| September | 3.88 | 5.3 h | 5,878,617 |
| October | 3.58 | 5.9 h | 3,953,083 |
| November | 2.97 | 10.1 h | 923,539 |

More forecasts are therefore followed by a snapshot after the arrival: 86.0 % and 73.0 % of forecast stops, against 41.1 %. Peak RSS was 5.0–5.98 GB with DuckDB capped at 4 GB, and nothing spilled to disk. Consequences for the next experiments: month differences mix season with cadence, and a pooled number is dominated by September ([DATA_CARD](DATA_CARD.md)).

**19:23–19:25 · EXP-003 and EXP-004 pre-registered** (draft PR #1). Two dated amendments followed before any model was trained.
- **Amendment 1: a sliding window of two training weeks.** September and October hold 6.4 and 4.3 times November's examples, so an expanding window would have trained on about 10 million rows, mostly at another snapshot cadence ([FAIL-018](failures/FAIL-018-months-differ-in-snapshot-cadence.md)).
- **Amendment 2: the cadence confound.** A secondary slice by observation age, and equal-weight pooling.

**19:33–20:24 · EXP-003 run** (git `2029928`, 3,076 s, [EXP-003](experiments/EXP-003-does-the-gain-hold.md)).
- LightGBM − DB: −0.14 (Sep), −0.14 (Oct) and −0.15 (Nov) min, all intervals below zero; 9 of 9 test weeks better.
- By horizon:
  - 2–4 h better in every month;
  - every bucket below one hour worse in every month;
  - 1–2 h mixed, a pre-registered negative result.
- November reproduces EXP-001 exactly.
- The last fold reproduces EXP-002's seed-0 model: same rows, iteration 1,709, test MAE 1.7686 ([EXP-003-REPRO](../results/EXP-003-REPRO.json)).
- Peak RSS 6.84 GB, over the 6 GB budget ([FAIL-024](failures/FAIL-024-exp003-over-memory-budget.md)).

**20:30 · Why DB looks better in September and October** ([FAIL-025](failures/FAIL-025-db-forecast-equals-reported-delay.md)). Take delayed trains that had not yet left their origin, one to two hours ahead. DB's forecast equals the delay it reported later for 90.1 % of them in September, 78.2 % in October and 7.3 % in November ([CHECK-DB-EXACT](../results/CHECK-DB-EXACT.json)). In those months the "actual" arrival is mostly DB's forecast carried forward. The label rule can be fooled by a stale forecast once its time is past; the cause is not established. Month comparisons of DB's accuracy are therefore descriptive only.

**20:29–21:01 · EXP-004 run** (git `f7d0219`, 1,995 s, [EXP-004](experiments/EXP-004-without-db-forecast.md)).
- Without DB's forecast LightGBM scores 3.18, 3.15 and 3.38 min.
- Against DB that is +2.00, +1.81 and +1.46; against persistence −0.52, −0.54 and −0.51.
- It reaches 21.6 % [21.4, 21.9] of the full model's gain over persistence.
- 2–4 h ahead it beats DB in November only (−0.24).
- Peak RSS 6.82 GB, a second breach of the budget: the narrowed frames did not cover the bootstrap step. A streamed bootstrap is proposed, not measured.

**21:06 · Stage-1 write-up published in the repository.** [How good is Deutsche Bahn's own forecast?](writeups/how-good-is-db-forecast.md) and [Wie gut ist die Prognose der DB?](writeups/wie-gut-ist-die-db-prognose.md) are merged (PR #5). It builds on November and shows September and October with the FAIL-025 caveat. Stage 1's gate is met. Posting the write-up elsewhere is the owner's decision.

**Same day · Stage 2 without containers** (PRs #3 and #4; records [EXP-005](experiments/EXP-005-station-mapping.md), [EXP-006](experiments/EXP-006-ride-mapping.md), [ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md)).
- **Feature module.** A source-neutral feature module rebuilds September to November bit for bit and gives identical features from both adapters on the live archive.
- **Station map.** It covers 99.30 % of November's stops, and 99.49 % of checked mappings are confirmed. It was not accepted under the pre-registered rule ([FAIL-023](failures/FAIL-023-wilson-bound-without-minimum-n.md)); the served map without name-only mappings passed a second day.
- **Ride map.** Accepted: 99.96 % of checked matches are right.
