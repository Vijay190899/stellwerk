# Evaluation protocol

This document fixes how every number in Stellwerk is produced. Code that implements it: `stellwerk.features.compute` (examples and features, from the source-neutral event schema of [ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md)), `stellwerk.dataset.snapshots` (labels, splits, leakage rules), `stellwerk.evaluation` (metrics, bootstrap, slices), `stellwerk.experiments` (runners). Decisions behind it: [ADR-0002](adr/0002-target-and-horizon.md), [ADR-0005](adr/0005-db-forecast-reconstruction-and-leakage.md), [ADR-0009](adr/0009-cluster-bootstrap.md), [ADR-0011](adr/0011-baselines-and-model-selection.md).

## 1. Unit of prediction

An **example** is a pair (stop *s* of a train ride *r*, snapshot time *t*), where *t* is the time DB's Timetables API was queried for the station of *s*. It exists when:

1. *s* has a planned arrival and its arrival is not cancelled;
2. the snapshot at *t* lists *s* with a predicted arrival time `ca(t)`, and `ca(t) > t` (still pending by what was known at *t*);
3. `planned_arrival(s) ≤ t + 240 min`;
4. `|ca(t) − planned_arrival(s)| < 12 h` (plausibility, [FAIL-004](failures/FAIL-004-implausible-db-times.md));
5. no observation of *r* at or after *s* exists in snapshots ≤ *t* (consistency);
6. the label is observed (section 2).

## 2. Target and label

- **Target:** arrival delay in minutes, `final_arrival(s) − planned_arrival(s)`, from `monthly_processed_data`.
- **Observed label:** used only if the stop appears in a snapshot taken at least 2 minutes after `final_arrival(s)`. The processed final time is the last value DB reported; without a later snapshot it is DB's last forecast ([FAIL-002](failures/FAIL-002-final-time-is-not-an-observation.md)).
- Labels are never imputed.

## 3. Horizon

`horizon = planned_arrival(s) − t` in minutes, bucketed: `overdue` (≤ 0), `0–15`, `15–30`, `30–60`, `60–120`, `120–240`.

## 4. Information allowed at time *t* (leakage rules)

| Allowed | Not allowed |
|---|---|
| DB's predicted arrival and departure for *s* in the snapshot at *t* | Any snapshot taken after *t* |
| For ride *r*: delays at stops already left, seen in snapshots ≤ *t* (as-of join on snapshot time) | The final times of any stop, the label snapshot, the `label_observed` flag |
| Mean DB-predicted delay and count of pending trains at the same station in the same snapshot | Daily outcome statistics (the disrupted-day flag is a slice, never a feature) |
| Timetable facts: planned times, route length, position, planned dwell, minutes since planned origin departure, station volume, train type, station | |

`check_leakage` enforces: observation snapshot ≤ *t*; observed event ≤ its snapshot time; observed stop before the target; label observed; label snapshot > *t* and ≥ label time. The build fails if any row breaks a rule.

## 5. Splits

Temporal, by the calendar date of *t* (local time):

| Split | Dates (2026-11) | Rows | Rides |
|---|---|---|---|
| train | 1–14 Nov | 544,342 | 70,144 |
| validation | 15–21 Nov | 176,178 | 23,544 |
| test | 22–30 Nov | 203,019 | 25,573 |

**Embargo:** a training example is kept only if its label snapshot is before 15 Nov 00:00; a validation example only if before 22 Nov 00:00. The test split is read once, after the model configuration is frozen on validation.

## 6. Predictors

- **Schedule:** 0.
- **Persistence:** last observed delay of the ride (section 4), else 0.
- **DB forecast:** `ca(t) − planned_arrival(s)`.
- **LightGBM:** configuration chosen on validation among objectives L2, L1, Huber × target (delay, correction to DB); three seeds (0, 1, 2) of the frozen configuration.
- **80 % intervals:** quantile LightGBM at 10 % and 90 %; reference interval = DB forecast plus the 10 % and 90 % quantiles of training-week residuals per horizon bucket.

## 7. Metrics

Errors are `prediction − label` in minutes.

- **MAE** (headline), **RMSE**, **bias** (mean error; negative means the predictor is too early, i.e. underestimates delay), **within ±2 min** and **within ±5 min** shares.
- **Paired difference** to DB on identical rows: `metric(model) − metric(DB)`; negative MAE difference means the model is better.
- **Intervals:** empirical coverage of the 80 % interval and its mean width, per horizon bucket.

## 8. Uncertainty

95 % percentile intervals from a **cluster bootstrap over train rides** (ride = one train on one day), 1,000 replicates, seed 20261217; paired differences use the same resamples ([ADR-0009](adr/0009-cluster-bootstrap.md)). Slices with fewer than 30 rides get no interval. For LightGBM the spread across three seeds is reported alongside. Rides on the same day remain correlated (weather, disruptions), so the intervals are somewhat optimistic.

## 9. Slices (reported worst first by DB's MAE)

- horizon bucket;
- train category: ICE, IC, EC, RE, RB, S, other (mapping in `stellwerk.categories`; e.g. MEX and IRE count as RE, RS as S; when DB data names a private operator's brand such as HLB or NX, the line number such as RB90 decides, [FAIL-014](failures/FAIL-014-operator-brand-as-train-type.md));
- **hubs:** the 20 stations with most planned ICE/IC/EC arrivals per day, each separately, plus "non-hub" ([FAIL-008](failures/FAIL-008-hubs-by-stop-count.md));
- **disrupted vs normal day:** a day is disrupted if its share of observed arrivals ≥ 6 min late (DB's punctuality threshold) is in the top quartile of the month's days. In 2026-11: 16–20, 24–26 Nov;
- ride already departed its origin at *t* (by the timetable);
- ride has an observed delay at *t*.

## 10. Selection-bias check

Label observability depends on things known at *t* (horizon, DB's predicted delay). Every build records, per (horizon bucket × DB-predicted-delay bucket), how many candidates existed and how many had an observed label. EXP-001 reports MAE reweighted by the inverse observation rate per cell next to the unweighted MAE. This corrects for selection on those observables only.

## 11. Reporting rules

- Every table states n (rows and rides), the 95 % CI method, seeds, data fingerprint and code version; numbers come from `results/*.json`, which carry the command that produced them.
- Worst slices are shown, not only the overall number.
- Every README and EXP record has a "What this does not show" section.
- A model that does not beat DB is reported as not beating DB.
