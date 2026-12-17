# FAIL-001: Backfill crashed after the first download on a relative output path

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** bug
- **Severity:** would have broken a run

## Symptom

The first `backfill(['2026-11'], Path('data/raw/piebro'))` downloaded `monthly_processed_data/data-2026-11.parquet` and then stopped with `ValueError: '/Users/…/data/raw/piebro/monthly_processed_data/data-2026-11.parquet' is not in the subpath of 'data/raw/piebro'`.

## How it was detected

The first real run (JSON log of run `20261217T215301Z-1b4f4cab`).

## Root cause

`huggingface_hub.hf_hub_download` returns an absolute path even when `local_dir` is relative; `Path.relative_to` does not resolve either side.

## Fix

`backfill` resolves `out_dir` before downloading (`out_dir = out_dir.resolve()`), commit `19fb628`.

## Prevention

`tests/test_infra.py::test_backfill_relative_dir_and_manifest` runs the backfill from a relative directory with a fake downloader that returns absolute paths, like the real one.
