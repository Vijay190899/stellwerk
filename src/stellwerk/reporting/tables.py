"""Render Markdown tables from results JSON (``make tables``).

README and experiment records quote these tables verbatim, so numbers cannot drift from the
committed results files.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

LABELS = {
    "schedule": "Timetable (delay 0)",
    "persistence": "Persistence (last observed delay)",
    "db_forecast": "DB forecast",
    "lightgbm_seed0": "LightGBM, seed 0",
    "lightgbm_seed1": "LightGBM, seed 1",
    "lightgbm_seed2": "LightGBM, seed 2",
}
BUCKET_ORDER = ("overdue", "0-15", "15-30", "30-60", "60-120", "120-240")


def ci(m: Mapping[str, float], digits: int = 2, pct: bool = False, sign: bool = False) -> str:
    """Format ``{value, lo, hi}`` as ``v [lo, hi]`` (optionally as percentages).

    For a signed quantity (a paired difference) every number carries its sign.
    """
    fmt = f"{{:+.{digits}f}}" if sign else f"{{:.{digits}f}}"
    if pct:
        f1 = "{:+.1f}" if sign else "{:.1f}"
        v, lo, hi = (f1.format(100 * m[k]) for k in ("value", "lo", "hi"))
        return f"{v} % [{lo}, {hi}]"
    v, lo, hi = (fmt.format(m[k]) for k in ("value", "lo", "hi"))
    return f"{v} [{lo}, {hi}]"


def overall_table(block: Mapping[str, Any], models: Sequence[str]) -> str:
    """Predictor rows with MAE, RMSE, bias and within-±2/±5 shares, all with 95 % CIs."""
    metrics = block["overall"]["metrics"]
    lines = [
        "| Predictor | MAE (min) | RMSE (min) | Bias (min) | Within ±2 min | Within ±5 min |",
        "|---|---|---|---|---|---|",
    ]
    for model in models:
        if model not in metrics:
            continue
        m = metrics[model]
        lines.append(
            f"| {LABELS.get(model, model)} | {ci(m['mae'])} | {ci(m['rmse'])} "
            f"| {ci(m['bias'], sign=True)} "
            f"| {ci(m['within_2'], pct=True)} | {ci(m['within_5'], pct=True)} |"
        )
    return "\n".join(lines)


def paired_table(
    block: Mapping[str, Any], models: Sequence[str], reference: str = "db_forecast"
) -> str:
    """Paired differences to the reference on identical rows (negative MAE = better than DB)."""
    metrics = block["overall"]["metrics"]
    lines = [
        f"| Predictor − {LABELS.get(reference, reference)} "
        "| Δ MAE (min) | Δ RMSE (min) | Δ within ±2 min |",
        "|---|---|---|---|",
    ]
    for model in models:
        key = f"{model} - {reference}"
        if key not in metrics:
            continue
        m = metrics[key]
        lines.append(
            f"| {LABELS.get(model, model)} | {ci(m['mae'], sign=True)} "
            f"| {ci(m['rmse'], sign=True)} "
            f"| {ci(m['within_2'], pct=True, sign=True)} |"
        )
    return "\n".join(lines)


def slice_table(
    block: Mapping[str, Any],
    slice_name: str,
    models: Sequence[str],
    reference: str = "db_forecast",
    order: Sequence[str] | None = None,
    limit: int | None = None,
) -> str:
    """MAE with CIs per slice value for each model, plus the paired difference to the reference."""
    entries = [s for s in block["slices"] if s["slice"] == slice_name and s["metrics"]]
    if order is not None:
        rank = {v: i for i, v in enumerate(order)}
        entries.sort(key=lambda s: rank.get(str(s["value"]), len(rank)))
    entries = entries[:limit] if limit else entries
    diff_models = [m for m in models if m != reference]
    header = ["Slice", "n (rows / rides)", *(f"{LABELS.get(m, m)} MAE" for m in models)]
    header += [f"{LABELS.get(m, m)} − DB" for m in diff_models]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for s in entries:
        met = s["metrics"]
        cells = [str(s["value"]), f"{s['n_rows']:,} / {s['n_rides']:,}"]
        cells += [ci(met[m]["mae"]) if m in met else "–" for m in models]
        cells += [
            ci(met[f"{m} - {reference}"]["mae"], sign=True) if f"{m} - {reference}" in met else "–"
            for m in diff_models
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def interval_table(intervals: Mapping[str, Any]) -> str:
    """Coverage and width of the 80 % intervals per horizon bucket."""
    q = {r["horizon_bucket"]: r for r in intervals["lightgbm_quantile"]}
    d = {r["horizon_bucket"]: r for r in intervals["db_plus_empirical_residual_quantiles"]}
    lines = [
        "| Horizon | n | LightGBM quantile: coverage | width (min) "
        "| DB + residual quantiles: coverage | width (min) |",
        "|---|---|---|---|---|---|",
    ]
    for b in ("all", *BUCKET_ORDER):
        if b not in q:
            continue
        lines.append(
            f"| {b} | {q[b]['n']:,} | {100 * q[b]['coverage']:.1f} % "
            f"| {q[b]['mean_width_min']:.1f} "
            f"| {100 * d[b]['coverage']:.1f} % | {d[b]['mean_width_min']:.1f} |"
        )
    return "\n".join(lines)


def render(results_dir: Path) -> str:
    """All tables used by README and EXP records, as one Markdown document."""
    out: list[str] = []
    base = ["schedule", "persistence", "db_forecast"]
    seeds = ["lightgbm_seed0", "lightgbm_seed1", "lightgbm_seed2"]
    p1 = results_dir / "EXP-001.json"
    if p1.exists():
        e1 = json.loads(p1.read_text())
        a = e1["all_weeks"]
        out += [
            f"## EXP-001, all weeks (n = {a['overall']['n_rows']:,} examples, "
            f"{a['overall']['n_rides']:,} rides)",
            overall_table(a, base),
            paired_table(a, base),
            "### By horizon",
            slice_table(a, "horizon_bucket", base, order=BUCKET_ORDER),
            "### By train category",
            slice_table(a, "category", base),
            "### Worst hubs (by DB MAE)",
            slice_table(a, "hub", base, limit=8),
            "### Day type",
            slice_table(a, "disrupted_day", base),
            "### Ride already departed at t",
            slice_table(a, "ride_started", base),
            f"### Selection check: {json.dumps(e1['selection_sensitivity'])}",
        ]
    p2 = results_dir / "EXP-002.json"
    if p2.exists():
        e2 = json.loads(p2.read_text())
        t = e2["test_weeks"]
        models = [*base, *seeds]
        out += [
            f"## EXP-002, test weeks (n = {t['overall']['n_rows']:,} examples, "
            f"{t['overall']['n_rides']:,} rides)",
            overall_table(t, models),
            paired_table(t, models),
            "### By horizon (seed 0)",
            slice_table(t, "horizon_bucket", ["db_forecast", "lightgbm_seed0"], order=BUCKET_ORDER),
            "### By train category (seed 0)",
            slice_table(t, "category", ["db_forecast", "lightgbm_seed0"]),
            "### Worst hubs (seed 0)",
            slice_table(t, "hub", ["db_forecast", "lightgbm_seed0"], limit=8),
            "### Day type (seed 0)",
            slice_table(t, "disrupted_day", ["db_forecast", "lightgbm_seed0"]),
            "### Ride already departed at t (seed 0)",
            slice_table(t, "ride_started", ["db_forecast", "lightgbm_seed0"]),
            "### 80 % intervals",
            interval_table(e2["intervals_80"]),
        ]
    return "\n\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    args = parser.parse_args(argv)
    print(render(args.results), end="")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
