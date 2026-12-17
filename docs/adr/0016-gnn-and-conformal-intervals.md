# ADR-0016: Spatio-temporal GNN predictor with adaptive conformal intervals

- **Status:** Proposed (stage 3)
- **Date:** 2026-12-17

## Context

Delays propagate: a late ICE blocks a platform, a late feeder delays a waiting connection, and disruption on one corridor spreads to others. Tabular models see one train at a time. Published graph-neural-network work on rail delays uses Dutch, British and Indian networks (e.g. TUM 2025 on the Dutch network); none uses the German network. Passengers also need an honest range, not only a point.

## Decision (proposed)

- **Graph:** station nodes and train-run nodes; edges along each run's remaining route and between runs that share a station or corridor within a ±30 min window. Node features: the tabular features of [ADR-0011](0011-baselines-and-model-selection.md) plus station load.
- **Model:** PyTorch Geometric, a temporal encoder over the last 60 minutes of each run's observed delays, message passing over the snapshot graph, and a head that outputs quantiles (10, 50, 90 %) for every downstream stop, trained with pinball loss. Neighbour sampling keeps training on an 8 GB GPU; sweeps run as spot jobs ([ADR-0015](0015-hetzner-k3s-and-aws-spot.md)).
- **Gate:** beat LightGBM at one or more horizons with non-overlapping paired 95 % CIs, or publish the negative result.
- **Calibration:** adaptive conformal inference on top of the quantiles (online update of the miscoverage level per horizon), so 80 % intervals keep about 80 % coverage after network changes such as the timetable change. Coverage and width reported per horizon.
- **Connection probability:** P(arrival + minimum transfer time < connecting departure) from both trains' predictive distributions, with a reliability diagram and Brier score.

## Alternatives considered

- **Sequence models per train (LSTM/Transformer) without a graph.** Kept as an ablation; cannot see other trains.
- **Static graph over stations only.** Rejected: loses which train blocks which.
- **Split conformal only.** Rejected: assumes exchangeability, which the timetable change breaks.

## Consequences

- Positive: the most direct test of whether network structure adds information beyond DB's own forecast.
- Negative: highest engineering risk in the plan; EXP-002 already shows how little room DB leaves at short horizons.

## Links

- [PRIOR_ART](../PRIOR_ART.md) · [PLAN](../PLAN.md) stage 3 · [EXP-002](../experiments/EXP-002-can-a-tabular-model-beat-db.md)
