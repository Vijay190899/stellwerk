# EXP-003: Does LightGBM's gain over DB's forecast hold from September to November?

- **Date:** 2026-12-30 (pre-registered) · **Stage:** 1 · **Status:** pre-registered, not yet run
- **Results:** `results/EXP-003.json` once run · **MLflow:** experiment `stellwerk-EXP-003`
- **Reproduce:** `make cv-data cv` (exact commands are added here after the run)

> **Pre-registration.** Everything above "Results" was committed and pushed before EXP-003 was run. After the run only the sections from "Results" on are filled in; any later change above them is marked as an amendment with its date.

## Question

[EXP-002](EXP-002-can-a-tabular-model-beat-db.md) found that LightGBM correcting DB's forecast lowers the MAE from 1.98 to 1.77 min (paired −0.21 [−0.23, −0.19]) on nine test days at the end of November 2026, gaining beyond one hour and losing slightly within it. Does that hold in September and October, and in every week, when the model is retrained as new weeks arrive?

Secondary, descriptive: does DB's own accuracy by horizon and train category ([EXP-001](EXP-001-how-good-is-db-forecast.md)) look the same in September and October as in November?

## Hypothesis

- The overall gain holds in every month, at a similar size (a paired difference between −0.1 and −0.3 min).
- By horizon: a gain at 60–120 and 120–240 min in every month, and a small loss (LightGBM worse than DB) in every bucket below 60 min in every month.
- DB's accuracy has the same shape in every month: near zero within the first hour, several minutes beyond it. Its level moves with how disrupted the month was.

What would change our mind: a month in which the interval of the overall paired difference includes zero or lies above it.

## Design

**Data.** `piebro/deutsche-bahn-data` at revision `c1d8050d…`, months 2026-09, 2026-10 and 2026-11, each built on its own by `stellwerk build-dataset --months <month>` under the [evaluation protocol](../EVAL_PROTOCOL.md): the same example definition, labels, leakage checks and embargo rule, with the November split rule applied to each month (days 1–14, 15–21, 22 to the end). The 2026-11 dataset is the one EXP-001 and EXP-002 used. December 2026 is not complete yet and is left out. The fingerprints of all three datasets go into the results file.

**Weeks.** Each month is cut into four blocks by the calendar day of the snapshot time *t*: days 1–7, 8–14, 15–21, and 22 to the end of the month (9 or 10 days). That gives 12 weeks from 1 Sep to 30 Nov. The cuts at days 15 and 22 are where the dataset build applies its embargo, so no week straddles rows the build removed.

**Folds: expanding window, blocked by week.** Each test week from the fourth (22–30 Sep) to the twelfth (22–30 Nov) is one fold, so there are 9 folds:

- validation: the week before the test week, used only for early stopping;
- training: all weeks before the validation week, which is at least two weeks, the amount EXP-002 trained on;
- embargo: a training row is used only if its label snapshot is before the validation week starts, and a validation row only if its label snapshot is before the test week starts;
- test rows: rows with *t* in the test week whose label snapshot is before the week ends. This applies the build's embargo rule to every week alike (the build already removes such rows before days 15 and 22). The number of rows it removes is reported for each week.

A model is never trained or validated on its test week or on any later week.

> **Amendment 1 (2026-12-30, before any model was trained): a sliding window of two training weeks.**
>
> - **What the backfill showed.** The archive was snapshotted more often in September (3.9 runs a day, median gap 5.3 h) and October (3.6, 5.9 h) than in November (3.0, 10.1 h). Far more pending forecasts therefore have an observed label: 5,878,617 examples in September and 3,953,083 in October, against 923,539 in November ([DATASET-2026-09](../../results/DATASET-2026-09.json), [DATASET-2026-10](../../results/DATASET-2026-10.json), [DATASET-2026-11](../../results/DATASET-2026-11.json)).
> - **Why the expanding window was dropped.** Its last fold would train on about 10 million rows, 19 times EXP-002's training set, on single-threaded LightGBM. Its November folds would also learn mostly from September and October rows, whose features, such as the age of the last observed delay, follow a different snapshot cadence.
> - **The new training set.** Each fold now trains on the two weeks before its validation week, exactly the shape of EXP-002. Everything else stays as registered.
> - **A built-in check, reported as pass or fail.** The last fold trains on 1–14 Nov, validates on 15–21 Nov and tests on 22–30 Nov. Those are EXP-002's training and validation rows, so its model must be EXP-002's seed-0 model: best iteration 1,709. On identical test rows it must give EXP-002's test MAE of 1.7686.

> **Amendment 2 (2026-12-30, before any model was trained): the cadence confound and how pooled numbers are weighted.**
>
> - **Months differ in two ways at once.** Snapshot cadence and season change together: the median gap between snapshot runs is 5.3 h in September and 10.1 h in November, so features such as the last observed delay are fresher in September. A difference between months is therefore never read as seasonal. The decision rule compares LightGBM with DB within each month on identical rows, so it is not affected.
> - **A secondary slice that makes months comparable.** It is reported but decides nothing. Rows are grouped by the age of the latest observation of the ride at prediction time (`last_obs_age_min`): no observation yet, under 2 h, 2–6 h, and over 6 h. LightGBM, DB and their paired difference are reported per month in each bucket. Within a bucket, months are compared at roughly equal information.
> - **Pooled numbers.** September has 6.4 times as many examples as November, so a row-weighted pool is mostly September. Every pooled number is given two ways: with each month weighted equally (the mean of the three monthly values, with an interval from a cluster bootstrap stratified by month), and row-weighted with each month's share of rows stated beside it. The per-month results stay the headline.

**Predictors.**

- Timetable (delay 0), persistence and DB's forecast, as in EVAL_PROTOCOL section 6.
- LightGBM in EXP-002's frozen configuration: L1 objective on the correction to DB's forecast, the same 23 features, the same hyperparameters (learning rate 0.05, 127 leaves, at least 200 rows per leaf, feature and bagging fraction 0.8, L2 regularisation 1.0), at most 3,000 rounds with early stopping after 100 rounds without improvement on the validation week. Categorical vocabularies (500 most frequent stations) are fitted on each fold's training rows.
- Nothing is re-selected: not the objective, the target or any hyperparameter.
- Seed 0 only. EXP-002's three seeds differed by 0.003 min in test MAE, about seventy times less than the effect tested.

**Metrics and uncertainty.**

- As EXP-002: MAE (primary), RMSE, bias, and the shares within ±2 and ±5 min, plus the paired difference LightGBM − DB on identical rows.
- 95 % percentile intervals from 1,000 cluster-bootstrap replicates over train rides (seed 20261217), with paired differences on the same resamples ([ADR-0009](../adr/0009-cluster-bootstrap.md)).
- Reported at three levels:
  - per test week, overall and by horizon;
  - per month, pooling that month's test weeks, overall, by horizon and by train category;
  - pooled over all nine test weeks, with every slice of the protocol.
- September contributes one test week (22–30 Sep); October and November contribute four each.
- Secondary: timetable, persistence and DB on all rows of each monthly dataset, with EXP-001's definitions and slices (horizon, train category, day type, ride state). For November this must reproduce EXP-001 exactly; a mismatch is a bug, not a finding.

**Decision rule.** It was fixed before the run and is applied in code (`stellwerk.experiments.cv.verdict`). Let Δ = MAE(LightGBM) − MAE(DB), with 95 % interval [lo, hi].

- **Overall, per month:** the gain *holds* in a month if hi < 0, *fails* if lo > 0 and is *inconclusive* if the interval contains 0. The gain holds across September to November only if it holds in all three months.
- **Per horizon bucket:** the gain holds at a bucket if hi < 0 in every month. The loss holds there if lo > 0 in every month. Otherwise the bucket is *mixed*.
- **Weeks (secondary):** count the test weeks with hi < 0 overall. The gain is called *week-stable* if that holds in at least 8 of the 9 weeks.

**What counts as a negative result.** Either of these is published as a negative result:

- any month in which the overall interval does not lie below zero. The README's claim that LightGBM beats DB is then limited to the months where it holds, and this record says that the November gain does not carry over;
- any bucket at 60 minutes or more where the gain does not hold in every month.

## Results

Not yet run.
