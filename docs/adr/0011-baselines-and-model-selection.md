# ADR-0011: Baselines first, and model selection on the validation week only

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

A learned model is only interesting relative to what a passenger already gets. Three predictors need no training: the timetable, the last observed delay, and DB's own forecast. LightGBM is the expected strong tabular model. Tuning on the test weeks, or reporting the best of many configurations on test, would inflate the result.

## Decision

- Report three baselines on every evaluation: **schedule** (delay 0), **persistence** (last delay observed at a stop the ride had already left, else 0), and **DB forecast**. DB is the reference in every paired comparison.
- **LightGBM** uses the features listed in `stellwerk.dataset.snapshots.FEATURES`, including DB's forecast (it is known at *t*). Six configurations (objective L2, L1, Huber × target "delay" or "correction to DB") are compared on the validation week with seed 0; the one with the lowest validation MAE is frozen, retrained with seeds 0, 1 and 2, and scored once on the test weeks. Hyperparameters other than the objective are fixed in code.
- **Intervals:** quantile LightGBM (10 % and 90 %) gives an 80 % interval; its coverage is compared with an empirical interval around DB's forecast built from training-week residuals per horizon bucket.
- If LightGBM does not beat DB, that is reported as the result.

## Alternatives considered

- **Hyperparameter search on test.** Rejected: test is read once.
- **Exclude DB's forecast from the features.** Considered: it answers a different question ("can we forecast without DB?"). Kept for a later ablation; the live system will have DB-equivalent delays from GTFS-RT anyway.
- **Cross-validation over weeks.** Deferred until more months are downloaded.

## Consequences

- Positive: the comparison is fair and the selection step is visible in the results JSON (`selection_on_val`).
- Negative: one validation week is a small basis for choosing; the chosen objective could differ on another month.

## Links

- Code: `stellwerk.models`, `stellwerk.experiments.exp002` · [EXP-002](../experiments/EXP-002-can-a-tabular-model-beat-db.md)
