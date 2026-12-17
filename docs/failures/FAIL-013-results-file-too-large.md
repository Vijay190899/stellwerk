# FAIL-013: The first results file was 508 KB

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** performance (repository hygiene)
- **Severity:** cosmetic

## Symptom

`results/EXP-001.json` was 508 KB: every slice was stored twice (nested and as a flat table) with 16-digit floats and two-space indentation.

## How it was detected

`ls -la results/` before the first results commit; the brief asks for small committed summaries.

## Root cause

A flat table for documents was added to the payload instead of being derived from it.

## Fix

The flat table is computed on demand (`stellwerk.evaluation.report.flat_rows`), floats are rounded to four decimals in `write_results`, and indentation is one space.

## Prevention

`tests/test_figures.py::test_write_results_rounds_floats`.
