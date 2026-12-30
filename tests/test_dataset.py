"""End-to-end tests of staging, inspection and the leakage-safe dataset builder."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from stellwerk.dataset import pipeline
from stellwerk.dataset.snapshots import FEATURES, SplitSpec, build, check_contract, check_leakage
from stellwerk.errors import (
    ConfigurationError,
    DataContractError,
    LeakageError,
    SchemaDriftError,
)
from stellwerk.history.inspect import inspect
from stellwerk.history.tables import connect, month_files, scalar, stage
from tests.synthetic import SPLIT, write_raw


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    return write_raw(tmp_path / "raw")


@pytest.fixture
def built(raw: Path, tmp_path: Path) -> tuple[pl.DataFrame, object]:
    con = connect()
    stage(con, raw, ["2026-11"])
    out = tmp_path / "ds.parquet"
    report = build(con, out, SPLIT)
    return pl.read_parquet(out), report


def row(df: pl.DataFrame, stop_id: str, t: str) -> dict[str, object]:
    hit = df.filter((pl.col("id") == stop_id) & (pl.col("t").dt.strftime("%H:%M") == t))
    assert hit.height == 1, f"expected one row for {stop_id} at {t}, got {hit.height}"
    return hit.row(0, named=True)


def test_stage_counts_and_ride_key(raw: Path) -> None:
    con = connect()
    counts = stage(con, raw, ["2026-11"])
    assert counts == {"stops": 11, "changes": 21}
    keys = {r[0] for r in con.execute("SELECT DISTINCT ride_key FROM stops").fetchall()}
    assert "111-2611100800" in keys  # date part kept: train_line_ride_id alone repeats daily


def test_stage_rejects_missing_files_and_columns(tmp_path: Path, raw: Path) -> None:
    with pytest.raises(ConfigurationError):
        stage(connect(), tmp_path / "nothing", ["2026-11"])
    bad = tmp_path / "bad"
    for table in ("monthly_processed_data", "monthly_processed_data_change"):
        p = bad / table / "data-2026-11.parquet"
        p.parent.mkdir(parents=True)
        pq.write_table(pa.table({"id": [1]}), p)
    with pytest.raises(SchemaDriftError):
        stage(connect(), bad, ["2026-11"])


def test_pending_examples_and_features(built: tuple[pl.DataFrame, object]) -> None:
    df, _ = built
    b = row(df, "111-2611100800-2", "08:10")
    assert b["db_pred_delay_min"] == 5 and b["label_delay_min"] == 6
    assert b["horizon_bucket"] == "15-30" and b["horizon_min"] == 20
    assert b["last_obs_delay_min"] == 3 and b["last_obs_seq_gap"] == 1
    assert b["ride_started"] is True and b["split"] == "train"


def test_no_observation_from_after_t(built: tuple[pl.DataFrame, object]) -> None:
    df, _ = built
    c = row(df, "111-2611100800-3", "08:12")
    # The +6 departure at B was only seen at 08:50, after t = 08:12.
    assert c["last_obs_delay_min"] == 3
    d = row(df, "111-2611100800-4", "08:55")
    assert d["last_obs_delay_min"] == 6 and d["last_obs_seq_gap"] == 2


def test_overdue_trains_are_kept(built: tuple[pl.DataFrame, object]) -> None:
    df, _ = built
    f = row(df, "333-2611100700-1", "08:05")
    assert f["horizon_bucket"] == "overdue" and f["horizon_min"] == -5
    assert f["label_delay_min"] == 16


def test_unobserved_cancelled_and_implausible_rows_dropped(
    built: tuple[pl.DataFrame, object],
) -> None:
    df, report = built
    ids = set(df["id"].to_list())
    assert "222-2611100900-1" not in ids  # final time never observed after the event
    assert "555-2611100800-1" not in ids  # cancelled arrival
    assert "444-2611102300-1" not in ids  # +1426 min rollover artefact
    assert report.counts["excluded_implausible_db_time"] == 1  # type: ignore[attr-defined]


def test_embargo_and_splits(built: tuple[pl.DataFrame, object]) -> None:
    df, report = built
    assert "888-2611140800-1" not in set(df["id"].to_list())
    assert set(df["split"].to_list()) == {"train", "val", "test"}
    assert report.counts["rows_test"] == 1  # type: ignore[attr-defined]
    assert row(df, "666-2611160800-1", "08:00")["category"] == "ICE"
    # Operator brand "HLB" with line "RB90" is a regional train, not "other" (FAIL-014).
    assert row(df, "777-2611230800-1", "08:00")["category"] == "RB"


def test_features_present(built: tuple[pl.DataFrame, object]) -> None:
    df, _ = built
    assert set(FEATURES) <= set(df.columns)


def test_check_leakage_detects_future_information(raw: Path) -> None:
    con = connect()
    con.execute(
        """
        CREATE TABLE ex AS SELECT
            TIMESTAMP '2026-11-10 08:00' AS t,
            TIMESTAMP '2026-11-10 08:05' AS last_obs_snapshot_ts,
            TIMESTAMP '2026-11-10 07:59' AS last_obs_event_time,
            1 AS last_obs_seq_gap, true AS label_observed,
            TIMESTAMP '2026-11-10 18:00' AS label_snapshot_ts,
            TIMESTAMP '2026-11-10 09:00' AS label_time
        """
    )
    with pytest.raises(LeakageError, match="observation snapshot after t"):
        check_leakage(con, "ex")


def test_check_contract_rejects_nulls() -> None:
    con = connect()
    con.execute(
        """
        CREATE TABLE ex AS SELECT NULL::VARCHAR AS id, 'r' AS ride_key, TIMESTAMP '2026-11-10' AS t,
            1.0 AS label_delay_min, 1.0 AS db_pred_delay_min, 10.0 AS horizon_min, 'RE' AS category
        """
    )
    with pytest.raises(DataContractError):
        check_contract(con, "ex")


def test_split_spec_validates_order() -> None:
    with pytest.raises(ValueError):
        SplitSpec(date(2026, 11, 2), date(2026, 11, 1), date(2026, 11, 3), date(2026, 11, 4))


def test_inspect_reports_snapshot_semantics(raw: Path) -> None:
    con = connect()
    stage(con, raw, ["2026-11"])
    out = inspect(con, month_files(raw, "monthly_processed_data_change", ["2026-11"]))
    assert out["change_rows_raw"] == 21
    assert out["change_rows_with_planned_arrival_share"] == 0.0
    assert out["ride_ids"]["ride_days"] == 8
    assert 0 < out["label_observed_share_stops_with_pending_forecast"] < 1
    assert {"runs", "median_run_minutes"} <= set(out["snapshot_runs"])


def test_pipeline_writes_reports(raw: Path, tmp_path: Path) -> None:
    files = [
        {"path": "monthly_processed_data/data-2026-11.parquet", "sha256": "00"},
        {"path": "monthly_processed_data/data-2026-10.parquet", "sha256": "11"},
    ]
    (raw / "manifest.json").write_text(
        json.dumps({"repo_id": "x", "revision": "r", "files": files})
    )
    results = tmp_path / "results"
    path = pipeline.run_inspect(raw, ["2026-11"], tmp_path / "work", results, "test")
    inspected = json.loads(path.read_text())
    assert inspected["source"]["revision"] == "r"
    # Only the months that were built are cited as their source.
    assert inspected["source"]["files"] == {
        "monthly_processed_data/data-2026-11.parquet": "sha256:00"
    }
    out = pipeline.run_build(raw, ["2026-11"], tmp_path / "work", results, "test")
    report = json.loads((results / "DATASET-2026-11.json").read_text())
    assert report["output"]["fingerprint"].startswith("sha256:")
    assert report["split"] == {
        "start": "2026-11-01",
        "val_start": "2026-11-15",
        "test_start": "2026-11-22",
        "end": "2026-12-01",
    }
    assert out.exists() and out.with_suffix(".report.json").exists()


def test_split_for_months_applies_the_november_rule() -> None:
    # November reproduces the split of EXP-001/002 exactly.
    assert pipeline.split_for(["2026-11"]) == SPLIT
    assert pipeline.split_for(["2026-09"]) == SplitSpec(
        date(2026, 9, 1), date(2026, 9, 15), date(2026, 9, 22), date(2026, 10, 1)
    )
    # December rolls over the year; several months train on everything before the last month.
    assert pipeline.split_for(["2026-12", "2026-11"]) == SplitSpec(
        date(2026, 11, 1), date(2026, 12, 15), date(2026, 12, 22), date(2027, 1, 1)
    )
    with pytest.raises(ConfigurationError):
        pipeline.split_for(["2026-13"])


def test_scalar_handles_null() -> None:
    assert scalar(connect(), "SELECT NULL") == 0.0
