# FAIL-004: Implausible change times around midnight dominated DB's RMSE

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** wrong assumption about data
- **Severity:** would have changed a reported number

## Symptom

The first EXP-001 run gave DB's forecast an MAE of 1.98 min but an RMSE of 12.4 min with a 95 % interval of 8.0–15.1, worse than persistence. 62 examples had an absolute error above 600 min and contributed 69 % of DB's squared error. Example: a stop at Kiel-Elmschenhagen planned at 00:10 on 3 Nov; the snapshot at 23:07 on 2 Nov lists a changed time of 23:56 on 3 Nov (+1,426 min); the next snapshot says 00:12.

## How it was detected

Looking at the error tail before accepting the first table (the wide RMSE interval was the signal).

## Root cause

A date-rollover artefact in the parsed snapshots: all affected rows come from snapshots between 22:00 and 00:59 for stops planned between 00:00 and 01:59, with shifts of about +24 h, and on 29/30 Nov one ride with about +18 h. The real final delays of these stops were 0–5 min. A related signature appears in the live GTFS-RT feed: in one sample feed (2026-12-17, 21:50 UTC), 102 stop-time delays were more than an hour early, 22 of them close to −24 h (down to −86,465 s) and 80 between about −2.3 h and −1 h. The collector's row contract (−60 min … +24 h) dropped 111 such updates during its first 30-minute run.

## Fix

Plausibility rule in the dataset builder: DB changed times 12 h or more away from the plan are not forecasts and are excluded and counted (`excluded_implausible_db_time` = 68 in 2026-11), both for targets and for observations ([ADR-0005](../adr/0005-db-forecast-reconstruction-and-leakage.md)). The largest real arrival delay in 2026-11 is 435 min, well inside the bound. After the fix DB's RMSE is 6.86 [6.61, 7.12].

## Prevention

- `tests/synthetic.py` ride R4 (+1,426 min) and `test_unobserved_cancelled_and_implausible_rows_dropped`.
- The collector's row contract (−60 min … +24 h) with the `stellwerk_collector_invalid_rows_total{reason}` metric.
- The EVA ↔ GTFS adapter work ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md)) must normalise service-day boundaries explicitly.
