"""EXP-006: Can DB's trains be matched to gtfs.de trips, without train numbers?

Part A matches every DB ride of 2026-12-17 to the gtfs.de timetable of that day; Part B looks at
the only live overlap, the 30-minute collector run of that evening. Rules:
:mod:`stellwerk.mapping.rides`; decision rule with a minimum n: EXP-006 amendments 1 and 2.
"""

from __future__ import annotations

import json
import logging
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Final

import duckdb
import pyarrow as pa

from stellwerk.experiments import exp005
from stellwerk.features import gtfs_rt
from stellwerk.history.tables import connect
from stellwerk.mapping import rides
from stellwerk.mapping import timetable as tt
from stellwerk.tracking import RunStart, file_fingerprint, provenance, write_results

log = logging.getLogger(__name__)

MIN_CHECKED: Final = tt.min_n_for_bound(0.90)  # 35 (amendment 2, FAIL-023)
LIVE_WINDOW: Final = ("2026-12-17 22:57:00", "2026-12-17 23:27:00")
LATE_SNAPSHOT_FROM: Final = "2026-12-18 01:00:00"


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = con.sql(sql).to_arrow_table().to_pylist()
    return rows


def precision(confirmed: int, refuted: int) -> dict[str, Any]:
    """Precision with its Wilson interval, or "insufficient evidence" below the minimum n."""
    n = confirmed + refuted
    lo, hi = tt.wilson(confirmed, n)
    return {
        "checked": n,
        "confirmed": confirmed,
        "refuted": refuted,
        "precision": confirmed / n if n else None,
        "wilson_95": [lo, hi],
        "evidence": "sufficient" if n >= MIN_CHECKED else "insufficient evidence",
    }


def part_a(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Whole day: status of every DB ride, verdicts of the matched pairs, by category."""
    status = {
        r["status"]: r["n"]
        for r in _rows(con, "SELECT status, count(*) AS n FROM ride_status GROUP BY 1")
    }
    verdict = {
        r["verdict"]: r["n"]
        for r in _rows(con, "SELECT verdict, count(*) AS n FROM ride_check GROUP BY 1")
    }
    keyed = sum(n for s, n in status.items() if not s.startswith("no key"))
    out: dict[str, Any] = {
        "db_rides": sum(status.values()),
        "status": status,
        "keyed": keyed,
        "matched_share_of_keyed": status.get("matched", 0) / keyed if keyed else None,
        "verdicts": verdict,
        "precision": precision(verdict.get("confirmed", 0), verdict.get("refuted", 0)),
        "gtfs_trips_with_first_departure_in_window": int(
            con.execute("SELECT count(*) FROM gtfs_trips_day").fetchall()[0][0]
        ),
        "coupled_blind_spot": rides.coupled(con),
        # Descriptive, added after the first run: where the ambiguity comes from.
        "ambiguity": _ambiguity(con),
        "by_category": {},
    }
    by_cat = _rows(
        con,
        """
        SELECT s.category, s.status, c.verdict, count(*) AS n
        FROM ride_status s LEFT JOIN ride_check c USING (ride_key)
        GROUP BY ALL ORDER BY ALL
        """,
    )
    for cat in sorted({r["category"] for r in by_cat}):
        rows = [r for r in by_cat if r["category"] == cat]
        st: dict[str, int] = {}
        vd: dict[str, int] = {}
        for r in rows:
            st[r["status"]] = st.get(r["status"], 0) + r["n"]
            if r["verdict"]:
                vd[r["verdict"]] = vd.get(r["verdict"], 0) + r["n"]
        k = sum(n for s, n in st.items() if not s.startswith("no key"))
        out["by_category"][cat] = {
            "status": st,
            "matched_share_of_keyed": st.get("matched", 0) / k if k else None,
            "precision": precision(vd.get("confirmed", 0), vd.get("refuted", 0)),
        }
    return out


def _ambiguity(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    def one(sql: str) -> int:
        return int(con.execute(sql).fetchall()[0][0])

    return {
        "ambiguous_with_tied_gtfs_trips": one(
            """
            WITH c AS (
                SELECT c.ride_key, c.gap_min = min(c.gap_min) OVER (PARTITION BY c.ride_key) AS best
                FROM ride_candidates c JOIN ride_status s USING (ride_key)
                WHERE s.status = 'ambiguous'
            )
            SELECT count(*) FROM (SELECT ride_key FROM c WHERE best GROUP BY 1 HAVING count(*) > 1)
            """
        ),
        "gtfs_trip_pairs_with_the_same_key": one(
            """
            SELECT count(*) FROM gtfs_trips_day a JOIN gtfs_trips_day b
              ON a.origin_cluster = b.origin_cluster AND a.first_dep = b.first_dep
             AND a.category = b.category
             AND (a.trip_id < b.trip_id
                  OR (a.trip_id = b.trip_id AND a.service_date < b.service_date))
            """
        ),
        "db_ride_pairs_with_the_same_key": one(
            """
            SELECT count(*) FROM db_rides a JOIN db_rides b
              ON a.origin_cluster = b.origin_cluster AND a.first_dep = b.first_dep
             AND a.category = b.category AND a.ride_key < b.ride_key
            """
        ),
    }


def part_b(con: duckdb.DuckDBPyConnection, archive_files: list[str], run_id: str) -> dict[str, Any]:
    """The live overlap: archived trains, DB's trains running then, and reported times."""
    gtfs_rt.stage_archive(con, archive_files, run_id=run_id)
    gtfs_rt.create_tables(con, check=False)
    live = _rows(
        con,
        """
        WITH lt AS (
            SELECT trip_id, strptime(start_date, '%Y%m%d')::DATE AS service_date,
                   count(*) AS rows
            FROM live_rows WHERE start_date <> '' GROUP BY ALL
        )
        SELECT lt.*, t.trip_id IS NOT NULL AS evaluable, m.ride_key IS NOT NULL AS matched,
               c.verdict
        FROM lt
        LEFT JOIN gtfs_trips_day t USING (trip_id, service_date)
        LEFT JOIN ride_matches m USING (trip_id, service_date)
        LEFT JOIN ride_check c USING (ride_key)
        """,
    )
    evaluable = [r for r in live if r["evaluable"]]
    matched = [r for r in evaluable if r["matched"]]
    rows_eval = sum(r["rows"] for r in evaluable)
    verdicts = [r["verdict"] for r in matched]
    lo, hi = LIVE_WINDOW
    running = _rows(
        con,
        f"""
        WITH r AS (
            SELECT DISTINCT ride_key FROM db_calls
            WHERE (pa >= TIMESTAMP '{lo}' AND pa <= TIMESTAMP '{hi}')
               OR (pd >= TIMESTAMP '{lo}' AND pd <= TIMESTAMP '{hi}')
        ), in_archive AS (
            SELECT DISTINCT trip_id, strptime(start_date, '%Y%m%d')::DATE AS service_date
            FROM live_rows WHERE start_date <> ''
        )
        SELECT r.ride_key, m.trip_id IS NOT NULL AS matched,
               a.trip_id IS NOT NULL AS matched_in_archive
        FROM r LEFT JOIN ride_matches m USING (ride_key)
        LEFT JOIN in_archive a ON a.trip_id = m.trip_id AND a.service_date = m.service_date
        """,
    )
    return {
        "run_id": run_id,
        "live_trains": len(live),
        "not_evaluable": len(live) - len(evaluable),
        "evaluable": len(evaluable),
        "matched": len(matched),
        "matched_share": len(matched) / len(evaluable) if evaluable else None,
        "matched_share_rows": (sum(r["rows"] for r in matched) / rows_eval if rows_eval else None),
        "db_trains_running": len(running),
        "db_trains_running_matched_in_archive": sum(r["matched_in_archive"] for r in running),
        "db_trains_running_matched_share": (
            sum(r["matched_in_archive"] for r in running) / len(running) if running else None
        ),
        "verdicts": {v: verdicts.count(v) for v in sorted({str(v) for v in verdicts})},
        "precision": precision(verdicts.count("confirmed"), verdicts.count("refuted")),
        "reported_times": reported_times(con),
    }


def reported_times(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """DB's changed times after the evening against the last archived gtfs.de time, per call."""
    lo, hi = LIVE_WINDOW
    rows = _rows(
        con,
        f"""
        WITH late AS (
            SELECT stop_id, arg_max(ca, snapshot_local) AS ca, arg_max(cd, snapshot_local) AS cd
            FROM db_changes WHERE snapshot_local >= TIMESTAMP '{LATE_SNAPSHOT_FROM}'
            GROUP BY stop_id
        ), calls AS (
            SELECT m.ride_key, m.trip_id, m.service_date, d.stop_id, d.pa, d.pd, e.cluster
            FROM ride_matches m JOIN db_calls d USING (ride_key)
            JOIN eva_cluster e ON e.eva = d.eva
            WHERE coalesce(d.pa, d.pd) >= TIMESTAMP '{lo}'
              AND coalesce(d.pa, d.pd) <= TIMESTAMP '{hi}'
        ), gseq AS (
            SELECT trip_id, service_date, cluster, min(seq) AS seq FROM gtfs_calls GROUP BY ALL
        ), rt AS (
            SELECT stop_key, arg_max(arr_time, snapshot_ts) AS arr, arg_max(dep_time, snapshot_ts)
                   AS dep
            FROM events GROUP BY stop_key
        )
        SELECT c.stop_id,
               (epoch(rt.arr) - epoch(l.ca)) / 60.0 AS arr_diff_min,
               (epoch(rt.dep) - epoch(l.cd)) / 60.0 AS dep_diff_min
        FROM calls c JOIN late l USING (stop_id)
        JOIN gseq g ON g.trip_id = c.trip_id AND g.service_date = c.service_date
                   AND g.cluster = c.cluster
        JOIN rt ON rt.stop_key = c.trip_id || '|' || strftime(c.service_date, '%Y%m%d')
                                 || '-' || g.seq
        """,
    )
    diffs = [abs(d) for r in rows for d in (r["arr_diff_min"], r["dep_diff_min"]) if d is not None]
    diffs.sort()
    return {
        "calls": len(rows),
        "times_compared": len(diffs),
        "median_abs_diff_min": diffs[len(diffs) // 2] if diffs else None,
        "share_within_1_min": sum(d <= 1 for d in diffs) / len(diffs) if diffs else None,
    }


def decide(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """The pre-registered rule with amendment 2's minimum n."""
    pa_ = a["precision"]
    if pa_["evidence"] != "sufficient":
        part_a_result = "insufficient evidence"
    else:
        ok = (
            pa_["precision"] >= 0.95
            and (pa_["wilson_95"][0] or 0) >= 0.90
            and (a["matched_share_of_keyed"] or 0) >= 0.80
        )
        part_a_result = "pass" if ok else "fail"
    pb = b["precision"]
    if pb["evidence"] != "sufficient":
        part_b_result = "insufficient evidence"
    else:
        part_b_result = "pass" if pb["precision"] >= 0.95 else "fail"
    if part_a_result == "insufficient evidence":
        accepted: str = "insufficient evidence"
    elif part_a_result == "pass" and part_b_result != "fail":
        accepted = "accepted"
    else:
        accepted = "not accepted"
    return {"part_a": part_a_result, "part_b": part_b_result, "decision": accepted}


def source_fields(zips: list[Path], probe: Path | None) -> dict[str, Any]:
    """What the gtfs.de sources offer to identify a train (FAIL-020)."""
    out: dict[str, Any] = {"trips_txt_columns": {}}
    for z in zips:
        with zipfile.ZipFile(z) as zf, zf.open("trips.txt") as fh:
            header = fh.readline().decode("utf-8-sig").strip().split(",")
        out["trips_txt_columns"][z.stem] = header
    if probe is not None and probe.exists():
        from google.transit import gtfs_realtime_pb2

        feed = gtfs_realtime_pb2.FeedMessage()
        feed.ParseFromString(probe.read_bytes())
        fields: set[str] = set()
        for e in feed.entity:
            if e.HasField("trip_update"):
                fields |= {f.name for f, _ in e.trip_update.trip.ListFields()}
        out["gtfs_rt_trip_descriptor_fields"] = sorted(fields)
    return out


def run(
    processed_files: list[str],
    raw_dir: Path,
    parsed_dir: Path,
    zips: list[Path],
    archive_root: Path,
    run_id: str,
    probe: Path | None,
    results_dir: Path,
    work_dir: Path,
    day: date,
    command: str,
) -> dict[str, Any]:
    """Run Parts A and B and write ``results/EXP-006.json``."""
    run_start = RunStart.now()
    con = connect(memory_limit="1500MB", threads=2)
    stada = parsed_dir / f"stada-{day}.parquet"
    build = exp005.build_map(con, processed_files, stada, zips, work_dir)
    mapped = [r for r in build.table.to_pylist() if r["gtfs_parent_stop_id"] is not None]
    con.register(
        "_eva_cluster",
        pa.table(
            {
                "eva": [r["eva"] for r in mapped],
                "cluster": [r["gtfs_parent_stop_id"] for r in mapped],
                "method": [r["method"] for r in mapped],
            }
        ),
    )
    con.execute("CREATE TABLE eva_cluster AS SELECT * FROM _eva_cluster")
    plan = parsed_dir / f"db-plan-{day}.parquet"
    changes = parsed_dir / f"db-changes-{day}.parquet"
    con.execute(f"CREATE TABLE db_changes AS SELECT * FROM read_parquet('{changes}')")
    tt.db_calls(con, str(plan), day)
    tt.gtfs_calls(con, day, build.clusters)
    rides.keys(con)
    rides.match(con)
    rides.check(con)
    a = part_a(con)
    a["keyed_rides_starting_at_withheld_station"] = int(
        con.execute(
            """
            SELECT count(*) FROM db_rides r JOIN eva_cluster e ON e.eva = r.origin_eva
            WHERE e.method = 'name' AND r.first_dep IS NOT NULL
            """
        ).fetchall()[0][0]
    )
    files = sorted(str(p) for p in archive_root.rglob("*.parquet"))
    b = part_b(con, files, run_id)
    raw_manifest = json.loads((raw_dir / "raw_manifest.json").read_text())
    data = {
        **{Path(f).name: file_fingerprint(Path(f)) for f in processed_files},
        **{p.name: file_fingerprint(p) for p in zips},
        **{Path(f["path"]).name: f"sha256:{f['sha256']}" for f in raw_manifest["files"]},
        **{Path(f).name: file_fingerprint(Path(f)) for f in files},
        "station_map": build.digest,
    }
    payload = {
        "question": "Can DB's trains be matched to gtfs.de trips, without train numbers?",
        "key": {
            "fields": ["category", "origin station (EXP-005 map)", "first planned departure"],
            "max_departure_gap_min": rides.MAX_DEPARTURE_GAP_MIN,
            "check": {
                "stop_tolerance_min": rides.STOP_TOLERANCE_MIN,
                "confirmed_at": rides.CONFIRMED_AT,
                "refuted_below": rides.REFUTED_BELOW,
                "min_comparable_stops": rides.MIN_COMPARABLE,
            },
            "min_checked_for_a_bound": MIN_CHECKED,
        },
        "sources": source_fields(zips, probe),
        "part_a_whole_day": a,
        "part_b_live_overlap": b,
        "decision": decide(a, b),
        "provenance": provenance(command, 0, data, run_start),
    }
    write_results(results_dir / "EXP-006.json", payload)
    return payload
