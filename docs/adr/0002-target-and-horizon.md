# ADR-0002: Target, examples and forecast horizon

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

"Predict the delay" can mean arrival or departure delay, at the next stop or at any later stop, measured from the plan or from the last forecast, and the horizon can be counted from several clocks. The choice decides which baselines are comparable and which rows enter the evaluation. Two traps were found while inspecting the data ([INSPECT-2026-11](../../results/INSPECT-2026-11.json)):

1. If examples are selected by *planned* arrival after the snapshot time, every train that is already overdue (planned time passed, train not yet there) is dropped. Those are exactly the delayed trains.
2. DB's change snapshots rarely repeat the planned time ([FAIL-002](../failures/FAIL-002-final-time-is-not-an-observation.md)), so planned times must come from the processed table.

## Decision

- **Target:** the arrival delay in minutes at a stop, `final arrival time − planned arrival time`, for stops with a planned arrival that was not cancelled.
- **Example:** a pair (stop of a train ride, snapshot time *t*) such that, *using only information available at t*, the arrival is still pending: DB's predicted arrival time in the snapshot at *t* lies after *t*. This keeps overdue trains and uses no future information for selection.
- **Horizon:** `planned arrival − t`, bucketed as `overdue` (≤ 0), `0–15`, `15–30`, `30–60`, `60–120` and `120–240` minutes. Examples beyond 240 minutes are not built.
- **Label validity:** see [ADR-0005](0005-db-forecast-reconstruction-and-leakage.md); a label is used only when a later snapshot observed the stop after the event.

## Alternatives considered

- **Departure delay as target.** Rejected: passengers and connection checks care about arrivals; departure delay is kept as a feature.
- **Select examples by planned arrival > t.** Rejected: drops overdue trains, which biases every metric towards punctual trains.
- **Select by the final arrival > t.** Rejected: uses the label to choose rows (selection leakage).
- **Horizon from DB's predicted time.** Rejected as the bucket definition because it would let DB's own forecast define the slices it is evaluated on; the planned time is model-free.
- **Classification (late ≥ 6 min).** Rejected for now: the regression target carries more information and the punctuality threshold can be derived from it. Connection probability is planned for stage 3.

## Consequences

- Positive: baselines and models are scored on identical rows; the overdue bucket makes the hardest cases visible instead of silently excluded.
- Negative: horizons are only as fine as the snapshot cadence (about three runs a day in the history), so most stops contribute one example, not one per minute.
- Negative: cancellations are a separate problem and are not modelled.

## Links

- Code: `stellwerk.dataset.snapshots` · Protocol: [EVAL_PROTOCOL](../EVAL_PROTOCOL.md) · Data: [DATA_CARD](../DATA_CARD.md)
