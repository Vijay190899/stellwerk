"""Render the result figures as plain SVG from the committed results JSON (``make figures``).

House style (docs/results/README.md):

* 960-wide canvas, 32 px padding, explicit dark background so it reads on GitHub's light and dark
  themes; one font stack and one type scale: title 20 bold, subtitle 14, labels 13, dense value
  columns and footer 12.
* Title, subtitle, legend, row labels and footer share one left edge. The title states the
  finding; the subtitle says what is measured, n and the CI method; the footer names the source
  file, code version and data month.
* Estimates are points with capped 95 % CI whiskers (hidden, and said so, when narrower than the
  marker); bars only for counts and shares, from zero; one axis per panel; nice ticks; neutral
  reference lines with a short label; U+2212 minus signs; values beyond the axis are labelled.
* Each predictor keeps one colour and one marker shape in every figure (dark steps of a
  CVD-validated palette); text uses text inks, never series colours.
* Output is deterministic, so CI can check that ``assets/`` matches ``results/``.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Final
from xml.sax.saxutils import escape

W: Final = 960
PAD: Final = 32
RIGHT: Final = W - PAD
SURFACE: Final = "#101b22"
TEXT: Final = "#e8eef2"
TEXT_2: Final = "#9fb0bb"
GRID: Final = "#243540"
REFERENCE: Final = "#8fa1ab"
NEUTRAL_BAR: Final = "#5b8ea6"  # counts in the label funnel: deliberately neutral, not a predictor
FONT: Final = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
MARKER: Final = 18.0  # CIs shorter than this (marker plus caps) are hidden, never drawn as stubs
THIN: Final = " "  # thin space before %
MINUS: Final = "−"


@dataclass(frozen=True)
class Series:
    key: str
    label: str
    color: str
    shape: str


SCHEDULE: Final = Series("schedule", "Timetable (zero delay)", "#338ced", "circle")
PERSISTENCE: Final = Series("persistence", "Persistence (last observed delay)", "#e76624", "square")
DB: Final = Series("db_forecast", "DB forecast", "#00a888", "diamond")
LIGHTGBM: Final = Series("lightgbm_seed0", "LightGBM (seed 0)", "#d28e05", "triangle")
SERIES: Final = (SCHEDULE, PERSISTENCE, DB, LIGHTGBM)

# Every colour a figure may use (checked by tests/test_figures.py).
PALETTE: Final = frozenset(
    {SURFACE, TEXT, TEXT_2, GRID, REFERENCE, NEUTRAL_BAR, *(s.color for s in SERIES)}
)

BUCKETS: Final = ("overdue", "0-15", "15-30", "30-60", "60-120", "120-240")
BUCKET_LABELS: Final = {
    "all": "All",
    "overdue": "Overdue",
    "0-15": "0–15",
    "15-30": "15–30",
    "30-60": "30–60",
    "60-120": "60–120",
    "120-240": "120–240",
}
FEATURE_LABELS: Final = {
    "station": "Station (500 most frequent)",
    "horizon_min": "Horizon",
    "train_type": "Train type",
    "sched_gap_min": "Planned time from last observed stop",
    "origin_elapsed_min": "Time since planned origin departure",
    "station_daily_stops": "Station volume",
    "station_mean_db_delay_min": "DB's mean predicted delay at station",
    "ride_len": "Ride length",
    "db_pred_delay_min": "DB's predicted arrival delay",
    "db_pred_dep_delay_min": "DB's predicted departure delay",
    "seq": "Position in ride",
    "stops_remaining": "Stops remaining",
    "hour": "Hour of day",
    "weekday": "Weekday",
    "station_pending": "Pending trains at station",
    "last_obs_delay_min": "Last observed delay",
    "last_obs_age_min": "Age of last observation",
    "last_obs_seq_gap": "Stops since last observation",
    "planned_dwell_min": "Planned dwell",
    "category": "Train category",
    "has_obs": "Has an observation",
    "replacement_train": "Replacement train",
    "additional_stop": "Additional stop",
}
OTHER_NOTE: Final = (
    "Other: services without an ICE, IC, EC, RE, RB or S code, e.g. replacement buses, "
    "night trains, Railjet, Flixtrain, tram-trains."
)
COVERAGE_NOTE: Final = (
    "DB's interval has zero width for overdue trains and the first hour: there its forecast "
    "usually equals its reported arrival."
)
# Fixed shortening rule for long station names (never cut by the renderer).
SHORT_NAMES: Final = {
    "Frankfurt am Main Flughafen Fernbahnhof": "Frankfurt (M) Flughafen Fernbf",
    "Frankfurt (Main) Hbf": "Frankfurt (M) Hbf",
}


# --------------------------------------------------------------------------- formatting


def text_width(s: str, size: float, bold: bool = False) -> float:
    """Conservative width estimate, the same rule the layout tests use for overlap checks."""
    return len(s) * size * (0.60 if bold else 0.56)


_GLYPHS: Final = (
    " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~"
)
_WIDTHS: Final = (
    278,
    278,
    355,
    556,
    556,
    889,
    667,
    191,
    333,
    333,
    389,
    584,
    278,
    333,
    278,
    278,
    556,
    556,
    556,
    556,
    556,
    556,
    556,
    556,
    556,
    556,
    278,
    278,
    584,
    584,
    584,
    556,
    1015,
    667,
    667,
    722,
    722,
    667,
    611,
    778,
    722,
    278,
    500,
    667,
    556,
    833,
    722,
    778,
    667,
    778,
    722,
    667,
    611,
    722,
    667,
    944,
    667,
    667,
    611,
    278,
    278,
    278,
    469,
    556,
    333,
    556,
    556,
    500,
    556,
    556,
    278,
    556,
    556,
    222,
    222,
    500,
    222,
    833,
    556,
    556,
    556,
    556,
    333,
    500,
    278,
    556,
    500,
    722,
    500,
    500,
    500,
    334,
    260,
    334,
    584,
)
_ADVANCE: Final = dict(zip(_GLYPHS, _WIDTHS, strict=True))


def measure(s: str, size: float) -> float:
    """Rendered width in the fallback fonts (Helvetica/Arial advance widths), for spacing."""
    return sum(_ADVANCE.get(ch, 556) for ch in s) * size / 1000


def _half_up(v: float, digits: int) -> Decimal:
    """Round half away from zero on the decimal value (0.3195 → 32.0 %, not 31.9 %)."""
    return Decimal(repr(round(v, 10))).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def num(v: float, digits: int = 2, sign: bool = False) -> str:
    """Number with a typographic minus (and an explicit plus if ``sign``)."""
    d = _half_up(v, digits)
    s = f"{d:+}" if sign else f"{d}"
    return s.replace("-", MINUS)


def pct(v: float, digits: int = 1) -> str:
    return f"{_half_up(100 * v, digits)}{THIN}%"


def ci_text(m: Mapping[str, float], digits: int = 2, sign: bool = False) -> str:
    """``v [lo, hi]``; for a signed quantity every number carries its sign."""
    v, lo, hi = (num(m[k], digits, sign) for k in ("value", "lo", "hi"))
    return f"{v} [{lo}, {hi}]"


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


def nice_ticks(lo: float, hi: float, target: int = 5) -> list[float]:
    """4-6 ticks at a nice step covering [lo, hi]."""
    step = _nice_step((hi - lo) / target)
    a, b = math.floor(lo / step + 1e-6) * step, math.ceil(hi / step - 1e-6) * step
    return [round(a + i * step, 10) for i in range(round((b - a) / step) + 1)]


def tick_label(v: float, step: float, unit: str = "") -> str:
    digits = (
        0
        if abs(step - round(step)) < 1e-9
        else (1 if abs(step * 10 - round(step * 10)) < 1e-9 else 2)
    )
    return num(v, digits) + unit


# --------------------------------------------------------------------------- canvas


@dataclass
class Canvas:
    """One figure: header, body parts and footer, in the house style."""

    title: str
    subtitle: Sequence[str]
    desc: str
    source: str
    notes: Sequence[str] = ()
    parts: list[str] = field(default_factory=list)
    height: float = 0.0

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: int = 13,
        fill: str = TEXT,
        anchor: str = "start",
        bold: bool = False,
    ) -> None:
        w = ' font-weight="700"' if bold else ""
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}"{w}{a}>'
            f"{escape(s)}</text>"
        )

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        stroke: str = GRID,
        width: float = 1.0,
        dash: str | None = None,
    ) -> None:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{width:g}"{d}/>'
        )

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str,
        opacity: float = 1.0,
        tip: str | None = None,
        outline: str | None = None,
    ) -> None:
        o = f' fill-opacity="{opacity:g}"' if opacity < 1 else ""
        line = f' stroke="{outline}" stroke-width="1"' if outline else ""
        t = f"<title>{escape(tip)}</title>" if tip else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0.0):.1f}" height="{h:.1f}" rx="2" '
            f'fill="{fill}"{o}{line}>{t}</rect>'
        )

    def marker(self, shape: str, x: float, y: float, color: str, tip: str) -> None:
        t = f"<title>{escape(tip)}</title>"
        ring = f'stroke="{SURFACE}" stroke-width="1.5"'
        if shape == "circle":
            self.parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{color}" {ring}>{t}</circle>'
            )
        elif shape == "square":
            self.parts.append(
                f'<rect x="{x - 4.5:.1f}" y="{y - 4.5:.1f}" width="9" height="9" rx="1" '
                f'fill="{color}" {ring}>{t}</rect>'
            )
        elif shape == "diamond":
            p = f"{x:.1f},{y - 6:.1f} {x + 6:.1f},{y:.1f} {x:.1f},{y + 6:.1f} {x - 6:.1f},{y:.1f}"
            self.parts.append(f'<polygon points="{p}" fill="{color}" {ring}>{t}</polygon>')
        else:
            p = f"{x:.1f},{y - 6:.1f} {x + 6:.1f},{y + 4.5:.1f} {x - 6:.1f},{y + 4.5:.1f}"
            self.parts.append(f'<polygon points="{p}" fill="{color}" {ring}>{t}</polygon>')

    def chevron(self, x: float, y: float, color: str, tip: str) -> None:
        """Upward chevron marking a value above the axis."""
        p = f"{x - 5:.1f},{y + 3:.1f} {x:.1f},{y - 3:.1f} {x + 5:.1f},{y + 3:.1f}"
        self.parts.append(
            f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="2.5" '
            'stroke-linecap="round" stroke-linejoin="round">'
            f"<title>{escape(tip)}</title></polyline>"
        )

    def whisker_h(self, x_lo: float, x_hi: float, y: float, color: str) -> bool:
        """Horizontal CI with 6 px caps; skipped (returns False) if narrower than the marker."""
        if x_hi - x_lo < MARKER:
            return False
        self.line(x_lo, y, x_hi, y, stroke=color, width=2)
        self.line(x_lo, y - 3, x_lo, y + 3, stroke=color, width=2)
        self.line(x_hi, y - 3, x_hi, y + 3, stroke=color, width=2)
        return True

    def whisker_v(self, x: float, y_lo: float, y_hi: float, color: str) -> bool:
        """Vertical CI (y_lo below y_hi on screen) with 6 px caps; skipped if too short."""
        if y_lo - y_hi < MARKER:
            return False
        self.line(x, y_lo, x, y_hi, stroke=color, width=2)
        self.line(x - 3, y_lo, x + 3, y_lo, stroke=color, width=2)
        self.line(x - 3, y_hi, x + 3, y_hi, stroke=color, width=2)
        return True

    def header(self) -> float:
        """Title and subtitle; return the baseline of the last subtitle line."""
        self.text(PAD, 52, self.title, size=20, bold=True)
        y = 52.0
        for i, line in enumerate(self.subtitle[:2]):
            y += 26 if i == 0 else 20
            self.text(PAD, y, line, size=14, fill=TEXT_2)
        return y

    def legend(self, series: Sequence[Series], y: float, gap: float = 28.0) -> None:
        """One row of legend items with equal gaps, starting at the shared left edge."""
        x = float(PAD)
        for s in series:
            self.marker(s.shape, x + 5, y - 4.5, s.color, s.label)
            self.text(x + 16, y, s.label)
            x += 16 + measure(s.label, 13) + gap

    def render(self) -> str:
        h = round(self.height + 18 * len(self.notes))
        for i, note in enumerate(self.notes):
            self.text(PAD, h - 30 - 18 * (len(self.notes) - i), note, size=12, fill=TEXT_2)
        self.text(PAD, h - 30, self.source, size=12, fill=TEXT_2)
        head = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" '
            f'viewBox="0 0 {W} {h}" role="img" aria-labelledby="t d" font-family="{FONT}">',
            f'<title id="t">{escape(self.title)}</title>',
            f'<desc id="d">{escape(self.desc)}</desc>',
            f'<rect x="0" y="0" width="{W}" height="{h}" rx="12" fill="{SURFACE}"/>',
        ]
        return "\n".join([*head, *self.parts, "</svg>"]) + "\n"


def display(value: object) -> str:
    """Row label for a slice value: fixed short names, capitalised 'Other'."""
    s = str(value)
    return SHORT_NAMES.get(s, "Other" if s == "other" else s)


def source_line(*files: tuple[str, Mapping[str, Any]], month: str) -> str:
    """``Source: results/X.json · code abc1234 · 2026-11 data`` (one code per distinct SHA)."""
    shas = [str(d.get("provenance", {}).get("git_sha", "unknown"))[:7] for _, d in files]
    if len(set(shas)) == 1:
        names = ", ".join(f"results/{n}.json" for n, _ in files)
        return f"Source: {names} · code {shas[0]} · {month} data"
    named = ", ".join(f"results/{n}.json (code {s})" for (n, _), s in zip(files, shas, strict=True))
    return f"Source: {named} · {month} data"


def month_of(exp: Mapping[str, Any]) -> str:
    m = re.search(r"(\d{4}-\d{2})", str(exp.get("dataset", {}).get("path", "")))
    return m.group(1) if m else "unknown"


# --------------------------------------------------------------------------- forest panels


@dataclass(frozen=True)
class Row:
    """One row of a dot-and-whisker table: label, estimate with CI, rides."""

    label: str
    m: Mapping[str, float]
    rides: int
    quoted: bool = False
    pooled: bool = False


def forest(
    c: Canvas,
    groups: Sequence[tuple[str, Sequence[Row]]],
    pooled: Row | None,
    series: Series,
    top: float,
    axis_title: str,
    value_header: str,
    zero: bool = False,
    reference: tuple[float, str] | None = None,
    sign: bool = False,
    include: Sequence[float] = (),
    tick_target: int = 5,
) -> float:
    """Dot-and-whisker table: labels | plot | value column | rides. Returns the bottom y.

    ``include`` lists values the axis must cover even if no row reaches them, e.g. a little of
    the positive side of a zero line so that "DB better" has room on the plot.
    """
    lab_r, x0, x1, val_x, rides_r, pitch = 262.0, 280.0, 640.0, 664.0, float(RIGHT), 28.0
    rows = [r for _, rs in groups for r in rs] + ([pooled] if pooled else [])
    extra = [*([0.0] if zero or reference else []), *include]
    lo = min([r.m["lo"] for r in rows] + extra)
    hi = max([r.m["hi"] for r in rows] + extra)
    ticks = nice_ticks(lo, hi, tick_target)
    a, b = ticks[0], ticks[-1]

    def sx(v: float) -> float:
        return x0 + (x1 - x0) * (v - a) / (b - a)

    # Column headers.
    y = top + 14
    c.text(val_x, y, value_header, fill=TEXT_2)
    c.text(rides_r, y, "Rides", fill=TEXT_2, anchor="end")

    def inside(v: float, label: str) -> float:
        half = text_width(label, 12) / 2
        return min(max(sx(v), x0 + half), x1 - half)

    if zero:
        c.text(
            inside(0.0, "no difference"), y, "no difference", size=12, fill=TEXT_2, anchor="middle"
        )
    if reference is not None:
        c.text(
            inside(reference[0], reference[1]),
            y,
            reference[1],
            size=12,
            fill=TEXT_2,
            anchor="middle",
        )
    plot_top = y + 10
    y = plot_top
    placed: list[tuple[Row, float]] = []
    for name, rs in groups:
        y += 12
        c.text(PAD, y + 13, name, bold=True)
        y += 22
        for r in rs:
            placed.append((r, y + pitch / 2))
            y += pitch
    if pooled is not None:
        y += 8
        c.line(PAD, y, rides_r, y, stroke=GRID)
        y += 4
        placed.append((pooled, y + pitch / 2))
        y += pitch
    bottom = y + 4
    for t in ticks:
        c.line(sx(t), plot_top, sx(t), bottom)
    if zero:
        c.line(sx(0), plot_top, sx(0), bottom, stroke=REFERENCE, width=1.5)
    if reference is not None:
        c.line(
            sx(reference[0]),
            plot_top,
            sx(reference[0]),
            bottom,
            stroke=REFERENCE,
            width=1.5,
            dash="5 4",
        )
    for r, cy in placed:
        c.text(lab_r, cy + 4.5, r.label, anchor="end", bold=r.pooled)
        c.whisker_h(sx(r.m["lo"]), sx(r.m["hi"]), cy, series.color)
        tip = f"{r.label}: {ci_text(r.m, sign=sign)}, {r.rides:,} rides"
        c.marker("diamond" if r.pooled else series.shape, sx(r.m["value"]), cy, series.color, tip)
        strong = r.quoted or r.pooled
        c.text(
            val_x, cy + 4.5, ci_text(r.m, sign=sign), fill=TEXT if strong else TEXT_2, bold=strong
        )
        c.text(rides_r, cy + 4.5, f"{r.rides:,}", size=12, fill=TEXT_2, anchor="end")
    step = ticks[1] - ticks[0]
    for t in ticks:
        c.text(sx(t), bottom + 18, tick_label(t, step), fill=TEXT_2, anchor="middle")
    y = bottom + 18
    if zero:
        y += 20
        c.text(sx(0) - 8, y, "← LightGBM better", fill=TEXT_2, anchor="end")
        c.text(sx(0) + 8, y, "DB better →", fill=TEXT_2)
    y += 22
    c.text((x0 + x1) / 2, y, axis_title, fill=TEXT_2, anchor="middle")
    return y


# --------------------------------------------------------------------------- figures


def horizon_chart(exp2: Mapping[str, Any]) -> str:
    """MAE with 95 % CIs per horizon bucket for the four predictors (test weeks)."""
    res = exp2["test_weeks"]
    n, rides = res["overall"]["n_rows"], res["overall"]["n_rides"]
    by_bucket = {
        s["value"]: s for s in res["slices"] if s["slice"] == "horizon_bucket" and s["metrics"]
    }
    buckets = [b for b in BUCKETS if b in by_bucket]
    present = [s for s in SERIES if any(s.key in by_bucket[b]["metrics"] for b in buckets)]
    c = Canvas(
        title="Errors grow with the horizon; beyond one hour LightGBM beats DB",
        subtitle=[
            f"MAE by forecast horizon on the test weeks, 22–30 Nov 2026: n = {n:,} forecasts, "
            f"{rides:,} rides.",
            "95 % cluster-bootstrap CIs over rides; intervals narrower than the marker are hidden.",
        ],
        desc="Dot-and-whisker chart of mean absolute error in minutes for the timetable, "
        "persistence, DB's forecast and LightGBM in six horizon buckets. Values above the axis "
        "are drawn at its top with a labelled leader.",
        source=source_line(("EXP-002", exp2), month=month_of(exp2)),
    )
    y = c.header() + 30
    c.legend(present, y)
    # The overdue bucket's timetable error (about 20 min) would flatten every other bucket, so
    # the axis covers the remaining buckets and larger values get a labelled leader.
    scale = [b for b in buckets if b != "overdue"] or buckets
    top_val = max(
        by_bucket[b]["metrics"][s.key]["mae"]["hi"]
        for b in scale
        for s in present
        if s.key in by_bucket[b]["metrics"]
    )
    ticks = nice_ticks(0.0, top_val)
    y_max = ticks[-1]
    axis_y = y + 36
    c.text(PAD, axis_y, "MAE (minutes)", fill=TEXT_2)
    n_clip = max(
        (
            sum(
                1
                for s in present
                if s.key in by_bucket[b]["metrics"]
                and by_bucket[b]["metrics"][s.key]["mae"]["value"] > y_max
            )
            for b in buckets
        ),
        default=0,
    )
    plot_top = axis_y + 26 + 18 * n_clip
    plot_h = 240.0
    left = PAD + 32.0
    pw = RIGHT - left

    def sy(v: float) -> float:
        return plot_top + plot_h * (1 - v / y_max)

    step = ticks[1] - ticks[0]
    for t in ticks:
        c.line(
            left,
            sy(t),
            RIGHT,
            sy(t),
            stroke=REFERENCE if t == 0 else GRID,
            width=1.5 if t == 0 else 1.0,
        )
        c.text(left - 8, sy(t) + 4.5, tick_label(t, step), fill=TEXT_2, anchor="end")
    band = pw / len(buckets)
    spread = min(band * 0.62, 26.0 * len(present))
    for i, b in enumerate(buckets):
        cx = left + band * (i + 0.5)
        entry = by_bucket[b]
        c.text(cx, plot_top + plot_h + 22, BUCKET_LABELS[b], anchor="middle")
        c.text(
            cx,
            plot_top + plot_h + 40,
            f"n = {entry['n_rows']:,}",
            size=12,
            fill=TEXT_2,
            anchor="middle",
        )
        clipped = [
            s
            for s in present
            if s.key in entry["metrics"] and entry["metrics"][s.key]["mae"]["value"] > y_max
        ]
        for j, s in enumerate(present):
            m = entry["metrics"].get(s.key)
            if m is None:
                continue
            mae = m["mae"]
            x = cx - spread / 2 + spread * (j + 0.5) / len(present)
            tip = (
                f"{s.label}, horizon {BUCKET_LABELS[b]}: MAE {num(mae['value'])} min "
                f"(95% CI {num(mae['lo'])} to {num(mae['hi'])}), n = {entry['n_rows']:,}"
            )
            if s in clipped:
                # Off the scale: an upward chevron in the series colour above the plot area
                # with its value beside it; nothing is drawn on the top gridline. The leftmost
                # sits highest so the labels never collide.
                k = len(clipped) - 1 - clipped.index(s)
                cy = plot_top - 14 - 18 * k
                c.chevron(x, cy, s.color, tip)
                c.text(x + 9, cy + 4.5, num(mae["value"], 1))
                continue
            c.whisker_v(x, sy(mae["lo"]), sy(min(mae["hi"], y_max)), s.color)
            c.marker(s.shape, x, sy(mae["value"]), s.color, tip)
    y = plot_top + plot_h + 66
    c.text(
        left + pw / 2,
        y,
        "Forecast horizon: planned arrival minus snapshot time (minutes)",
        fill=TEXT_2,
        anchor="middle",
    )
    c.height = y + 60
    return c.render()


def delta_chart(exp2: Mapping[str, Any]) -> str:
    """Paired MAE difference LightGBM − DB with 95 % CIs, by horizon and train category."""
    res = exp2["test_weeks"]
    key = "lightgbm_seed0 - db_forecast"
    n, rides = res["overall"]["n_rows"], res["overall"]["n_rides"]
    hz = {s["value"]: s for s in res["slices"] if s["slice"] == "horizon_bucket" and s["metrics"]}
    horizon_rows = [
        Row(
            f"{BUCKET_LABELS[b]} min" if b != "overdue" else "Overdue",
            hz[b]["metrics"][key]["mae"],
            hz[b]["n_rides"],
            quoted=b == "120-240",
        )
        for b in BUCKETS
        if b in hz
    ]
    cats = [s for s in res["slices"] if s["slice"] == "category" and s["metrics"]]
    cats.sort(key=lambda s: -s["metrics"][key]["mae"]["value"])
    cat_rows = [
        Row(display(s["value"]), s["metrics"][key]["mae"], s["n_rides"], quoted=s["value"] == "ICE")
        for s in cats
    ]
    pooled = Row("All test forecasts", res["overall"]["metrics"][key]["mae"], rides, pooled=True)
    c = Canvas(
        title="LightGBM beats DB beyond one hour and loses slightly within it",
        subtitle=[
            "Paired MAE difference, LightGBM (seed 0) minus DB's forecast, on identical "
            "forecasts; "
            f"n = {n:,}.",
            "95 % cluster-bootstrap CIs over rides; intervals narrower than the marker are hidden.",
        ],
        desc="Forest plot of the paired MAE difference in minutes with 95 % confidence intervals "
        "by horizon (in horizon order) and by train category (smallest gain first), with a zero "
        "line and the pooled difference last. Negative values favour LightGBM.",
        source=source_line(("EXP-002", exp2), month=month_of(exp2)),
        notes=[OTHER_NOTE],
    )
    y = c.header() + 18
    y = forest(
        c,
        [("By forecast horizon", horizon_rows), ("By train category", cat_rows)],
        pooled,
        LIGHTGBM,
        y,
        "Δ MAE, LightGBM − DB (minutes)",
        "Δ MAE [95 % CI]",
        zero=True,
        sign=True,
    )
    c.height = y + 60
    return c.render()


def slices_chart(exp1: Mapping[str, Any]) -> str:
    """DB forecast MAE with 95 % CIs by train category and for the 8 worst hubs (all weeks)."""
    res = exp1["all_weeks"]
    n = res["overall"]["n_rows"]
    overall = res["overall"]["metrics"]["db_forecast"]["mae"]
    quoted = {"IC", "ICE", "Frankfurt am Main Flughafen Fernbahnhof"}

    def rows(kind: str, limit: int | None) -> list[Row]:
        sl = [
            s
            for s in res["slices"]
            if s["slice"] == kind and s["metrics"] and s["value"] != "non-hub"
        ]
        sl.sort(key=lambda s: -s["metrics"]["db_forecast"]["mae"]["value"])
        return [
            Row(
                display(s["value"]),
                s["metrics"]["db_forecast"]["mae"],
                s["n_rides"],
                quoted=str(s["value"]) in quoted,
            )
            for s in sl[:limit]
        ]

    n_hubs = len([s for s in res["slices"] if s["slice"] == "hub" and s["value"] != "non-hub"])
    c = Canvas(
        title="DB's forecast is worst for long-distance trains and at their hubs",
        subtitle=[
            f"MAE of DB's forecast, all weeks of November 2026, worst first; n = {n:,} forecasts.",
            "95 % cluster-bootstrap CIs over rides; dashed line: all forecasts.",
        ],
        desc="Dot-and-whisker table of DB forecast MAE in minutes with 95 % confidence intervals "
        f"for seven train categories and the 8 worst of {n_hubs} long-distance hubs, sorted worst "
        "first, with the pooled value last and as a dashed reference line.",
        source=source_line(("EXP-001", exp1), month=month_of(exp1)),
        notes=[OTHER_NOTE],
    )
    y = c.header() + 18
    y = forest(
        c,
        [
            ("By train category", rows("category", None)),
            (f"Hubs, 8 worst of {n_hubs}", rows("hub", 8)),
        ],
        Row("All forecasts", overall, res["overall"]["n_rides"], pooled=True),
        DB,
        y,
        "MAE of DB's forecast (minutes)",
        "MAE [95 % CI]",
        reference=(overall["value"], "all forecasts"),
    )
    c.height = y + 60
    return c.render()


def coverage_chart(exp2: Mapping[str, Any]) -> str:
    """Empirical coverage of the 80 % intervals (top) and mean width (bottom), by horizon."""
    iv = exp2["intervals_80"]
    nominal = float(iv["nominal"])
    lgb = {r["horizon_bucket"]: r for r in iv["lightgbm_quantile"]}
    dbi = {r["horizon_bucket"]: r for r in iv["db_plus_empirical_residual_quantiles"]}
    cats = [b for b in (*BUCKETS, "all") if b in lgb and b in dbi]
    lgb_s = Series("lgb", "LightGBM quantile models (10 %, 90 %)", LIGHTGBM.color, LIGHTGBM.shape)
    db_s = Series("db", "DB forecast + training-week residual quantiles", DB.color, DB.shape)
    c = Canvas(
        title="80 % intervals: calibrated overall, too narrow at long horizons",
        subtitle=[
            f"Share of test arrivals inside the 80 % interval, and its mean width; "
            f"n = {lgb['all']['n']:,} forecasts.",
            "Coverage was not bootstrapped in EXP-002, so no CIs are shown. LightGBM seed 0.",
        ],
        desc="Two panels sharing horizon categories: empirical coverage with a dashed nominal 80 % "
        "line, and mean interval width in minutes, for two interval methods; the pooled "
        "value last.",
        source=source_line(("EXP-002", exp2), month=month_of(exp2)),
        notes=[COVERAGE_NOTE],
    )
    y = c.header() + 30
    c.legend([lgb_s, db_s], y)
    left = PAD + 44.0
    pw = RIGHT - left
    band = pw / (len(cats) + 0.4)  # extra room before the pooled column

    def cx(i: int) -> float:
        return left + band * (i + 0.5 + (0.4 if cats[i] == "all" else 0.0))

    covs = [r["coverage"] for r in (*lgb.values(), *dbi.values())]
    cov_ticks = nice_ticks(min(0.7, math.floor(min(covs) * 10 + 1e-6) / 10), 1.0, target=4)
    lo = cov_ticks[0]
    # Panel 1: coverage.
    title1 = f"Coverage (%), axis from {round(100 * lo)}{THIN}%"
    c.text(PAD, y + 36, title1, fill=TEXT_2)
    p1_top, p1_h = y + 58, 200.0

    def sy1(v: float) -> float:
        return p1_top + p1_h * (1 - (v - lo) / (1.0 - lo))

    for t in cov_ticks:
        c.line(left, sy1(t), RIGHT, sy1(t))
        c.text(left - 8, sy1(t) + 4.5, f"{round(100 * t)}{THIN}%", fill=TEXT_2, anchor="end")
    c.line(left, sy1(nominal), RIGHT, sy1(nominal), stroke=REFERENCE, width=1.5, dash="5 4")
    c.text(
        left + 6, sy1(nominal) + 17, f"nominal {round(100 * nominal)}{THIN}%", size=12, fill=TEXT_2
    )
    # Panel 2: width.
    widths = [r["mean_width_min"] for r in (*lgb.values(), *dbi.values())]
    wt = nice_ticks(0.0, max(widths), target=3)
    p2_title = p1_top + p1_h + 36
    c.text(PAD, p2_title, "Mean interval width (minutes)", fill=TEXT_2)
    p2_top, p2_h = p2_title + 22, 100.0

    def sy2(v: float) -> float:
        return p2_top + p2_h * (1 - v / wt[-1])

    for t in wt:
        c.line(
            left,
            sy2(t),
            RIGHT,
            sy2(t),
            stroke=REFERENCE if t == 0 else GRID,
            width=1.5 if t == 0 else 1.0,
        )
        c.text(left - 8, sy2(t) + 4.5, tick_label(t, wt[1] - wt[0]), fill=TEXT_2, anchor="end")
    # Separator before the pooled column.
    if "all" in cats:
        xs = (cx(cats.index("all")) + cx(cats.index("all") - 1)) / 2
        c.line(xs, p1_top - 4, xs, p2_top + p2_h + 44, stroke=GRID)
    quoted = {"all", "120-240"}
    for i, b in enumerate(cats):
        for k, (s, src) in enumerate(((lgb_s, lgb), (db_s, dbi))):
            x = cx(i) + (-9 if k == 0 else 9)
            r = src[b]
            tip = (
                f"{s.label}, {BUCKET_LABELS[b]}: coverage {pct(r['coverage'])}, "
                f"mean width {num(r['mean_width_min'], 1)} min, n = {r['n']:,}"
            )
            c.marker(s.shape, x, sy1(r["coverage"]), s.color, tip)
            c.marker(s.shape, x, sy2(r["mean_width_min"]), s.color, tip)
            if s is lgb_s and b in quoted:
                if abs(r["coverage"] - nominal) < 0.03:  # keep clear of the nominal line
                    c.text(x, sy1(r["coverage"]) + 22, pct(r["coverage"]), anchor="middle")
                else:
                    c.text(x - 11, sy1(r["coverage"]) + 4.5, pct(r["coverage"]), anchor="end")
        label = BUCKET_LABELS[b] + ("" if b in ("all", "overdue") else " min")
        c.text(cx(i), p2_top + p2_h + 22, label, anchor="middle", bold=b == "all")
        c.text(
            cx(i), p2_top + p2_h + 40, f"n = {lgb[b]['n']:,}", size=12, fill=TEXT_2, anchor="middle"
        )
    y = p2_top + p2_h + 66
    c.text(
        left + pw / 2,
        y,
        "Forecast horizon: planned arrival minus snapshot time",
        fill=TEXT_2,
        anchor="middle",
    )
    c.height = y + 60
    return c.render()


def funnel_chart(dataset: Mapping[str, Any], inspect: Mapping[str, Any]) -> str:
    """Forecast examples left after each build step, with dropped remainders and reasons."""
    k = dataset["counts"]
    split = dataset["split"]
    unobserved = 1 - float(inspect["checks"]["label_observed_share_stops_with_pending_forecast"])
    total = int(k["candidates_pending_at_t"])
    after = int(k["after_embargo"])

    def span(a: str, b: str) -> str:
        """'1–14 Nov' for [a, b) in one month; ISO dates otherwise."""
        last = date.fromisoformat(b) - timedelta(days=1)
        first = date.fromisoformat(a)
        if first.month == last.month:
            return f"{first.day}–{last.day} {first:%b}"
        return f"{first.isoformat()} to {last.isoformat()}"

    steps: list[tuple[str, int, int, str | None, bool]] = [
        ("Arrival pending at t, ≤ 240 min ahead", total, total, None, False),
        ("Final arrival time present", int(k["with_label_row"]), total, None, False),
        (
            "Arrival seen in a later snapshot",
            int(k["label_observed"]),
            int(k["with_label_row"]),
            "no snapshot after arrival",
            False,
        ),
        (
            "After the train/validation embargo",
            after,
            int(k["label_observed"]),
            "label seen after the split boundary",
            False,
        ),
        (
            f"Train: {span(split['start'], split['val_start'])}",
            int(k["rows_train"]),
            after,
            None,
            True,
        ),
        (
            f"Validation: {span(split['val_start'], split['test_start'])}",
            int(k["rows_val"]),
            after,
            None,
            True,
        ),
        (
            f"Test: {span(split['test_start'], split['end'])}",
            int(k["rows_test"]),
            after,
            None,
            True,
        ),
    ]
    share = int(k["label_observed"]) / total
    words = "a third" if abs(share - 1 / 3) < 0.04 else pct(share, 0)
    months = ", ".join(dataset.get("months", ["unknown"]))
    c = Canvas(
        title=f"Only {words} of forecasts can be scored against an observed arrival",
        subtitle=[
            "Forecast examples (stop × snapshot time) left after each step of the dataset build.",
            f"For {round(100 * unobserved)}{THIN}% of stops with a pending forecast the final time "
            "is DB's own last forecast (FAIL-002).",
        ],
        desc="Horizontal bars of example counts after each build step, from zero, with the "
        "dropped remainder as a lighter segment and its reason; counts and the share kept from "
        "the previous step in columns on the right.",
        source=source_line(
            ("DATASET-2026-11", dataset), ("INSPECT-2026-11", inspect), month=months
        ),
    )
    y = c.header() + 32
    x0, x1, count_r, kept_r, bar_h, pitch = 330.0, 700.0, 822.0, float(RIGHT), 22.0, 26.0
    c.text(count_r, y, "Examples", fill=TEXT_2, anchor="end")
    c.text(kept_r, y, "Kept", fill=TEXT_2, anchor="end")
    top = y + 14

    ticks = nice_ticks(0.0, float(total), target=4)

    def sx(v: float) -> float:
        return x0 + (x1 - x0) * v / ticks[-1]

    y = top
    rows_y: list[float] = []
    sub_y = 0.0
    for _, _, _, _, indent in steps:
        if indent and rows_y and not steps[len(rows_y) - 1][4]:
            sub_y = y + 8 + pitch / 2  # sub-header row for the split shares
            y += 8 + pitch
        rows_y.append(y)
        y += pitch
    bottom = y
    if sub_y:
        c.text(PAD, sub_y + 4.5, f"Split of the {after:,} examples", fill=TEXT_2)
        c.text(kept_r, sub_y + 4.5, "Share", fill=TEXT_2, anchor="end")
    for t in ticks:
        c.line(
            sx(t),
            top - 4,
            sx(t),
            bottom,
            stroke=REFERENCE if t == 0 else GRID,
            width=1.5 if t == 0 else 1.0,
        )
        c.text(
            sx(t),
            bottom + 18,
            "0" if t == 0 else f"{t / 1e6:g}{THIN}M",
            fill=TEXT_2,
            anchor="middle",
        )
    for (name, count, prev, reason, indent), ry in zip(steps, rows_y, strict=True):
        cy = ry + pitch / 2
        c.text(PAD + (16 if indent else 0), cy + 4.5, name, fill=TEXT_2 if indent else TEXT)
        c.rect(x0, cy - bar_h / 2, sx(count) - x0, bar_h, NEUTRAL_BAR, tip=f"{name}: {count:,}")
        if not indent and prev > count:
            c.rect(
                sx(count),
                cy - bar_h / 2,
                sx(prev) - sx(count),
                bar_h,
                NEUTRAL_BAR,
                opacity=0.35,
                tip=f"dropped: {prev - count:,}",
                outline=NEUTRAL_BAR,
            )
            if reason:
                width = text_width(reason, 12)
                inside = sx(prev) - sx(count) >= width + 16
                rx = sx(count) + 8 if inside else sx(prev) + 6
                c.text(rx, cy + 4.5, reason, size=12, fill=TEXT)
        key = reason is not None and reason.startswith("no snapshot")  # the step the title is about
        c.text(count_r, cy + 4.5, f"{count:,}", anchor="end", bold=key)
        kept = count / prev
        c.text(
            kept_r,
            cy + 4.5,
            "start" if prev == count and not indent else pct(kept),
            fill=TEXT_2 if indent else TEXT,
            anchor="end",
            bold=key,
        )
    y = bottom + 40
    c.text((x0 + x1) / 2, y, "Forecast examples (millions)", fill=TEXT_2, anchor="middle")
    c.height = y + 60
    return c.render()


def importance_chart(exp2: Mapping[str, Any], top_n: int = 12) -> str:
    """Top features of LightGBM seed 0 by share of total split gain."""
    allf = exp2["feature_importance_seed0"]
    imp = allf[:top_n]
    c = Canvas(
        title="Station, horizon and train type carry most of the model's gain",
        subtitle=[
            f"Top {len(imp)} of {len(allf)} features of LightGBM (seed 0) by share of total split "
            "gain.",
            "Gain share is not causal; station is a categorical with 500 levels and collects "
            "gain easily.",
        ],
        desc="Horizontal bars of gain share in percent for the most important LightGBM features, "
        "sorted, from zero, with values at the bar ends.",
        source=source_line(("EXP-002", exp2), month=month_of(exp2)),
    )
    y = c.header() + 24
    x0, x1, bar_h, pitch = 330.0, 840.0, 22.0, 26.0
    ticks = nice_ticks(0.0, max(r["gain_share"] for r in imp), target=4)

    def sx(v: float) -> float:
        return x0 + (x1 - x0) * v / ticks[-1]

    top = y
    bottom = top + pitch * len(imp)
    for t in ticks:
        c.line(
            sx(t),
            top - 4,
            sx(t),
            bottom,
            stroke=REFERENCE if t == 0 else GRID,
            width=1.5 if t == 0 else 1.0,
        )
        c.text(sx(t), bottom + 18, f"{round(100 * t)}{THIN}%", fill=TEXT_2, anchor="middle")
    for i, r in enumerate(imp):
        cy = top + pitch * i + pitch / 2
        name = FEATURE_LABELS.get(r["feature"], r["feature"])
        c.text(PAD, cy + 4.5, name)
        c.rect(
            x0,
            cy - bar_h / 2,
            sx(r["gain_share"]) - x0,
            bar_h,
            LIGHTGBM.color,
            tip=f"{name}: {pct(r['gain_share'])}",
        )
        c.text(sx(r["gain_share"]) + 6, cy + 4.5, pct(r["gain_share"]))
    y = bottom + 40
    c.text((x0 + x1) / 2, y, "Share of total split gain (%)", fill=TEXT_2, anchor="middle")
    c.height = y + 60
    return c.render()


CV_TITLE: Final = "LightGBM beats DB's forecast in all nine test weeks, September to November"
MONTH_LONG: Final = {"2026-09": "September", "2026-10": "October", "2026-11": "November"}


def cv_chart(exp3: Mapping[str, Any]) -> str:
    """EXP-003: paired MAE difference LightGBM − DB per month and per test week, with 95 % CIs."""
    key = "lightgbm - db_forecast"
    by_month, by_week, labels = exp3["by_month"], exp3["by_week"], exp3["weeks"]
    pooled_rows = exp3["pooled_row_weighted"]["result"]["overall"]
    weeks_per_month = {m: sum(1 for w in by_week if w.startswith(m)) for m in by_month}

    def plural(n: int) -> str:
        return f"{n} test week" + ("" if n == 1 else "s")

    month_rows = [
        Row(
            f"{MONTH_LONG.get(m, m)} ({plural(weeks_per_month[m])})",
            by_month[m]["overall"]["metrics"][key]["mae"],
            by_month[m]["overall"]["n_rides"],
            quoted=True,
        )
        for m in sorted(by_month)
    ]
    week_rows = [
        Row(labels.get(w, w), by_week[w]["overall"]["metrics"][key]["mae"],
            by_week[w]["overall"]["n_rides"])
        for w in sorted(by_week)
    ]  # fmt: skip
    pooled = Row(
        "All, months weighted equally",
        exp3["pooled_equal_weight"]["overall"]["mae_difference"][key],
        pooled_rows["n_rides"],
        pooled=True,
    )
    first, last = sorted(by_month)[0], sorted(by_month)[-1]
    c = Canvas(
        title=CV_TITLE,
        subtitle=[
            "Paired MAE difference, LightGBM minus DB's forecast, on identical forecasts; "
            f"n = {pooled_rows['n_rows']:,} forecasts.",
            "Each week is scored by a model trained only on earlier weeks. 95 % cluster-bootstrap "
            "CIs over rides.",
        ],
        desc="Forest plot of the paired MAE difference in minutes between LightGBM and DB's "
        "forecast with 95 % confidence intervals, for each month (its test weeks pooled) and "
        "each of the nine test weeks, with a zero line and the mean of the three months last. "
        "Negative values favour LightGBM.",
        source=source_line(("EXP-003", exp3), month=f"{first} to {last}"),
        notes=[
            "In September and October DB's forecast often equals the later reported delay "
            "(FAIL-025); both models inherit this,",
            "so sizes are not comparable between months. All: the mean of the three monthly "
            "differences.",
            "Intervals narrower than the marker are hidden.",
        ],
    )
    y = c.header() + 18
    y = forest(
        c,
        [("By month", month_rows), ("By test week", week_rows)],
        pooled,
        Series("lightgbm", "LightGBM", LIGHTGBM.color, LIGHTGBM.shape),
        y,
        "Δ MAE, LightGBM − DB (minutes)",
        "Δ MAE [95 % CI]",
        zero=True,
        sign=True,
        include=(0.05,),
        tick_target=6,
    )
    c.height = y + 60
    return c.render()


# --------------------------------------------------------------------------- entry point

FIGURES: Final[dict[str, tuple[tuple[str, ...], Callable[..., str]]]] = {
    "results-exp002-horizon.svg": (("EXP-002",), horizon_chart),
    "results-exp002-delta.svg": (("EXP-002",), delta_chart),
    "results-exp002-coverage.svg": (("EXP-002",), coverage_chart),
    "data-label-funnel.svg": (("DATASET-2026-11", "INSPECT-2026-11"), funnel_chart),
    "results-exp001-slices.svg": (("EXP-001",), slices_chart),
    "model-feature-importance.svg": (("EXP-002",), importance_chart),
    "results-exp003-weeks.svg": (("EXP-003",), cv_chart),
}


def render(results_dir: Path, out_dir: Path) -> list[Path]:
    """Write every figure whose source results files exist; return the written paths."""
    written: list[Path] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (sources, fn) in FIGURES.items():
        paths = [results_dir / f"{s}.json" for s in sources]
        if not all(p.exists() for p in paths):
            continue
        target = out_dir / name
        target.write_text(fn(*(json.loads(p.read_text()) for p in paths)))
        written.append(target)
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
