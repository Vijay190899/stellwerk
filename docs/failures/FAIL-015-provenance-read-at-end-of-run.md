# FAIL-015: Provenance read the git SHA at the end of a run

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** bug (reproducibility)
- **Severity:** would have mislabelled results

## Symptom

`INSPECT-2026-11.json`, `DATASET-2026-11.json` and `EXP-001.json` from one pipeline run all recorded `e56ae33…-dirty`. The code that ran was the clean commit `e56ae33`; a Makefile line had been edited while the pipeline was running.

## How it was detected

Checking the `provenance.git_sha` field of every results file before writing the experiment records.

## Root cause

`provenance()` called `git rev-parse HEAD` and `git status` when the run *finished*. Any edit or commit during a run (EXP-002 takes tens of minutes) would have been attributed to its results: "dirty" for an edit, or a later SHA than the one executed for a commit.

## Fix

`RunStart.now()` captures the SHA and the clock at the start of every run (`stellwerk.tracking`, commit `841638d`); all runners pass it to `provenance()`. Documentation (`docs/`, `*.md`) no longer marks the tree dirty, as it cannot change a result. The affected results were discarded and the pipeline rerun from a clean commit.

## Prevention

`tests/test_infra.py::test_tracking_helpers` checks that the recorded SHA is the one captured at start. The experiment records state the SHA of each results file.
