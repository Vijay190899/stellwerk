# FAIL-024: EXP-003 and EXP-004 peaked at about 6.8 GB, over the 6 GB memory budget

- **Date:** 2026-12-30
- **Stage:** 1
- **Type:** performance (shared machine)
- **Severity:** no result changed; two runs broke the memory budget agreed for this laptop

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

The bootstrap chunk was left at 100. A smaller chunk changes the floating-point summation order, and with it the last digits of existing intervals.

**The fix was not enough for the evaluation step.** EXP-004 ran with `d5c8462` in place. Its nine training folds stayed at about 3.4 GB, but its evaluation peaked at 6,816,169,984 bytes (6.82 GB), a second breach. Samples every 5 s showed 4.1–6.4 GB. The cause is the pooled cluster bootstrap: it keeps a 100 × 650,000-ride weight matrix per chunk next to 6.2 million test rows and the joined EXP-003 predictions. The run was allowed to finish because all folds were trained and the machine had headroom.

**Proposed, not measured:** stream the bootstrap so that no full replicate × ride matrix sits beside the test frame. Two ways:

- generate the resampling weights per smaller chunk of rides, accumulating each metric's numerator and denominator;
- use Poisson(1) weights per chunk, a different but standard bootstrap that would need its own check against the current intervals.

Also drop the string columns (`id`, station names) once predictions are joined. No full-scale run is planned before the fix is implemented and measured.

## Prevention

- Every long run is wrapped in `/usr/bin/time -l`, and its peak goes into the experiment record and [COMPUTE](../COMPUTE.md).
- `cv.TEST_COLUMNS` is the single list of what evaluation keeps.
