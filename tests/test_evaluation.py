"""Metrics, cluster bootstrap, slice reports and baselines."""

from __future__ import annotations

import math

import numpy as np
import polars as pl
import pytest

from stellwerk.evaluation.bootstrap import ClusterSums, cluster_bootstrap, factorize, point_metrics
from stellwerk.evaluation.report import EvalConfig, evaluate, flat_rows
from stellwerk.models.baselines import BASELINES


def test_point_metrics() -> None:
    m = point_metrics(np.array([0.0, 2.0, -3.0, 6.0]))
    assert m["mae"] == pytest.approx(11 / 4)
    assert m["rmse"] == pytest.approx(math.sqrt(49 / 4))
    assert m["bias"] == pytest.approx(5 / 4)
    assert m["within_2"] == 0.5 and m["within_5"] == 0.75
    assert all(math.isnan(v) for v in point_metrics(np.array([])).values())


def test_factorize() -> None:
    codes, k = factorize(["b", "a", "b", "c"])
    assert k == 3 and codes.tolist() == [1, 0, 1, 2]
    empty, k_empty = factorize([])
    assert k_empty == 0 and empty.size == 0


def test_cluster_sums_match_point_metrics() -> None:
    rng = np.random.default_rng(0)
    err = rng.normal(size=200)
    codes, k = factorize(rng.integers(0, 20, 200))
    sums = ClusterSums.from_errors(codes, err, k)
    agg = {m: float(v[0]) for m, v in sums.metrics().items()}
    for m, v in point_metrics(err).items():
        assert agg[m] == pytest.approx(v)


def test_bootstrap_is_deterministic_and_brackets_point() -> None:
    rng = np.random.default_rng(1)
    codes, _ = factorize(rng.integers(0, 50, 500))
    errs = {"a": rng.normal(size=500), "b": rng.normal(size=500) * 2}
    r1 = cluster_bootstrap(codes, errs, reference="a", n_boot=200, seed=7)
    r2 = cluster_bootstrap(codes, errs, reference="a", n_boot=200, seed=7)
    assert r1 == r2
    for model in ("a", "b", "b - a"):
        for m in ("mae", "rmse", "within_2"):
            v = r1[model][m]
            assert v["lo"] <= v["value"] <= v["hi"]
    assert r1["b - a"]["mae"]["lo"] > 0  # b is clearly worse
    assert cluster_bootstrap(codes, {}, n_boot=10) == {}


def test_cluster_bootstrap_wider_than_iid_for_correlated_errors() -> None:
    rng = np.random.default_rng(2)
    rides = np.repeat(np.arange(100), 20)
    err = rng.normal(size=100)[rides] * 3 + rng.normal(size=2000) * 0.1  # shared ride effect
    clustered = cluster_bootstrap(factorize(rides)[0], {"m": err}, n_boot=300)["m"]["mae"]
    iid = cluster_bootstrap(np.arange(2000), {"m": err}, n_boot=300)["m"]["mae"]
    assert (clustered["hi"] - clustered["lo"]) > 2 * (iid["hi"] - iid["lo"])


def frame(n_rides: int = 40, per: int = 5) -> pl.DataFrame:
    rng = np.random.default_rng(3)
    n = n_rides * per
    label = rng.integers(0, 10, n).astype(float)
    return pl.DataFrame(
        {
            "ride_key": np.repeat([f"r{i}" for i in range(n_rides)], per),
            "label_delay_min": label,
            "db_pred_delay_min": label + rng.integers(-1, 2, n),
            "last_obs_delay_min": [None if i % 3 == 0 else float(v) for i, v in enumerate(label)],
            "horizon_bucket": rng.choice(["0-15", "60-120"], n),
            "category": rng.choice(["RE", "ICE"], n),
            "disrupted_day": rng.random(n) > 0.5,
            "ride_started": rng.random(n) > 0.5,
            "has_obs": rng.random(n) > 0.5,
            "is_hub": np.arange(n) < 6,
            "station_name": ["Köln Hbf"] * n,
        }
    )


def test_baselines() -> None:
    df = frame()
    assert BASELINES["schedule"](df).sum() == 0
    assert BASELINES["persistence"](df)[0] == 0.0  # no observation -> schedule
    assert np.array_equal(BASELINES["db_forecast"](df), df["db_pred_delay_min"].to_numpy())


def test_evaluate_slices_worst_first_and_small_slices_without_ci() -> None:
    df = frame()
    preds = {name: fn(df) for name, fn in BASELINES.items()}
    res = evaluate(df, preds, EvalConfig(n_boot=50, min_rides=5))
    assert res["overall"]["n_rows"] == 200 and res["overall"]["n_rides"] == 40
    maes = [s["metrics"]["db_forecast"]["mae"]["value"] for s in res["slices"] if s["metrics"]]
    assert maes == sorted(maes, reverse=True)
    hub = next(s for s in res["slices"] if s["slice"] == "hub" and s["value"] == "Köln Hbf")
    assert hub["n_rides"] == 2 and hub["metrics"] is None
    rows = flat_rows(res, ["db_forecast", "schedule - db_forecast", "missing"])
    assert {r["model"] for r in rows} == {"db_forecast", "schedule - db_forecast"}
    assert rows[0]["slice"] == "overall" and "mae_lo" in rows[0]
