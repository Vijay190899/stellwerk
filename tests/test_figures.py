"""Figure quality checks: every figure, rendered from a fixture and from the committed results.

Checks (docs/results/README.md, "House style"):
1. the SVG parses, has <title> and <desc>, and a background rect covers the viewBox;
2. no two text boxes overlap and every text box lies inside the viewBox minus 8 px
   (width from Helvetica/Arial advance widths + 5 %, + 8 % more for bold; height 1.2 × size);
3. every font size is at least 12;
4. fill and stroke colours come from the declared palette;
5. two renders are byte-identical.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from stellwerk.reporting import figures
from stellwerk.tracking import write_results

NS = "{http://www.w3.org/2000/svg}"
REPO_RESULTS = Path(__file__).resolve().parents[1] / "results"


# --------------------------------------------------------------------------- fixture


def _m(v: float, half: float = 0.1) -> dict[str, float]:
    return {"value": v, "lo": v - half, "hi": v + half}


def _metric_block(base: float) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for i, key in enumerate(("schedule", "persistence", "db_forecast", "lightgbm_seed0")):
        out[key] = {"mae": _m(base + i * 0.5), "rmse": _m(base * 2)}
    out["lightgbm_seed0 - db_forecast"] = {"mae": _m(-0.2 + base / 50, 0.05)}
    return out


def fixture_results(root: Path) -> Path:
    """Small results files with every field the figures read, including awkward cases:
    an off-scale overdue bucket, CIs narrower than the marker, a long hub name."""
    prov = {"provenance": {"git_sha": "abc1234def"}}
    hz = []
    for i, b in enumerate(figures.BUCKETS):
        block = _metric_block(1.0 + i)
        if b == "overdue":
            block["schedule"]["mae"] = _m(25.0, 0.5)
            block["persistence"]["mae"] = _m(12.0, 0.5)
        if b == "0-15":
            block["db_forecast"]["mae"] = _m(0.05, 0.01)  # narrower than the marker
        hz.append(
            {
                "slice": "horizon_bucket",
                "value": b,
                "n_rows": 1000 + i,
                "n_rides": 100 + i,
                "metrics": block,
            }
        )
    cats = [
        {
            "slice": "category",
            "value": c,
            "n_rows": 500,
            "n_rides": 50,
            "metrics": _metric_block(2.0 + j),
        }
        for j, c in enumerate(("ICE", "IC", "RE", "S"))
    ]
    hubs = [
        {
            "slice": "hub",
            "value": name,
            "n_rows": 200,
            "n_rides": 40,
            "metrics": _metric_block(3.0 + j),
        }
        for j, name in enumerate(("Frankfurt am Main Flughafen Fernbahnhof", "Köln Hbf", "non-hub"))
    ]
    block = {
        "overall": {"n_rows": 12345, "n_rides": 678, "metrics": _metric_block(1.5)},
        "slices": [*hz, *cats, *hubs],
    }
    rows = [
        {"horizon_bucket": b, "n": 100, "coverage": 0.70 + 0.03 * i, "mean_width_min": 1.0 + i}
        for i, b in enumerate(("all", *figures.BUCKETS))
    ]
    dataset = {"path": "data/work/snapshots-2026-11.parquet", "fingerprint": "sha256:" + "0" * 64}
    write_results(root / "EXP-001.json", {"all_weeks": block, "dataset": dataset, **prov})
    write_results(
        root / "EXP-002.json",
        {
            "test_weeks": block,
            "dataset": dataset,
            "intervals_80": {
                "nominal": 0.8,
                "lightgbm_quantile": rows,
                "db_plus_empirical_residual_quantiles": rows,
            },
            "feature_importance_seed0": [
                {"feature": f, "gain_share": 0.3 / (i + 1)}
                for i, f in enumerate(list(figures.FEATURE_LABELS)[:14])
            ],
            **prov,
        },
    )
    counts = {
        "candidates_pending_at_t": 3_000_000,
        "with_label_row": 2_990_000,
        "label_observed": 1_000_000,
        "after_embargo": 900_000,
        "rows_train": 500_000,
        "rows_val": 200_000,
        "rows_test": 200_000,
    }
    split = {
        "start": "2026-11-01",
        "val_start": "2026-11-15",
        "test_start": "2026-11-22",
        "end": "2026-12-01",
    }
    write_results(
        root / "DATASET-2026-11.json",
        {"counts": counts, "split": split, "months": ["2026-11"], **prov},
    )
    write_results(
        root / "INSPECT-2026-11.json",
        {
            "checks": {"label_observed_share_stops_with_pending_forecast": 0.41},
            "provenance": {"git_sha": "fff0000"},
        },
    )
    key = "lightgbm - db_forecast"

    def cv_block(v: float, half: float, rides: int) -> dict[str, Any]:
        return {"n_rows": rides * 9, "n_rides": rides, "metrics": {key: {"mae": _m(v, half)}}}

    weeks = ["2026-09-22", *(f"2026-10-{d:02d}" for d in (1, 8, 15, 22))]
    weeks += [f"2026-11-{d:02d}" for d in (1, 8, 15, 22)]
    write_results(
        root / "EXP-003.json",
        {
            "weeks": {w: f"week {w[-2:]}/{w[5:7]}" for w in weeks},
            "by_month": {
                m: {"overall": cv_block(-0.2 - i / 10, 0.02, 9000)}
                for i, m in enumerate(("2026-09", "2026-10", "2026-11"))
            },
            # The second week's interval is narrower than the marker and must not be drawn.
            "by_week": {
                w: {"overall": cv_block(-0.25 + i / 40, 0.001 if i == 1 else 0.05, 3000)}
                for i, w in enumerate(weeks)
            },
            "pooled_equal_weight": {"overall": {"mae_difference": {key: _m(-0.3, 0.03)}}},
            "pooled_row_weighted": {"result": {"overall": {"n_rows": 123456, "n_rides": 7890}}},
            **prov,
        },
    )
    return root


# --------------------------------------------------------------------------- checks


def text_boxes(root: ET.Element) -> list[tuple[str, float, float, float, float]]:
    boxes = []
    for t in root.iter(f"{NS}text"):
        s = "".join(t.itertext())
        size = float(t.get("font-size", "0"))
        bold = t.get("font-weight") in ("700", "bold")
        # Advance widths of the fallback fonts (Helvetica/Arial) plus a 5 % margin, 8 % more
        # for bold. The rough len x size x 0.56 rule over-estimates long labels by about 15 %
        # and would forbid the exact 28 px legend gap.
        w = figures.measure(s, size) * 1.05 * (1.08 if bold else 1.0)
        x, y = float(t.get("x", "0")), float(t.get("y", "0"))
        anchor = t.get("text-anchor", "start")
        x0 = x - w if anchor == "end" else x - w / 2 if anchor == "middle" else x
        boxes.append((s, x0, y - 0.95 * size, x0 + w, y + 0.25 * size))
    return boxes


def check_svg(svg: str, name: str) -> None:
    root = ET.fromstring(svg)
    assert root.get("role") == "img", name
    assert root.find(f"{NS}title") is not None and root.find(f"{NS}desc") is not None, name
    _, _, vw, vh = (float(v) for v in root.get("viewBox", "").split())
    bg = root.find(f"{NS}rect")
    assert bg is not None and float(bg.get("width", 0)) == vw and float(bg.get("height", 0)) == vh
    boxes = text_boxes(root)
    for s, x0, y0, x1, y1 in boxes:
        assert x0 >= 8 and y0 >= 8 and x1 <= vw - 8 and y1 <= vh - 8, f"{name}: {s!r} outside"
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            overlap = a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]
            assert not overlap, f"{name}: text {a[0]!r} overlaps {b[0]!r}"
    for t in root.iter(f"{NS}text"):
        assert float(t.get("font-size", "0")) >= 12, f"{name}: font below 12 px"
    for el in root.iter():
        for attr in ("fill", "stroke"):
            colour = el.get(attr)
            if colour and colour != "none":
                assert colour.lower() in figures.PALETTE, f"{name}: colour {colour} not in palette"


def render_twice(results: Path, tmp: Path) -> dict[str, str]:
    first = figures.render(results, tmp / "a")
    second = figures.render(results, tmp / "b")
    assert [p.name for p in first] == list(figures.FIGURES)
    out = {}
    for a, b in zip(first, second, strict=True):
        assert a.read_bytes() == b.read_bytes(), f"{a.name} is not deterministic"
        out[a.name] = a.read_text()
    return out


# --------------------------------------------------------------------------- tests


def test_fixture_figures_meet_the_house_style(tmp_path: Path) -> None:
    svgs = render_twice(fixture_results(tmp_path / "results"), tmp_path)
    for name, svg in svgs.items():
        check_svg(svg, name)
    horizon = svgs["results-exp002-horizon.svg"]
    assert (
        ">25.0<" in horizon and ">12.0<" in horizon and "<polyline" in horizon
    )  # off-scale chevrons
    assert "Frankfurt (M) Flughafen Fernbf" in svgs["results-exp001-slices.svg"]
    assert "no difference" in svgs["results-exp002-delta.svg"]
    weeks = svgs["results-exp003-weeks.svg"]
    assert "September (1 test week)" in weeks and "November (4 test weeks)" in weeks
    assert "All, months weighted equally" in weeks and "2026-09 to 2026-11 data" in weeks
    assert "nominal 80 %" in svgs["results-exp002-coverage.svg"]
    assert "no snapshot after arrival" in svgs["data-label-funnel.svg"]
    assert "code abc1234" in horizon and "(code fff0000)" in svgs["data-label-funnel.svg"]
    delta = svgs["results-exp002-delta.svg"]
    assert "-0." not in delta.split("</desc>")[1]  # U+2212 minus only
    assert (
        "Other: services without" in delta
        and "Split of the 900,000" in svgs["data-label-funnel.svg"]
    )


@pytest.mark.skipif(not (REPO_RESULTS / "EXP-002.json").exists(), reason="no committed results")
def test_committed_figures_meet_the_house_style(tmp_path: Path) -> None:
    for name, svg in render_twice(REPO_RESULTS, tmp_path).items():
        check_svg(svg, name)
        assert len(svg.encode()) < 40_000, f"{name} over 40 KB"


def test_check_svg_catches_overlap_and_small_text() -> None:
    base = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" role="img">'
        '<title>t</title><desc>d</desc><rect width="200" height="100" fill="#101b22"/>{}</svg>'
    )
    with pytest.raises(AssertionError, match="overlaps"):
        check_svg(
            base.format(
                '<text x="20" y="50" font-size="13">abc</text>'
                '<text x="25" y="52" font-size="13">def</text>'
            ),
            "x",
        )
    with pytest.raises(AssertionError, match="below 12"):
        check_svg(base.format('<text x="20" y="50" font-size="11">abc</text>'), "x")
    with pytest.raises(AssertionError, match="outside"):
        check_svg(base.format('<text x="190" y="50" font-size="13">abcdef</text>'), "x")
    with pytest.raises(AssertionError, match="palette"):
        check_svg(base.format('<circle fill="#ff0000"/>'), "x")


def test_render_skips_missing_results_and_cli(tmp_path: Path) -> None:
    assert figures.render(tmp_path, tmp_path / "out") == []
    results = fixture_results(tmp_path / "r")
    assert figures.main(["--results", str(results), "--out", str(tmp_path / "o")]) == 0


def test_number_formatting() -> None:
    assert figures.num(-0.62) == "−0.62"
    assert figures.num(0.02, sign=True) == "+0.02"
    assert figures.pct(0.798) == "79.8 %"
    assert figures.ci_text({"value": -0.21, "lo": -0.23, "hi": -0.19}, sign=True) == (
        "−0.21 [−0.23, −0.19]"
    )
    assert figures.tick_label(2.5, 0.5) == "2.5"
    assert figures.tick_label(4.0, 2.0) == "4"
    assert figures.tick_label(0.25, 0.25) == "0.25"
    assert figures.nice_ticks(-1.22, 0.5) == [-1.5, -1.0, -0.5, 0.0, 0.5]
    assert figures.month_of({}) == "unknown"
    assert figures.pct(0.3195) == "32.0\u2009%"  # half up on the decimal value
    assert figures.display("other") == "Other"


def test_nice_scales() -> None:
    assert figures._nice_step(0) == 1.0
    assert figures._nice_step(1.2) == 2.0
    assert figures._nice_step(6.0) == 10.0
    assert figures._nice_max(0) == 1.0
    assert figures._nice_max(5.9) == 6
    assert figures._nice_max(95) == 100


def test_write_results_rounds_floats(tmp_path: Path) -> None:
    path = write_results(tmp_path / "x.json", {"a": [1.234567, (2.0,)], "b": {"c": 1 / 3}})
    assert json.loads(path.read_text()) == {"a": [1.2346, [2.0]], "b": {"c": 0.3333}}
