# FAIL-011: `--duration` overran by one poll interval

- **Date:** 2026-12-17
- **Stage:** 0
- **Type:** bug
- **Severity:** cosmetic

## Symptom

`stellwerk collect --duration 50 --interval 15` ran for 60.2 s.

## How it was detected

The run summary's `wall_s` in the smoke test.

## Root cause

The loop waited a full interval before checking the deadline.

## Fix

The loop waits for the shorter of the remaining interval and the remaining duration, then stops; the 30-minute run then ended at 1,800.0 s.

## Prevention

`tests/test_collector.py::test_run_stops_on_duration_and_writes_summary` and `test_run_stops_on_event`.
