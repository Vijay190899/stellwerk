# Model card: Stellwerk LightGBM arrival-delay model (stage 1)

## Model details

- **Type:** gradient-boosted trees (LightGBM 4.7.0, built without OpenMP, `deterministic=True`).
- **Configuration:** objective L1 (absolute error) on the **correction to DB's forecast** (`label − db_pred_delay_min`), chosen on the validation week among six configurations ([EXP-002](experiments/EXP-002-can-a-tabular-model-beat-db.md)); 1,709 boosting rounds selected by early stopping for seed 0.
- **Seeds:** 0, 1, 2 (three models of the same configuration; all three are evaluated).
- **Version:** trained by `stellwerk exp002` at git `72c8ddb` on dataset `sha256:2bdc751e…` ([EXP-002.json](../results/EXP-002.json)). Models are not saved or published at this stage; MLflow holds params and metrics.
- **Owner:** Vijay Ananth Karunanithi. **Licence:** MIT (code); training data CC BY 4.0 (Deutsche Bahn AG).

## Intended use

- **For:** research and benchmarking of short-term arrival-delay forecasts on the German rail network, and as the tabular baseline that later models (GNN, stage 3) must beat.
- **Input at forecast time *t*:** DB's predicted arrival delay for the stop, the delay last observed for the same ride before *t*, and timetable facts. The model therefore **depends on DB's live forecast**; it is a correction layer, not an independent forecaster.
- **Not for:** operational dispatching, safety decisions, passenger guarantees, or any use outside Germany's rail network. It has not been served live.

## Training data

- November 2026 from `piebro/deutsche-bahn-data` (revision `c1d8050d…`), forecast snapshots built under the leakage rules of [ADR-0005](adr/0005-db-forecast-reconstruction-and-leakage.md) and [EVAL_PROTOCOL](EVAL_PROTOCOL.md).
- Train: snapshots 1–14 Nov, 544,342 examples from 70,144 rides (labels known before 15 Nov). Validation: 15–21 Nov, 176,178 / 23,544. Test: 22–30 Nov, 203,019 / 25,573.
- Only examples whose arrival was observed in a later snapshot (31 % of candidates); see [DATA_CARD](DATA_CARD.md) for the resulting bias.

## Features (23)

`horizon_min`, `db_pred_delay_min`, `db_pred_dep_delay_min`, `has_obs`, `last_obs_delay_min`, `last_obs_age_min`, `last_obs_seq_gap`, `sched_gap_min`, `station_mean_db_delay_min`, `station_pending`, `seq`, `stops_remaining`, `ride_len`, `origin_elapsed_min`, `planned_dwell_min`, `hour`, `weekday`, `station_daily_stops`, `category`, `train_type`, `station` (500 most frequent, others share one code), `replacement_train`, `additional_stop`. Categorical vocabularies are fitted on the training split only.

## Training procedure

Six configurations (objective L2, L1 or Huber; target the delay itself or the correction to DB's forecast) were trained with seed 0 and compared on the validation week by MAE; the best was retrained with three seeds. Fixed hyperparameters: learning rate 0.05, 127 leaves, at least 200 examples per leaf, feature and bagging fraction 0.8, L2 regularisation 1.0, early stopping after 100 rounds without validation improvement (max 3,000). Quantile models at 10 % and 90 % (correction target) give an 80 % interval.

## Performance (test weeks 22–30 Nov 2026)

n = 203,019 forecasts from 25,573 rides; 95 % cluster-bootstrap intervals over rides; full tables in [EXP-002](experiments/EXP-002-can-a-tabular-model-beat-db.md).

| Predictor | MAE (min) | RMSE (min) | Bias (min) | Within ±2 min |
|---|---|---|---|---|
| DB forecast | 1.98 [1.88, 2.07] | 6.87 [6.34, 7.51] | -1.79 [-1.89, -1.70] | 83.2 % [82.7, 83.8] |
| LightGBM, seed 0 | 1.77 [1.68, 1.86] | 6.24 [5.72, 6.87] | -1.02 [-1.10, -0.93] | 82.7 % [82.2, 83.2] |
| Paired difference (seed 0 − DB) | -0.21 [-0.23, -0.19] | -0.63 [-0.68, -0.59] | | -0.5 % [-0.8, -0.3] |

Seeds 1 and 2: MAE 1.77 each; spread across seeds 1.7657–1.7686.

| Horizon | DB forecast MAE | LightGBM MAE | Difference |
|---|---|---|---|
| overdue | 0.20 | 0.23 | +0.04 [+0.03, +0.04] |
| 0–60 min | 0.04–0.23 | 0.06–0.26 | +0.02 (all three buckets, intervals exclude 0) |
| 60–120 min | 2.19 | 2.05 | -0.14 [-0.17, -0.11] |
| 120–240 min | 4.80 | 4.18 | -0.62 [-0.67, -0.56] |

80 % intervals from the quantile models cover 79.8 % of test arrivals overall, but 82–84 % in the first hour and 74.9 % at 120–240 min: not calibrated per horizon.

**Across months** ([EXP-003](experiments/EXP-003-does-the-gain-hold.md)). The same configuration was retrained week by week from September to November. Its paired difference to DB is −0.14 [−0.15, −0.14] (Sep), −0.14 [−0.14, −0.13] (Oct) and −0.15 [−0.16, −0.14] (Nov), and it is better in all nine test weeks.

- The gain comes from horizons of two hours and more (−0.39 to −0.59 min).
- At one to two hours it helps only in November.
- Below one hour it is worse than DB in every month.

**Without DB's forecast** ([EXP-004](experiments/EXP-004-without-db-forecast.md)), the model is 1.46–2.00 min worse than DB in every month. It is a correction layer on DB's forecast, not a replacement.

**Where it should not be used:** below 60 minutes ahead the model is slightly worse than DB's own forecast in every month, and between 60 and 120 minutes it helps only in November. A horizon gate (DB below 120 minutes) is planned, not yet tested.

## Feature importance

![Station, horizon and train type carry most of the model's gain: 32.0 %, 12.7 % and 10.1 % of total split gain for LightGBM seed 0](../assets/model-feature-importance.svg)

Gain share is not causal: it measures how much the trees' splits on a feature reduced the training loss. `station` is a categorical with 500 levels, so it offers many candidate splits and collects gain easily. All 23 shares are in [EXP-002.json](../results/EXP-002.json).

## Limitations and risks

- **Labels are DB-reported arrivals**, not independent measurements; at short horizons the label and DB's forecast are partly the same number.
- **Depends on DB's forecast as an input.** If that input changes behaviour (new prognosis system, timetable change), the model's correction can become wrong. Drift monitoring is planned (stage 4).
- **Train/serve skew:** trained on DB Timetables snapshots, while live serving will use gtfs.de GTFS-RT with different identifiers and cadence ([ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md)). The model has not been evaluated on live data.
- **One month of data**, before the December 2026 timetable change; seasonal effects (autumn leaves, winter) are not separated.
- **Selection:** observed-label examples over-represent arrivals that DB predicted on time.

## Ethical considerations

No personal data. Forecast errors could mislead passengers about connections if served without intervals; any public service must show uncertainty and credit data sources (CC BY 4.0, CC BY-SA 4.0).
