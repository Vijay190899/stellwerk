# FAIL-005: LightGBM wheel could not load on macOS (missing libomp)

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** environment
- **Severity:** would have broken a run

## Symptom

The first EXP-002 run failed on import: `OSError: dlopen(…/lightgbm/lib/lib_lightgbm.dylib): Library not loaded: @rpath/libomp.dylib`, having searched `/opt/homebrew/opt/libomp/lib` and `/opt/local/lib/libomp`.

## How it was detected

First run of `stellwerk exp002`.

## Root cause

LightGBM's macOS arm64 wheel links OpenMP from Homebrew. The machine has no Homebrew, and the project rules forbid global installs. scikit-learn's bundled `libomp.dylib` has a different install name, so it cannot stand in without patching binaries.

## Fix

Build LightGBM from source without OpenMP through uv (`no-binary-package = ["lightgbm"]`, `cmake.define.USE_OPENMP = "OFF"` in `pyproject.toml`), commit `de1090f`. The build takes about 30 s and needs only a C++ compiler; CI on Ubuntu builds the same way. Training became single-threaded, so `num_threads` was replaced by `deterministic=True`.

## Prevention

The build setting is in the lockfile-backed project config, so `make setup` reproduces it everywhere; CI imports and trains LightGBM in `tests/test_models_and_experiments.py`. Decision recorded in [ADR-0007](../adr/0007-tooling.md).
