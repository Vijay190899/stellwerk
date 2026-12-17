"""Render README figures as plain SVG from the committed results JSON (``make figures``).

The output is deterministic (no timestamps, fixed number formatting) so CI can check that
``assets/`` matches ``results/``. Figures carry their own dark background so they read the same
on GitHub's light and dark themes; colours are the dark steps of a CVD-validated categorical
palette, and every series also has its own marker shape.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

SURFACE = "#101b22"
TEXT = "#e8eef2"
TEXT_2 = "#9fb0bb"
GRID = "#24323b"
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"


@dataclass(frozen=True)
class Series:
    key: str
    label: str
    color: str
    shape: str


SERIES = (
    Series("schedule", "Timetable (zero delay)", "#338ced", "circle"),
    Series("persistence", "Persistence (last observed delay)", "#e76624", "square"),
    Series("db_forecast", "Deutsche Bahn forecast", "#00a888", "diamond"),
    Series("lightgbm_seed0", "LightGBM (seed 0)", "#d28e05", "triangle"),
)
BUCKETS = ("overdue", "0-15", "15-30", "30-60", "60-120", "120-240")
BUCKET_LABELS = {
    "overdue": "overdue",
    "0-15": "0–15 min",
    "15-30": "15–30",
    "30-60": "30–60",
    "60-120": "60–120",
    "120-240": "120–240",
}


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    exp = 10.0 ** math.floor(math.log10(value))
    for step in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0):
        if value <= step * exp:
            return step * exp
    return 10.0 * exp


def _nice_step(raw: float) -> float:
    """Round a raw tick step up to 1, 2, 2.5 or 5 times a power of ten."""
    if raw <= 0:
        return 1.0
    exp = 10.0 ** math.floor(math.log10(raw))
    for step in (1.0, 2.0, 2.5, 5.0):
        if raw <= step * exp:
            return step * exp
    return 10.0 * exp


def _marker(shape: str, x: float, y: float, color: str, title: str) -> str:
    t = f"<title>{escape(title)}</title>"
    stroke = f'stroke="{SURFACE}" stroke-width="2"'
    if shape == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="{color}" {stroke}>{t}</circle>'
    if shape == "square":
        return (
            f'<rect x="{x - 5:.1f}" y="{y - 5:.1f}" width="10" height="10" rx="1.5" '
            f'fill="{color}" {stroke}>{t}</rect>'
        )
    if shape == "diamond":
        pts = f"{x:.1f},{y - 7:.1f} {x + 7:.1f},{y:.1f} {x:.1f},{y + 7:.1f} {x - 7:.1f},{y:.1f}"
        return f'<polygon points="{pts}" fill="{color}" {stroke}>{t}</polygon>'
    pts = f"{x:.1f},{y - 7:.1f} {x + 6.5:.1f},{y + 5:.1f} {x - 6.5:.1f},{y + 5:.1f}"
    return f'<polygon points="{pts}" fill="{color}" {stroke}>{t}</polygon>'


def horizon_chart(
    slices: Sequence[dict[str, Any]],
    series: Sequence[Series],
    title: str,
    subtitle: str,
    width: int = 960,
    height: int = 440,
) -> str:
    """Dot-and-whisker chart of MAE with 95 % CIs per horizon bucket and model."""
    by_bucket = {s["value"]: s for s in slices if s["slice"] == "horizon_bucket" and s["metrics"]}
    buckets = [b for b in BUCKETS if b in by_bucket]
    present = [s for s in series if any(s.key in by_bucket[b]["metrics"] for b in buckets)]
    # The overdue bucket's timetable error (about 20 min) would flatten every other bucket, so
    # the axis is scaled to the remaining buckets and larger values are clipped and labelled.
    scale_buckets = [b for b in buckets if b != "overdue"] or buckets
    top = max(
        (by_bucket[b]["metrics"][s.key]["mae"]["hi"] for b in scale_buckets for s in present
         if s.key in by_bucket[b]["metrics"]),
        default=1.0,
    )  # fmt: skip
    y_max = _nice_max(top * 1.05)
    left, right, plot_top, bottom = 64, 24, 128, 64
    pw, ph = width - left - right, height - plot_top - bottom

    def y(v: float) -> float:
        return plot_top + ph * (1 - v / y_max)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="t d" '
        f'font-family="{FONT}">',
        f'<title id="t">{escape(title)}</title>',
        f'<desc id="d">{escape(subtitle)}</desc>',
        f'<rect width="{width}" height="{height}" rx="12" fill="{SURFACE}"/>',
        f'<text x="{left - 40}" y="34" fill="{TEXT}" font-size="18" font-weight="600">'
        f"{escape(title)}</text>",
        f'<text x="{left - 40}" y="56" fill="{TEXT_2}" font-size="13">{escape(subtitle)}</text>',
    ]
    # Legend: one row, shape + label in text ink.
    lx: float = left - 40
    for s in present:
        out.append(_marker(s.shape, lx + 6, 84, s.color, s.label))
        out.append(
            f'<text x="{lx + 18}" y="88.5" fill="{TEXT}" font-size="13">{escape(s.label)}</text>'
        )
        lx += 30 + 7.2 * len(s.label)
    # Grid and y axis: a round step (1, 2, 2.5 or 5 times a power of ten), about five ticks.
    step = _nice_step(y_max / 5)
    n_ticks = round(y_max / step)
    for i in range(n_ticks + 1):
        v = step * i
        yy = y(v)
        out.append(
            f'<line x1="{left}" x2="{width - right}" y1="{yy:.1f}" y2="{yy:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            f'<text x="{left - 10}" y="{yy + 4:.1f}" fill="{TEXT_2}" font-size="12" '
            f'text-anchor="end">{v:g}</text>'
        )
    out.append(
        f'<text x="16" y="{plot_top + ph / 2:.1f}" fill="{TEXT_2}" font-size="12" '
        f'transform="rotate(-90 16 {plot_top + ph / 2:.1f})" text-anchor="middle">'
        "MAE (minutes)</text>"
    )
    # Marks.
    band = pw / max(len(buckets), 1)
    spread = min(band * 0.6, 28.0 * len(present))
    for i, b in enumerate(buckets):
        cx = left + band * (i + 0.5)
        entry = by_bucket[b]
        out.append(
            f'<text x="{cx:.1f}" y="{plot_top + ph + 22}" fill="{TEXT}" font-size="13" '
            f'text-anchor="middle">{escape(BUCKET_LABELS[b])}</text>'
        )
        out.append(
            f'<text x="{cx:.1f}" y="{plot_top + ph + 40}" fill="{TEXT_2}" font-size="11" '
            f'text-anchor="middle">n = {entry["n_rows"]:,}</text>'
        )
        n_clipped = 0
        for j, s in enumerate(present):
            m = entry["metrics"].get(s.key)
            if m is None:
                continue
            x = cx - spread / 2 + spread * (j + 0.5) / len(present)
            mae = m["mae"]
            clipped = mae["value"] > y_max
            lo, hi = min(mae["lo"], y_max), min(mae["hi"], y_max)
            out.append(
                f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y(lo):.1f}" y2="{y(hi):.1f}" '
                f'stroke="{s.color}" stroke-width="2" stroke-linecap="round"/>'
            )
            if clipped:
                out.append(
                    f'<text x="{x:.1f}" y="{plot_top - 6 - 13 * n_clipped}" fill="{TEXT}" '
                    f'font-size="11" text-anchor="middle">↑ {mae["value"]:.1f}</text>'
                )
                n_clipped += 1
            tip = (
                f"{s.label}, horizon {BUCKET_LABELS[b]}: MAE {mae['value']:.2f} min "
                f"(95% CI {mae['lo']:.2f}–{mae['hi']:.2f}), n = {entry['n_rows']:,}"
            )
            out.append(_marker(s.shape, x, y(min(mae["value"], y_max)), s.color, tip))
    out.append(
        f'<text x="{left + pw / 2:.1f}" y="{height - 8}" fill="{TEXT_2}" font-size="12" '
        'text-anchor="middle">Forecast horizon: planned arrival minus snapshot time</text>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render(results_dir: Path, out_dir: Path) -> list[Path]:
    """Write every figure whose source results file exists; return the written paths."""
    written: list[Path] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    exp2 = results_dir / "EXP-002.json"
    if exp2.exists():
        data = json.loads(exp2.read_text())
        res = data["test_weeks"]
        n = res["overall"]["n_rows"]
        rides = res["overall"]["n_rides"]
        svg = horizon_chart(
            res["slices"],
            SERIES,
            "Arrival-delay error by forecast horizon, test weeks (22–30 Nov 2026)",
            f"Mean absolute error; whiskers are 95% cluster-bootstrap CIs over train rides. "
            f"n = {n:,} forecasts from {rides:,} rides.",
        )
        path = out_dir / "results-exp002-horizon.svg"
        path.write_text(svg)
        written.append(path)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--out", type=Path, default=Path("assets"))
    args = parser.parse_args(argv)
    for path in render(args.results, args.out):
        print(path)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
