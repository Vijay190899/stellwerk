# FAIL-003: `train_line_ride_id` is not unique per day

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** wrong assumption about data
- **Severity:** would have changed a reported number (confidence intervals)

## Symptom

`train_line_ride_id` looked like a per-ride identifier. In 2026-11 there are 101,655 distinct values but 1,232,699 distinct rides when the departure date in the stop id is included.

## How it was detected

Inspection query before the bootstrap was written (`ride_ids` in [INSPECT-2026-11](../../results/INSPECT-2026-11.json)).

## Root cause

The value is a hash of the train's line and number, repeated on every day it runs; the stop `id` (`<hash>-<yymmddHHMM>-<stop index>`) carries the date.

## Fix

`ride_key` = stop id without its trailing stop index (`regexp_replace(id, '-[0-9]+$', '')`), used for the as-of join of observations and as the bootstrap cluster. Using the hash alone would have merged a train's 30 days into one cluster: wider intervals and observations borrowed across days (a leakage path for "last observed delay").

## Prevention

`tests/test_dataset.py::test_stage_counts_and_ride_key` asserts that the ride key keeps the date part; the inspection result records both counts for every month.
