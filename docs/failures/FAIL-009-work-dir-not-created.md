# FAIL-009: Pipeline failed on a fresh checkout because the work directory did not exist

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** bug
- **Severity:** would have broken a run

## Symptom

`IOException: Cannot open file ".../work/stellwerk.duckdb": No such file or directory` in `test_pipeline_writes_reports`.

## How it was detected

The end-to-end pipeline test, which runs in an empty temporary directory.

## Root cause

`connect()` assumed `data/work/` existed, which was true only on the development machine.

## Fix

`connect()` creates the parent directory of the database file.

## Prevention

`tests/test_dataset.py::test_pipeline_writes_reports` runs `inspect` and `build-dataset` from scratch on every CI run.
