"""Week-level blocked cross-validation (EXP-003/004): weeks, folds, embargo, verdicts, runners."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from stellwerk.dataset.snapshots import FEATURES, HORIZON_BUCKETS
from stellwerk.errors import DataContractError
from stellwerk.evaluation.report import EvalConfig
from stellwerk.experiments import cv, exp003, exp004
from stellwerk.experiments.common import DatasetHandle
from stellwerk.models import gbm
from stellwerk.reporting import tables

MONTHS = ("2026-09", "2026-10", "2026-11")


def test_month_weeks_cut_at_days_8_15_22() -> None:
    weeks = cv.month_weeks("2026-10")
    assert [w.key for w in weeks] == ["2026-10-01", "2026-10-08", "2026-10-15", "2026-10-22"]
    assert weeks[-1].end == datetime(2026, 11, 1)
    assert weeks[-1].label == "22–31 Oct" and weeks[0].month == "2026-10"
    assert cv.month_weeks("2026-11")[-1].label == "22–30 Nov"


def test_weeks_must_be_consecutive() -> None:
    assert len(cv.weeks_for(MONTHS)) == 12
    with pytest.raises(ValueError, match="not consecutive"):
        cv.weeks_for(["2026-09", "2026-11"])


def test_sliding_folds_train_two_weeks_before_validation() -> None:
    folds = cv.sliding_folds(cv.weeks_for(MONTHS))
    assert len(folds) == 9
    first, last = folds[0], folds[-1]
    assert first.test.key == "2026-09-22" and first.val.key == "2026-09-15"
    assert [w.key for w in first.train] == ["2026-09-01", "2026-09-08"]
    # The last fold has EXP-002's split: train 1-14 Nov, validate 15-21 Nov, test 22-30 Nov.
    assert [w.key for w in last.train] == ["2026-11-01", "2026-11-08"]
    assert last.val.key == "2026-11-15" and last.test.key == "2026-11-22"
    assert last.to_json()["month"] == "2026-11"


def test_embargo_filters() -> None:
    fold = cv.sliding_folds(cv.weeks_for(["2026-11"]))[0]  # train 1-14, val 15-21, test 22-30
    t = [datetime(2026, 11, d, 20) for d in (3, 14, 14, 21, 21, 29, 30)]
    label = [
        datetime(2026, 11, 4),  # train, label known early
        datetime(2026, 11, 14, 22),  # train, label known before validation
        datetime(2026, 11, 15, 8),  # train row whose label falls into validation: dropped
        datetime(2026, 11, 21, 22),  # validation
        datetime(2026, 11, 22, 8),  # validation row labelled in the test week: dropped
        datetime(2026, 11, 29, 22),  # test
        datetime(2026, 12, 1, 8),  # test row labelled after the week: dropped
    ]
    df = pl.DataFrame({"t": t, "label_snapshot_ts": label, "i": range(7)})
    assert df.filter(cv.train_filter(fold))["i"].to_list() == [0, 1]
    assert df.filter(cv.val_filter(fold))["i"].to_list() == [3]
    assert df.filter(cv.test_filter(fold))["i"].to_list() == [5]


def _result(diff: str, cis: dict[str, tuple[float, float]]) -> dict[str, Any]:
    def entry(lo: float, hi: float) -> dict[str, Any]:
        return {"metrics": {diff: {"mae": {"value": (lo + hi) / 2, "lo": lo, "hi": hi}}}}

    overall = entry(*cis.pop("overall"))
    slices = [{"slice": "horizon_bucket", "value": b, **entry(*ci)} for b, ci in cis.items()]
    return {"overall": overall, "slices": slices}


def test_verdict_applies_the_preregistered_rule() -> None:
    d = "lightgbm - db_forecast"
    cis = {
        "2026-09": ((-0.3, -0.1), (-0.8, -0.5), (0.01, 0.02)),
        "2026-10": ((-0.2, -0.1), (-0.6, -0.4), (-0.01, 0.02)),
        "2026-11": ((-0.23, -0.19), (-0.7, -0.5), (0.01, 0.03)),
    }
    by_month = {
        m: _result(d, {"overall": o, "120-240": late, "0-15": early})
        for m, (o, late, early) in cis.items()
    }
    weeks = {f"w{i}": _result(d, {"overall": (-0.3, -0.1) if i else (-0.1, 0.1)}) for i in range(9)}
    out = cv.verdict(by_month, d, weeks, buckets=("0-15", "120-240", "overdue"))
    assert out["overall_across_months"] == "better in every month"
    assert out["by_horizon"]["120-240"]["across_months"] == "better in every month"
    assert out["by_horizon"]["0-15"]["by_month"]["2026-10"] == "inconclusive"
    assert out["by_horizon"]["0-15"]["across_months"] == "mixed"
    assert out["by_horizon"]["overdue"]["across_months"] == "mixed"  # absent slice
    assert out["weeks"] == {**out["weeks"], "better": 8, "of": 9, "week_stable": True}
    assert cv.classify({"value": 1, "lo": 0.5, "hi": 2}) == "worse"
    assert cv.across(["worse", "worse"]) == "worse in every month"


def test_pooled_mae_equal_and_row_weights() -> None:
    def stratum(errors: dict[str, list[float]], rides: list[str]) -> cv.Stratum:
        frame = pl.DataFrame({"ride_key": rides, "label_delay_min": [0.0] * len(rides)})
        return cv.stratum(frame, {k: np.array(v) for k, v in errors.items()})

    big = stratum({"a": [1.0] * 6, "b": [2.0] * 6}, ["r1", "r1", "r2", "r2", "r3", "r3"])
    small = stratum({"a": [3.0, 3.0], "b": [2.0, 2.0]}, ["s1", "s2"])
    obs_eq, draws_eq = cv.pooled_mae([big, small], True, n_boot=50, seed=1)
    obs_row, _ = cv.pooled_mae([big, small], False, n_boot=50, seed=1)
    assert obs_eq == pytest.approx({"a": 2.0, "b": 2.0})  # (1 + 3) / 2, (2 + 2) / 2
    assert obs_row == pytest.approx({"a": 12 / 8, "b": 2.0})
    assert draws_eq["a"].shape == (50,)
    summary = cv.pooled_summary(obs_eq, draws_eq, [("a", "b")])
    diff = summary["mae_difference"]["a - b"]
    assert diff["value"] == pytest.approx(0.0) and diff["lo"] <= diff["hi"]
    # Constant errors within each month: every resample gives the same pooled MAE.
    assert summary["mae"]["a"]["lo"] == pytest.approx(2.0)


def test_with_slices_and_dst_exposure() -> None:
    frame = pl.DataFrame(
        {
            "t": [datetime(2026, 10, 25, 1), datetime(2026, 10, 24, 12), datetime(2026, 9, 1)],
            "pa": [datetime(2026, 10, 25, 3, 30), datetime(2026, 10, 24, 14), datetime(2026, 9, 1)],
            "label_time": [
                datetime(2026, 10, 25, 3, 40),
                datetime(2026, 10, 25, 2, 30),
                datetime(2026, 9, 1, 1),
            ],
            "has_obs": [True, True, False],
            "last_obs_age_min": [30.0, 400.0, None],
        }
    )  # fmt: skip
    # Row 0 spans the repeated hour, row 1 arrives inside it, row 2 is in September.
    assert cv.dst_exposure(frame) == 2
    sliced = cv.with_slices(frame)
    assert sliced["obs_age_bucket"].to_list() == ["<2h", ">6h", "none"]
    assert sliced["month"].to_list() == ["2026-10", "2026-10", "2026-09"]


def synthetic_month(
    path: Path, month: str, n_rides: int = 400, per: int = 5, seed: int = 0
) -> Path:
    """A built dataset for one month with the real columns; DB is good early and biased late."""
    rng = np.random.default_rng(seed)
    year, mon = (int(x) for x in month.split("-"))
    start = datetime(year, mon, 1)
    days = (datetime(year + mon // 12, mon % 12 + 1, 1) - start).days
    n = n_rides * per
    t = [start + timedelta(minutes=float(m)) for m in np.sort(rng.uniform(0, days * 1440 - 1, n))]
    horizon = rng.uniform(-10, 240, n)
    obs = rng.integers(0, 15, n).astype(float)
    db = np.where(horizon < 60, obs, 0.0)
    label = np.clip(db + 0.02 * horizon + rng.normal(0, 1, n), -5, None).round()
    bucket = np.select(
        [horizon <= 0, horizon <= 15, horizon <= 30, horizon <= 60, horizon <= 120],
        list(HORIZON_BUCKETS[:5]),
        HORIZON_BUCKETS[5],
    )
    pa = [ti + timedelta(minutes=float(h)) for ti, h in zip(t, horizon, strict=True)]
    cols: dict[str, object] = {
        "id": [f"{month}-s{i}" for i in range(n)],
        "ride_key": [f"{month}-r{i % n_rides}" for i in range(n)],
        "t": t,
        "pa": pa,
        "label_time": [p + timedelta(minutes=float(d)) for p, d in zip(pa, label, strict=True)],
        "label_snapshot_ts": [ti + timedelta(hours=float(h)) for ti, h in
                              zip(t, rng.uniform(0.5, 12, n), strict=True)],
        "label_delay_min": label,
        "horizon_bucket": bucket,
        "category": rng.choice(["RE", "ICE", "S"], n),
        "train_type": rng.choice(["RE", "ICE", "S"], n),
        "station": rng.choice(["8000207", "8000105", "8011160"], n),
        "station_name": "Köln Hbf",
        "is_hub": rng.random(n) > 0.7,
        "disrupted_day": rng.random(n) > 0.8,
        "ride_started": horizon < 60,
        "has_obs": rng.random(n) > 0.5,
        "horizon_min": horizon,
        "db_pred_delay_min": db,
        "last_obs_age_min": rng.uniform(0, 600, n),
    }  # fmt: skip
    for f in FEATURES:
        if f not in cols:
            cols[f] = rng.normal(size=n)
    cols["last_obs_delay_min"] = np.where(rng.random(n) > 0.3, obs, np.nan)
    pl.DataFrame(cols).with_columns(pl.col("last_obs_delay_min").fill_nan(None)).write_parquet(path)
    path.with_suffix(".report.json").write_text(json.dumps({"months": [month]}))
    return path


@pytest.fixture
def months(tmp_path: Path) -> list[Path]:
    return [synthetic_month(tmp_path / f"snapshots-{m}.parquet", m, seed=i)
            for i, m in enumerate(MONTHS)]  # fmt: skip


def test_exp003_and_exp004_run_end_to_end(
    months: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gbm, "BASE_PARAMS", {**gbm.BASE_PARAMS, "min_data_in_leaf": 20})
    results = tmp_path / "results"
    preds = tmp_path / "work" / "exp003-predictions.parquet"
    # Passed out of order: the runner sorts by month.
    out = exp003.run(
        months[::-1], results, preds, n_boot=20, command="test", track=False, max_rounds=30
    )
    assert out["folds"][0]["test_week"] == "2026-09-22"
    assert len(out["folds"]) == 9 and set(out["by_month"]) == set(MONTHS)
    assert set(out["by_week"]) == {f["test_week"] for f in out["folds"]}
    assert out["decision"]["weeks"]["of"] == 9
    assert set(out["pooled_row_weighted"]["row_share_by_month"]) == set(MONTHS)
    eq = out["pooled_equal_weight"]["overall"]["mae_difference"]["lightgbm - db_forecast"]
    assert eq["lo"] <= eq["value"] <= eq["hi"]
    assert out["exp002_check"] is None and out["exp001_check"] is None  # no reference files
    assert out["predictions"]["rows"] == pl.read_parquet(preds).height
    slices = {e["slice"] for e in out["by_month"]["2026-10"]["slices"]}
    assert slices == {"horizon_bucket", "category", "obs_age_bucket"}
    first = out["by_month"]["2026-10"]["slices"][0]["metrics"]
    assert set(first["db_forecast"]) == {"mae", "bias"}  # compact slices
    saved = json.loads((results / "EXP-003.json").read_text())
    assert saved["provenance"]["command"] == "test"

    out4 = exp004.run(months, results, preds, n_boot=20, command="test", track=False,
                      max_rounds=30)  # fmt: skip
    assert "db_pred_delay_min" not in out4["model"]["features"]
    assert len(out4["model"]["features"]) == len(FEATURES) - 3
    assert set(out4["decision"]) == {
        "without_db_vs_db", "without_db_vs_full", "without_db_vs_persistence",
    }  # fmt: skip
    assert set(out4["share_of_gain_over_persistence_without_db"]["by_month"]) == set(MONTHS)
    pair = out4["other_pairs"]["lightgbm_no_db - lightgbm_full"]["by_month"]["2026-11"]
    assert "lightgbm_no_db - lightgbm_full" in pair["overall"]["metrics"]

    # make tables renders both experiments from the results files.
    rendered = tables.render(results)
    assert "## EXP-003, decision" in rendered and "## EXP-004, decision" in rendered
    assert "| Sep | Oct | Nov |" in rendered and "22–30 Nov" in rendered

    # A changed predictions file is refused.
    pl.read_parquet(preds).head(5).write_parquet(preds)
    with pytest.raises(DataContractError):
        exp004.run(months, results, preds, n_boot=5, track=False, max_rounds=5)


def test_exp003_checks_against_exp001_and_exp002(
    months: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gbm, "BASE_PARAMS", {**gbm.BASE_PARAMS, "min_data_in_leaf": 20})
    results = tmp_path / "results"
    results.mkdir()
    nov = exp003.month_baselines(DatasetHandle.open(months[2]), EvalConfig(n_boot=10))[1]
    (results / "EXP-001.json").write_text(json.dumps({"all_weeks": {"overall": nov}}))
    (results / "EXP-002.json").write_text(
        json.dumps(
            {
                "selection_on_val": {"chosen": {"best_iteration": -1}},
                "dataset": {"rows": {"test": 1}},
                "lightgbm_test_mae_by_seed": {"seed0": 1.0},
            }
        )
    )
    out = exp003.run(months, results, tmp_path / "p.parquet", n_boot=10, track=False,
                     max_rounds=10)  # fmt: skip
    assert out["exp001_check"] == {"reproduces_exp001_all_weeks_mae": True}
    assert out["exp002_check"]["pass"] is False  # a different best iteration fails the check


def test_reproduce_exp002_passes_only_on_identical_model(
    months: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gbm, "BASE_PARAMS", {**gbm.BASE_PARAMS, "min_data_in_leaf": 20})
    results = tmp_path / "results"
    results.mkdir()
    reference = {
        "dataset": {"rows": {"train": 0, "val": 0, "test": 0}},
        "selection_on_val": {"chosen": {"best_iteration": 0}},
        "lightgbm_test_mae_by_seed": {"seed0": 0.0},
    }
    (results / "EXP-002.json").write_text(json.dumps(reference))
    first = exp003.reproduce_exp002(months[2], results, max_rounds=30)
    assert first["pass"] is False and first["fold"]["test_week"] == "2026-11-22"
    observed = {k: v[0] for k, v in first["checks_observed_vs_expected"].items()}
    reference = {
        "dataset": {"rows": {k: observed[f"{k}_rows"] for k in ("train", "val", "test")}},
        "selection_on_val": {"chosen": {"best_iteration": observed["best_iteration"]}},
        "lightgbm_test_mae_by_seed": {"seed0": first["test_mae"]},
    }
    (results / "EXP-002.json").write_text(json.dumps(reference))
    # Training is deterministic, so a second run reproduces the first exactly.
    assert exp003.reproduce_exp002(months[2], results, max_rounds=30)["pass"] is True
    assert (results / "EXP-003-REPRO.json").exists()


def test_db_exact_check_counts_by_group(months: list[Path], tmp_path: Path) -> None:
    from stellwerk.experiments import checks

    out = checks.db_exact(months, tmp_path, command="test")
    assert set(out["by_month"]) == set(MONTHS)
    rows = out["by_month"]["2026-09"]
    assert sum(r["n"] for r in rows) == pl.read_parquet(months[0]).height
    assert all(0 <= r["db_equals_reported_share"] <= 1 for r in rows)
    assert (tmp_path / "CHECK-DB-EXACT.json").exists()
