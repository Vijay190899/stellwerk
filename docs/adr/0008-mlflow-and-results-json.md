# ADR-0008: Experiment tracking: committed results JSON plus a local MLflow store

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Every number in the README must come from a run executed for this repository and carry the command that reproduces it. Results must survive without any server, and a reviewer cloning the repository should see them. At the same time, stage 4 needs a model registry, which MLflow provides.

## Decision

Each experiment writes `results/EXP-xxx.json` (committed, floats rounded to four decimals) containing the full metric tables with CIs and a provenance block: command, git SHA (with `-dirty` if source files were modified; generated outputs are ignored), data fingerprints (SHA-256 of the built dataset and of each downloaded file), seeds, hardware, package versions and wall time. The same params, metrics and tags (git SHA, data fingerprint) and the JSON as artefact are logged to MLflow with a local SQLite backend (`sqlite:///mlflow.db`, gitignored). Experiment records cite both the JSON path and the MLflow run IDs. The README figure is rendered from the JSON by `make figures`.

## Alternatives considered

- **MLflow only.** Rejected: the SQLite file is not committed, so results would be invisible on GitHub and lost with the machine.
- **Weights & Biases.** Rejected: hosted account, and results would live outside the repository.
- **DVC metrics.** Considered: overlaps with the JSON approach; may be added for data versioning later.
- **CSV tables.** Rejected: nested slices with CIs and provenance fit JSON better; tables in docs are generated from the JSON.

## Consequences

- Positive: results are reviewable in a pull request, diffable, and reproducible from a command. MLflow gives a UI and the registry path for stage 4.
- Negative: two places to keep in sync; the JSON is the source of truth, MLflow a mirror.
- Negative: `mlflow-skinny` needs SQLAlchemy and Alembic explicitly for the SQLite store.

## Links

- Code: `stellwerk.tracking` · [results index](../results/README.md)
