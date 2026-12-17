# FAIL-016: Four documents quoted the fingerprint of a superseded dataset

- **Date:** 2026-12-18
- **Stage:** 1
- **Type:** documentation error (reproducibility)
- **Severity:** would have misled anyone checking a result against its data

## Symptom

EXP-001, EXP-002, the model card and the data card cited the built dataset by a hash beginning d3f50582, from a build that no longer exists. The committed results files record `sha256:2bdc751e…`.

## How it was detected

While adding the data version to the figure subtitles, the fingerprint was read from `results/EXP-002.json` and did not match the documents.

## Root cause

The dataset was rebuilt after the category fix ([FAIL-014](FAIL-014-operator-brand-as-train-type.md)), which changes the `category` column and therefore the file's hash. The documents had been written from the earlier build's output and were not regenerated from the results files.

## Fix

The four documents now quote `sha256:2bdc751e…`, the fingerprint in `DATASET-2026-11.json`, `EXP-001.json` and `EXP-002.json`. No result changed: the numbers were always computed on the current dataset.

## Prevention

`tests/test_docs.py` fails CI if any `sha256:` prefix or full hash quoted in a README or document is not a fingerprint in `results/*.json`. Figures and tables read fingerprints from the results files instead of quoting them.
