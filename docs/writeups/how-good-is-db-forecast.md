# How good is Deutsche Bahn's own forecast?

*Stellwerk write-up for stage 1 · 30 December 2026 · Deutsch: [Wie gut ist die Prognose der DB?](wie-gut-ist-die-db-prognose.md)*

**The short answer: within the first hour DB's forecast is almost exact. Two to four hours ahead it is off by almost five minutes, barely better than the timetable, and it is consistently too optimistic.**

Every running train in Germany has a predicted arrival time, shown in DB's apps and on platform displays. Passengers plan their connections with it, and the people running buses, trams and onward trains react to it. How close those predictions come to what then happens is not published. This note measures it, using 923,539 forecasts that DB made in November 2026 for trains that had not yet arrived. Each is compared with the arrival DB reported afterwards. September and October are added as a check.

## In short

- **On average DB's forecast was off by 1.90 minutes** (95 % interval 1.86–1.94) in November 2026. Assuming no delay at all would be off by 4.67 minutes; carrying the last known delay forward, by 3.86.
- **The horizon decides almost everything.** In the first hour DB is nearly exact, partly because its forecast and its reported arrival come from the same system. Two to four hours ahead it is off by 4.76 minutes, only 0.59 better than the timetable.
- **DB forecasts running trains, not future ones.** For trains already on their way the error is 0.95 minutes. For trains that have not yet left their first station it is 2.43, against 3.40 for the timetable.
- **Long-distance trains are the weak spot, and DB is consistently optimistic.** ICE 6.44 and IC 7.05 minutes against 0.89 for the S-Bahn. The worst stations are Frankfurt Airport long-distance (7.40), Dortmund (6.72) and Fulda (6.58). In all 40 slices reported for November, DB expects trains earlier than they arrive.
- **The error is partly systematic, and a model can correct some of it, but only with DB's help.** A model that corrects DB's forecast beat it in each of nine test weeks from September to November, by 0.14–0.15 minutes a month, all of it from horizons beyond one hour. Without DB's forecast as an input, the same model is far worse than DB.

## Why measure it

A delay forecast is only useful if one knows how far to trust it. A forecast that is exact ten minutes ahead but no better than the timetable two hours ahead calls for different decisions than one that degrades slowly. This applies to a passenger choosing between two connections and to a dispatcher deciding whether a connection should wait. It also gives anyone building a better forecast a fair baseline: the operator's own forecast, on the same stops at the same moments, instead of a straw man.

## How it was measured

**The data.** Deutsche Bahn publishes its timetable and live changes through the Timetables API. The open archive [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data) (CC BY 4.0) queries this API three to four times a day and keeps every answer; since November 2025 it covers all stations. One answer is a snapshot. For every train due at a station in the next hours it holds the planned time and DB's current predicted time.

**A forecast.** At snapshot time *t*, for a stop the train has not reached yet, DB's predicted arrival minus the planned arrival is DB's forecast of the delay. The horizon is how far ahead of the planned arrival the forecast was made, from overdue trains to four hours ahead.

**The truth, and a trap.** The archive's "final" arrival time looks like the observed arrival. For most stops it is not. It is simply the last value DB reported, and if no snapshot was taken after the train arrived, that value is DB's last forecast. Scoring DB against it would score DB against itself ([FAIL-002](../failures/FAIL-002-final-time-is-not-an-observation.md)). A forecast is therefore scored only if a later snapshot saw the train arrive. Even then the "actual" is the time DB reported, not an independent measurement.

<p align="center"><img src="../../assets/data-label-funnel.svg" alt="Only a third of November's forecasts can be scored against an observed arrival: of 3,242,541 pending forecasts, 1,013,879 (31.3 %) had a snapshot after the arrival" width="100%"></p>

**Two simple rules for comparison.** The *timetable* rule predicts no delay. *Persistence* carries forward the delay last observed at a stop the train has already left. With snapshots hours apart, that observation can be stale.

**Uncertainty.** Ranges in square brackets are 95 % intervals from 1,000 bootstrap resamples of whole train rides, because forecasts for the same train are not independent ([evaluation protocol](../EVAL_PROTOCOL.md)).

## What we found

### 1. Under two minutes on average, less than half the error of the simple rules

November 2026, 923,539 forecasts from 119,261 train rides ([EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md)):

| Predictor | Mean absolute error (min) | Within ±2 min | Within ±5 min |
|---|---|---|---|
| Timetable (no delay) | 4.67 [4.60, 4.75] | 65.0 % | 79.6 % |
| Persistence (last observed delay) | 3.86 [3.79, 3.92] | 68.8 % | 83.1 % |
| **DB's forecast** | **1.90 [1.86, 1.94]** | **84.2 %** | **91.3 %** |

Most of the gap to the simple rules comes from trains that are already moving: DB knows where they are, and the archive's last observation may be hours old.

### 2. The horizon decides

| Horizon (planned arrival minus forecast time) | Forecasts | DB's error (min) | Timetable's error (min) | DB within ±2 min |
|---|---|---|---|---|
| Overdue (planned time already passed) | 35,176 | 0.32 [0.24, 0.40] | 22.05 | 99.0 % |
| 0–15 min | 131,608 | 0.05 [0.03, 0.06] | 3.45 | 99.8 % |
| 15–30 min | 122,299 | 0.06 [0.05, 0.07] | 3.26 | 99.7 % |
| 30–60 min | 180,334 | 0.28 [0.25, 0.30] | 3.09 | 98.0 % |
| 60–120 min | 208,372 | 2.45 [2.38, 2.51] | 3.92 | 76.9 % |
| 120–240 min | 245,750 | 4.76 [4.65, 4.88] | 5.35 | 62.2 % |

Within the first hour DB is close to exact. That part flatters DB. At such short horizons its forecast and its reported arrival come from the same system, and at stations without automatic train detection the reported arrival can be the last forecast. Beyond an hour the forecast shows its real skill: 2.45 minutes at one to two hours, 4.76 at two to four, where the timetable alone scores 5.35. Far ahead, DB mostly forecasts "on time" unless a train is already late.

### 3. DB extrapolates running trains

| State of the train at forecast time | Forecasts | DB's error (min) | Timetable's error (min) |
|---|---|---|---|
| Already on its way | 328,594 | 0.95 [0.90, 1.00] | 6.99 |
| Not yet departed from its first station | 594,945 | 2.43 [2.37, 2.48] | 3.40 |

For a train that has not started, DB's forecast is barely better than the timetable. Its strength is propagating a delay that already exists.

### 4. Long-distance trains and their hubs are the weak spot, and DB is always optimistic

| Train category | Forecasts | DB's error (min) | DB's bias (min) |
|---|---|---|---|
| IC | 6,443 | 7.05 [6.18, 7.94] | −6.42 |
| ICE | 30,399 | 6.44 [6.13, 6.76] | −5.56 |
| EC | 1,075 | 6.43 [5.26, 7.60] | −5.26 |
| RE | 189,741 | 2.86 [2.75, 2.98] | −2.60 |
| RB | 300,711 | 1.82 [1.75, 1.89] | −1.69 |
| S-Bahn | 378,601 | 0.89 [0.84, 0.93] | −0.77 |

The stations where DB's forecast is worst are long-distance hubs on busy corridors:

- Frankfurt Airport long-distance station, 7.40 minutes;
- Dortmund, 6.72;
- Fulda, 6.58;
- Duisburg, 6.33;
- Hannover, 5.98.

<p align="center"><img src="../../assets/results-exp001-slices.svg" alt="DB's forecast is worst for long-distance trains and at their hubs: IC 7.05, ICE 6.44 and Frankfurt Flughafen Fernbahnhof 7.40 minutes MAE against 1.90 for all forecasts" width="100%"></p>

A negative bias means the forecast expects the train earlier than it arrives. It is negative in all 40 slices reported for November: by horizon, train category, station and day type.

### 5. Disrupted days

On the eight most disrupted days of November, DB's error rises from 1.80 [1.76, 1.84] to 2.32 [2.19, 2.45] minutes. These are the quarter of days with the highest share of arrivals six minutes or more late. Its lead over the simple rules holds on those days.

### 6. September and October: a warning rather than a comparison

The same measurement on September and October gives a much lower error: 1.23 [1.21, 1.24] and 1.32 [1.31, 1.34] minutes, against 1.90 in November ([EXP-003](../experiments/EXP-003-does-the-gain-hold.md)). It is tempting to read this as an autumn effect. The data does not allow that. A check of the archive ([CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json)) takes trains that ended up at least three minutes late but had not even left their first station when the forecast was made, one to two hours ahead. In September DB's forecast equals the delay it reported later for 90.1 % of them, in October for 78.2 %, in November for 7.3 %. No forecast can know that. In those months the archive's "actual" arrival is mostly DB's own forecast carried forward, out to two hours. That makes DB look better than it is ([FAIL-025](../failures/FAIL-025-db-forecast-equals-reported-delay.md)). The archive was also queried more often in those months, 3.9 and 3.6 times a day against 3.0.

What does hold in all three months:

- DB is near-exact in the first hour and weakest two to four hours ahead (3.02, 3.14 and 4.76 minutes);
- long-distance trains are hardest;
- DB's bias is negative in all 51 month-level slices and in every month overall.

### 7. The error is partly systematic: can it be corrected?

DB's optimism is consistent enough for a model to learn it. A gradient-boosted model (LightGBM) that takes DB's forecast and corrects it was tested week by week from September to November; each week was predicted by a model trained only on earlier weeks ([EXP-003](../experiments/EXP-003-does-the-gain-hold.md)).

- **It beat DB's forecast in all nine test weeks**, by 0.14 minutes in September and October and 0.15 in November, mostly by correcting the optimism. In November the bias moved from −1.72 to −1.13 minutes.
- **The gain comes entirely from long horizons.** Two to four hours ahead the model lowers the error by 0.39–0.59 minutes in every month. Within the first hour it is slightly worse than DB in every month. Between one and two hours it helps in November only.

<p align="center"><img src="../../assets/results-exp003-weeks.svg" alt="LightGBM beats DB's forecast in all nine test weeks from September to November: the paired MAE difference is −0.14 in September and October and −0.15 in November" width="100%"></p>

Without DB's forecast as an input, the same model is far worse than DB: 3.15–3.38 minutes against DB's 1.18–1.91 in the same weeks ([EXP-004](../experiments/EXP-004-without-db-forecast.md)). It still beats carrying the last delay forward by about half a minute. But it achieves only about a fifth (21.6 % [21.4, 21.9]) of what the model with DB's forecast gains over that rule. DB's forecast carries information the archive cannot rebuild, above all where each train is now. Only two to four hours ahead in November did the model without DB beat DB, by 0.24 minutes.

So DB's forecast is the right starting point, and its long-range optimism is the clearest place to improve it.

## What this does not show

- **An independent measurement of punctuality.** The "actual" arrival is the time DB reported, seen in a later snapshot. Where a station has no automatic train detection, that time can itself be an estimate. This flatters DB most in the first hour, and in September and October up to two hours ahead (section 6).
- **Every forecast DB made.** Only forecasts whose arrival a later snapshot saw are scored: 31 % of candidates in November, 69 % in October and 80 % in September. A reweighting check on November moved DB's error from 1.90 to 1.88 minutes ([EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md)), but it corrects only for horizon and DB's predicted delay.
- **Seasonal effects.** The three months differ in season, in how often the archive queried DB and in how often the "actual" is DB's own forecast. A difference between months can come from any of these.
- **Winter or the new timetable.** All data is from before the timetable change of 13/14 December 2026.
- **What passengers saw.** This note measures the values the API returned, not what apps or displays showed.
- **Cancellations.** Cancelled arrivals are excluded.
- **Exact intervals.** Trains on the same day share weather and disruptions, and resampling whole rides treats days as independent. The intervals are therefore somewhat too narrow.
- **The clock change.** On 25 October the clocks went back. Timestamps are local time, so 268 October forecasts whose horizon or arrival falls into the repeated hour carry an error of up to 60 minutes. They are left in.

## Sources and reproduction

- **Data:** [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data) at revision `c1d8050d…`, data by Deutsche Bahn AG under CC BY 4.0. Fingerprints are in the [data card](../DATA_CARD.md).
- **Numbers:**
  - [EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md) ([results](../../results/EXP-001.json)): November.
  - [EXP-003](../experiments/EXP-003-does-the-gain-hold.md) ([results](../../results/EXP-003.json)): September and October, and the weekly comparison.
  - [EXP-004](../experiments/EXP-004-without-db-forecast.md) ([results](../../results/EXP-004.json)): the model without DB's forecast.
  - [CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json): the exactness check.
  - Every results file names the code version, data fingerprint, hardware and command that produced it.
- **To reproduce:** `make setup data dataset eval` for November, then `make cv-data cv` for September to November.
