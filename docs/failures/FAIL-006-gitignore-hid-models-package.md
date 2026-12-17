# FAIL-006: An ignore rule for model files hid the `stellwerk.models` package

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** CI breakage (caught before push)
- **Severity:** would have broken CI

## Symptom

`git add src/stellwerk/models` printed "The following paths are ignored by one of your .gitignore files: src/stellwerk/models", and the commit went in without the LightGBM and baseline modules.

## How it was detected

Reading the `git add` output while committing.

## Root cause

`.gitignore` contained `models/` (meant for trained model files at the repository root), which matches a directory of that name at any depth.

## Fix

Anchor the rule to the root (`/models/`), commit `5fffb2a`, then commit the package.

## Prevention

CI imports every module in a fresh checkout (`make test`); a missing package fails the run. Ignore rules for artefacts are anchored to the root.
