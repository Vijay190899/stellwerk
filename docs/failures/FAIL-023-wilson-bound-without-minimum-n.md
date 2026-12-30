# FAIL-023: EXP-005's decision rule demanded a confidence bound that a small method could never reach

- **Date:** 2026-12-30
- **Stage:** 2
- **Type:** wrong experiment design (pre-registered decision rule)
- **Severity:** changed a reported decision: the station map was not accepted although no checked mapping of the failing method was wrong

## Symptom

[EXP-005](../experiments/EXP-005-station-mapping.md) required every mapping method with at least 30 checked stations to reach a precision of at least 95 % with a Wilson lower bound of at least 90 %. The name-only method had 32 checked stations, and all 32 were confirmed. Its Wilson interval is [89.3 %, 100 %], so the rule failed it, and with it the whole map ([EXP-005.json](../../results/EXP-005.json), `decision`).

## How it was detected

Reading the decision block of the results file: one condition was false while its precision was 100 %.

## Root cause

For *n* checked cases that are all right, the Wilson lower bound is *n* / (*n* + 1.96²). It stays below 0.90 until *n* = 35. The rule set the bar on the interval but its minimum sample size at 30, below the point where the bar can be reached at all, and it had no outcome for "too few cases to tell". A pre-registered rule must be feasible for every case it applies to; this one was not checked against small *n* before it was published.

## Fix

- EXP-005's verdict stands as pre-registered: **not accepted**. It is not regraded.
- A dated amendment to EXP-005, decided after its result, serves the map without the 32 name-only mappings and repeats the check, with the rule unchanged, on another day (2026-12-18). It is reported next to EXP-005, not instead of it. Name-only mappings return only under a new pre-registered rule with a feasible *n*.
- EXP-006 was amended before it measured anything: every condition on a Wilson bound applies only from 35 checked cases, and below that its outcome is "insufficient evidence", neither pass nor fail ([EXP-006](../experiments/EXP-006-ride-mapping.md), amendment 2).

## Prevention

- Experiment template rule: every condition on an interval states its minimum *n*, chosen so that a perfect result passes, and an "insufficient evidence" outcome below it.
- `tests/test_mapping.py::test_wilson_minimum_n` checks that 35 out of 35 is the smallest perfect result whose lower bound reaches 90 %.
