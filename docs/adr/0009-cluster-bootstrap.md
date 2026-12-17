# ADR-0009: Confidence intervals by cluster bootstrap over train rides

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Examples are not independent. One delayed train produces late arrivals at every later stop and, when it is seen in more than one snapshot, several examples for the same stop. Row-level bootstrap or textbook standard errors would treat 923,539 examples as independent and give intervals that are far too narrow. A test on synthetic data with a shared ride effect shows the row-level interval more than two times narrower (`test_cluster_bootstrap_wider_than_iid_for_correlated_errors`).

## Decision

All 95 % intervals are percentile intervals from a bootstrap that resamples whole **train rides** (ride key = DB stop id without the stop index, i.e. one train on one day) with replacement, 1,000 replicates, seed 20261217. Metrics are recomputed from per-ride sums (count, absolute error, squared error, signed error, within ±2 and ±5 min), so a replicate costs one matrix product. Paired differences (model − DB) use the same resampled rides for both models. Slices with fewer than 30 rides are reported without intervals. LightGBM is trained with three seeds and the spread across seeds is reported next to the bootstrap interval.

## Alternatives considered

- **Row bootstrap.** Rejected: ignores within-ride dependence.
- **Block bootstrap over days.** Considered: days also share weather and disruption. With 9 test days the interval would rest on very few blocks; rides nest within days, and the disrupted-day slice shows the day effect directly. Revisit when several months are available.
- **Two-level bootstrap (days, then rides).** Deferred for the same reason.
- **Analytic standard errors with clustering (sandwich).** Rejected: within ±2 min shares and RMSE are not simple means of independent terms, and the bootstrap gives all metrics with one method.

## Consequences

- Positive: intervals reflect the real unit of independence that passengers experience (a train), and paired differences are tighter than separate intervals because errors of DB and of a model on the same ride are correlated.
- Negative: rides on the same day remain dependent, so intervals are still somewhat optimistic; stated in every EXP record.

## Links

- Code: `stellwerk.evaluation.bootstrap` · [EVAL_PROTOCOL](../EVAL_PROTOCOL.md)
