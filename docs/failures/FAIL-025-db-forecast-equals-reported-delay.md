# FAIL-025: In September and October, DB's forecast one to two hours ahead equals its later reported delay

- **Date:** 2026-12-30
- **Stage:** 1
- **Type:** wrong assumption about data (label circularity, extending [FAIL-002](FAIL-002-final-time-is-not-an-observation.md))
- **Severity:** would have changed a reported conclusion: month comparisons of DB's accuracy, and the reading of EXP-003's 60–120 min result

## Symptom

In [EXP-003](../experiments/EXP-003-does-the-gain-hold.md), DB's MAE at 60–120 min ahead is 0.22 min in September, 0.55 in October and 2.45 in November. The timetable's MAE there barely moves (3.55, 3.65, 3.92). LightGBM beats DB at 60–120 min in November but is slightly worse in September and October.

## How it was detected

Reading the month-by-horizon tables before writing EXP-003 up: a forecast one to two hours ahead with an error of 0.22 minutes is not plausible. A check was then written and committed (`stellwerk check-db-exact`, [CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json)). It takes arrivals at least 3 minutes off the timetable whose train had not left its origin at *t*. In September, DB's forecast 60–120 min ahead equals the delay DB reported later for 90.1 % of the 496,417 such forecasts; in October for 78.2 %; in November for 7.3 %. At 120–240 min the shares are 5.6 %, 4.9 % and 0.5 %.

## Root cause

Not established. For nine in ten delayed trains that have not yet departed, no real-time forecast can know the exact delay two hours ahead. The archive's "actual" arrival for these stops is therefore DB's own earlier forecast carried forward. This is the circularity of FAIL-002 and EXP-001 (DB is exact in the first hour), reaching out to two hours in September and October. **Our label rule can be fooled by construction.** FAIL-002's "observed" flag only requires that a snapshot listed the stop at least 2 minutes after the reported arrival time. Suppose DB never replaces a forecast with a measured time, for example at a station without automatic detection. Then the stale forecast passes the test as soon as a snapshot is taken after it, and more frequent snapshots make that more likely.

Candidates:

- this mechanism, made more frequent by the higher cadence in September and October (3.9 and 3.6 runs a day against 3.0; [DATA_CARD](../DATA_CARD.md));
- a change in how the archive queried DB;
- a change in what DB's API reports as an arrival.

The archive alone cannot tell these apart, so the cause is not established.

## Fix

No data was changed, and EXP-003's pre-registered decision stands as computed. What changes is how results are read:

- month-to-month differences in DB's accuracy are not interpreted as seasonal or as better forecasting;
- EXP-003 reports 60–120 min as mixed and explains why;
- the write-up "How good is DB's own forecast?" builds on November, where the effect is smallest, and shows the other months with this caveat.

## Prevention

- `stellwerk check-db-exact` runs in `make cv` for every month built, and its shares are in a committed results file.
- The data card lists the issue as a known gap.
- Any new month gets the check before its DB accuracy is quoted.
- An independent arrival signal would settle it; the live GTFS-RT archive is one candidate ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md)).
