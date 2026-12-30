"""The source-neutral feature module: golden digests, schema contract, adapters and parity."""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from stellwerk import cli, gtfs_tables
from stellwerk.dataset.snapshots import DEFAULT_SPLIT, build
from stellwerk.errors import ConfigurationError, DataContractError, SchemaDriftError
from stellwerk.features import golden, gtfs_rt, parity, piebro, schema
from stellwerk.features.compute import build_features
from stellwerk.features.digest import parquet_digest, table_digest
from stellwerk.history.tables import connect, stage
from tests import synthetic, synthetic_live, synthetic_random

# Content digests of the datasets built from the two synthetic months by the dataset builder as
# it was on main (commit 8273b6e) before the feature module existed. The refactored builder must
# reproduce them bit for bit; the same check on the real months is `stellwerk golden`
# (results/GOLDEN-FEATURES.json).
GOLDEN_RULES = "sha256:a1706cbe468814fb091eb944bcc7ad2521752f77319933f48e9dad77655e8fa7"
GOLDEN_RANDOM = "sha256:7b8792264aa59db7bea6a1795012043371ab3dde3fa7f84623071803878a4a1f"


def _build(raw: Path, out: Path, split: object) -> Path:
    con = connect()
    stage(con, raw, ["2026-11"])
    build(con, out, split)  # type: ignore[arg-type]
    return out


def test_golden_rule_fixture(tmp_path: Path) -> None:
    raw = synthetic.write_raw(tmp_path / "raw")
    assert parquet_digest(_build(raw, tmp_path / "ds.parquet", synthetic.SPLIT)).digest == (
        GOLDEN_RULES
    )


def test_golden_random_month(tmp_path: Path) -> None:
    raw = synthetic_random.write_raw(tmp_path / "raw")
    digest = parquet_digest(_build(raw, tmp_path / "ds.parquet", DEFAULT_SPLIT))
    assert digest.rows == 539
    assert digest.digest == GOLDEN_RANDOM


def test_digest_ignores_row_order_and_sees_every_bit() -> None:
    base = pa.table(
        {
            "t": pa.array([1, 2, 3], pa.int64()),
            "id": ["a", "b", "c"],
            "x": pa.array([0.0, None, 1.5]),
            "s": ["x", None, ""],
            "b": [True, None, False],
            "ts": pa.array([1000, None, 3000], pa.timestamp("ns")),
        }
    )
    shuffled = base.take([2, 0, 1])
    assert table_digest(base).digest == table_digest(shuffled).digest
    neg_zero = base.set_column(2, "x", pa.array([-0.0, None, 1.5]))
    assert table_digest(neg_zero).differing_columns(table_digest(base)) == ["x"]
    null_vs_empty = base.set_column(3, "s", pa.array(["x", "", ""]))
    assert table_digest(null_vs_empty).differing_columns(table_digest(base)) == ["s"]
    as_us = base.set_column(5, "ts", base["ts"].cast(pa.timestamp("us")))
    assert table_digest(as_us).differing_columns(table_digest(base)) == ["ts"]
    assert table_digest(base.drop_columns(["b"])).differing_columns(table_digest(base)) == ["b"]


def test_digest_rejects_bad_keys_and_types() -> None:
    with pytest.raises(DataContractError, match="not in table"):
        table_digest(pa.table({"t": [1]}))
    with pytest.raises(DataContractError, match="uniquely"):
        table_digest(pa.table({"t": [1, 1], "id": ["a", "a"]}))
    with pytest.raises(DataContractError, match="does not support"):
        table_digest(pa.table({"t": [1], "id": ["a"], "l": pa.array([[1]])}))


def test_schema_check_rejects_drift_and_broken_keys() -> None:
    con = connect()
    con.execute("CREATE TABLE stops AS SELECT 1 AS id")
    con.execute("CREATE VIEW plan AS SELECT 'k' AS stop_key")
    with pytest.raises(SchemaDriftError, match="plan has columns"):
        schema.check(con, ("plan",))
    cols = ", ".join(f"NULL::{t} AS {c}" for c, t in schema.PLAN.items())
    con.execute(f"CREATE OR REPLACE VIEW plan AS SELECT {cols} FROM range(2)")
    ev = ", ".join(f"NULL::{t} AS {c}" for c, t in schema.EVENTS.items())
    con.execute(f"CREATE OR REPLACE VIEW events AS SELECT {ev}")
    with pytest.raises(DataContractError, match="null key"):
        schema.check(con)


def test_piebro_adapter_exposes_the_schema(tmp_path: Path) -> None:
    con = connect()
    stage(con, synthetic.write_raw(tmp_path / "raw"), ["2026-11"])
    piebro.create_views(con)
    assert schema.describe(con, "events")["snapshot_ts"].startswith("TIMESTAMP")
    assert con.execute("SELECT count(*) FROM plan").fetchall()[0][0] == 11


@pytest.fixture
def live(tmp_path: Path) -> tuple[list[Path], list[str]]:
    zips = synthetic_live.write_static(tmp_path / "static")
    root = synthetic_live.write_archive(tmp_path / "live")
    return zips, sorted(str(p) for p in root.rglob("*.parquet"))


def test_static_tables_keep_feeds_apart(live: tuple[list[Path], list[str]]) -> None:
    zips, _ = live
    con = connect()
    counts = gtfs_tables.load(con, zips)
    assert counts["gtfs_stops"] == 8 and counts["gtfs_trips"] == 4
    routes = con.execute(
        "SELECT feed, route_short_name FROM gtfs_routes WHERE route_id = 'r1' ORDER BY feed"
    ).fetchall()
    assert routes == [("fv_free", "ICE 23"), ("rv_free", "RE1")]
    overlap = gtfs_tables.id_overlap(zips)
    assert overlap["routes"] == {"ids": 3, "shared": 1, "shared_and_different": 1}
    assert overlap["stops"]["shared"] == 7 and overlap["stops"]["shared_and_different"] == 0
    running = {
        day: sorted(
            r[0]
            for r in con.execute(
                f"SELECT trip_id FROM gtfs_trips WHERE (feed, service_id) IN "
                f"{gtfs_tables.active_services(day)}"
            ).fetchall()
        )
        for day in ("2026-12-17", "2026-12-19", "2026-12-24")
    }
    assert running == {
        "2026-12-17": ["T1", "T2", "T3"],
        "2026-12-19": ["T1", "T2", "T3"],  # Saturday: rv s1 added by exception
        "2026-12-24": ["T2", "T3"],  # fv s1 removed by exception
    }


def test_gtfs_local_time_follows_noon_minus_12h() -> None:
    con = connect()
    sql = gtfs_tables.local_time_sql("DATE '2026-10-25'", "5400")
    (value,) = con.execute(f"SELECT {sql}").fetchall()[0]
    # 01:30 on the day daylight saving ends: "noon minus 12 h" is 01:00 CEST, so 02:30 CEST.
    assert value == datetime(2026, 10, 25, 2, 30)
    assert parity.gtfs_local(date(2026, 10, 25), 5400) == value
    assert parity.gtfs_local(date(2026, 12, 17), 25 * 3600 + 1800) == datetime(2026, 12, 18, 1, 30)


def test_gtfs_rt_adapter_rules(live: tuple[list[Path], list[str]]) -> None:
    zips, files = live
    con = connect()
    gtfs_tables.load(con, zips)
    assert gtfs_rt.stage_archive(con, files) == 16
    con.execute("CREATE TABLE eva_of AS SELECT 'P2' AS gtfs_parent_stop_id, '08000002' AS station")
    counts = gtfs_rt.create_tables(con, station_of="eva_of")
    assert counts.rows_without_static_trip == 1 and counts.rows_without_static_stop == 1
    plan = {r[0]: r for r in con.execute("SELECT * FROM plan").fetchall()}
    t1 = [plan[f"T1|20261217-{i}"] for i in range(1, 5)]
    assert [r[2] for r in t1] == ["gtfs:P1", "08000002", "gtfs:P3", "gtfs:P4"]
    assert t1[0][7] is None and t1[0][8] == datetime(2026, 12, 17, 23, 50)  # origin: no arrival
    assert t1[1][7] == datetime(2026, 12, 18, 0, 20)  # 24:20:30, truncated to the minute
    assert t1[3][8] is None and t1[3][9] is True  # terminus: no departure; skipped -> cancelled
    assert t1[0][4] == "ICE" and plan["T3|20261217-1"][11] is True  # REPLACEMENT trip
    events = con.execute(
        "SELECT arr_time FROM events WHERE stop_key = 'T1|20261217-2' ORDER BY snapshot_ts"
    ).fetchall()
    # +150 s and +200 s on 00:20:30, truncated to the minute.
    assert [e[0] for e in events] == [datetime(2026, 12, 18, 0, 23), datetime(2026, 12, 18, 0, 23)]
    (absolute,) = con.execute(
        "SELECT arr_time FROM events WHERE stop_key = 'T3|20261217-3'"
    ).fetchall()[0]
    assert absolute == datetime(2026, 12, 18, 0, 41)  # absolute UTC time, local and truncated
    con.execute(
        "CREATE OR REPLACE TABLE eva_of AS SELECT 'P2' AS gtfs_parent_stop_id, x AS station "
        "FROM (VALUES ('a'), ('b')) v(x)"
    )
    with pytest.raises(DataContractError, match="several stations"):
        gtfs_rt.create_tables(con, station_of="eva_of")


def test_state_grid_carries_the_latest_value(live: tuple[list[Path], list[str]]) -> None:
    zips, files = live
    con = connect()
    gtfs_tables.load(con, zips)
    gtfs_rt.stage_archive(con, files)
    counts = gtfs_rt.create_tables(con, snapshot_every_s=600)
    # T1 origin was written once, at the first poll; on the grid it also exists at the second.
    origin = con.execute("SELECT count(*) FROM events WHERE stop_key = 'T1|20261217-1'").fetchall()[
        0
    ][0]
    assert origin == 2 and counts.events > counts.archive_rows - 3
    build_features(con, datetime(2026, 12, 17), datetime(2026, 12, 19))
    pending = con.execute(
        "SELECT station_pending FROM features WHERE station = 'gtfs:P2' ORDER BY t LIMIT 1"
    ).fetchall()[0][0]
    assert pending == 2  # T1 and T3 both pending at Bdorf


@pytest.mark.parametrize("every", [None, 600])
def test_adapter_parity_on_synthetic_archive(
    live: tuple[list[Path], list[str]], tmp_path: Path, every: int | None
) -> None:
    zips, files = live
    result = parity.compare(
        files,
        zips,
        tmp_path / "work",
        datetime(2026, 12, 17),
        datetime(2026, 12, 19),
        snapshot_every_s=every,
    )
    assert result.via_gtfs_rt.rows > 0
    assert result.identical, result.via_piebro.differing_columns(result.via_gtfs_rt)


def test_station_mean_does_not_depend_on_row_order() -> None:
    """FAIL-019: a floating-point sum depended on the order rows reached the window."""
    base = datetime(2026, 12, 17, 12, 0)
    rng = random.Random(7)
    plan, events = [], []
    for i in range(60):  # 60 trains pending at one station in one snapshot
        planned = base + timedelta(minutes=20 + i)
        plan.append(
            {"stop_key": f"r{i}-2", "ride_key": f"r{i}", "station": "X", "station_name": "X",
             "train_type": "RE", "category": "RE", "seq": 2, "planned_arr": planned,
             "planned_dep": None, "arrival_canceled": False, "additional_stop": False,
             "replacement_train": False}
        )  # fmt: skip
        delay = timedelta(seconds=rng.randrange(-120, 900))  # whole seconds, fractional minutes
        events.append(
            {"stop_key": f"r{i}-2", "snapshot_ts": base, "arr_time": planned + delay,
             "dep_time": None}
        )  # fmt: skip
    digests = set()
    for seed in range(5):
        random.Random(seed).shuffle(plan)
        random.Random(seed + 100).shuffle(events)
        con = connect()
        con.register("p", pa.Table.from_pylist(plan))
        con.register("e", pa.Table.from_pylist(events))
        cols = ", ".join(f"CAST({c} AS {t}) AS {c}" for c, t in schema.PLAN.items())
        con.execute(f"CREATE TABLE plan AS SELECT {cols} FROM p")
        cols = ", ".join(f"CAST({c} AS {t}) AS {c}" for c, t in schema.EVENTS.items())
        con.execute(f"CREATE TABLE events AS SELECT {cols} FROM e")
        schema.check(con)
        build_features(con, base, base + timedelta(days=1))
        feats = con.sql("SELECT * FROM features").to_arrow_table()
        assert feats.num_rows == 60
        digests.add(table_digest(feats).columns["station_mean_db_delay_min"])
    assert len(digests) == 1


def test_parity_and_golden_commands(
    live: tuple[list[Path], list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zips, files = live
    archive = Path(files[0]).parents[2]
    out = tmp_path / "PARITY.json"
    code = cli.main(
        ["parity", "--archive", str(archive), "--static", *map(str, zips), "--work",
         str(tmp_path / "pw"), "--out", str(out)]
    )  # fmt: skip
    assert code == 0 and json.loads(out.read_text())["identical"] is True

    raw = synthetic_random.write_raw(tmp_path / "raw")
    reference = _build(raw, tmp_path / "ref" / "snapshots-2026-11.parquet", DEFAULT_SPLIT)
    results = tmp_path / "results"
    results.mkdir()
    record: dict[str, dict[str, object]] = {
        "output": {"fingerprint": "sha256:" + "0" * 64},
        "provenance": {"git_sha": "abc"},
        "counts": {"after_embargo": 539},
    }
    (results / "DATASET-2026-11.json").write_text(json.dumps(record))
    gold = tmp_path / "GOLDEN.json"
    args = [
        *("golden", "--months", "2026-11", "--raw", str(raw), "--work", str(tmp_path / "gw")),
        *("--results", str(results), "--reference", str(reference.parent), "--out", str(gold)),
    ]
    assert cli.main(args) == 1  # the recorded fingerprint is not the file's
    payload = json.loads(gold.read_text())["months"]["2026-11"]
    assert payload["content_identical"] is True and payload["fingerprint_identical"] is False
    record["output"]["fingerprint"] = payload["candidate"]["fingerprint"]
    (results / "DATASET-2026-11.json").write_text(json.dumps(record))
    assert cli.main(args) == 0
    no_ref = golden.run(["2026-11"], raw, tmp_path / "gw", results, None, gold, "test")
    assert no_ref["identical"] is True and no_ref["months"]["2026-11"]["content_identical"] is None
    with pytest.raises(ConfigurationError):
        golden.run(["2026-10"], raw, tmp_path / "gw", results, None, gold, "test")
    with pytest.raises(ConfigurationError):
        parity.run(tmp_path / "empty", zips, tmp_path / "pw", out, "test")


def test_static_loader_rejects_missing_files(tmp_path: Path) -> None:
    import zipfile

    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("stops.txt", "stop_id,stop_name\n")
    with pytest.raises(SchemaDriftError, match="lacks columns"):
        gtfs_tables.load(connect(), [bad])
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("agency.txt", "x\n")
    with pytest.raises(SchemaDriftError, match="missing"):
        gtfs_tables.load(connect(), [bad])


def test_live_rendering_matches_piebro_layout(live: tuple[list[Path], list[str]]) -> None:
    zips, files = live
    rows = pq.read_table(files[0]).to_pylist()
    stops, changes = parity.live_as_piebro(rows, zips, station_of={"P2": "08000002"})
    ids = stops.column("id").to_pylist()
    assert "T1|20261217-2" in ids and stops.schema == parity.STOPS_SCHEMA
    assert changes.num_rows > 0 and set(changes.column("eva").to_pylist()) >= {"08000002"}
