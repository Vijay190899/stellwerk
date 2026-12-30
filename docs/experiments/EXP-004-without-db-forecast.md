# EXP-004: How much of LightGBM's gain is DB's own information?

- **Date:** 2026-12-30 (pre-registered) · **Stage:** 1 · **Status:** pre-registered, not yet run
- **Results:** `results/EXP-004.json` once run · **MLflow:** experiment `stellwerk-EXP-004`
- **Reproduce:** `make cv-data cv` (exact commands are added here after the run)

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

Not yet run.
