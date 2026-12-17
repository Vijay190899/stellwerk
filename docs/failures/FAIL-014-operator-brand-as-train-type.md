# FAIL-014: 43 % of examples fell into the train category "other"

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** wrong assumption about data
- **Severity:** would have changed a reported number (train-type slices)

## Symptom

The first full EXP-001 table had a category "other" with 400,055 of 923,539 examples (43 %), more than RE and RB together. Its top raw `train_type` values were HLB, ARV, OE, NX, Bus, NWB, BRB, ag, SBH and vlx.

## How it was detected

Reading the slice table before writing the experiment record: a slice that large cannot be "other".

## Root cause

The DB Timetables API reports the operator's brand as the train category for many private operators (Hessische Landesbahn, Arverio, ODEG, National Express, NordWestBahn, …). The product (RB, RE, S) is in the line number (`RB90`, `RE1`, `S6`). The category mapping looked only at `train_type`.

## Fix

Staging computes `category = train_category(train_type)` unless that is "other", then `train_category(line_number)`, then "other" (`stellwerk.history.tables`, commit `e9f3688`). Over all November stops, "other" drops from 4,411,493 to 122,364; NULLs are now explicit "other". The dataset was rebuilt and EXP-001/002 rerun; earlier numbers with the old mapping were never published.

## Prevention

Synthetic ride R7 in `tests/synthetic.py` is run by an operator brand ("HLB") on line "RB90" and must be categorised RB (`test_embargo_and_splits`). The size of the "other" slice is visible in every results file.
