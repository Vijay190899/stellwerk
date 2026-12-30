# EXP-004: How much of LightGBM's gain is DB's own information?

- **Date:** 2026-12-30 (pre-registered, then run) · **Stage:** 1 · **Status:** done
- **Results:** [`results/EXP-004.json`](../../results/EXP-004.json) (git `f7d0219`) · **MLflow:** experiment `stellwerk-EXP-004`, run `18049850e3d140a1bad488c05224d93d`
- **Reproduce:** `make cv-data`, then `uv run stellwerk exp003` (writes the per-row predictions) and `uv run stellwerk exp004` (both in `make cv`); tables: `make tables`

> **Pre-registration.** Everything above "Results" was committed and pushed before EXP-004 was run. After the run only the sections from "Results" on are filled in; any later change above them is marked as an amendment with its date.

## Question

The LightGBM of [EXP-002](EXP-002-can-a-tabular-model-beat-db.md) takes DB's own forecast as an input and learns a correction to it. How good is the same model without DB's forecast? Compared on identical rows with persistence, DB's forecast and the full LightGBM of [EXP-003](EXP-003-does-the-gain-hold.md), this measures how much of the full model's accuracy is DB's information.

## Hypothesis

- Without DB's forecast, LightGBM is clearly worse than DB overall and in every bucket below 60 minutes. DB knows where running trains are now; the archive's last observed delay can be hours old.
- It beats persistence overall, because it learns typical delays by station, train type and time of day.
- At 120–240 minutes, where DB is barely better than the timetable (EXP-001), it comes close to DB. Whether it beats DB there is the open question.
- It is worse than the full LightGBM overall and in every month: DB's forecast carries information the archive's features cannot rebuild.

## Design

**Shared with EXP-003.** The same datasets, weeks, folds, embargo, test rows, seed, hyperparameters and early stopping.

> **Amendment 1 (2026-12-30, before any model was trained).** The folds are those of EXP-003 as amended there: a sliding window of two training weeks.

> **Amendment 2 (2026-12-30, before any model was trained).** As in EXP-003's Amendment 2:
>
> - Month differences mix season with snapshot cadence and are not read as seasonal.
> - The same secondary slice by age of the latest observation (none, under 2 h, 2–6 h, over 6 h) is reported per month.
> - Every pooled number, including the share of the gain that needs no DB forecast, is given with months weighted equally (stratified cluster bootstrap) and row-weighted with each month's share stated.

**Features.** The 23 features of EXP-002 minus the three computed from DB's predicted times: `db_pred_delay_min`, `db_pred_dep_delay_min` and `station_mean_db_delay_min`. That leaves 20 features.

**Target and objective.** The model predicts the arrival delay itself with an L1 objective.

- The correction-to-DB target cannot be formed without DB's forecast.
- L1 was the best objective for this target in EXP-002's selection (validation MAE 1.797).
- Nothing is re-selected.

**Dependence on DB that remains.** The ablation removes DB's forecast as an input, not DB from the data:

- Examples are selected by DB's predicted arrival being after *t* (EVAL_PROTOCOL section 1). For an overdue row, the horizon itself shows that DB expects the train later than planned.
- `station_pending` counts the trains DB considers pending at the station.
- Observed delays and labels are times reported by DB.

**Full-model predictions.** These are read from the per-row predictions EXP-003 stores, whose fingerprint is recorded, and joined on (stop `id`, *t*). The run fails if any test row is missing.

**Metrics and uncertainty.**

- As EXP-003: MAE (primary), RMSE, bias, and the shares within ±2 and ±5 min.
- Paired differences on identical rows:
  - without-DB − DB;
  - without-DB − persistence;
  - without-DB − full LightGBM.
- 95 % intervals from 1,000 cluster-bootstrap replicates over rides (seed 20261217), on the same resamples for every pair.
- Reported per test week (overall), per month and pooled, overall and by horizon.
- **Share of the gain over persistence that needs no DB forecast:** (MAE persistence − MAE without-DB) / (MAE persistence − MAE full), pooled, with a 95 % interval from the same resamples.

**Decision rule.** It was fixed before the run and is applied in code (`stellwerk.experiments.cv.verdict`). Each paired difference is called *better* if its interval lies below 0 in every month, *worse* if it lies above 0 in every month, and *mixed* otherwise. These verdicts answer four questions:

- **Can the model replace DB's forecast?** Yes only if without-DB − DB is *better* overall. Expected: no.
- **Does DB's forecast add information the model cannot rebuild?** Yes if without-DB − full is *worse* overall. Expected: yes.
- **Where does the model beat DB without DB's help?** Each horizon bucket is classified by without-DB − DB as better, worse or mixed. Expected: worse below 60 minutes; 120–240 minutes is open.
- **Is it more than persistence?** Yes if without-DB − persistence is *better* overall.

**What counts as a negative result.** Each of these is published as found:

- If the model without DB is not worse than the full model (the interval contains 0 or lies below it), the gain of EXP-002 and EXP-003 does not depend on DB's forecast.
- If it does not beat persistence, the archive's features add nothing beyond the last observed delay.

## Results

Run on 2026-12-30 from commit `f7d0219`: EXP-003's 9 folds and 6,225,867 test forecasts. Full-model predictions came from EXP-003's stored file (`sha256:9219e472…`, checked against EXP-003.json). Apple M5, single-threaded LightGBM, wall time 1,995 s. Peak RSS was 6.82 GB, **again over the 6 GB budget** ([FAIL-024](../failures/FAIL-024-exp003-over-memory-budget.md)). Narrowing the evaluation frames kept training at about 3.4 GB, but the pooled bootstrap step still exceeded the budget. Results are unaffected.

### Decision (applied in code, `decision` in the results file)

| Question | Paired difference | Sep | Oct | Nov | Verdict |
|---|---|---|---|---|---|
| Can the model replace DB's forecast? | without DB − DB | worse | worse | worse | **no**: worse in every month |
| Does DB's forecast add information the model cannot rebuild? | without DB − full LightGBM | worse | worse | worse | **yes**: worse in every month and every horizon |
| Is it more than persistence? | without DB − persistence | better | better | better | **yes**: better in every month, every horizon and all 9 weeks |
| Where does it beat DB without DB's help? | without DB − DB by horizon | | | | nowhere in every month; 120–240 min is mixed (better only in November) |

### By month

| | Sep | Oct | Nov |
|---|---|---|---|
| Persistence MAE | 3.70 [3.66, 3.74] | 3.69 [3.66, 3.72] | 3.88 [3.82, 3.95] |
| DB forecast MAE | 1.18 [1.16, 1.20] | 1.34 [1.32, 1.35] | 1.91 [1.87, 1.95] |
| LightGBM with DB's forecast (EXP-003) | 1.04 [1.02, 1.06] | 1.20 [1.18, 1.21] | 1.76 [1.72, 1.80] |
| **LightGBM without DB's forecast** | **3.18 [3.14, 3.22]** | **3.15 [3.12, 3.17]** | **3.38 [3.32, 3.43]** |
| without DB − DB | +2.00 [+1.97, +2.03] | +1.81 [+1.79, +1.83] | +1.46 [+1.43, +1.50] |
| without DB − persistence | −0.52 [−0.53, −0.51] | −0.54 [−0.55, −0.54] | −0.51 [−0.53, −0.49] |
| without DB − full LightGBM | +2.14 [+2.11, +2.17] | +1.95 [+1.93, +1.97] | +1.61 [+1.58, +1.65] |
| Share of the full model's gain over persistence reached without DB | 19.5 % [19.1, 19.9] | 21.9 % [21.6, 22.1] | 24.0 % [23.3, 24.6] |

Pooled with months weighted equally:

- without DB − DB: +1.76 [+1.74, +1.77];
- without DB − persistence: −0.52 [−0.53, −0.52];
- without DB − full: +1.90 [+1.88, +1.92];
- share of the gain over persistence reached without DB: 21.6 % [21.4, 21.9] (row-weighted 21.5 % [21.3, 21.7]).

**Without DB − DB by horizon:**

| Horizon | Sep | Oct | Nov |
|---|---|---|---|
| overdue | +6.49 [+6.05, +6.95] | +5.81 [+5.59, +6.04] | +6.05 [+5.78, +6.37] |
| 0–15 | +2.35 [+2.30, +2.41] | +2.22 [+2.19, +2.25] | +2.16 [+2.12, +2.21] |
| 15–30 | +2.73 [+2.68, +2.79] | +2.65 [+2.62, +2.69] | +2.41 [+2.36, +2.46] |
| 30–60 | +2.90 [+2.85, +2.96] | +2.82 [+2.78, +2.85] | +2.29 [+2.25, +2.34] |
| 60–120 | +2.79 [+2.75, +2.84] | +2.48 [+2.46, +2.51] | +0.95 [+0.90, +1.00] |
| 120–240 | +0.48 [+0.45, +0.51] | +0.35 [+0.33, +0.37] | **−0.24 [−0.29, −0.19]** |

**Without DB − persistence by horizon:** better in every bucket and month, from −0.12 (0–15 min, November) to −3.77 (overdue, November). At 2–4 hours: −0.65, −0.60, −0.71.

**By test week:** the model without DB's forecast is worse than DB in all 9 weeks (+1.24 to +2.01) and better than persistence in all 9.

**Feature importance, last fold** (gain share, not causal): train type 21.3 %, station 21.3 %, last observed delay 12.0 %, station volume 6.0 %, ride length 5.3 %, horizon 5.1 %.

## Analysis

1. **DB's forecast cannot be replaced from the archive's other information.** Without it, LightGBM's error is 3.15–3.38 min, against DB's 1.18–1.91, in every month and every horizon below two hours. Its share within ±2 min (66.0–66.8 %) is no better than persistence's (66.1–68.9 %).
2. **But it is more than persistence.** It lowers persistence's error by about half a minute in every month, most of all far ahead (−0.60 to −0.71 at 2–4 h) and for overdue trains. It has learned typical delays by train type, station and ride length.
3. **About a fifth of the full model's advantage over persistence needs no DB forecast** (21.6 % [21.4, 21.9] with months weighted equally). The other four fifths are DB's information: where trains are now, and in the first hour often the very number that later becomes the "actual" arrival (FAIL-002, FAIL-025).
4. **Two to four hours ahead, the model without DB beats DB in November** (−0.24 [−0.29, −0.19]) but not in September or October (+0.48, +0.35). This fits EXP-001: far ahead in November, DB is barely better than the timetable. Whether the September and October picture reflects better DB forecasts or more circular labels cannot be separated ([FAIL-025](../failures/FAIL-025-db-forecast-equals-reported-delay.md)).
5. **The hypothesis held** on all four points. The open question at 120–240 min came out mixed.

## Failure slices

The model without DB's forecast is worst where only DB knows the current state:

- overdue trains: +5.8 to +6.5 min worse than DB;
- rides whose latest observation is 2–6 h old: +15.6 to +17.8 min worse than DB in each month (1,990–4,833 rows a month);
- the handful of rides with an observation over 6 h old: +41 to +43 (41 and 111 rows).

With a stale observation, it cannot tell a recovered train from a still-late one.

## What this does not show

- **A forecaster independent of DB.** Examples are selected by DB's predicted time, `station_pending` counts what DB considers pending, and labels are DB-reported (see Design).
- **The best model without DB.** The configuration was frozen from EXP-002's direct-target L1 model, and nothing was re-tuned for 20 features.
- **Network effects.** A model that sees other trains (stage 3) might recover more of DB's information.
- **Comparable months.** As in EXP-003, labels in September and October are more often DB's forecast.

## Decision

- LightGBM stays a correction layer on DB's forecast, as the model card says. It is not a replacement.
- The 2–4 h result in November (the model without DB beats DB) is the one place a DB-independent model looks viable. It is the horizon the stage-3 GNN should be judged on first, against both DB and the full LightGBM.
