"""Provenance, results JSON and MLflow logging (ADR-0008).

Every experiment writes ``results/EXP-xxx.json`` (committed) with the git SHA, data
fingerprints, seeds, hardware, wall time and the exact command, and mirrors params, metrics and
artefacts to a local MLflow store (``sqlite:///mlflow.db``, not committed). The JSON file is the
source of truth for every number in the README and the experiment records.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_TRACKING_URI = "sqlite:///mlflow.db"
_PACKAGES = ("duckdb", "polars", "numpy", "lightgbm", "pyarrow", "mlflow-skinny")


def git_sha(repo: Path = Path()) -> str:
    """Return ``HEAD`` with a ``-dirty`` suffix if the work tree has uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
        ).stdout.strip()
        # Generated outputs (results, figures) and documentation do not make the code dirty.
        dirty = subprocess.run(
            [
                "git",
                "status",
                "--porcelain",
                "--untracked-files=no",
                "--",
                ".",
                ":(exclude)results",
                ":(exclude)assets",
                ":(exclude)docs",
                ":(exclude)*.md",
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{sha}-dirty" if dirty else sha


def file_fingerprint(path: Path, chunk: int = 1 << 20) -> str:
    """SHA-256 of a file, prefixed with ``sha256:``."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return f"sha256:{digest.hexdigest()}"


def hardware() -> dict[str, Any]:
    """Machine description recorded with every result."""
    info: dict[str, Any] = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "python": sys.version.split()[0],
    }
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string", "hw.memsize"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.split("\n")
            info["cpu"] = out[0].strip()
            info["memory_gb"] = round(int(out[1]) / 2**30, 1)
    except (OSError, subprocess.CalledProcessError, ValueError, IndexError):
        pass
    return info


def package_versions() -> dict[str, str]:
    versions = {}
    for pkg in _PACKAGES:
        try:
            versions[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            versions[pkg] = "not installed"
    return versions


@dataclass(frozen=True)
class RunStart:
    """Code version and clock captured when a run *starts* (FAIL-015).

    Reading the git SHA at the end of a long run would attribute the result to whatever was
    committed or edited while it ran.
    """

    git_sha: str
    t0: float

    @classmethod
    def now(cls) -> RunStart:
        return cls(git_sha=git_sha(), t0=time.monotonic())

    def elapsed(self) -> float:
        return time.monotonic() - self.t0


def provenance(command: str, seed: int, data: Mapping[str, str], run: RunStart) -> dict[str, Any]:
    """Bundle everything needed to reproduce or audit a result."""
    return {
        "command": command,
        "git_sha": run.git_sha,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": seed,
        "data": dict(data),
        "hardware": hardware(),
        "packages": package_versions(),
        "wall_time_s": round(run.elapsed(), 1),
    }


def _rounded(obj: Any, digits: int) -> Any:
    if isinstance(obj, float):
        return round(obj, digits)
    if isinstance(obj, Mapping):
        return {k: _rounded(v, digits) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_rounded(v, digits) for v in obj]
    return obj


def write_results(path: Path, payload: Mapping[str, Any], digits: int = 4) -> Path:
    """Write a results JSON (floats rounded to ``digits``) with a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_rounded(payload, digits), indent=1, default=str) + "\n")
    return path


def log_mlflow(
    experiment: str,
    run_name: str,
    params: Mapping[str, Any],
    metrics: Mapping[str, float],
    tags: Mapping[str, str],
    artifacts: list[Path] | None = None,
    tracking_uri: str = DEFAULT_TRACKING_URI,
) -> str:
    """Log one run to MLflow and return its run id."""
    import mlflow

    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params({k: str(v)[:500] for k, v in params.items()})
        mlflow.log_metrics({k: float(v) for k, v in metrics.items()})
        mlflow.set_tags(dict(tags))
        for art in artifacts or []:
            mlflow.log_artifact(str(art))
        run_id: str = run.info.run_id
    log.info("mlflow run logged", extra={"experiment": experiment, "mlflow_run_id": run_id})
    return run_id
