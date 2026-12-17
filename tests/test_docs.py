"""Documents may only quote fingerprints that exist in the committed results (FAIL-016)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
HEX = re.compile(r"[0-9a-f]{64}")
QUOTED = re.compile(r"sha256:([0-9a-f]{8,})|`([0-9a-f]{64})`")


def _strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for k, v in obj.items() for s in (*_strings(k), *_strings(v))]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def known_fingerprints(results: Path) -> set[str]:
    found: set[str] = set()
    for path in results.glob("*.json"):
        for s in _strings(json.loads(path.read_text())):
            found.update(HEX.findall(s))
    return found


def quoted_fingerprints(paths: list[Path]) -> list[tuple[str, str]]:
    out = []
    for path in paths:
        for m in QUOTED.finditer(path.read_text()):
            out.append((str(path.relative_to(ROOT)), m.group(1) or m.group(2)))
    return out


@pytest.mark.skipif(not (ROOT / "results").exists(), reason="no committed results")
def test_quoted_fingerprints_exist_in_results() -> None:
    known = known_fingerprints(ROOT / "results")
    docs = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
    quoted = quoted_fingerprints(docs)
    assert quoted, "expected at least one quoted fingerprint"
    stale = [(f, h) for f, h in quoted if not any(k.startswith(h) for k in known)]
    assert not stale, f"fingerprints not in results/*.json: {stale}"


def test_quoted_pattern_matches_prefix_and_full_forms(tmp_path: Path) -> None:
    doc = tmp_path / "x.md"
    doc.write_text("dataset `sha256:2bdc751e…` and `" + "a" * 64 + "`")
    found = {h for _, h in QUOTED.findall(doc.read_text())} | {
        h for h, _ in QUOTED.findall(doc.read_text())
    }
    assert {"2bdc751e", "a" * 64} <= found
