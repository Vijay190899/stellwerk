# EXP-002: Can a tabular model beat Deutsche Bahn's own forecast?

- **Date:** 2026-12-17 · **Stage:** 1 · **Status:** done
- **Results:** [`results/EXP-002.json`](../../results/EXP-002.json) (git `72c8ddb`, dataset `sha256:2bdc751e…`) · **MLflow:** experiment `stellwerk-EXP-002`, runs `616b01045b0045e296a20ecaa6c0fdda` (seed 0), `52ed0b7d95c848eb9e223442609e186d` (seed 1), `08efb28645944291bd222779d0565a69` (seed 2)
- **Reproduce:** `make data dataset`, then `uv run stellwerk exp002 --dataset data/work/snapshots-2026-11.parquet` (part of `make eval`); tables: `make tables`; figure: `make figures`

## Question

Given everything known at forecast time *t*, including DB's own forecast, can a gradient-boosted model predict the arrival delay more accurately than DB's forecast alone, on the same stops at the same moments?

## Hypothesis

Yes, but only a little, and only where DB is weak: long horizons, long-distance trains and trains that have not started yet, mainly by correcting DB's systematic optimism (EXP-001: bias −1.7 min). In the first hour, where DB's forecast and its reported arrival largely coincide, no model can improve on DB and any correction is expected to hurt slightly. A null result would be reported as such.

## Setup

- **Data:** the EXP-001 dataset (November 2026). Train 1–14 Nov: 544,342 examples, 70,144 rides; validation 15–21 Nov: 176,178 / 23,544; test 22–30 Nov: 203,019 / 25,573. Labels of training and validation examples are known before the next split starts (embargo).
- **Features (23):** DB's predicted arrival and departure delay at *t*; last observed delay, its age and stop gap; scheduled time from the last observed stop; DB's mean predicted delay and number of pending trains at the same station in the same snapshot; position and length of the ride; minutes since planned origin departure; planned dwell; hour; weekday; station volume; train category and type; station (500 most frequent); replacement and additional-stop flags ([MODEL_CARD](../MODEL_CARD.md)).
- **Selection (validation week only, seed 0):** objective L2, L1 or Huber × target "delay" or "correction to DB's forecast". Learning rate 0.05, 127 leaves, ≥ 200 examples per leaf, early stopping after 100 rounds.

| Objective | Target | Rounds | Validation MAE | Validation RMSE |
|---|---|---|---|---|
| L2 | delay | 99 | 2.068 | 6.889 |
| L1 | delay | 1,488 | 1.797 | 7.088 |
| Huber | delay | 3,000 | 1.827 | 7.199 |
| L2 | correction | 80 | 1.965 | 7.005 |
| **L1** | **correction** | **1,709** | **1.750** | 7.242 |
| Huber | correction | 2,127 | 1.772 | 7.268 |
| *DB forecast (reference)* | | | *1.991* | *7.952* |

- **Frozen configuration:** L1 on the correction to DB, retrained with seeds 0, 1, 2; test read once. Quantile models (10 %, 90 %) on the correction give an 80 % interval.
- **Uncertainty:** 1,000 cluster-bootstrap replicates over train rides, seed 20261217; paired differences to DB on the same resamples.
- **Hardware:** Apple M5, single-threaded LightGBM (built without OpenMP); wall time 809 s for 11 fits and evaluation.

## Results

Test weeks, n = 203,019 forecasts from 25,573 rides:

| Predictor | MAE (min) | RMSE (min) | Bias (min) | Within ±2 min | Within ±5 min |
|---|---|---|---|---|---|
| Timetable (delay 0) | 4.50 [4.33, 4.67] | 12.24 [11.41, 13.18] | -4.42 [-4.58, -4.25] | 66.3 % [65.6, 67.0] | 80.6 % [80.0, 81.3] |
| Persistence (last observed delay) | 3.72 [3.58, 3.86] | 10.48 [9.66, 11.35] | -3.25 [-3.39, -3.12] | 70.0 % [69.3, 70.6] | 83.8 % [83.2, 84.4] |
| DB forecast | 1.98 [1.88, 2.07] | 6.87 [6.34, 7.51] | -1.79 [-1.89, -1.70] | 83.2 % [82.7, 83.8] | 90.7 % [90.3, 91.1] |
| LightGBM, seed 0 | 1.77 [1.68, 1.86] | 6.24 [5.72, 6.87] | -1.02 [-1.10, -0.93] | 82.7 % [82.2, 83.2] | 91.6 % [91.2, 92.0] |
| LightGBM, seed 1 | 1.77 [1.68, 1.85] | 6.27 [5.75, 6.90] | -1.06 [-1.15, -0.98] | 82.8 % [82.2, 83.3] | 91.6 % [91.2, 92.0] |
| LightGBM, seed 2 | 1.77 [1.68, 1.85] | 6.27 [5.75, 6.90] | -1.06 [-1.15, -0.98] | 82.7 % [82.2, 83.3] | 91.5 % [91.2, 92.0] |

Paired with DB on identical rows (by horizon and train category: [results-exp002-delta.svg](../../assets/results-exp002-delta.svg), shown in the README):

| Predictor − DB forecast | Δ MAE (min) | Δ RMSE (min) | Δ within ±2 min |
|---|---|---|---|
| Timetable (delay 0) | +2.53 [+2.41, +2.65] | +5.38 [+4.79, +6.04] | -16.9 % [-17.4, -16.4] |
| Persistence (last observed delay) | +1.75 [+1.66, +1.83] | +3.61 [+3.12, +4.09] | -13.3 % [-13.7, -12.9] |
| LightGBM, seed 0 | -0.21 [-0.23, -0.19] | -0.63 [-0.68, -0.59] | -0.5 % [-0.8, -0.3] |
| LightGBM, seed 1 | -0.21 [-0.23, -0.19] | -0.60 [-0.64, -0.56] | -0.5 % [-0.7, -0.2] |
| LightGBM, seed 2 | -0.21 [-0.23, -0.19] | -0.60 [-0.64, -0.56] | -0.5 % [-0.7, -0.3] |

Seed spread of the test MAE: 1.7657–1.7686.

**By horizon** (seed 0; figure: [results-exp002-horizon.svg](../../assets/results-exp002-horizon.svg)):

| Horizon | n (rows / rides) | DB forecast MAE | LightGBM MAE | LightGBM − DB |
|---|---|---|---|---|
| overdue | 7,625 / 4,002 | 0.20 [0.10, 0.32] | 0.23 [0.14, 0.35] | +0.04 [+0.03, +0.04] |
| 0–15 | 30,378 / 10,644 | 0.06 [0.02, 0.10] | 0.07 [0.04, 0.11] | +0.02 [+0.01, +0.02] |
| 15–30 | 28,254 / 9,860 | 0.04 [0.02, 0.07] | 0.06 [0.04, 0.09] | +0.02 [+0.02, +0.02] |
| 30–60 | 33,752 / 9,594 | 0.23 [0.19, 0.28] | 0.26 [0.22, 0.30] | +0.02 [+0.02, +0.03] |
| 60–120 | 40,393 / 6,254 | 2.19 [2.07, 2.32] | 2.05 [1.94, 2.17] | -0.14 [-0.17, -0.11] |
| 120–240 | 62,617 / 9,393 | 4.80 [4.58, 5.02] | 4.18 [3.98, 4.38] | -0.62 [-0.67, -0.56] |

**By train category** (seed 0):

| Category | n (rows / rides) | DB forecast MAE | LightGBM MAE | LightGBM − DB |
|---|---|---|---|---|
| EC | 204 / 57 | 7.89 [4.60, 12.35] | 7.58 [4.54, 11.89] | -0.31 [-1.07, +0.50] |
| ICE | 7,355 / 1,516 | 6.63 [6.08, 7.23] | 5.58 [5.12, 6.07] | -1.05 [-1.22, -0.87] |
| IC | 1,256 / 209 | 6.13 [4.80, 7.61] | 5.72 [4.60, 6.98] | -0.41 [-0.93, +0.10] |
| other | 3,741 / 828 | 6.06 [4.70, 7.74] | 5.51 [4.29, 7.14] | -0.54 [-0.75, -0.33] |
| RE | 40,677 / 5,820 | 2.80 [2.59, 3.04] | 2.46 [2.27, 2.68] | -0.34 [-0.40, -0.28] |
| RB | 67,556 / 9,323 | 1.97 [1.82, 2.12] | 1.79 [1.65, 1.93] | -0.18 [-0.21, -0.15] |
| S | 82,230 / 7,820 | 0.89 [0.79, 1.02] | 0.82 [0.73, 0.93] | -0.07 [-0.09, -0.06] |

**Day type and ride state** (seed 0):

| Slice | n (rows / rides) | DB forecast MAE | LightGBM MAE | LightGBM − DB |
|---|---|---|---|---|
| Disrupted day (24–26 Nov in test) | 59,243 / 8,867 | 3.11 [2.90, 3.35] | 2.74 [2.54, 2.97] | -0.38 [-0.41, -0.33] |
| Normal day | 143,776 / 17,331 | 1.51 [1.43, 1.59] | 1.37 [1.30, 1.44] | -0.14 [-0.16, -0.12] |
| Ride not yet departed at *t* | 132,029 / 15,701 | 2.55 [2.43, 2.66] | 2.27 [2.16, 2.39] | -0.27 [-0.30, -0.25] |
| Ride already running at *t* | 70,990 / 11,354 | 0.92 [0.81, 1.03] | 0.83 [0.74, 0.93] | -0.08 [-0.11, -0.06] |

**80 % intervals** (nominal coverage 80 %; figure: [results-exp002-coverage.svg](../../assets/results-exp002-coverage.svg), shown in the README):

| Horizon | n | LightGBM quantile: coverage | width (min) | DB + residual quantiles: coverage | width (min) |
|---|---|---|---|---|---|
| all | 203,019 | 79.8 % | 4.2 | 91.8 % | 4.9 |
| overdue | 7,625 | 82.5 % | 1.0 | 98.9 % | 0.0 |
| 0–15 | 30,378 | 82.2 % | 0.1 | 99.8 % | 0.0 |
| 15–30 | 28,254 | 83.0 % | 0.2 | 99.7 % | 0.0 |
| 30–60 | 33,752 | 83.8 % | 0.7 | 96.0 % | 0.0 |
| 60–120 | 40,393 | 79.5 % | 5.6 | 84.4 % | 6.0 |
| 120–240 | 62,617 | 74.9 % | 9.5 | 86.2 % | 12.0 |

**Feature importance** (seed 0, share of total gain; figure in the [model card](../MODEL_CARD.md)): station 32.0 %, horizon 12.7 %, train type 10.1 %, scheduled time from the last observed stop 6.8 %, minutes since planned origin departure 5.7 %, station volume 4.5 %, DB's mean predicted delay at the station 3.9 %, ride length 3.3 %.

## Analysis

1. **LightGBM beats DB's forecast on the test weeks: MAE 1.77 against 1.98, a paired difference of −0.21 min [−0.23, −0.19], or 10.5 %.** RMSE falls by 0.63 min. All three seeds agree to within 0.003 min, so the gain is not a lucky seed.
2. **The gain is where DB is weak, as hypothesised.** At 120–240 min the error falls from 4.80 to 4.18 (−0.62 [−0.67, −0.56]), for ICE trains from 6.63 to 5.58, on disrupted days by 0.38, for trains not yet departed by 0.27. Most of it is a correction of DB's optimism: bias moves from −1.79 to −1.02 min. The importance of station, train type and horizon says the model learns where and for which lines DB is systematically too early.
3. **In the first hour LightGBM is slightly worse than DB**, by 0.02–0.04 min with intervals that exclude zero, and its share within ±2 min is 0.5 points lower overall. There DB's forecast and its reported arrival mostly coincide (EXP-001), so any correction can only add error. The obvious remedy is a horizon gate (use DB's forecast below 60 min, the model above). That is a code decision to be tested as its own experiment; it has **not been run**.
4. **The 80 % intervals are right on average and wrong by horizon.** Quantile LightGBM covers 79.8 % overall, but 82–84 % in the first hour and only 74.9 % at 120–240 min. The empirical interval around DB covers 91.8 % and has zero width in the first hour. Per-horizon calibration (conformal, stage 3) is needed before intervals are shown to passengers.

## Failure slices (worst first, by LightGBM MAE)

| Slice | n (rows / rides) | LightGBM MAE | LightGBM − DB |
|---|---|---|---|
| Frankfurt Flughafen Fernbahnhof | 241 / 201 | 9.28 | -1.43 [-2.07, -0.83] |
| EC | 204 / 57 | 7.58 | -0.31 [-1.07, +0.50] |
| Hannover Hbf | 661 / 531 | 6.02 | -0.97 [-1.35, -0.61] |
| Göttingen | 237 / 190 | 5.76 | -0.21 [-0.80, +0.41] |
| IC | 1,256 / 209 | 5.72 | -0.41 [-0.93, +0.10] |
| ICE | 7,355 / 1,516 | 5.58 | -1.05 [-1.22, -0.87] |
| other | 3,741 / 828 | 5.51 | -0.54 [-0.75, -0.33] |
| Fulda | 294 / 235 | 5.51 | -0.37 [-0.88, +0.14] |

Long-distance trains remain the hardest case for both: even after correction, an ICE arrival is off by 5.6 min on average. For EC, IC and five hubs (Göttingen, Fulda, Erfurt, Stuttgart, Augsburg) the interval of the difference includes zero: with a few hundred rides or fewer per slice in nine test days, the data cannot tell whether the model helps there. LightGBM is significantly worse than DB in exactly four slices, the four horizon buckets below 60 minutes.

## What this does not show

- **Not a model independent of DB.** DB's forecast is an input; the result says DB's forecast can be corrected, not that DB can be replaced. An ablation without it has not been run.
- The label is DB's own reported arrival; the first-hour results say little about real forecasting skill (EXP-001).
- One month, nine test days, three of them disrupted; selection used a single validation week. The improvement may differ in other seasons and after the December 2026 timetable change.
- Trained and tested on the archived DB snapshots only. The live system will serve on GTFS-RT ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md)); nothing here has run live.
- Rides on the same day are not independent; intervals are somewhat optimistic.

## Decision

- **LightGBM (L1 on the correction to DB) is the stage-1 tabular baseline** the GNN must beat at one or more horizons ([ADR-0016](../adr/0016-gnn-and-conformal-intervals.md)).
- Next experiments (planned, not run): a horizon gate that keeps DB's forecast below 60 min; LightGBM without DB's forecast as a feature; the same protocol on 2026-09 and 2026-10 with week-level cross-validation; per-horizon conformal calibration of the 80 % interval.
