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
    "lightgbm": "LightGBM",
    "lightgbm_full": "LightGBM with DB's forecast",
    "lightgbm_no_db": "LightGBM without DB's forecast",
}
MONTH_NAMES = {"2026-09": "Sep", "2026-10": "Oct", "2026-11": "Nov"}
OBS_AGE_ORDER = ("none", "<2h", "2-6h", ">6h")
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


def _entry(block: Mapping[str, Any], slice_name: str | None, value: str | None) -> Any:
    if slice_name is None:
        return block["overall"]
    return next(
        (e for e in block["slices"] if e["slice"] == slice_name and str(e["value"]) == value),
        None,
    )


def month_matrix(
    by_month: Mapping[str, Any],
    key: str,
    slice_name: str | None,
    values: Sequence[str],
    sign: bool = True,
    with_n: bool = True,
) -> str:
    """One row per slice value, one column per month: MAE (or MAE difference) with its CI."""
    months = sorted(by_month)
    header = ["Slice", *(MONTH_NAMES.get(m, m) for m in months)]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for value in values:
        cells = [value]
        for m in months:
            e = _entry(by_month[m], slice_name, value)
            if not e or not e.get("metrics") or key not in e["metrics"]:
                cells.append("–")
                continue
            n = f" (n = {e['n_rows']:,})" if with_n else ""
            cells.append(ci(e["metrics"][key]["mae"], sign=sign) + n)
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def week_table(
    by_week: Mapping[str, Any],
    labels: Mapping[str, str],
    models: Sequence[str],
    diffs: Sequence[str],
) -> str:
    """Per test week: n, MAE of each model, paired MAE differences."""
    header = ["Test week", "n (rows / rides)", *(f"{LABELS.get(m, m)} MAE" for m in models)]
    header += [d.replace(" - ", " − ") for d in diffs]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for week in sorted(by_week):
        o = by_week[week]["overall"]
        met = o["metrics"]
        cells = [labels.get(week, week), f"{o['n_rows']:,} / {o['n_rides']:,}"]
        cells += [ci(met[m]["mae"]) for m in models]
        cells += [ci(met[d]["mae"], sign=True) for d in diffs]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def pooled_table(
    equal: Mapping[str, Any], row: Mapping[str, Any], models: Sequence[str], diffs: Sequence[str]
) -> str:
    """Pooled MAE and differences: each month weighted equally, and row-weighted."""
    shares = ", ".join(
        f"{MONTH_NAMES.get(m, m)} {100 * v:.0f} %"
        for m, v in sorted(row["row_share_by_month"].items())
    )
    met = row["result"]["overall"]["metrics"]
    lines = [
        f"| Quantity | Months weighted equally | Row-weighted ({shares}) |",
        "|---|---|---|",
    ]
    for m in models:
        lines.append(
            f"| {LABELS.get(m, m)} MAE | {ci(equal['overall']['mae'][m])} | {ci(met[m]['mae'])} |"
        )
    for d in diffs:
        lines.append(
            f"| {d.replace(' - ', ' − ')} | {ci(equal['overall']['mae_difference'][d], sign=True)} "
            f"| {ci(met[d]['mae'], sign=True)} |"
        )
    return "\n".join(lines)


def fold_table(folds: Sequence[Mapping[str, Any]], labels: Mapping[str, str]) -> str:
    lines = [
        "| Test week | Validation week | Training weeks | Train rows | Val rows | Test rows "
        "| Dropped (label after week) | Best iteration | Fit (s) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for f in folds:
        train = " + ".join(labels.get(w, w) for w in f["train_weeks"])
        test, val = (
            labels.get(f["test_week"], f["test_week"]),
            labels.get(f["val_week"], f["val_week"]),
        )
        lines.append(
            f"| {test} | {val} "
            f"| {train} | {f['rows']['train']:,} | {f['rows']['val']:,} | {f['rows']['test']:,} "
            f"| {f['test_rows_label_after_week']:,} | {f['best_iteration']:,} "
            f"| {f['seconds']:.0f} |"
        )
    return "\n".join(lines)


def render_cv(e3: Mapping[str, Any] | None, e4: Mapping[str, Any] | None) -> list[str]:
    """Tables for EXP-003 (blocked CV) and EXP-004 (without DB's forecast)."""
    out: list[str] = []
    base = ["schedule", "persistence", "db_forecast"]
    if e3 is not None:
        labels = e3["weeks"]
        bm = e3["by_month"]
        d = "lightgbm - db_forecast"
        out += [
            "## EXP-003, decision",
            "```json\n" + json.dumps(e3["decision"], indent=1) + "\n```",
            f"EXP-001 check: {json.dumps(e3['exp001_check'])}",
            f"EXP-002 check: {json.dumps(e3['exp002_check'])}",
            f"DST rows by month: {json.dumps(e3['dst_rows_by_month'])}",
            "### Folds",
            fold_table(e3["folds"], labels),
            "### By month (test weeks pooled within the month)",
            month_matrix(bm, "db_forecast", None, ["DB forecast MAE"], sign=False),
            month_matrix(bm, "lightgbm", None, ["LightGBM MAE"], sign=False),
            month_matrix(bm, d, None, ["LightGBM − DB"]),
            "### LightGBM − DB by horizon and month",
            month_matrix(bm, d, "horizon_bucket", BUCKET_ORDER),
            "### LightGBM − DB by train category and month",
            month_matrix(bm, d, "category", ["ICE", "IC", "EC", "RE", "RB", "S", "other"]),
            "### LightGBM − DB by age of the latest observation and month (secondary)",
            month_matrix(bm, d, "obs_age_bucket", OBS_AGE_ORDER),
            "### DB forecast MAE by age of the latest observation and month (secondary)",
            month_matrix(bm, "db_forecast", "obs_age_bucket", OBS_AGE_ORDER, sign=False),
            "### By test week",
            week_table(e3["by_week"], labels, ["db_forecast", "lightgbm"], [d]),
            "### Pooled over all test weeks",
            pooled_table(
                e3["pooled_equal_weight"],
                e3["pooled_row_weighted"],
                ["persistence", "db_forecast", "lightgbm"],
                [d],
            ),
        ]
        bl = e3["baselines_all_rows_by_month"]
        out += ["## EXP-003, DB and baselines on all rows of each month"]
        for m in sorted(bl):
            o = bl[m]["overall"]
            out += [
                f"### {m} (n = {o['n_rows']:,} examples, {o['n_rides']:,} rides)",
                overall_table(bl[m], base),
                paired_table(bl[m], base),
            ]
        out += [
            "### DB forecast MAE by horizon and month (all rows)",
            month_matrix(bl, "db_forecast", "horizon_bucket", BUCKET_ORDER, sign=False),
            "### Timetable MAE by horizon and month (all rows)",
            month_matrix(bl, "schedule", "horizon_bucket", BUCKET_ORDER, sign=False),
            "### DB forecast MAE by train category and month (all rows)",
            month_matrix(
                bl,
                "db_forecast",
                "category",
                ["ICE", "IC", "EC", "RE", "RB", "S", "other"],
                sign=False,
            ),
            "### DB forecast MAE by day type and ride state (all rows)",
            month_matrix(bl, "db_forecast", "disrupted_day", ["True", "False"], sign=False),
            month_matrix(bl, "db_forecast", "ride_started", ["True", "False"], sign=False),
        ]
    if e4 is not None:
        bm = e4["by_month"]
        nd = "lightgbm_no_db"
        out += [
            "## EXP-004, decision",
            "```json\n" + json.dumps(e4["decision"], indent=1) + "\n```",
            "### Share of the full model's gain over persistence that needs no DB forecast",
            "```json\n"
            + json.dumps(e4["share_of_gain_over_persistence_without_db"], indent=1)
            + "\n```",
            "### By month",
            month_matrix(bm, nd, None, ["Without DB MAE"], sign=False),
            month_matrix(bm, f"{nd} - db_forecast", None, ["Without DB − DB"]),
        ]
        for pair, block in e4["other_pairs"].items():
            out.append(month_matrix(block["by_month"], pair, None, [pair.replace(" - ", " − ")]))
        out += [
            "### Without DB − DB by horizon and month",
            month_matrix(bm, f"{nd} - db_forecast", "horizon_bucket", BUCKET_ORDER),
            "### Without DB − full LightGBM by horizon and month",
            month_matrix(
                e4["other_pairs"][f"{nd} - lightgbm_full"]["by_month"],
                f"{nd} - lightgbm_full",
                "horizon_bucket",
                BUCKET_ORDER,
            ),
            "### Without DB − persistence by horizon and month",
            month_matrix(
                e4["other_pairs"][f"{nd} - persistence"]["by_month"],
                f"{nd} - persistence",
                "horizon_bucket",
                BUCKET_ORDER,
            ),
            "### By test week",
            week_table(
                e4["by_week"],
                {},
                ["db_forecast", "lightgbm_full", nd],
                [f"{nd} - db_forecast", "lightgbm_full - db_forecast"],
            ),
            "### Pooled over all test weeks",
            pooled_table(
                e4["pooled_equal_weight"],
                e4["pooled_row_weighted"],
                ["persistence", "db_forecast", "lightgbm_full", nd],
                [f"{nd} - db_forecast", "lightgbm_full - db_forecast"],
            ),
        ]
    return out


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
    loaded = {}
    for name in ("EXP-003", "EXP-004"):
        path = results_dir / f"{name}.json"
        loaded[name] = json.loads(path.read_text()) if path.exists() else None
    out += render_cv(loaded["EXP-003"], loaded["EXP-004"])
    return "\n\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    args = parser.parse_args(argv)
    print(render(args.results), end="")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
