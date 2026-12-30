# FAIL-017: `build-dataset` used November's split for every month

- **Date:** 2026-12-30
- **Stage:** 1
- **Type:** bug
- **Severity:** would have broken a run (empty datasets for every month but November)

## Symptom

`stellwerk build-dataset --months 2026-09` would have built its candidates only from snapshots between 1 and 30 November 2026. The September files hold no such snapshots, so the dataset would have been empty, or nearly empty where the monthly change files overlap on a boundary day.

## How it was detected

Reading `stellwerk.dataset.pipeline` before backfilling September and October. `run_build` passed the constant `DEFAULT_SPLIT` (1–14, 15–21, 22–30 Nov) to the builder whatever months were requested. The release had been tested with one month only, which happened to be the month the constant described.

## Root cause

The split was written as a constant for the first month built and never tied to the `--months` argument. Every test used November data, so none could notice.

## Fix

`split_for(months)` applies the November rule to any months: training from the first day of the first month to day 14 of the last, validation on days 15–21, test from day 22 to the end. For `2026-11` it returns exactly the old split, so the 2026-11 dataset and its fingerprint are unchanged. Commit `7752291`, merged in PR #2.

## Prevention

`tests/test_dataset.py::test_split_for_months_applies_the_november_rule` checks September, the year rollover from December to January and that November is unchanged. `test_pipeline_writes_reports` asserts the split written to the build report. Every DATASET results file records its split, and the data card lists the split rule.
