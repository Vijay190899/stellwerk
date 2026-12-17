"""LightGBM wrapper and both experiment runners on a small synthetic dataset."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from stellwerk.dataset.snapshots import FEATURES, HORIZON_BUCKETS
from stellwerk.experiments import exp001, exp002
from stellwerk.models import gbm


def synthetic_dataset(path: Path, n_rides: int = 300, per: int = 6, seed: int = 0) -> Path:
    """A dataset with the real column set where DB is good and the label has a learnable bias."""
    rng = np.random.default_rng(seed)
    n = n_rides * per
    horizon = rng.uniform(-10, 240, n)
    obs = rng.integers(0, 15, n).astype(float)
    db = np.where(horizon < 60, obs, 0.0)
    label = np.clip(db + 0.02 * horizon + rng.normal(0, 1, n), -5, None).round()
    bucket = np.select(
        [horizon <= 0, horizon <= 15, horizon <= 30, horizon <= 60, horizon <= 120],
        list(HORIZON_BUCKETS[:5]),
        HORIZON_BUCKETS[5],
    )
    split = np.repeat(rng.choice(["train", "val", "test"], n_rides, p=[0.6, 0.2, 0.2]), per)
    cols: dict[str, object] = {
        "id": [f"s{i}" for i in range(n)],
        "ride_key": np.repeat([f"r{i}" for i in range(n_rides)], per),
        "split": split,
        "label_delay_min": label,
        "horizon_bucket": bucket,
        "db_pred_bucket": np.where(db < 1, "<1", "1-5"),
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
    }
    for f in FEATURES:
        if f not in cols:
            cols[f] = rng.normal(size=n)
    cols["last_obs_delay_min"] = np.where(rng.random(n) > 0.3, obs, np.nan)
    pl.DataFrame(cols).with_columns(pl.col("last_obs_delay_min").fill_nan(None)).write_parquet(path)
    cells = [
        {"horizon_bucket": b, "db_pred_bucket": d, "candidates": 10, "observed": 5}
        for b in HORIZON_BUCKETS
        for d in ("<1", "1-5")
    ]
    path.with_suffix(".report.json").write_text(
        json.dumps({"observation_cells": cells, "counts": {}})
    )
    return path


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    return synthetic_dataset(tmp_path / "ds.parquet")


def test_encoder_maps_unseen_to_zero() -> None:
    train = pl.DataFrame(
        {
            "category": ["RE", "RE", "S"],
            "train_type": ["RE", "RE", "S"],
            "station": ["a", "a", "b"],
            "x": [1.0, 2.0, 3.0],
        }
    )
    enc = gbm.FeatureEncoder(
        features=("x", "category", "station"), categorical=("category", "train_type", "station")
    ).fit(train)
    test = pl.DataFrame(
        {
            "category": ["RE", "ICE"],
            "train_type": ["RE", None],
            "station": ["b", "zzz"],
            "x": [5.0, None],
        }
    )
    x = enc.transform(test)
    assert x.shape == (2, 3)
    assert x[0, 1] == 1 and x[1, 1] == 0 and x[1, 2] == 0
    assert np.isnan(x[1, 0])
    assert enc.categorical_indices == [1, 2]


def test_residual_target_round_trip(dataset: Path) -> None:
    df = pl.read_parquet(dataset)
    y = gbm.make_target(df, "residual")
    back = gbm.to_delay(df, y, "residual")
    assert np.allclose(back, df["label_delay_min"].to_numpy())
    assert np.array_equal(gbm.to_delay(df, y, "direct"), y)


def test_train_predict_importance(dataset: Path) -> None:
    df = pl.read_parquet(dataset)
    tr, va = df.filter(pl.col("split") == "train"), df.filter(pl.col("split") == "val")
    enc = gbm.FeatureEncoder().fit(tr)
    model = gbm.train(
        enc.transform(tr), gbm.make_target(tr, "direct"),
        enc.transform(va), gbm.make_target(va, "direct"),
        enc.categorical_indices, FEATURES, "l2", "direct", seed=0, max_rounds=50,
        extra={"min_data_in_leaf": 20},
    )  # fmt: skip
    pred = gbm.predict(model, enc.transform(va))
    assert pred.shape == (va.height,)
    imp = gbm.importance(model, FEATURES)
    assert imp[0]["gain_share"] >= imp[-1]["gain_share"]
    assert sum(r["gain_share"] for r in imp) == pytest.approx(1.0)


def test_exp001_runs_without_mlflow(dataset: Path, tmp_path: Path) -> None:
    out = exp001.run(dataset, tmp_path / "results", n_boot=20, command="test", track=False)
    saved = json.loads((tmp_path / "results" / "EXP-001.json").read_text())
    assert saved["experiment"] == "EXP-001" and saved["provenance"]["command"] == "test"
    db = out["all_weeks"]["overall"]["metrics"]["db_forecast"]["mae"]
    assert db["lo"] <= db["value"] <= db["hi"]
    assert set(out["selection_sensitivity"]["reweighted_mae"]) == {
        "schedule",
        "persistence",
        "db_forecast",
    }


def test_exp002_runs_and_tracks(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gbm, "BASE_PARAMS", {**gbm.BASE_PARAMS, "min_data_in_leaf": 20})
    monkeypatch.setattr(exp002, "GRID", (("l2", "direct"), ("l2", "residual")))
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    monkeypatch.setattr("stellwerk.tracking.DEFAULT_TRACKING_URI", uri)
    from stellwerk import tracking

    original = tracking.log_mlflow
    monkeypatch.setattr(
        exp002, "log_mlflow", lambda *a, **k: original(*a, **{**k, "tracking_uri": uri})
    )
    out = exp002.run(dataset, tmp_path / "results", n_boot=20, command="test", max_rounds=40)
    assert out["selection_on_val"]["chosen"]["objective"] == "l2"
    assert set(out["mlflow_run_ids"]) == {"lightgbm_seed0", "lightgbm_seed1", "lightgbm_seed2"}
    cov = out["intervals_80"]["lightgbm_quantile"][0]
    assert cov["horizon_bucket"] == "all" and 0 <= cov["coverage"] <= 1
    assert (
        out["intervals_80"]["db_plus_empirical_residual_quantiles"][0]["n"]
        == out["dataset"]["rows"]["test"]
    )
