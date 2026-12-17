"""The README figure renders deterministically from a results file."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from stellwerk.reporting import figures
from stellwerk.tracking import write_results


def _metric(v: float) -> dict[str, dict[str, float]]:
    return {"mae": {"value": v, "lo": v - 0.1, "hi": v + 0.2}}


def fake_results(tmp_path: Path) -> Path:
    slices = [
        {
            "slice": "horizon_bucket",
            "value": b,
            "n_rows": 1000 + i,
            "n_rides": 100,
            "metrics": {
                s.key: _metric(30.0 if b == "overdue" else 1.0 + i + j)
                for j, s in enumerate(figures.SERIES)
            },
        }
        for i, b in enumerate(("0-15", "60-120", "overdue"))
    ]
    slices.append({"slice": "category", "value": "RE", "n_rows": 1, "n_rides": 1, "metrics": None})
    payload = {"test_weeks": {"overall": {"n_rows": 3003, "n_rides": 100}, "slices": slices}}
    write_results(tmp_path / "EXP-002.json", payload)
    return tmp_path


def test_render_is_valid_deterministic_svg(tmp_path: Path) -> None:
    results = fake_results(tmp_path / "results")
    first = figures.render(results, tmp_path / "a")
    second = figures.render(results, tmp_path / "b")
    assert [p.name for p in first] == ["results-exp002-horizon.svg"]
    assert first[0].read_text() == second[0].read_text()
    root = ET.fromstring(first[0].read_text())
    assert root.get("role") == "img"
    text = first[0].read_text()
    assert "Deutsche Bahn forecast" in text and "overdue" in text and "n = 3,003" in text
    assert text.index("overdue") < text.index("0–15 min")  # fixed bucket order
    assert "↑ 30.0" in text  # off-scale overdue values are clipped and labelled


def test_render_skips_missing_results_and_cli(tmp_path: Path) -> None:
    assert figures.render(tmp_path, tmp_path / "out") == []
    results = fake_results(tmp_path / "r")
    assert figures.main(["--results", str(results), "--out", str(tmp_path / "o")]) == 0


def test_nice_step() -> None:
    assert figures._nice_step(0) == 1.0
    assert figures._nice_step(1.2) == 2.0
    assert figures._nice_step(0.9) == 1.0
    assert figures._nice_step(6.0) == 10.0


def test_nice_max() -> None:
    assert figures._nice_max(0) == 1.0
    assert figures._nice_max(4.3) == 5
    assert figures._nice_max(5.9) == 6
    assert figures._nice_max(11) == 15
    assert figures._nice_max(95) == 100


def test_write_results_rounds_floats(tmp_path: Path) -> None:
    path = write_results(tmp_path / "x.json", {"a": [1.234567, (2.0,)], "b": {"c": 1 / 3}})
    assert json.loads(path.read_text()) == {"a": [1.2346, [2.0]], "b": {"c": 0.3333}}
