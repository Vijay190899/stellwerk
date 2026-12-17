# FAIL-002: The "final" arrival time is often DB's last forecast, not an observation

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** wrong assumption about data (label leakage risk)
- **Severity:** would have changed a reported number

## Symptom

The plan assumed that `monthly_processed_data` holds actual arrival times and the change snapshots hold forecasts made before them. Inspection of 2026-11 ([INSPECT-2026-11](../../results/INSPECT-2026-11.json)) showed:

- the processed final time equals the value in the *last* change snapshot of that stop for 99.98 % of stops;
- snapshots run 2.97 times a day (not about 4), median gap 10.1 h, longest 16.2 h;
- of the 3,456,588 stops that had a pending forecast in some snapshot, only 41.1 % were seen again in a snapshot after the event.

So for 59 % of the stops we could forecast, the "actual" is DB's own last prediction. Evaluating DB against it would score DB against itself. In addition, only 3.3 % of change rows carry the planned time, so the first horizon histogram put 18.7 M rows with a missing planned time into the "> 6 h" bucket before the planned time was joined from the processed table.

## How it was detected

Deliberately: before designing the dataset, the assumption was turned into queries (`stellwerk inspect`): horizon of change rows relative to the snapshot, coverage, revisions, and whether any snapshot exists after the final time.

## Root cause

The DB Timetables API returns "changed times" (`ct`), which are forecasts before an event and reported times after it, and the piebro job queries it only about three times a day. The processed table takes the latest `ct` it saw, whether or not the event had happened by then.

## Fix

Label rule in `stellwerk.dataset.snapshots`: a label is used only if a snapshot of the stop was taken at least 2 minutes after the final arrival time (`label_observed`); planned times always come from the processed table. Recorded as [ADR-0005](../adr/0005-db-forecast-reconstruction-and-leakage.md); 31.3 % of candidate examples survive.

## Prevention

- `check_leakage` rejects any dataset row with an unobserved label or a label snapshot at or before *t*.
- `tests/test_dataset.py::test_unobserved_cancelled_and_implausible_rows_dropped` uses ride R2 in `tests/synthetic.py`, whose only snapshot is before the event.
- The observability bias this rule introduces is measured in every build (`observation_cells`) and reported in EXP-001.
