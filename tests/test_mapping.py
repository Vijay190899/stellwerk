"""Station map rules, timetable check helpers and the piebro raw-day parser."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from stellwerk import cli, gtfs_tables
from stellwerk.errors import ConfigurationError, DataContractError, SchemaDriftError
from stellwerk.experiments import exp005
from stellwerk.history import raw
from stellwerk.history.tables import connect
from stellwerk.mapping import stations as sm
from stellwerk.mapping import timetable as tt
from tests import synthetic_live

NAMES = [
    ("Frankfurt(Main)Hbf", "frankfurtmainhbf"),
    ("Frankfurt (Main) Hauptbahnhof", "frankfurtmainhbf"),
    ("Aachen, Hbf", "aachenhbf"),
    ("Köln Messe/Deutz", "koelnmessedeutz"),
    ("Sankt Augustin", "staugustin"),
    ("St. Ingbert", "stingbert"),
    ("Hauptstraße", "hauptstr"),
    ("Görlitz Bahnhof", "goerlitzbf"),
    (None, ""),
]


@pytest.mark.parametrize(("name", "key"), NAMES)
def test_normalise(name: str | None, key: str) -> None:
    assert sm.normalise(name) == key


def test_name_variants() -> None:
    assert sm.name_keys("Musterdorf, Bahnhof") == ["musterdorfbf", "musterdorf"]
    assert sm.name_keys("Musterdorf Hbf") == ["musterdorfhbf"]
    assert "reeperbahn" in sm.name_variants("Hamburg, Reeperbahn")
    assert "berlinwarschauerstr" in sm.name_variants("S+U Warschauer Str. (Berlin)")
    assert "berlinsuedkreuz" in sm.name_variants("S Südkreuz Bhf (Berlin)")
    assert "horka" in sm.name_variants("Horka (OL) Bahnhof")
    assert "hirschfelde" in sm.name_variants("Hirschfelde/Neiße Bahnhof")
    assert "leipzighbf" not in sm.name_variants("Leipzig Hbf (tief)")  # a level is a station
    assert sm.name_variants("Aachen, Hbf") == []  # "Hbf" alone is too generic
    assert sm.name_variants(None) == []


def _gtfs(con: Any, stops: list[tuple[str, str, str | None, float, float]]) -> sm.Parents:
    con.execute(
        "CREATE OR REPLACE TABLE gtfs_stops (stop_id VARCHAR, stop_name VARCHAR, "
        "parent_id VARCHAR, lat DOUBLE, lon DOUBLE, location_type INTEGER)"
    )
    for sid, name, parent, lat, lon in stops:
        con.execute(
            "INSERT INTO gtfs_stops VALUES (?, ?, ?, ?, ?, 0)", [sid, name, parent or sid, lat, lon]
        )
    return sm.Parents.load(con)


STOPS = [
    ("G", "Görlitz Bahnhof", None, 51.1468, 14.9783),
    ("Gc", "Görlitz", "G", 51.1468, 14.9784),
    ("G8", "Görlitz Gl. 8", None, 51.14676, 14.97883),  # a platform as its own station
    ("E1", "Erfurt, Hauptbahnhof", None, 50.9723, 11.0381),
    ("E2", "Erfurt Hbf", None, 50.9725, 11.0385),  # the same station twice
    ("F", "Frankfurt (Main) Hauptbahnhof", None, 50.10716, 8.663763),
    ("Ft", "Frankfurt (Main) Hauptbahnhof tief", None, 50.107166, 8.662505),
    ("N1", "Neustadt Bahnhof", None, 49.0, 8.0),
    ("N2", "Neustadt Bahnhof", None, 50.0, 10.0),  # same name far away: ambiguous
    ("W", "Wismar", None, 53.9, 11.4),
]


def test_parents_cluster_platforms_and_duplicates() -> None:
    p = _gtfs(connect(), STOPS)
    assert p.cluster["G8"] == p.cluster["G"] == p.cluster["Gc"] == "G"  # most children wins
    assert p.cluster["E1"] == p.cluster["E2"]
    assert p.cluster["Ft"] != p.cluster["F"]  # "tief" stays a station of its own
    assert len(p.ids) == 7
    assert p.by_name("Görlitz") == "G" and p.by_name("Neustadt") is None
    assert p.by_name("Unknown") is None


def test_station_rules() -> None:
    p = _gtfs(connect(), STOPS)
    st = sm.DbStation

    def m(s: sm.DbStation, exc: sm.Exception_ | None = None) -> dict[str, object]:
        return sm.map_station(s, p, exc)

    assert m(st("1", "Görlitz", None, 51.1467, 14.9788))["method"] == "name+coord"
    assert m(st("2", "Wismar", None, None, None))["method"] == "name"
    assert m(st("3", "Anderswo", None, 50.97226, 11.0382))["method"] == "coord"
    far = m(st("4", "Wismar", None, 48.0, 9.0))
    assert far["gtfs_parent_stop_id"] is None and far["reason"] == "name match too far away"
    conflict = m(st("5", "Frankfurt (Main) Hbf", None, 50.107110, 8.662561))
    assert str(conflict["reason"]).startswith("conflict")
    assert m(st("6", None, "Nirgendwo", None, None))["reason"] == "no candidate, no coordinates"
    assert m(st("7", "Nirgendwo", None, 47.0, 7.0))["reason"] == "no candidate"
    exc = sm.Exception_("5", "map", "Frankfurt (Main) Hauptbahnhof tief", 50.107166, 8.662505, "x")
    reviewed = m(st("5", "Frankfurt (Main) Hbf", None, 50.107110, 8.662561), exc)
    assert reviewed["gtfs_parent_stop_id"] == "Ft" and reviewed["confidence"] == "high"
    none = sm.Exception_("7", "none", "", None, None, "closed")
    assert m(st("7", "X", None, None, None), none)["method"] == "reviewed"
    missing = sm.Exception_("8", "map", "Gone", None, None, "x")
    assert "not found" in str(m(st("8", "X", None, None, None), missing)["reason"])
    assert sm.resolve_exception(sm.Exception_("9", "map", "Wismar", None, None, "x"), p) == "W"


def test_exception_list_contract() -> None:
    assert sm.load_exceptions()  # the packaged list parses
    assert sm.exceptions_digest().startswith("sha256:")
    header = "eva,decision,gtfs_name,lat,lon,reason\n"
    with pytest.raises(DataContractError, match="map or none"):
        sm.load_exceptions(header + "1,maybe,X,,,why\n")
    with pytest.raises(DataContractError, match="no reason"):
        sm.load_exceptions(header + "1,map,X,,,\n")
    with pytest.raises(DataContractError, match="twice"):
        sm.load_exceptions(header + "1,none,,,,a\n01,none,,,,b\n")


def test_build_reverse_and_digest() -> None:
    p = _gtfs(connect(), STOPS)
    stations = [
        sm.DbStation("00000001", "Görlitz", None, 51.1467, 14.9788),
        sm.DbStation("00000002", "Görlitz", None, 51.1467, 14.9788),
        sm.DbStation("00000003", "Nirgendwo", None, 47.0, 7.0),
    ]
    table = sm.build(stations, p, [])
    assert table.column("gtfs_parent_stop_id").to_pylist() == ["G", "G", None]
    rev = sm.reverse(table, {"00000001": 5, "00000002": 9}, p)
    assert dict(zip(*rev.to_pydict().values(), strict=True)) == {
        "G": "00000002", "G8": "00000002", "Gc": "00000002"
    }  # fmt: skip
    assert sm.clusters(p).num_rows == len(STOPS)
    served = sm.with_served(table.set_column(2, "method", pa.array(["name", "coord", None])))
    assert served.column("served").to_pylist() == [False, True, False]
    rev = sm.reverse(served, {"00000001": 5, "00000002": 9}, p)
    assert set(rev.column("station").to_pylist()) == {"00000002"}
    assert sm.reverse(served.filter(pa.array([True, False, True])), {}, p).num_rows == 0
    assert sm.map_digest(table) == sm.map_digest(table.take([2, 0, 1]))


def test_wilson_minimum_n() -> None:
    n = tt.min_n_for_bound(0.90)
    assert n == 35
    assert (tt.wilson(n, n)[0] or 0) >= 0.90 > (tt.wilson(n - 1, n - 1)[0] or 0)


def test_wilson() -> None:
    lo, hi = tt.wilson(95, 100)
    assert lo is not None and hi is not None
    assert 0.88 < lo < 0.89 and 0.97 < hi < 0.98
    assert tt.wilson(0, 0) == (None, None)
    assert tt.wilson(10, 10)[1] == pytest.approx(1.0)


def _plan_rows() -> list[dict[str, Any]]:
    def r(sid: str, eva: str, cat: str, pa_: str | None, pd_: str | None) -> dict[str, Any]:
        ride, _, idx = sid.rpartition("-")
        f = "%Y-%m-%d %H:%M"
        return {
            "stop_id": sid, "ride_key": ride, "idx": int(idx), "eva": eva, "station_name": eva,
            "category_label": cat, "train_number": "1", "line": None,
            "pa": datetime.strptime(pa_, f) if pa_ else None,
            "pd": datetime.strptime(pd_, f) if pd_ else None,
        }  # fmt: skip

    return [
        r("t2-2612170800-1", "00000003", "RE", None, "2026-12-17 08:00"),
        r("t2-2612170800-2", "00000004", "RE", "2026-12-17 08:20", "2026-12-17 08:21"),
        r("t2-2612170800-3", "00000001", "RE", "2026-12-17 08:45", None),
        r("bus-2612170900-1", "00000001", "Bus", None, "2026-12-17 09:00"),
        r("x-2612170100-1", "00000001", "RE", None, "2026-12-17 01:00"),  # before 02:00
    ]


def test_timetable_calls_and_agreement(tmp_path: Path) -> None:
    con = connect()
    gtfs_tables.load(con, synthetic_live.write_static(tmp_path / "static"))
    plan = tmp_path / "plan.parquet"
    pq.write_table(pa.Table.from_pylist(_plan_rows(), schema=raw.PLAN_SCHEMA), plan)
    assert tt.db_calls(con, str(plan), date(2026, 12, 17)) == 3  # no bus, nothing before 02:00
    clusters = sm.clusters(sm.Parents.load(con))
    assert tt.gtfs_calls(con, date(2026, 12, 17), clusters) == 5
    pairs = pa.table({"eva": ["00000003", "00000004", "00000001"], "cluster": ["P3", "P1", "P1"]})
    got = {r["eva"]: r for r in tt.agreement(con, pairs).to_pylist()}
    assert got["00000003"]["agreement"] == 1.0  # T2 leaves Cstadt at 08:00 in both
    assert got["00000004"]["agreement"] == 0.0  # wrong station
    assert got["00000001"]["n_db"] == 1 and got["00000001"]["agreement"] == 1.0


def test_precision_and_decision() -> None:
    rows: list[dict[str, Any]] = [{"eva": str(i), "n_db": 20, "agreement": 0.9} for i in range(40)]
    rows += [{"eva": "x", "n_db": 5, "agreement": 0.0}, {"eva": "y", "n_db": 30, "agreement": 0.1}]
    vol: dict[str, int] = {str(r["eva"]): 10 for r in rows}
    p = exp005._precision(rows, vol, 0.5)
    assert p["checked"] == 41 and p["confirmed"] == 40 and p["unchecked"] == 1
    chk = {"by_method": {"name": p}, "agreement_of": {"h": 0.9, "g": 0.2}}
    dec = exp005.decide({"stop_share": 0.99}, chk, ["h", "g"])
    assert dec["accepted"] is False and dec["hubs"] == {"h": True, "g": False}
    assert exp005.tier_of({"a": 3, "b": 2, "c": 1}, ["c"]) == {
        "a": "top 200", "b": "top 200", "c": "hub"
    }  # fmt: skip


PLAN_XML = (
    "<?xml version='1.0' encoding='UTF-8'?><timetable station='Aheim'>"
    '<s id="-123-2612170800-1"><tl c="RE" n="4711"/><dp pt="2612170800" l="RE1"/></s>'
    '<s id="-123-2612170800-2"><tl c="RE" n="4711"/><ar pt="2612170820"/><dp pt="2612170821"/></s>'
    '<s id="broken"><tl c="RE"/></s></timetable>'
)
FCHG_XML = (
    '<timetable station="Aheim" eva="8000001">'
    '<s id="-123-2612170800-2" eva="8000001"><ar ct="2612170823" cs="c"/><dp ct="2612170824"/></s>'
    "<s id='no-eva'/></timetable>"
)
STADA = json.dumps(
    {"result": [{"number": 1, "name": "Aheim", "category": 3, "evaNumbers": [
        {"number": 8000001, "isMain": True,
         "geographicCoordinates": {"coordinates": [8.0, 50.0]}}]}]}
)  # fmt: skip


def test_parse_responses() -> None:
    rows = raw.parse_plan("https://x/plan/08000001/261217/08", PLAN_XML)
    assert [r["idx"] for r in rows] == [1, 2] and rows[0]["ride_key"] == "-123-2612170800"
    assert rows[0]["pa"] is None and rows[0]["pd"] == datetime(2026, 12, 17, 8, 0)
    assert rows[0]["line"] == "RE1" and rows[1]["eva"] == "08000001"
    ch = raw.parse_changes(datetime(2026, 12, 17, 6, 0, tzinfo=UTC), FCHG_XML)
    assert len(ch) == 1 and ch[0]["snapshot_local"] == datetime(2026, 12, 17, 7, 0)
    assert ch[0]["arrival_cancelled"] is True and ch[0]["cd"] == datetime(2026, 12, 17, 8, 24)
    st = raw.parse_stations(STADA)
    assert st == [{"eva": "08000001", "name": "Aheim", "lon": 8.0, "lat": 50.0, "is_main": True,
                   "stada_number": 1, "stada_category": 3}]  # fmt: skip
    assert raw.db_time(None) is None and raw.eva8(8000001) == "08000001"


def _raw_day(root: Path) -> Path:
    rows = [
        {"timestamp": datetime(2026, 12, 17, 9, 45), "url": "https://x/fchg/08000001",
         "api_name": "timetables/v1/fchg", "response_data": FCHG_XML, "status_code": "200"},
        {"timestamp": datetime(2026, 12, 17, 9, 50), "url": "https://x/plan/08000001/261217/08",
         "api_name": "timetables/v1/plan", "response_data": PLAN_XML, "status_code": "200"},
        {"timestamp": datetime(2026, 12, 17, 9, 51), "url": "https://x/plan/08000001/261217/09",
         "api_name": "timetables/v1/plan", "response_data": PLAN_XML, "status_code": "200"},
        {"timestamp": datetime(2026, 12, 17, 9, 52), "url": "https://x/plan/08000002/261217/09",
         "api_name": "timetables/v1/plan", "response_data": None, "status_code": None},
        {"timestamp": datetime(2026, 12, 17, 9, 45), "url": "https://x/stations?category=3",
         "api_name": "station-data/v2/stations", "response_data": STADA, "status_code": "200"},
    ]  # fmt: skip
    path = (
        root / "raw_data" / "year=2026" / "month=12" / "day=17" / "date_2026-12-17_hour_09.parquet"
    )
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(rows), path)
    return root


def test_parse_day_and_request_stats(tmp_path: Path) -> None:
    root = _raw_day(tmp_path / "raw")
    con = connect()
    parsed = raw.parse_day(con, root, date(2026, 12, 17), tmp_path / "out")
    assert parsed.counts == {"plan_stops": 2, "change_rows": 1, "stada_eva": 1}  # deduplicated
    stats = raw.request_stats(con, raw.raw_files(root, date(2026, 12, 17)), date(2026, 12, 17))
    assert stats["plan_requests"] == 3 and stats["plan_requests_failed"] == 1
    assert len(stats["fchg_runs_utc"]) == 1
    with pytest.raises(ConfigurationError):
        raw.raw_files(root, date(2026, 12, 18))
    bad = tmp_path / "bad" / "date_2026-12-17_x.parquet"
    bad.parent.mkdir()
    pq.write_table(pa.table({"url": ["x"]}), bad)
    with pytest.raises(SchemaDriftError):
        list(raw.responses(con, [str(bad)], "timetables/v1/plan"))


def test_backfill_days_lists_two_folders(tmp_path: Path) -> None:
    listed: list[str] = []

    def lister(folder: str, revision: str) -> list[str]:
        listed.append(folder)
        return [
            f"{folder}/date_2026-12-17_hour_23.parquet",
            f"{folder}/date_2026-12-18_hour_00.parquet",
        ]

    def downloader(
        *, repo_id: str, filename: str, repo_type: str, revision: str, local_dir: str
    ) -> str:
        path = Path(local_dir) / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        return str(path.resolve())

    recs = raw.backfill_days([date(2026, 12, 17)], tmp_path, lister=lister, downloader=downloader)
    assert listed == ["raw_data/year=2026/month=12/day=17", "raw_data/year=2026/month=12/day=18"]
    assert len(recs) == 2 and all("2026-12-17" in r.path for r in recs)
    manifest = json.loads((tmp_path / "raw_manifest.json").read_text())
    assert manifest["revision"] == raw.RAW_REVISION and len(manifest["files"]) == 2
    with pytest.raises(ConfigurationError):
        raw.backfill_days(
            [date(2026, 12, 17)], tmp_path, lister=lambda f, r: [], downloader=downloader
        )


def test_exp005_end_to_end(tmp_path: Path) -> None:
    zips = synthetic_live.write_static(tmp_path / "static")
    processed = tmp_path / "processed.parquet"
    pq.write_table(
        pa.table({"eva": ["00000001", "00000003", "00000004", "00000009"],
                  "station_name": ["Aheim Hbf", "Cstadt", "Dburg", "Nirgendwo"]}),
        processed,
    )  # fmt: skip
    parsed = tmp_path / "parsed"
    parsed.mkdir()
    pq.write_table(pa.Table.from_pylist(_plan_rows(), schema=raw.PLAN_SCHEMA),
                   parsed / "db-plan-2026-12-17.parquet")  # fmt: skip
    stada = [{"eva": "00000001", "name": "Aheim Hbf", "lon": 8.0, "lat": 50.0, "is_main": True,
              "stada_number": 1, "stada_category": 1}]  # fmt: skip
    pq.write_table(pa.Table.from_pylist(stada, schema=raw.STATIONS_SCHEMA),
                   parsed / "stada-2026-12-17.parquet")  # fmt: skip
    dataset = tmp_path / "ds.parquet"
    pq.write_table(pa.table({"station": ["00000001", "00000009", "00000003"]}), dataset)
    record = tmp_path / "DATASET.json"
    record.write_text(json.dumps({"hubs": ["00000001"]}))
    rawdir = tmp_path / "raw"
    rawdir.mkdir()
    (rawdir / "raw_manifest.json").write_text(
        json.dumps({"files": [{"path": "a/b.parquet", "sha256": "0"}]})
    )
    results = tmp_path / "results"
    code = cli.main(
        ["exp005", "--processed", str(processed), "--raw", str(rawdir), "--parsed", str(parsed),
         "--static", *map(str, zips), "--dataset", str(dataset), "--dataset-record", str(record),
         "--results", str(results), "--work", str(tmp_path / "work"), "--no-mlflow"]
    )  # fmt: skip
    assert code == 0
    out = json.loads((results / "EXP-005.json").read_text())
    assert (
        out["coverage"]["stations_mapped"] == 3 and out["coverage"]["dataset_example_share"] > 0.6
    )
    assert out["unmapped_worst_first"][0]["eva"] == "00000009"
    assert out["check"]["overall"]["checked"] == 0  # too few calls in the fixture to check
    assert out["map"]["digest"].startswith("sha256:")
    assert (tmp_path / "work" / "station_of.parquet").exists()
    args = ["exp005-followup", "--processed", str(processed), "--raw", str(rawdir), "--parsed",
            str(parsed), "--static", *map(str, zips), "--dataset", str(dataset),
            "--dataset-record", str(record), "--results", str(results), "--work",
            str(tmp_path / "work"), "--day", "2026-12-17"]  # fmt: skip
    assert cli.main(args) == 0
    follow = json.loads((results / "EXP-005-FOLLOWUP-2026-12-17.json").read_text())
    assert follow["map"]["digest"] == out["map"]["digest"]
    assert set(follow["check"]["by_method"]) == set(sm.SERVED_METHODS)
    assert follow["withheld"]["stop_share_lost"] >= 0


def _ride_fixture(tmp_path: Path) -> Any:
    from stellwerk.mapping import rides

    con = connect()
    gtfs_tables.load(con, synthetic_live.write_static(tmp_path / "static"))
    plan_rows = _plan_rows()

    # a second RE from Cstadt at 08:00 on another route (a twin of t2 at the origin), a ride
    # whose origin is missing, and one with no gtfs.de candidate
    def row(sid: str, eva: str, pd_: str | None, pa_: str | None = None) -> dict[str, Any]:
        ride, _, idx = sid.rpartition("-")
        return {
            "stop_id": sid, "ride_key": ride, "idx": int(idx), "eva": eva, "station_name": eva,
            "category_label": "RE", "train_number": "2", "line": None,
            "pa": datetime.fromisoformat(pa_) if pa_ else None,
            "pd": datetime.fromisoformat(pd_) if pd_ else None,
        }  # fmt: skip

    plan_rows += [
        row("t9-2612170600-2", "00000004", "2026-12-17 06:20", "2026-12-17 06:19"),
        row("t8-2612171200-1", "00000003", "2026-12-17 12:00"),
        row("t8-2612171200-2", "00000004", None, "2026-12-17 12:20"),
    ]
    plan = tmp_path / "plan.parquet"
    pq.write_table(pa.Table.from_pylist(plan_rows, schema=raw.PLAN_SCHEMA), plan)
    tt.db_calls(con, str(plan), date(2026, 12, 17))
    tt.gtfs_calls(con, date(2026, 12, 17), sm.clusters(sm.Parents.load(con)))
    con.execute(
        "CREATE TABLE eva_cluster AS SELECT * FROM (VALUES ('00000001', 'P1', 'name+coord'), "
        "('00000003', 'P3', 'name+coord'), ('00000004', 'P4', 'coord')) v(eva, cluster, method)"
    )
    rides.keys(con)
    rides.match(con)
    rides.check(con)
    return con


def test_ride_matching_and_check(tmp_path: Path) -> None:
    from stellwerk.mapping import rides

    con = _ride_fixture(tmp_path)
    status = dict(con.execute("SELECT ride_key, status FROM ride_status").fetchall())
    assert status["t2-2612170800"] == "matched"
    assert status["t9-2612170600"] == "no key: origin not in plan"
    assert status["t8-2612171200"] == "no candidate"
    (verdict, comparable, agreeing) = con.execute(
        "SELECT verdict, comparable, agreeing FROM ride_check WHERE ride_key = 't2-2612170800'"
    ).fetchall()[0]
    assert (verdict, comparable, agreeing) == ("confirmed", 2, 2)
    assert rides.coupled(con) == 0
    from stellwerk.experiments import exp006

    a = exp006.part_a(con)
    assert a["status"]["matched"] == 1 and a["precision"]["evidence"] == "insufficient evidence"
    assert a["ambiguity"]["gtfs_trip_pairs_with_the_same_key"] == 0
    assert exp006.decide(a, {"precision": exp006.precision(0, 0)})["decision"] == (
        "insufficient evidence"
    )
    good = {"precision": exp006.precision(40, 0), "matched_share_of_keyed": 0.9}
    assert exp006.decide(good, {"precision": exp006.precision(1, 1)})["decision"] == "accepted"
    bad = {"precision": exp006.precision(40, 0), "matched_share_of_keyed": 0.5}
    assert exp006.decide(bad, {"precision": exp006.precision(40, 0)})["decision"] == "not accepted"


def test_exp006_end_to_end(tmp_path: Path) -> None:
    zips = synthetic_live.write_static(tmp_path / "static")
    archive = synthetic_live.write_archive(tmp_path / "live")
    processed = tmp_path / "processed.parquet"
    pq.write_table(
        pa.table({"eva": ["00000001", "00000003", "00000004"],
                  "station_name": ["Aheim Hbf", "Cstadt", "Dburg"]}),
        processed,
    )  # fmt: skip
    parsed = tmp_path / "parsed"
    parsed.mkdir()
    pq.write_table(pa.Table.from_pylist(_plan_rows(), schema=raw.PLAN_SCHEMA),
                   parsed / "db-plan-2026-12-17.parquet")  # fmt: skip
    pq.write_table(pa.Table.from_pylist([], schema=raw.CHANGES_SCHEMA),
                   parsed / "db-changes-2026-12-17.parquet")  # fmt: skip
    pq.write_table(pa.Table.from_pylist([], schema=raw.STATIONS_SCHEMA),
                   parsed / "stada-2026-12-17.parquet")  # fmt: skip
    rawdir = tmp_path / "raw"
    rawdir.mkdir()
    (rawdir / "raw_manifest.json").write_text(json.dumps({"files": []}))
    results = tmp_path / "results"
    args = ["exp006", "--processed", str(processed), "--raw", str(rawdir), "--parsed", str(parsed),
            "--static", *map(str, zips), "--archive", str(archive), "--run", "run-1",
            "--probe", str(tmp_path / "none.pb"), "--results", str(results),
            "--work", str(tmp_path / "work")]  # fmt: skip
    assert cli.main(args) == 0
    out = json.loads((results / "EXP-006.json").read_text())
    assert out["sources"]["trips_txt_columns"]["fv_free"] == ["route_id", "service_id", "trip_id"]
    assert out["part_a_whole_day"]["status"]["matched"] == 1
    assert out["part_b_live_overlap"]["live_trains"] == 4  # T1, T2, T3 and T9 (not static)
    assert out["decision"]["decision"] == "insufficient evidence"
