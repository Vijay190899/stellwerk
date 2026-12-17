# ADR-0007: Tooling: uv, ruff, strict mypy, pytest, and LightGBM built without OpenMP

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

The repository should install the same way on a laptop, in CI and on a small VPS, without touching global machine configuration. The development machine is an Apple M5 without Homebrew.

## Decision

- **uv** with Python 3.12, a `src/` layout and a committed `uv.lock`; `make setup` runs `uv python install 3.12` and `uv sync --locked`.
- **ruff** for linting and formatting, **mypy --strict** over `src` and `tests`, **pytest** with a coverage floor of 85 % on the package (CI fails below it). Tests use small synthetic fixtures; CI downloads no data.
- **LightGBM built from source without OpenMP** (`[tool.uv] no-binary-package` plus `cmake.define.USE_OPENMP=OFF`). The macOS wheel links Homebrew's `libomp`, which is not installed here and should not be installed globally ([FAIL-005](../failures/FAIL-005-lightgbm-libomp.md)). The build needs only a C++ compiler and takes about 30 s.
- **GitHub Actions** runs `make setup lint test figures` on every push; the figures step fails if `assets/` is stale.
- `make` targets reproduce every result: `setup`, `lint`, `test`, `data`, `dataset`, `eval`, `figures`, `collect`.

## Alternatives considered

- **Poetry or pip-tools.** Rejected: slower, and uv also manages the interpreter.
- **Install libomp globally (Homebrew).** Rejected: global change outside the project; also not reproducible for others.
- **XGBoost or scikit-learn's HistGradientBoosting instead of LightGBM.** Rejected: XGBoost's macOS wheel has the same libomp dependency; the plan names LightGBM, and its quantile objective is used for intervals.
- **Black + flake8 + isort.** Rejected: ruff covers all three.

## Consequences

- Positive: single-threaded LightGBM with `deterministic=True` gives bit-for-bit repeatable models for a fixed seed, which matters for "results JSON reproduces the README".
- Negative: training is single-threaded; EXP-002 trains 11 models and takes tens of minutes instead of a few.
- Negative: CI compiles LightGBM on every cold cache.

## Links

- [pyproject.toml](../../pyproject.toml) · [Makefile](../../Makefile) · [CI workflow](../../.github/workflows/ci.yml)
