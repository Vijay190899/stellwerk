# FAIL-018: The pre-registered cross-validation assumed months of similar size

- **Date:** 2026-12-30
- **Stage:** 1
- **Type:** wrong assumption about data
- **Severity:** would have changed a reported number (November folds trained mostly on a different snapshot cadence), and the run was not feasible on the laptop as designed

## Symptom

EXP-003 was pre-registered with an expanding window: each fold trains on every week before its validation week. After the backfill, September had 5,878,617 examples and October 3,953,083, against 923,539 in November ([DATASET-2026-09](../../results/DATASET-2026-09.json), [DATASET-2026-10](../../results/DATASET-2026-10.json), [DATASET-2026-11](../../results/DATASET-2026-11.json)). The last fold would have trained on about 10 million rows, 19 times EXP-002's training set, on single-threaded LightGBM.

## How it was detected

The row counts of the two new builds, read before any model was trained. The inspections explain them. The archive ran 3.88 snapshot runs a day in September and 3.58 in October against 2.97 in November, with median gaps of 5.3 h and 5.9 h against 10.1 h. So 86.0 % and 73.0 % of forecast stops were seen again after the arrival, against 41.1 % ([INSPECT-2026-09](../../results/INSPECT-2026-09.json), [INSPECT-2026-10](../../results/INSPECT-2026-10.json)).

## Root cause

The design was written from November's numbers alone. It assumed the archive's cadence, and therefore the number of labelled forecasts, was about the same every month. It is not: the source changes how often it queries DB. Cadence also changes the features. The last observed delay is fresher when snapshots are more frequent, so an expanding window would have trained the November folds mostly on September and October rows with a different feature distribution.

## Fix

Two amendments, dated and pushed before any model was trained ([EXP-003](../experiments/EXP-003-does-the-gain-hold.md)):

1. **A sliding window of two training weeks.** This is EXP-002's shape, and the last fold becomes an exact reproduction of EXP-002.
2. **Explicit handling of the cadence confound:**
   - month differences are not read as seasonal;
   - a secondary slice by the age of the latest observation is added;
   - pooled numbers are given with equal month weights as well as row-weighted.

## Prevention

- Inspect and build every month before fixing an experiment's design, and quote the row counts in the pre-registration.
- The data card reports cadence and label observability per month.
- `cv.pooled_mae` makes equal-weight pooling the default for any cross-month number.
