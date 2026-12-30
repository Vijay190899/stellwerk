"""Golden test: the feature module rebuilds each month's dataset bit for bit (ADR-0012).

For every month the dataset is rebuilt with the code checked out now, at a bounded memory
budget, and compared with the reference: the build of the same month by the code on ``main``
before the feature module existed. The reference is identified twice:

* by the file fingerprint that ``main`` recorded in ``results/DATASET-<month>.json``;
* by the content digest (:mod:`stellwerk.features.digest`) of a reference file built from
  ``main``, if one is given. The content digest survives Parquet writer changes; the
  fingerprint is the stronger check while the writer is unchanged.
"""

from __future__ import annotations

import json
import multiprocessing
import resource
import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from stellwerk.dataset.pipeline import split_for
from stellwerk.dataset.snapshots import build
from stellwerk.errors import ConfigurationError
from stellwerk.features.digest import parquet_digest
from stellwerk.history.tables import connect, stage
from stellwerk.tracking import RunStart, file_fingerprint, provenance, write_results


def peak_rss_mb(who: int = resource.RUSAGE_SELF) -> float:
    """Peak resident memory in MiB of this process, or of its largest finished child.

    ``ru_maxrss`` is in bytes on macOS and in KiB on Linux.
    """
    peak = resource.getrusage(who).ru_maxrss
    return round(peak / 2**20 if sys.platform == "darwin" else peak / 2**10, 1)


def build_month(
    raw_dir: Path, month: str, work_dir: Path, memory_limit: str, threads: int
) -> tuple[Path, dict[str, int]]:
    """Build one month into ``work_dir`` exactly as ``stellwerk build-dataset`` would."""
    db = work_dir / f"golden-{month}.duckdb"
    db.unlink(missing_ok=True)
    con = connect(db, memory_limit=memory_limit, threads=threads)
    try:
        stage(con, raw_dir, [month])
        out = work_dir / f"snapshots-{month}.parquet"
        report = build(con, out, split_for([month]))
    finally:
        con.close()
        db.unlink(missing_ok=True)
    return out, report.counts


def _digest(path: Path) -> dict[str, Any]:
    return {"fingerprint": file_fingerprint(path), "digest": parquet_digest(path)}


def _isolated[T](fn: Callable[..., T], *args: Any) -> T:
    """Run ``fn(*args)`` in a fresh process and return its result."""
    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as p:
        return p.submit(fn, *args).result()


def _reference(results_dir: Path, month: str) -> dict[str, Any]:
    path = results_dir / f"DATASET-{month}.json"
    if not path.exists():
        raise ConfigurationError(f"no reference build record {path}")
    data = json.loads(path.read_text())
    return {
        "record": path.name,
        "fingerprint": data["output"]["fingerprint"],
        "git_sha": data["provenance"]["git_sha"],
        "rows": data["counts"]["after_embargo"],
    }


def run(
    months: list[str],
    raw_dir: Path,
    work_dir: Path,
    results_dir: Path,
    reference_dir: Path | None,
    out: Path,
    command: str,
    memory_limit: str = "1500MB",
    threads: int = 2,
) -> dict[str, Any]:
    """Rebuild ``months``, compare with the references and write the results JSON to ``out``."""
    run_start = RunStart.now()
    work_dir.mkdir(parents=True, exist_ok=True)
    entries: dict[str, Any] = {}
    for month in months:
        ref = _reference(results_dir, month)
        # Builds and digests each run in a process of their own, so the memory one step holds
        # is returned before the next starts (FAIL-022).
        path, counts = _isolated(build_month, raw_dir, month, work_dir, memory_limit, threads)
        cand = _isolated(_digest, path)
        entry: dict[str, Any] = {
            "reference": ref,
            "candidate": {
                "fingerprint": cand["fingerprint"],
                "content_digest": cand["digest"].digest,
                "rows": cand["digest"].rows,
                "counts": counts,
            },
        }
        ref_file = reference_dir / f"snapshots-{month}.parquet" if reference_dir else None
        if ref_file is not None and ref_file.exists():
            ref_digest = _isolated(_digest, ref_file)
            entry["reference"]["file_fingerprint_checked"] = ref_digest["fingerprint"]
            entry["reference"]["content_digest"] = ref_digest["digest"].digest
            entry["differing_columns"] = ref_digest["digest"].differing_columns(cand["digest"])
        entry["fingerprint_identical"] = entry["candidate"]["fingerprint"] == ref["fingerprint"]
        ref_content = entry["reference"].get("content_digest")
        # Without a reference file only the recorded fingerprint can be compared.
        entry["content_identical"] = (
            None if ref_content is None else ref_content == cand["digest"].digest
        )
        entries[month] = entry
    payload = {
        "question": "Does the source-neutral feature module rebuild every month bit for bit?",
        "months": entries,
        "identical": all(
            e["fingerprint_identical"] and e["content_identical"] is not False
            for e in entries.values()
        ),
        "settings": {"duckdb_memory_limit": memory_limit, "duckdb_threads": threads},
        "peak_rss_mb": {
            "coordinator": peak_rss_mb(),
            "largest_step": peak_rss_mb(resource.RUSAGE_CHILDREN),
        },
        "provenance": provenance(
            command, 0, {m: e["candidate"]["fingerprint"] for m, e in entries.items()}, run_start
        ),
    }
    write_results(out, payload)
    return payload
