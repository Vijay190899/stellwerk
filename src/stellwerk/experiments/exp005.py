"""EXP-005: Can every DB station be mapped to a gtfs.de station, and are the mappings right?

:func:`build_map` applies the rules of :mod:`stellwerk.mapping.stations` (names and coordinates
only) and writes the map. :func:`run` adds what the pre-registration asks for: coverage by stop
volume and hub tier, the precision of every method against the timetable check (the same
trains at the same minutes on 2026-12-17), and the unmapped stations worst first.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from stellwerk import gtfs_tables
from stellwerk.history.tables import connect
from stellwerk.mapping import stations as sm
from stellwerk.mapping import timetable as tt
from stellwerk.tracking import RunStart, file_fingerprint, log_mlflow, provenance, write_results

log = logging.getLogger(__name__)

MIN_CALLS: Final = 10
CONFIRM_AT: Final = 0.5
SENSITIVITY: Final = (0.3, 0.7)
DIAGNOSTIC_RADIUS_M: Final = 5000.0
METHODS: Final = ("name+coord", "name", "coord", "reviewed")
TIERS: Final = ("hub", "top 200", "201-1000", "rest")


@dataclass(frozen=True)
class MapBuild:
    """The station map and everything derived from it."""

    table: pa.Table
    station_of: pa.Table
    clusters: pa.Table
    volume: dict[str, int]
    parents: sm.Parents
    digest: str


def build_map(
    con: duckdb.DuckDBPyConnection,
    processed_files: list[str],
    stada_file: Path,
    zips: list[Path],
    out_dir: Path,
) -> MapBuild:
    """Build the map from names and coordinates and write it under ``out_dir``."""
    gtfs_tables.load(con, zips)
    parents = sm.Parents.load(con)
    stations, volume = sm.load_db_stations(con, processed_files, str(stada_file))
    table = sm.build(stations, parents, sm.load_exceptions())
    digest = sm.map_digest(table)  # over the rule output, as frozen for EXP-005
    table = sm.with_served(table)
    station_of = sm.reverse(table, volume, parents)
    clusters = sm.clusters(parents)
    out_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out_dir / "station_map.parquet")
    pq.write_table(station_of, out_dir / "station_of.parquet")
    pq.write_table(clusters, out_dir / "gtfs_clusters.parquet")
    return MapBuild(table, station_of, clusters, volume, parents, digest)


def tier_of(volume: dict[str, int], hubs: list[str]) -> dict[str, str]:
    """Hub tier of every EVA: the 20 hubs, then ranks by 2026-11 stops."""
    ranked = sorted(volume, key=lambda e: (-volume[e], e))
    rank = {e: i + 1 for i, e in enumerate(ranked)}
    out = {}
    for e in volume:
        if e in hubs:
            out[e] = "hub"
        elif rank[e] <= 200:
            out[e] = "top 200"
        elif rank[e] <= 1000:
            out[e] = "201-1000"
        else:
            out[e] = "rest"
    return out


def coverage(
    build: MapBuild, hubs: list[str], dataset_stations: pa.Array | None, served: bool = False
) -> dict[str, Any]:
    """Share of stops, of EVA numbers and of dataset examples at mapped (or served) stations."""
    mapped = {
        r["eva"]
        for r in build.table.to_pylist()
        if r["gtfs_parent_stop_id"] is not None and (r["served"] or not served)
    }
    vol = build.volume
    tiers = tier_of(vol, hubs)
    total = sum(vol.values())
    out: dict[str, Any] = {
        "stations": len(vol),
        "stations_mapped": len(mapped),
        "station_share": len(mapped) / len(vol),
        "stops": total,
        "stops_at_mapped": sum(vol[e] for e in mapped),
        "stop_share": sum(vol[e] for e in mapped) / total,
        "by_tier": {},
    }
    for tier in TIERS:
        evas = [e for e, t in tiers.items() if t == tier]
        stops = sum(vol[e] for e in evas)
        out["by_tier"][tier] = {
            "stations": len(evas),
            "stations_mapped": sum(e in mapped for e in evas),
            "stop_share": sum(vol[e] for e in evas if e in mapped) / stops if stops else None,
        }
    if dataset_stations is not None:
        is_mapped = pc.is_in(dataset_stations, value_set=pa.array(sorted(mapped), pa.string()))
        n = len(dataset_stations)
        out["dataset_examples"] = n
        out["dataset_example_share"] = pc.sum(is_mapped).as_py() / n
    return out


def _precision(rows: list[dict[str, Any]], volume: dict[str, int], at: float) -> dict[str, Any]:
    checked = [r for r in rows if r["n_db"] >= MIN_CALLS]
    confirmed = [r for r in checked if r["agreement"] >= at]
    lo, hi = tt.wilson(len(confirmed), len(checked))
    weight = sum(volume[r["eva"]] for r in checked)
    return {
        "mapped": len(rows),
        "checked": len(checked),
        "unchecked": len(rows) - len(checked),
        "confirmed": len(confirmed),
        "refuted": len(checked) - len(confirmed),
        "precision": len(confirmed) / len(checked) if checked else None,
        "wilson_95": [lo, hi],
        "precision_stop_weighted": (
            sum(volume[r["eva"]] for r in confirmed) / weight if weight else None
        ),
    }


def check(
    con: duckdb.DuckDBPyConnection,
    build: MapBuild,
    plan_file: Path,
    day: date,
    methods: tuple[str, ...] = METHODS,
) -> dict[str, Any]:
    """The timetable check of every mapping, by method, plus diagnostics for unmapped EVAs."""
    n_db = tt.db_calls(con, str(plan_file), day)
    n_gtfs = tt.gtfs_calls(con, day, build.clusters)
    mapped = [
        r
        for r in build.table.to_pylist()
        if r["gtfs_parent_stop_id"] is not None and r["method"] in methods
    ]
    pairs = pa.table(
        {
            "eva": pa.array([r["eva"] for r in mapped], pa.string()),
            "cluster": pa.array([r["gtfs_parent_stop_id"] for r in mapped], pa.string()),
        }
    )
    agree = {r["eva"]: r for r in tt.agreement(con, pairs).to_pylist()}
    rows = [{**r, **agree[r["eva"]]} for r in mapped]
    out: dict[str, Any] = {
        "day": str(day),
        "db_calls": n_db,
        "gtfs_calls": n_gtfs,
        "rule": f"checked if at least {MIN_CALLS} DB calls; confirmed if agreement >= {CONFIRM_AT}",
        "overall": _precision(rows, build.volume, CONFIRM_AT),
        "by_method": {
            m: _precision([r for r in rows if r["method"] == m], build.volume, CONFIRM_AT)
            for m in methods
        },
        "sensitivity": {
            str(at): {
                m: _precision([r for r in rows if r["method"] == m], build.volume, at)
                for m in methods
            }
            for at in SENSITIVITY
        },
    }
    refuted = [r for r in rows if r["n_db"] >= MIN_CALLS and r["agreement"] < CONFIRM_AT]
    out["refuted_worst_first"] = [
        {
            "eva": r["eva"],
            "db_name": r["db_name"],
            "gtfs_name": r["gtfs_name"],
            "method": r["method"],
            "distance_m": r["distance_m"],
            "stops_per_day_2026_11": round(build.volume[r["eva"]] / 30, 1),
            "db_calls": r["n_db"],
            "agreement": round(r["agreement"], 3),
            "db_calls_by_label": _counts(
                con,
                "SELECT category_label, count(*) FROM db_calls WHERE eva = ? GROUP BY 1",
                r["eva"],
            ),
            "gtfs_calls_by_category": _counts(
                con,
                "SELECT category, count(*) FROM gtfs_calls WHERE cluster = ? GROUP BY 1",
                r["gtfs_parent_stop_id"],
            ),
        }
        for r in sorted(refuted, key=lambda r: -build.volume[r["eva"]])[:25]
    ]
    out["agreement_of"] = {r["eva"]: r["agreement"] for r in rows}
    out["diagnostic_unmapped"] = _diagnostic(con, build)
    return out


def _counts(con: duckdb.DuckDBPyConnection, sql: str, key: str) -> dict[str, int]:
    return {str(k): int(n) for k, n in con.execute(sql, [key]).fetchall()}


def _diagnostic(con: duckdb.DuckDBPyConnection, build: MapBuild) -> dict[str, Any]:
    """For unmapped EVAs with coordinates: the best-agreeing GTFS station within 5 km."""
    stada = {
        r["eva"]: r
        for r in con.sql("SELECT eva, lat, lon FROM db_stada").to_arrow_table().to_pylist()
    }
    unmapped = [r["eva"] for r in build.table.to_pylist() if r["gtfs_parent_stop_id"] is None]
    pairs_e: list[str] = []
    pairs_c: list[str] = []
    for eva in unmapped:
        s = stada.get(eva)
        if s is None or s["lat"] is None:
            continue
        d = sm.haversine_m(build.parents.lat, build.parents.lon, s["lat"], s["lon"])
        for i in (d <= DIAGNOSTIC_RADIUS_M).nonzero()[0]:
            pairs_e.append(eva)
            pairs_c.append(build.parents.ids[int(i)])
    if not pairs_e:
        return {"evaluated": 0, "best_at_least_0_5": 0, "stations": []}
    table = tt.agreement(con, pa.table({"eva": pairs_e, "cluster": pairs_c})).to_pylist()
    best: dict[str, dict[str, Any]] = {}
    for r in table:
        if r["n_db"] >= MIN_CALLS and (
            r["eva"] not in best or r["agreement"] > best[r["eva"]]["agreement"]
        ):
            best[r["eva"]] = r
    listed = sorted(best.values(), key=lambda r: -build.volume[r["eva"]])
    return {
        "evaluated": len(best),
        "best_at_least_0_5": sum(r["agreement"] >= CONFIRM_AT for r in best.values()),
        "stations": [
            {
                "eva": r["eva"],
                "best_gtfs_station": build.parents.name_of(r["cluster"]),
                "agreement": round(r["agreement"], 3),
                "db_calls": r["n_db"],
            }
            for r in listed[:25]
        ],
    }


def unmapped_worst_first(build: MapBuild, n: int = 25) -> list[dict[str, Any]]:
    rows = [r for r in build.table.to_pylist() if r["gtfs_parent_stop_id"] is None]
    rows.sort(key=lambda r: (-build.volume[r["eva"]], r["eva"]))
    return [
        {
            "eva": r["eva"],
            "db_name": r["db_name"],
            "stops_per_day_2026_11": round(build.volume[r["eva"]] / 30, 1),
            "reason": r["reason"],
        }
        for r in rows[:n]
    ]


def decide(cov: dict[str, Any], chk: dict[str, Any], hubs: list[str]) -> dict[str, Any]:
    """The pre-registered decision rule, condition by condition."""
    methods_ok = {
        m: bool(p["precision"] >= 0.95 and (p["wilson_95"][0] or 0.0) >= 0.90)
        for m, p in chk["by_method"].items()
        if p["checked"] >= 30
    }
    agree = chk["agreement_of"]
    hubs_ok = {h: h in agree and agree[h] is not None and agree[h] >= CONFIRM_AT for h in hubs}
    conditions = {
        "methods_with_30_checked_precise": methods_ok,
        "stop_share_at_least_95pct": cov["stop_share"] >= 0.95,
        "all_hubs_mapped_and_confirmed": all(hubs_ok.values()),
        "hubs": hubs_ok,
    }
    conditions["accepted"] = (
        all(methods_ok.values())
        and conditions["stop_share_at_least_95pct"]
        and conditions["all_hubs_mapped_and_confirmed"]
    )
    return conditions


def run(
    processed_files: list[str],
    raw_dir: Path,
    parsed_dir: Path,
    zips: list[Path],
    dataset: Path,
    dataset_record: Path,
    results_dir: Path,
    work_dir: Path,
    day: date,
    command: str,
    track: bool = True,
) -> dict[str, Any]:
    """Build the map, measure coverage and precision, write ``results/EXP-005.json``."""
    run_start = RunStart.now()
    con = connect(memory_limit="1500MB", threads=2)
    stada_file = parsed_dir / f"stada-{day}.parquet"
    plan_file = parsed_dir / f"db-plan-{day}.parquet"
    con.execute(f"CREATE TABLE db_stada AS SELECT * FROM read_parquet('{stada_file}')")
    build = build_map(con, processed_files, stada_file, zips, work_dir)
    hubs = json.loads(dataset_record.read_text())["hubs"]
    stations = pq.read_table(dataset, columns=["station"]).column("station").combine_chunks()
    cov = coverage(build, hubs, stations)
    chk = check(con, build, plan_file, day)
    methods = {
        m: int(pc.sum(pc.equal(build.table.column("method"), m)).as_py() or 0) for m in METHODS
    }
    raw_manifest = json.loads((raw_dir / "raw_manifest.json").read_text())
    data = {
        **{Path(f).name: file_fingerprint(Path(f)) for f in processed_files},
        **{p.name: file_fingerprint(p) for p in zips},
        **{Path(f["path"]).name: f"sha256:{f['sha256']}" for f in raw_manifest["files"]},
        "dataset": file_fingerprint(dataset),
        "station_exceptions.csv": sm.exceptions_digest(),
        "station_map": build.digest,
    }
    decision = decide(cov, chk, hubs)
    chk.pop("agreement_of")
    payload = {
        "question": "Can every DB station be mapped to a gtfs.de station, and are they right?",
        "map": {
            "digest": build.digest,
            "methods": methods,
            "gtfs_stations": len(build.parents.ids),
            "rules": {
                "coord_max_m": sm.COORD_MAX_M,
                "name_max_m": sm.NAME_MAX_M,
                "exceptions": len(sm.load_exceptions()),
            },
        },
        "coverage": cov,
        "check": chk,
        "unmapped_worst_first": unmapped_worst_first(build),
        "decision": decision,
        "provenance": provenance(command, 0, data, run_start),
    }
    out = write_results(results_dir / "EXP-005.json", payload)
    if track:
        payload["mlflow_run_id"] = log_mlflow(
            "stellwerk-EXP-005",
            "station-map",
            params={"day": str(day), "coord_max_m": sm.COORD_MAX_M, "name_max_m": sm.NAME_MAX_M},
            metrics={
                "stop_share": cov["stop_share"],
                "precision": chk["overall"]["precision"] or 0.0,
            },
            tags={"git_sha": run_start.git_sha, "map_digest": build.digest},
            artifacts=[out],
        )
        write_results(out, payload)
    return payload


def followup(
    processed_files: list[str],
    raw_dir: Path,
    parsed_dir: Path,
    zips: list[Path],
    dataset: Path,
    dataset_record: Path,
    results_dir: Path,
    work_dir: Path,
    day: date,
    command: str,
) -> dict[str, Any]:
    """EXP-005 amendment 1: the served map (no name-only mappings), its cost, a new check day.

    Decided after EXP-005's result and reported next to it, not instead of it. The map is built
    exactly as for EXP-005 (same StaDa archive of 2026-12-17, same rules); only the check day
    changes, and the check rule is EXP-005's, unchanged, for the served methods.
    """
    run_start = RunStart.now()
    con = connect(memory_limit="1500MB", threads=2)
    stada_file = parsed_dir / "stada-2026-12-17.parquet"
    con.execute(f"CREATE TABLE db_stada AS SELECT * FROM read_parquet('{stada_file}')")
    build = build_map(con, processed_files, stada_file, zips, work_dir)
    hubs = json.loads(dataset_record.read_text())["hubs"]
    stations = pq.read_table(dataset, columns=["station"]).column("station").combine_chunks()
    all_mapped = coverage(build, hubs, stations)
    served = coverage(build, hubs, stations, served=True)
    withheld = [r for r in build.table.to_pylist() if r["gtfs_parent_stop_id"] and not r["served"]]
    withheld.sort(key=lambda r: (-build.volume[r["eva"]], r["eva"]))
    chk = check(con, build, parsed_dir / f"db-plan-{day}.parquet", day, sm.SERVED_METHODS)
    decision = decide(served, chk, hubs)
    chk.pop("agreement_of")
    raw_manifest = json.loads((raw_dir / "raw_manifest.json").read_text())
    data = {
        **{Path(f).name: file_fingerprint(Path(f)) for f in processed_files},
        **{p.name: file_fingerprint(p) for p in zips},
        **{Path(f["path"]).name: f"sha256:{f['sha256']}" for f in raw_manifest["files"]},
        "dataset": file_fingerprint(dataset),
        "station_exceptions.csv": sm.exceptions_digest(),
        "station_map": build.digest,
    }
    payload = {
        "question": "EXP-005 amendment 1: the served map without name-only mappings, checked "
        f"again on {day} with the unchanged rule",
        "map": {"digest": build.digest, "served_methods": list(sm.SERVED_METHODS)},
        "withheld": {
            "stations": len(withheld),
            "stop_share_lost": all_mapped["stop_share"] - served["stop_share"],
            "dataset_example_share_lost": (
                all_mapped["dataset_example_share"] - served["dataset_example_share"]
            ),
            "list": [
                {
                    "eva": r["eva"],
                    "db_name": r["db_name"],
                    "gtfs_name": r["gtfs_name"],
                    "distance_m": r["distance_m"],
                    "stops_per_day_2026_11": round(build.volume[r["eva"]] / 30, 1),
                }
                for r in withheld
            ],
        },
        "coverage_served": served,
        "unmapped_reasons": dict(
            Counter(r["reason"] for r in build.table.to_pylist() if not r["gtfs_parent_stop_id"])
        ),
        "check": chk,
        "decision": decision,
        "provenance": provenance(command, 0, data, run_start),
    }
    write_results(results_dir / f"EXP-005-FOLLOWUP-{day}.json", payload)
    return payload
