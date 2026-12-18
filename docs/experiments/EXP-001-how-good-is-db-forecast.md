# EXP-001: How good is Deutsche Bahn's own forecast?

- **Date:** 2026-12-17 · **Stage:** 1 · **Status:** done
- **Results:** [`results/EXP-001.json`](../../results/EXP-001.json) (git `72c8ddb`, dataset `sha256:2bdc751e…`) · **MLflow:** experiment `stellwerk-EXP-001`, run `3aab850f115a400582354d197a54d9bc`
- **Reproduce:** `make data dataset` then `uv run stellwerk exp001 --dataset data/work/snapshots-2026-11.parquet` (part of `make eval`); tables: `make tables`

## Question

When DB's live systems publish a predicted arrival time for a train that has not arrived yet, how far is it from the time DB later reports, by horizon, train type, station and day? How much better is it than the timetable and than carrying the last observed delay forward?

## Hypothesis

DB's forecast clearly beats the timetable and persistence overall. Error grows with horizon, is largest for long-distance trains and at long-distance hubs, and is worse on disrupted days. Expected MAE of a few minutes.

## Setup

- **Data:** `piebro/deutsche-bahn-data` revision `c1d8050d…`, November 2026, built with the rules in [EVAL_PROTOCOL](../EVAL_PROTOCOL.md): 923,539 examples (stop × snapshot time with the arrival still pending by DB's own prediction) from 119,261 train rides, each with an observed label ([ADR-0005](../adr/0005-db-forecast-reconstruction-and-leakage.md)). Test weeks: 22–30 Nov, 203,019 examples, 25,573 rides.
- **Predictors:** timetable (delay 0), persistence (last delay observed at a stop the ride had already left, in snapshots at or before *t*; else 0), DB forecast. No training, so all four weeks are used; the test weeks are reported separately for EXP-002.
- **Uncertainty:** 95 % percentile intervals from 1,000 cluster-bootstrap replicates over train rides, seed 20261217; paired differences on the same resamples ([ADR-0009](../adr/0009-cluster-bootstrap.md)).
- **Hardware:** Apple M5, 10 cores, 16 GB; wall time 8.8 s.

## Results

All weeks, n = 923,539 examples from 119,261 rides:

| Predictor | MAE (min) | RMSE (min) | Bias (min) | Within ±2 min | Within ±5 min |
|---|---|---|---|---|---|
| Timetable (delay 0) | 4.67 [4.60, 4.75] | 12.23 [11.91, 12.55] | -4.59 [-4.66, -4.52] | 65.0 % [64.7, 65.3] | 79.6 % [79.3, 79.8] |
| Persistence (last observed delay) | 3.86 [3.79, 3.92] | 10.43 [10.11, 10.75] | -3.40 [-3.46, -3.33] | 68.8 % [68.6, 69.2] | 83.1 % [82.8, 83.3] |
| DB forecast | 1.90 [1.86, 1.94] | 6.86 [6.61, 7.12] | -1.71 [-1.75, -1.67] | 84.2 % [84.0, 84.5] | 91.3 % [91.1, 91.4] |

Paired with DB on identical rows: timetable +2.77 min MAE [+2.72, +2.83], persistence +1.96 [+1.91, +2.00]. Test weeks only (n = 203,019, 25,573 rides): DB 1.98 [1.88, 2.07], persistence 3.72 [3.58, 3.86], timetable 4.51 [4.33, 4.67].

**By horizon** (planned arrival minus snapshot time):

| Horizon | n (rows / rides) | Timetable MAE | Persistence MAE | DB forecast MAE | Timetable − DB | Persistence − DB |
|---|---|---|---|---|---|---|
| overdue | 35,176 / 18,901 | 22.05 [21.42, 22.64] | 10.02 [9.55, 10.47] | 0.32 [0.24, 0.40] | +21.73 [+21.14, +22.30] | +9.71 [+9.28, +10.13] |
| 0–15 | 131,608 / 47,992 | 3.45 [3.38, 3.51] | 2.33 [2.28, 2.38] | 0.05 [0.03, 0.06] | +3.40 [+3.34, +3.46] | +2.28 [+2.23, +2.33] |
| 15–30 | 122,299 / 43,615 | 3.26 [3.20, 3.33] | 2.68 [2.63, 2.74] | 0.06 [0.05, 0.07] | +3.21 [+3.15, +3.27] | +2.62 [+2.57, +2.67] |
| 30–60 | 180,334 / 47,868 | 3.09 [3.01, 3.15] | 2.82 [2.75, 2.88] | 0.28 [0.25, 0.30] | +2.81 [+2.75, +2.87] | +2.54 [+2.49, +2.59] |
| 60–120 | 208,372 / 35,286 | 3.92 [3.82, 4.03] | 3.76 [3.66, 3.85] | 2.45 [2.38, 2.51] | +1.47 [+1.41, +1.53] | +1.31 [+1.26, +1.36] |
| 120–240 | 245,750 / 41,230 | 5.35 [5.23, 5.47] | 5.22 [5.10, 5.34] | 4.76 [4.65, 4.88] | +0.59 [+0.54, +0.63] | +0.46 [+0.41, +0.50] |

**By train category:**

| Category | n (rows / rides) | Timetable MAE | Persistence MAE | DB forecast MAE |
|---|---|---|---|---|
| IC | 6,443 / 1,073 | 18.44 [16.81, 20.19] | 13.95 [12.65, 15.37] | 7.05 [6.18, 7.94] |
| ICE | 30,399 / 6,627 | 17.79 [16.90, 18.68] | 13.45 [12.80, 14.10] | 6.44 [6.13, 6.76] |
| EC | 1,075 / 372 | 17.38 [14.73, 20.04] | 14.21 [12.19, 16.27] | 6.43 [5.26, 7.60] |
| other | 16,569 / 3,741 | 12.72 [11.62, 13.85] | 10.25 [9.34, 11.23] | 4.90 [4.38, 5.49] |
| RE | 189,741 / 27,598 | 6.35 [6.17, 6.55] | 5.23 [5.07, 5.40] | 2.86 [2.75, 2.98] |
| RB | 300,711 / 43,526 | 3.74 [3.65, 3.85] | 3.25 [3.16, 3.36] | 1.82 [1.75, 1.89] |
| S | 378,601 / 36,324 | 2.90 [2.83, 2.97] | 2.40 [2.33, 2.46] | 0.89 [0.84, 0.93] |

**Day type and ride state:**

| Slice | n (rows / rides) | Timetable MAE | Persistence MAE | DB forecast MAE |
|---|---|---|---|---|
| Disrupted day (16–20, 24–26 Nov) | 178,960 / 25,108 | 6.13 [5.90, 6.36] | 4.83 [4.65, 5.02] | 2.32 [2.19, 2.45] |
| Normal day | 744,579 / 95,107 | 4.32 [4.25, 4.40] | 3.62 [3.56, 3.69] | 1.80 [1.76, 1.84] |
| Ride not yet departed at *t* | 594,945 / 73,399 | 3.40 [3.33, 3.46] | 3.40 [3.33, 3.47] | 2.43 [2.37, 2.48] |
| Ride already running at *t* | 328,594 / 51,441 | 6.99 [6.83, 7.16] | 4.68 [4.56, 4.80] | 0.95 [0.90, 1.00] |

**Selection check:** reweighting each example by the inverse rate at which labels are observed in its (horizon × DB-predicted-delay) cell moves DB's MAE from 1.90 to 1.88, persistence from 3.86 to 3.83 and the timetable from 4.67 to 4.53.

## Analysis

1. **DB's forecast is far better than the obvious alternatives.** It halves the error of persistence and is within ±2 min for 84 % of pending arrivals. Its bias is negative (−1.7 min): DB tends to predict trains earlier than they arrive; the bias is negative in all 40 reported slices.
2. **The headline is dominated by short horizons, and those are partly circular.** Within the first hour DB is within ±2 min for 98–99.8 % of arrivals. At these horizons DB's forecast and DB's reported "actual" come from the same system, and where a station has no automatic detection the reported time can simply be the last forecast. The horizons that reveal forecasting skill are 60–120 min (DB MAE 2.45) and 120–240 min (4.76), where DB is only 0.6 min better than the timetable.
3. **DB forecasts running trains, not future ones.** For rides that have not left their origin at *t*, DB's MAE is 2.43 and barely beats the timetable (3.40); for running rides it is 0.95. The share of non-zero DB forecasts falls steeply beyond 60 min: DB propagates current delays and otherwise predicts "on time".
4. **Persistence is weak here because the archive is sparse.** Its "last observed delay" comes from snapshots that can be hours old (about three runs per day); in live serving it would be minutes old. It is still better than the timetable everywhere.

## Failure slices (worst first, by DB MAE)

![DB's forecast is worst for long-distance trains and at their hubs: IC 7.05, ICE 6.44 and Frankfurt Flughafen Fernbahnhof 7.40 minutes MAE against 1.90 for all forecasts](../../assets/results-exp001-slices.svg)

| Slice | n (rows / rides) | DB forecast MAE | Timetable MAE |
|---|---|---|---|
| Frankfurt Flughafen Fernbahnhof | 1,138 / 1,004 | 7.40 [6.37, 8.53] | 18.56 [16.53, 20.70] |
| IC | 6,443 / 1,073 | 7.05 [6.18, 7.94] | 18.44 [16.81, 20.19] |
| Dortmund Hbf | 2,062 / 1,865 | 6.72 [6.08, 7.39] | 18.28 [16.91, 19.75] |
| Fulda | 1,297 / 1,115 | 6.58 [5.90, 7.32] | 17.20 [15.80, 18.70] |
| ICE | 30,399 / 6,627 | 6.44 [6.13, 6.76] | 17.79 [16.90, 18.68] |
| EC | 1,075 / 372 | 6.43 [5.26, 7.60] | 17.38 [14.73, 20.04] |
| Duisburg Hbf | 1,673 / 1,511 | 6.33 [5.69, 7.07] | 15.87 [14.62, 17.38] |
| Hannover Hbf | 2,827 / 2,514 | 5.98 [5.50, 6.46] | 15.54 [14.43, 16.76] |

Long-distance trains and the stations they serve are where DB's forecast is worst: these trains are later, travel further between updates, and the hubs (Frankfurt airport, the Ruhr, Fulda, Hannover) sit on the most congested corridors. All eight worst slices have a strongly negative bias: DB is too optimistic about long-distance trains.

## What this does not show

- The label is DB's own reported arrival, observed in a later snapshot, not an independent measurement. Short-horizon accuracy is therefore an upper bound on DB's real skill.
- Only examples whose label was observed are scored (31 % of candidates). The reweighting check corrects for selection on horizon and DB's prediction only, not on the unobserved outcome.
- One month (November 2026), before the timetable change of 13/14 December.
- Rides on the same day are not independent (weather, disruptions); the ride-level intervals are somewhat optimistic.
- Cancellations are excluded.

## Decision

- Report DB's accuracy by horizon, never only the pooled MAE, and lead with horizons of 60 minutes and more in any public write-up.
- EXP-002 uses DB's forecast as both baseline and feature, and the 60–240 min horizons and long-distance slices are where a model has room to help.
- Add months before drawing conclusions about seasonality; build the long-distance slice from more than one month.
