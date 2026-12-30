# EXP-NNN: <question as a sentence>

- **Date:** YYYY-MM-DD · **Stage:** N · **Status:** planned / done
- **Results:** `results/EXP-NNN.json` · **MLflow:** experiment `stellwerk-EXP-NNN`, run IDs …
- **Reproduce:** `make …`

## Question

## Hypothesis

What we expect and what would change our mind.

## Decision rule

Fixed before the run. Every condition on a confidence interval states its minimum *n*, chosen so that a perfect result can pass (a Wilson lower bound of 90 % needs at least 35 cases), and has an "insufficient evidence" outcome below it ([FAIL-023](../failures/FAIL-023-wilson-bound-without-minimum-n.md)).

## Setup

- Data: source, revision, months, dataset fingerprint, rows and rides per split
- Split and leakage rules: link to EVAL_PROTOCOL sections
- Models and seeds
- Hardware and wall time (from the results JSON)
- Command

## Results

Tables with n, 95 % CIs (method), seeds. Worst slices first.

## Analysis

## Failure slices

Where the model or baseline is worst, and why.

## What this does not show

## Decision

What we do next because of this result.
