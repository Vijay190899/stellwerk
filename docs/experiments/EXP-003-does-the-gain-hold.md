# EXP-003: Does LightGBM's gain over DB's forecast hold from September to November?

- **Date:** 2026-12-30 (pre-registered, then run) · **Stage:** 1 · **Status:** done
- **Results:** [`results/EXP-003.json`](../../results/EXP-003.json) (git `2029928`); reproduction check [`results/EXP-003-REPRO.json`](../../results/EXP-003-REPRO.json) (git `f7d0219`); data check [`results/CHECK-DB-EXACT.json`](../../results/CHECK-DB-EXACT.json) (git `786c57b`) · **MLflow:** experiment `stellwerk-EXP-003`, run `465aa10b2c6e4b57acc8f62c579ddb66`
- **Reproduce:** `make cv-data`, then `uv run stellwerk exp003`, `uv run stellwerk exp003-repro` and `uv run stellwerk check-db-exact` (all in `make cv`); tables: `make tables`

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

Run on 2026-12-30 from commit `2029928`: 9 folds, 6,225,867 test forecasts. Apple M5, single-threaded LightGBM, wall time 3,076 s. Peak RSS was 6.84 GB, **over the 6 GB budget** ([FAIL-024](../failures/FAIL-024-exp003-over-memory-budget.md)); results are unaffected, and the evaluation now keeps only the columns it reads.

### Decision (applied in code, `decision` in the results file)

| Rule | Sep | Oct | Nov | Verdict |
|---|---|---|---|---|
| Overall, LightGBM − DB | better | better | better | **the gain holds in all three months** |
| 120–240 min | better | better | better | the gain holds |
| 60–120 min | worse | worse | better | **mixed: a pre-registered negative result** |
| 30–60, 15–30, 0–15 min, overdue | worse | worse | worse | the loss holds in every month |
| Weeks with the interval below 0 | | | | 9 of 9, week-stable |

### Checks

- **EXP-001 reproduced.** DB, persistence and the timetable on all November rows give EXP-001's MAE values and intervals exactly (`exp001_check`).
- **EXP-002 reproduced: pass.** The last fold has EXP-002's 544,342 training and 176,178 validation rows and stops at the same iteration, 1,709. On EXP-002's own 203,019 test rows it gives the same test MAE, 1.7686 ([EXP-003-REPRO](../../results/EXP-003-REPRO.json)). Within EXP-003 that fold is scored on 202,586 rows: 433 rows labelled after 30 Nov are dropped by the uniform test rule, which gives 1.7689.
- **Daylight-saving time.** 268 October forecasts touch the repeated hour of 25 October; they are left in (`dst_rows_by_month`).

### Folds

| Test week | Validation week | Training weeks | Train rows | Val rows | Test rows | Dropped (label after week) | Best iteration | Fit (s) |
|---|---|---|---|---|---|---|---|---|
| 22–30 Sep | 15–21 Sep | 1–7 Sep + 8–14 Sep | 2,811,718 | 1,403,582 | 1,551,336 | 111,981 | 2,343 | 512 |
| 1–7 Oct | 22–30 Sep | 8–14 Sep + 15–21 Sep | 2,736,678 | 1,551,336 | 641,975 | 101,625 | 2,070 | 407 |
| 8–14 Oct | 1–7 Oct | 15–21 Sep + 22–30 Sep | 2,954,918 | 641,975 | 718,459 | 0 | 2,838 | 509 |
| 15–21 Oct | 8–14 Oct | 22–30 Sep + 1–7 Oct | 2,305,292 | 718,459 | 1,310,947 | 0 | 2,207 | 455 |
| 22–31 Oct | 15–21 Oct | 1–7 Oct + 8–14 Oct | 1,462,059 | 1,310,947 | 1,129,706 | 50,371 | 1,908 | 318 |
| 1–7 Nov | 22–31 Oct | 8–14 Oct + 15–21 Oct | 2,029,406 | 1,129,706 | 272,643 | 49,662 | 2,998 | 358 |
| 8–14 Nov | 1–7 Nov | 15–21 Oct + 22–31 Oct | 2,440,653 | 272,643 | 222,037 | 0 | 782 | 109 |
| 15–21 Nov | 8–14 Nov | 22–31 Oct + 1–7 Nov | 1,452,720 | 222,037 | 176,178 | 0 | 2,217 | 177 |
| 22–30 Nov | 15–21 Nov | 1–7 Nov + 8–14 Nov | 544,342 | 176,178 | 202,586 | 433 | 1,709 | 77 |

The fold for 1–7 Nov stopped at 2,998 of at most 3,000 rounds, so the cap was close to binding there.

### By month (each month's test weeks pooled)

| | Sep (1 test week) | Oct (4 test weeks) | Nov (4 test weeks) |
|---|---|---|---|
| n (forecasts / rides) | 1,551,336 / 150,886 | 3,801,087 / 387,909 | 873,444 / 113,564 |
| DB forecast MAE | 1.18 [1.16, 1.20] | 1.34 [1.32, 1.35] | 1.91 [1.87, 1.95] |
| LightGBM MAE | 1.04 [1.02, 1.06] | 1.20 [1.18, 1.21] | 1.76 [1.72, 1.80] |
| **LightGBM − DB** | **−0.14 [−0.15, −0.14]** | **−0.14 [−0.14, −0.13]** | **−0.15 [−0.16, −0.14]** |
| Δ RMSE | −0.46 [−0.48, −0.44] | −0.41 [−0.42, −0.40] | −0.54 [−0.56, −0.51] |
| Δ within ±2 min (points) | −0.4 [−0.4, −0.3] | −0.5 [−0.5, −0.4] | −0.9 [−0.9, −0.8] |
| Bias: DB → LightGBM | −1.05 → −0.54 | −1.20 → −0.73 | −1.72 → −1.13 |

**LightGBM − DB by horizon:**

| Horizon | Sep | Oct | Nov |
|---|---|---|---|
| overdue | +0.01 [+0.01, +0.01] | +0.02 [+0.02, +0.02] | +0.07 [+0.06, +0.07] |
| 0–15 | +0.01 [+0.01, +0.01] | +0.01 [+0.01, +0.01] | +0.05 [+0.05, +0.05] |
| 15–30 | +0.01 [+0.01, +0.01] | +0.01 [+0.01, +0.01] | +0.06 [+0.05, +0.06] |
| 30–60 | +0.01 [+0.01, +0.01] | +0.01 [+0.01, +0.01] | +0.06 [+0.06, +0.06] |
| 60–120 | +0.007 [+0.006, +0.009] | +0.003 [+0.002, +0.004] | −0.10 [−0.11, −0.09] |
| 120–240 | −0.40 [−0.41, −0.39] | −0.39 [−0.39, −0.38] | −0.59 [−0.61, −0.56] |

**LightGBM − DB by train category:**

| Category | Sep | Oct | Nov |
|---|---|---|---|
| ICE | −0.48 [−0.54, −0.43] | −0.44 [−0.47, −0.41] | −0.77 [−0.84, −0.70] |
| IC | −0.53 [−0.67, −0.41] | −0.47 [−0.53, −0.41] | −0.85 [−1.05, −0.68] |
| EC | −0.21 [−0.40, −0.02] | −0.25 [−0.34, −0.16] | −0.62 [−0.87, −0.38] |
| RE | −0.28 [−0.29, −0.26] | −0.26 [−0.27, −0.25] | −0.28 [−0.30, −0.26] |
| RB | −0.13 [−0.14, −0.12] | −0.14 [−0.14, −0.13] | −0.13 [−0.15, −0.12] |
| S | −0.07 [−0.08, −0.07] | −0.07 [−0.07, −0.07] | −0.02 [−0.03, −0.02] |
| other | −0.25 [−0.30, −0.21] | −0.20 [−0.23, −0.17] | −0.46 [−0.54, −0.39] |

**Secondary slice: age of the latest observation of the ride at *t*** (Amendment 2; reported, not decisive):

| Age | LightGBM − DB, Sep | Oct | Nov | DB MAE, Sep | Oct | Nov |
|---|---|---|---|---|---|---|
| none yet | −0.16 [−0.17, −0.16] | −0.16 [−0.16, −0.15] | −0.20 [−0.21, −0.19] | 1.35 | 1.51 | 2.29 |
| under 2 h | −0.03 [−0.03, −0.02] | −0.03 [−0.03, −0.02] | −0.03 [−0.03, −0.02] | 0.33 | 0.46 | 0.84 |
| 2–6 h | −0.32 [−0.44, −0.20] | −0.27 [−0.35, −0.19] | −0.59 [−0.78, −0.39] | 1.95 | 3.45 | 7.15 |
| over 6 h | −0.15 [−0.58, +0.14] (n = 41) | +0.01 [−0.15, +0.14] (n = 111) | no rows | 0.39 | 1.58 | – |

### By test week

![LightGBM beats DB's forecast in all nine test weeks, September to November: the paired MAE difference is −0.14 in September and October and −0.15 in November, and −0.07 to −0.22 in single weeks](../../assets/results-exp003-weeks.svg)

The figure is rendered by `make figures` from `by_month`, `by_week` and `pooled_equal_weight` (shown in the README). To draw it, `forest()` gained two optional arguments, `include` and `tick_target`; both are off by default, and the other figures render byte-identical.


| Test week | n (forecasts / rides) | DB forecast MAE | LightGBM MAE | LightGBM − DB |
|---|---|---|---|---|
| 22–30 Sep | 1,551,336 / 150,886 | 1.18 [1.16, 1.20] | 1.04 [1.02, 1.06] | −0.14 [−0.15, −0.14] |
| 1–7 Oct | 641,975 / 58,118 | 0.97 [0.94, 1.00] | 0.89 [0.87, 0.92] | −0.07 [−0.08, −0.07] |
| 8–14 Oct | 718,459 / 66,171 | 1.11 [1.08, 1.14] | 0.99 [0.96, 1.02] | −0.12 [−0.13, −0.12] |
| 15–21 Oct | 1,310,947 / 137,276 | 1.21 [1.18, 1.23] | 1.06 [1.04, 1.08] | −0.15 [−0.15, −0.14] |
| 22–31 Oct | 1,129,706 / 126,344 | 1.84 [1.80, 1.87] | 1.67 [1.64, 1.70] | −0.17 [−0.18, −0.16] |
| 1–7 Nov | 272,643 / 35,844 | 1.84 [1.78, 1.91] | 1.70 [1.64, 1.77] | −0.14 [−0.15, −0.13] |
| 8–14 Nov | 222,037 / 28,638 | 1.88 [1.78, 1.98] | 1.82 [1.73, 1.91] | −0.06 [−0.08, −0.05] |
| 15–21 Nov | 176,178 / 23,544 | 1.99 [1.89, 2.10] | 1.77 [1.68, 1.88] | −0.22 [−0.24, −0.20] |
| 22–30 Nov | 202,586 / 25,538 | 1.98 [1.89, 2.06] | 1.77 [1.69, 1.85] | −0.21 [−0.23, −0.19] |

### Pooled over the nine test weeks

| | Months weighted equally | Row-weighted (Sep 25 %, Oct 61 %, Nov 14 %) |
|---|---|---|
| Persistence MAE | 3.76 [3.73, 3.79] | 3.72 [3.70, 3.74] |
| DB forecast MAE | 1.48 [1.46, 1.49] | 1.38 [1.36, 1.39] |
| LightGBM MAE | 1.33 [1.32, 1.35] | 1.24 [1.23, 1.25] |
| **LightGBM − DB** | **−0.14 [−0.15, −0.14]** | −0.14 [−0.14, −0.14] |

### Secondary: DB and the simple rules on all rows of each month

EXP-001's definitions, every example of each monthly dataset:

| Month | n (forecasts / rides) | Timetable MAE | Persistence MAE | DB forecast MAE | DB within ±2 min | DB bias |
|---|---|---|---|---|---|---|
| Sep | 5,878,617 / 600,788 | 4.06 [4.04, 4.09] | 3.65 [3.63, 3.67] | 1.23 [1.21, 1.24] | 88.2 % [88.1, 88.3] | −1.10 [−1.11, −1.08] |
| Oct | 3,953,083 / 400,406 | 4.15 [4.12, 4.18] | 3.68 [3.66, 3.71] | 1.32 [1.31, 1.34] | 87.4 % [87.3, 87.5] | −1.19 [−1.20, −1.17] |
| Nov | 923,539 / 119,261 | 4.67 [4.60, 4.75] | 3.86 [3.79, 3.92] | 1.90 [1.86, 1.94] | 84.2 % [84.0, 84.5] | −1.71 [−1.75, −1.67] |

| DB forecast MAE by horizon | Sep | Oct | Nov |
|---|---|---|---|
| overdue | 0.11 [0.06, 0.19] | 0.14 [0.10, 0.19] | 0.32 [0.24, 0.40] |
| 0–15 | 0.01 [0.01, 0.02] | 0.02 [0.01, 0.02] | 0.05 [0.03, 0.06] |
| 15–30 | 0.02 [0.01, 0.04] | 0.03 [0.02, 0.04] | 0.06 [0.05, 0.07] |
| 30–60 | 0.03 [0.03, 0.04] | 0.09 [0.08, 0.09] | 0.28 [0.25, 0.30] |
| 60–120 | 0.22 [0.21, 0.23] | 0.55 [0.53, 0.56] | 2.45 [2.38, 2.51] |
| 120–240 | 3.02 [2.99, 3.04] | 3.14 [3.11, 3.18] | 4.76 [4.65, 4.88] |

DB's bias is negative in all 51 month-level slices (horizon, train category, day type and ride state in each month) and in every month overall.

### Why DB looks so much better in September and October

At 60–120 minutes DB's error is 0.22 min in September and 2.45 in November, while the timetable's is 3.55 and 3.92. [CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json) shows why. Take arrivals at least 3 minutes off the timetable whose train had not yet left its origin at *t*, one to two hours ahead:

| Month | Rows | DB's forecast equals the delay DB reported later |
|---|---|---|
| Sep | 496,417 | 90.1 % |
| Oct | 351,956 | 78.2 % |
| Nov | 52,848 | 7.3 % |

For 120–240 min it is 5.6 %, 4.9 % and 0.5 %.

A forecast cannot know the exact delay of a train that has not departed, for nine in ten delayed trains. In September and October the "actual" arrival in the archive is therefore mostly DB's own earlier forecast carried forward, out to two hours. This is FAIL-002's circularity reaching further, not better forecasting ([FAIL-025](../failures/FAIL-025-db-forecast-equals-reported-delay.md)). The label rule can be fooled by construction: it needs a snapshot after the reported arrival, and a forecast that DB never replaced with a measured time passes once its time is past. More frequent snapshots make that more likely. The cause is not established.

## Analysis

1. **The gain holds in every month and in every test week.** LightGBM lowers the MAE by 0.14 min in September, 0.14 in October and 0.15 in November, all with intervals well below zero. With months weighted equally the gain is −0.14 [−0.15, −0.14]. All nine test weeks show a gain, from −0.06 (8–14 Nov) to −0.22 (15–21 Nov). The 22–30 Nov week reproduces EXP-002 (−0.21). The November weeks that EXP-002 did not test show −0.14, −0.06 and −0.22, so EXP-002's single test week was at the high end of the range.
2. **The gain is a long-horizon gain.** At 120–240 min it holds in every month (−0.40, −0.39, −0.59). In every bucket below 60 min LightGBM is worse than DB in every month, by +0.01 to +0.07 min: the loss holds as hypothesised.
3. **60–120 min is mixed, a negative result against the hypothesis.** LightGBM is better there in November (−0.10) but slightly worse in September (+0.007) and October (+0.003). In those months DB's forecast at 60–120 min already equals the later reported arrival for most delayed trains (above), so any correction can only add error. Whether this would hold against an independent measurement of arrivals cannot be tested with this archive.
4. **Most of the gain is a correction of DB's optimism.** Bias moves from −1.05 to −0.54 (Sep), −1.20 to −0.73 (Oct) and −1.72 to −1.13 (Nov). The gain is largest for long-distance trains: ICE −0.44 to −0.77, IC −0.47 to −0.85. It is smallest for the S-Bahn (−0.02 to −0.07).
5. **Months are not comparable, even at equal observation age.** Within each age bucket DB's error is lower in September than in November (under 2 h: 0.33 against 0.84; no observation yet: 1.35 against 2.29). So fresher features do not explain the difference. The exactness check points to the labels instead. Month-to-month differences in DB's accuracy are not read as seasonal.

## Failure slices (pooled, row-weighted)

| Slice | n (rows / rides) | LightGBM MAE | DB MAE | LightGBM − DB |
|---|---|---|---|---|
| EC | 5,260 / 1,862 | 4.48 | 4.80 | −0.32 [−0.40, −0.23] |
| Frankfurt Flughafen Fernbahnhof | 5,039 / 4,665 | 4.35 | 4.98 | −0.63 [−0.71, −0.55] |
| Duisburg Hbf | 3,664 / 3,407 | 4.12 | 5.04 | −0.92 [−1.05, −0.79] |
| Fulda | 5,475 / 4,993 | 4.04 | 4.67 | −0.63 [−0.70, −0.55] |
| Dortmund Hbf | 10,438 / 9,693 | 3.91 | 4.45 | −0.54 [−0.60, −0.48] |
| IC | 32,838 / 4,741 | 3.88 | 4.44 | −0.55 [−0.61, −0.50] |
| ICE | 132,900 / 23,811 | 3.82 | 4.34 | −0.52 [−0.55, −0.50] |

Long-distance trains and their hubs stay the hardest case for both predictors, as in EXP-001 and EXP-002. Pooled over all weeks, LightGBM is significantly worse than DB in exactly the four buckets below 60 minutes, by 0.02–0.03 min. The only slice whose interval includes zero is the rare "latest observation over 6 h old" (144 rides).

## What this does not show

- **Seasonality.** Months differ in snapshot cadence and, above all, in how often the "actual" arrival is DB's own forecast. Differences between months say more about the archive than about autumn.
- **An independent ground truth.** Labels are DB-reported arrivals. In September and October they coincide with DB's forecast out to two hours for most delayed trains.
- **Robustness to the training window.** Only the sliding window of two weeks was run (Amendment 1); an expanding window was not.
- **Seed variation.** One seed per fold. EXP-002's seeds differed by 0.003 min.
- **Winter, the December timetable change, or live serving.**
- **Exact intervals.** Rides on the same day share weather and disruptions, so the intervals are somewhat optimistic.

## Decision

- **The claim that LightGBM beats DB is upheld for September to November 2026.** The README reports it per month: −0.14, −0.14 and −0.15 min, positive in all nine test weeks.
- **The claim is limited to horizons of two hours and more.** Between one and two hours the result depends on the month, which is a pre-registered negative result. Below one hour DB wins in every month. A horizon gate that keeps DB's forecast below 120 minutes (not 60, as EXP-002 suggested) is the obvious next test; it has not been run.
- **Month comparisons of DB's own accuracy stay descriptive and are flagged** in the write-up, the data card and [FAIL-025](../failures/FAIL-025-db-forecast-equals-reported-delay.md).
