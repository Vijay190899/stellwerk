# FAIL-022: The content digest of one month held 7.8 GB of memory

- **Date:** 2026-12-30
- **Stage:** 2
- **Type:** performance (memory)
- **Severity:** would have broken a run on the shared machine; no number affected

## Symptom

The first golden run (`stellwerk golden --months 2026-09 2026-10 2026-11`) was stopped by hand while digesting October: its process had reached 7.8 GB resident memory, against a budget of 3 GB for this track on a 16 GB machine shared with another job. The DuckDB builds themselves stayed at about 2.3 GB.

## How it was detected

Watching the process's resident memory (`ps`) during the run, as the compute notes require for every long job.

## Root cause

`stellwerk.features.digest` was written and tested on November (923,539 rows). It read the whole Parquet file into Arrow, sorted a full copy of the table, and turned every string column into Python strings to hash them. September and October have 5.9 and 4.0 million rows ([DATASET-2026-09](../../results/DATASET-2026-09.json), [DATASET-2026-10](../../results/DATASET-2026-10.json)), six and four times November, because piebro snapshotted those months more often.

## Fix

- The digest now sorts only the key columns (`t`, `id`), then reads, reorders and hashes one column at a time, and hashes string columns straight from their Arrow offset and data buffers. Its values are unchanged: the golden digests recorded before the change still match.
- A trial run of September with the new digest still peaked at 3.0 GB, because DuckDB and Arrow keep memory they have freed until their process ends. `stellwerk golden` therefore runs every build and every digest in a process of its own, one after the other, and the coordinating process only collects their results.

## Prevention

- The golden results file records the peak memory of the run beside its settings ([GOLDEN-FEATURES.json](../../results/GOLDEN-FEATURES.json)).
- `tests/test_features.py` keeps the digest's definition fixed: the two golden digests recorded before the change must still match.
