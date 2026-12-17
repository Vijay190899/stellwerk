"""Helpers shared by the experiment runners."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from stellwerk.errors import ConfigurationError
from stellwerk.tracking import file_fingerprint


@dataclass(frozen=True)
class DatasetHandle:
    """A built snapshot dataset plus the metadata needed to cite it."""

    path: Path
    fingerprint: str
    build_report: dict[str, Any]

    @classmethod
    def open(cls, path: Path) -> DatasetHandle:
        if not path.exists():
            raise ConfigurationError(f"dataset {path} not found (run `make dataset`)")
        report_path = path.with_suffix(".report.json")
        report = json.loads(report_path.read_text()) if report_path.exists() else {}
        return cls(path=path, fingerprint=file_fingerprint(path), build_report=report)

    def load(self, split: str | None = None) -> pl.DataFrame:
        lf = pl.scan_parquet(self.path)
        if split is not None:
            lf = lf.filter(pl.col("split") == split)
        return lf.collect()


def headline(result: dict[str, Any], model: str, metric: str = "mae") -> dict[str, float]:
    """Pull ``{value, lo, hi}`` for one model/metric from an :func:`evaluate` result."""
    m: dict[str, float] = result["overall"]["metrics"][model][metric]
    return m
