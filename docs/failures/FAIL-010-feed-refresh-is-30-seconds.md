# FAIL-010: The feed refreshes every 30 s, not every 10 s as advertised

- **Date:** 2026-12-17
- **Stage:** 0
- **Type:** wrong assumption about data (operations)
- **Severity:** cosmetic for results; affects cost and the "every 60 s" design

## Symptom

gtfs.de states the realtime feed is updated every 10 s. In a 50-second smoke test with a 15 s poll interval, three new feeds and two HTTP 304 answers arrived, and header timestamps advanced by exactly 30 s. In the 30-minute run (30 s interval) there were 52 distinct header timestamps in 60 polls.

## How it was detected

The collector logs `feed_ts` on every poll and counts `not_modified` and `unchanged` outcomes.

## Root cause

The publisher's refresh cadence differs from the documentation (or varies over the day). Not under our control.

## Fix

Default poll interval 30 s, with conditional GET so an unchanged feed costs a 304 and no body; minimum 10 s enforced by the CLI.

## Prevention

`stellwerk_collector_polls_total{outcome}` and the run summary's `distinct_feed_timestamps` expose the real cadence; the runbook lists the check. If the publisher speeds up, the interval can be lowered without code changes.
