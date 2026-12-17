# ADR-0005: Reconstructing DB's forecast, and the leakage rules

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

The project's headline is a comparison with Deutsche Bahn's own live forecast on the same stops at the same moments. The plan assumed that each change snapshot holds DB's predicted time for future stops, about four times a day, and that the processed table holds the final actual times as labels. Before building anything, that assumption was tested on 2026-11 (`stellwerk inspect`, [INSPECT-2026-11](../../results/INSPECT-2026-11.json)):

| Check | Finding |
|---|---|
| Do snapshots contain predictions for events after the snapshot time? | Yes: 22.1 % of change rows with a predicted arrival are for a future event; 3,456,588 of 13,264,580 stops (26 %) get at least one such forecast |
| Are near-term planned stops listed? | 96.9 % of stops planned 0–60 min after a station snapshot are listed with a predicted time; 84.1 % at 60–120 min |
| How often? | 2.97 runs per day (not 4), each about 4.5 min long; median gap 10.1 h, longest 16.2 h. A stop appears in a median of 1 snapshot |
| How often does a forecast change between two snapshots? | 31.2 % of successive pairs for a pending stop; mean change 1.9 min, 99th percentile 29 min |
| Is the final time an observation? | **Only sometimes.** The processed final time equals the last snapshot's value for 99.98 % of stops. For stops that had a pending forecast, only 41.1 % were seen again after the event. For the rest, the "actual" is DB's own last forecast |
| Are planned times in the change rows? | Only in 3.3 % of rows |

The assumption therefore holds for the forecasts and fails for the labels. That is recorded as [FAIL-002](../failures/FAIL-002-final-time-is-not-an-observation.md).

## Decision

1. **DB's forecast** for a stop at time *t* is the predicted arrival in the change row of that stop with snapshot time *t*, minus the planned arrival from the processed table.
2. **Label rule.** A label is used only if some snapshot of the stop was taken at least 2 minutes after the final arrival time. Otherwise the example is dropped (31.3 % of candidates survive).
3. **Feature rule.** Features may only use change rows with snapshot time ≤ *t*. The "last observed delay" of a ride is the delay at the furthest stop that had already been left (departure, else arrival, at or before its own snapshot time), among snapshots ≤ *t* (as-of join). Static timetable attributes (planned times, route length, station volume, hubs) are allowed. Outcome-derived columns (final times, label snapshot) are never features.
4. **Selection rule.** Examples are chosen by DB's predicted time > *t* ([ADR-0002](0002-target-and-horizon.md)); nothing after *t* decides membership.
5. **Plausibility rule.** DB changed times 12 h or more away from the plan are treated as corrupt and dropped (68 candidates in 2026-11, [FAIL-004](../failures/FAIL-004-implausible-db-times.md)).
6. **Temporal split with embargo.** Train: snapshots 1–14 Nov; validation: 15–21 Nov; test: 22–30 Nov. A training example is kept only if its label snapshot falls before validation starts, and a validation example only if before test starts. Model selection uses validation only.
7. **Enforcement in code.** `check_leakage` rejects the dataset if any row has an observation from after *t*, an observed event after its own snapshot, an observed stop at or after the target, an unobserved label, or a label snapshot at or before *t*. `check_contract` rejects null keys and unknown categories. Both run on every build and are tested on synthetic rides built to break each rule.

## Alternatives considered

- **Use the processed final time as the label for every stop.** Rejected: for 59 % of forecast stops it is DB's own forecast; DB would be scored against itself.
- **Reconstruct actual times from later stops of the same ride.** Rejected for now: needs a running-time model and adds a modelling assumption to the label.
- **Impute unobserved labels.** Rejected: never impute labels (also a risk in the [plan](../PLAN.md)).
- **Random row split.** Rejected: rides and days leak across splits.
- **Treat a missing change row as "DB says on time".** Rejected for the main set: only stops explicitly listed with a predicted time are used, so DB's forecast is always an explicit value.

## Consequences

- Positive: the DB comparison is on identical rows with a label that DB did not write after the fact. Leakage rules are code with tests, not prose.
- Negative: two thirds of candidate examples are dropped, and the drop is not random: the observed share is 45 % when DB predicts < 1 min delay and 32 % for 1–15 min. EXP-001 reports a reweighting check for this ([EVAL_PROTOCOL](../EVAL_PROTOCOL.md)).
- Negative: even an "observed" label is DB's reported time. Where DB has no automatic detection, the reported time can itself be a frozen forecast, which favours DB at short horizons (EXP-001).
- Negative: the persistence baseline sees only snapshot observations, which can be hours old; in live serving it would be fresh.

## Links

- Code: `stellwerk.dataset.snapshots`, `stellwerk.history.inspect` · Tests: `tests/test_dataset.py`, `tests/synthetic.py`
- [FAIL-002](../failures/FAIL-002-final-time-is-not-an-observation.md) · [FAIL-003](../failures/FAIL-003-ride-id-not-unique.md) · [FAIL-004](../failures/FAIL-004-implausible-db-times.md) · [EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md)
