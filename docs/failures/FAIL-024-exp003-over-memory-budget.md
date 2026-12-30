# FAIL-024: EXP-003 peaked at 6.84 GB, over the 6 GB memory budget

- **Date:** 2026-12-30
- **Stage:** 1
- **Type:** performance (shared machine)
- **Severity:** no result changed; the run broke the memory budget agreed for this laptop

## Symptom

`/usr/bin/time -l uv run stellwerk exp003` reported a maximum resident set size of 6,836,846,592 bytes (6.84 GB). The budget for this track is 6 GB, because the 16 GB laptop is shared with another job. During model training the process stayed between 0.6 and 3.6 GB. Samples every 10 s during evaluation showed 3.7–5.4 GB, and the peak fell between samples.

## How it was detected

The `/usr/bin/time -l` summary at the end of the run (`data/logs/exp003.log`, not committed), checked before writing the results up.

## Root cause

Two evaluation steps held far more columns than they read:

- the baseline tables loaded a whole month (5.9 million rows in September) with every feature column;
- the nine test weeks (6.2 million rows) were concatenated with all their features before the cluster bootstrap allocated its replicate weights, 100 replicates × up to 650,000 rides per chunk.

The memory check was done for a single month (November, 0.9 million rows), not for three months.

## Fix

Commit `d5c8462`:

- test rows keep only the 15 columns evaluation reads (`cv.narrow`);
- the baseline months load 10 columns.

EXP-004 then ran under these settings; its peak RSS is recorded in [EXP-004](../experiments/EXP-004-without-db-forecast.md). The bootstrap chunk was left at 100. A smaller chunk changes the floating-point summation order, and with it the last digits of existing intervals.

## Prevention

- Every long run is wrapped in `/usr/bin/time -l`, and its peak goes into the experiment record and [COMPUTE](../COMPUTE.md).
- `cv.TEST_COLUMNS` is the single list of what evaluation keeps.
