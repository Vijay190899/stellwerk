"""Markdown tables are rendered from results JSON without hand-copied numbers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from stellwerk.reporting import tables
from stellwerk.tracking import write_results

METRICS = ("mae", "rmse", "bias", "within_2", "within_5")
MODELS = (
    "schedule",
    "persistence",
    "db_forecast",
    "lightgbm_seed0",
    "lightgbm_seed1",
    "lightgbm_seed2",
)


def _m(v: float) -> dict[str, dict[str, float]]:
    return {k: {"value": v, "lo": v - 0.1, "hi": v + 0.1} for k in METRICS}


def _metrics(base: float) -> dict[str, Any]:
    out: dict[str, Any] = {m: _m(base + i) for i, m in enumerate(MODELS)}
    out.update(
        {f"{m} - db_forecast": _m(i - 2.0) for i, m in enumerate(MODELS) if m != "db_forecast"}
    )
    return out


def _block() -> dict[str, Any]:
    slices: list[dict[str, Any]] = [
        {
            "slice": "horizon_bucket",
            "value": b,
            "n_rows": 10,
            "n_rides": 5,
            "metrics": _metrics(1.0),
        }
        for b in ("60-120", "overdue")
    ]
    slices += [
        {"slice": s, "value": v, "n_rows": 3, "n_rides": 2, "metrics": _metrics(2.0)}
        for s, v in (
            ("category", "ICE"),
            ("hub", "Köln Hbf"),
            ("disrupted_day", True),
            ("ride_started", False),
        )
    ]
    tiny: dict[str, Any] = {"slice": "hub", "value": "tiny", "n_rows": 1, "n_rides": 1}
    slices.append({**tiny, "metrics": None})
    return {"overall": {"n_rows": 1234, "n_rides": 56, "metrics": _metrics(1.5)}, "slices": slices}


def test_render_all_tables(tmp_path: Path) -> None:
    rows = [
        {"horizon_bucket": b, "n": 10, "coverage": 0.8, "mean_width_min": 4.0}
        for b in ("all", "overdue")
    ]
    write_results(
        tmp_path / "EXP-001.json",
        {"all_weeks": _block(), "selection_sensitivity": {"reweighted_mae": {"db_forecast": 1.0}}},
    )
    write_results(
        tmp_path / "EXP-002.json",
        {
            "test_weeks": _block(),
            "intervals_80": {
                "lightgbm_quantile": rows,
                "db_plus_empirical_residual_quantiles": rows,
            },
        },
    )
    md = tables.render(tmp_path)
    assert "n = 1,234 examples, 56 rides" in md
    assert "| DB forecast | 3.50 [3.40, 3.60] |" in md
    assert "80.0 %" in md and "| all | 10 |" in md
    assert md.index("| overdue |") < md.index("| 60-120 |")  # fixed horizon order
    assert "tiny" not in md  # slices without CIs are not tabulated
    assert tables.main(["--results", str(tmp_path)]) == 0


def test_ci_formatting() -> None:
    assert tables.ci({"value": 1.234, "lo": 1.0, "hi": 1.5}) == "1.23 [1.00, 1.50]"
    assert tables.ci({"value": 0.8421, "lo": 0.84, "hi": 0.845}, pct=True) == "84.2 % [84.0, 84.5]"
    signed = {"value": -0.31, "lo": -1.07, "hi": 0.5}
    assert tables.ci(signed, sign=True) == "-0.31 [-1.07, +0.50]"
    assert tables.ci({"value": -0.005, "lo": -0.008, "hi": 0.001}, pct=True, sign=True) == (
        "-0.5 % [-0.8, +0.1]"
    )
    assert tables.render(Path("/nonexistent")) == "\n"
