"""Small, hand-built piebro-style tables that exercise every rule of the dataset builder.

All times are naive local times, like the real data. Rides (ride key = stop id without index):

R1 ``111-2611100800`` stations A -> B -> C -> D, planned 08:00 / 08:30 / 09:00 / 09:30.
    08:05 snapshot of A: departed 08:03 (observed delay +3 at seq 1).
    08:10 snapshot of B: B predicted 08:35 (+5), pending.
    08:12 snapshot of C: C predicted 09:05 (+5), pending.
    08:50 snapshot of B: B departed 08:38 (observed +6), *after* the C example at 08:12.
    08:55 snapshot of D: D predicted 09:36 (+6), pending; must see the +6 observation.
    18:00 snapshots of B, C, D: final arrivals 08:36 (+6), 09:07 (+7), 09:37 (+7).
R2 ``222-2611100900`` station E only has a pending forecast and never a later snapshot, so its
    "final" time is the forecast itself and the example must be dropped (FAIL-002).
R3 ``333-2611100700`` station F planned 08:00, snapshot 08:05 still predicts 08:15: an overdue
    example (planned time passed, train not yet there).
R4 ``444-2611102300`` station G planned 00:10, snapshot 23:07 predicts +1426 min: an implausible
    rollover value that must be excluded (FAIL-004).
R5 ``555-2611100800`` station H, arrival cancelled: excluded.
R6 ``666-2611160800`` val day, R7 ``777-2611230800`` test day: one example each. R7 is run by a
    private operator whose brand ("HLB") is in ``train_type``; its category must come from the
    line number "RB90" (FAIL-014).
R8 ``888-2611140800`` train day whose label is only observed on 2026-11-15 (val start): embargo.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from stellwerk.dataset.snapshots import SplitSpec


def ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


SPLIT = SplitSpec(
    start=datetime(2026, 11, 1).date(),
    val_start=datetime(2026, 11, 15).date(),
    test_start=datetime(2026, 11, 22).date(),
    end=datetime(2026, 12, 1).date(),
)


def _stop(
    sid: str,
    eva: str,
    name: str,
    seq: int,
    pa: str | None,
    fa: str | None,
    pd: str | None = None,
    fd: str | None = None,
    train_type: str = "RE",
    cancelled: bool = False,
    line_number: str | None = "RE1",
) -> dict[str, Any]:
    return {
        "station_name": name,
        "xml_station_name": name,
        "eva": eva,
        "train_number": "4711",
        "line_number": line_number,
        "final_destination_station": "D",
        "delay_in_min": 0,
        "time": ts(fd or fa or "2026-11-10 00:00"),
        "arrival_is_canceled": cancelled,
        "departure_is_canceled": False,
        "train_type": train_type,
        "is_additional_stop": False,
        "is_replacement_train": False,
        "replaced_train_type": None,
        "replaced_train_number": None,
        "has_plan_record": True,
        "train_line_ride_id": sid.rsplit("-", 2)[0],
        "train_line_station_num": seq,
        "arrival_planned_time": ts(pa) if pa else None,
        "arrival_change_time": ts(fa) if fa else None,
        "departure_planned_time": ts(pd) if pd else None,
        "departure_change_time": ts(fd) if fd else None,
        "id": sid,
    }


def _chg(sid: str, eva: str, snap: str, ca: str | None, cd: str | None = None) -> dict[str, Any]:
    return {
        "id": sid,
        "eva": eva,
        "station_name": eva,
        "xml_station_name": eva,
        "snapshot_timestamp": datetime.strptime(snap, "%Y-%m-%d %H:%M:%S"),
        "train_type": "RE",
        "train_number": "4711",
        "arrival_planned_time": None,
        "arrival_change_time": ts(ca) if ca else None,
        "arrival_cancellation_time": None,
        "departure_change_time": ts(cd) if cd else None,
    }


def stops() -> list[dict[str, Any]]:
    d = "2026-11-10"
    rows = [
        _stop("111-2611100800-1", "A", "Aheim", 1, None, None, f"{d} 08:00", f"{d} 08:03"),
        _stop(
            "111-2611100800-2",
            "B",
            "Bdorf",
            2,
            f"{d} 08:30",
            f"{d} 08:36",
            f"{d} 08:32",
            f"{d} 08:38",
        ),
        _stop(
            "111-2611100800-3",
            "C",
            "Cstadt",
            3,
            f"{d} 09:00",
            f"{d} 09:07",
            f"{d} 09:02",
            f"{d} 09:08",
        ),
        _stop("111-2611100800-4", "D", "Dburg", 4, f"{d} 09:30", f"{d} 09:37"),
        _stop("222-2611100900-1", "E", "Eheim", 1, f"{d} 10:00", f"{d} 10:04"),
        _stop("333-2611100700-1", "F", "Fdorf", 1, f"{d} 08:00", f"{d} 08:16"),
        _stop("444-2611102300-1", "G", "Gstadt", 1, "2026-11-11 00:10", "2026-11-11 00:12"),
        _stop("555-2611100800-1", "H", "Hburg", 1, f"{d} 09:00", f"{d} 09:00", cancelled=True),
        _stop(
            "666-2611160800-1",
            "B",
            "Bdorf",
            1,
            "2026-11-16 08:30",
            "2026-11-16 08:31",
            train_type="ICE",
        ),
        _stop(
            "777-2611230800-1",
            "C",
            "Cstadt",
            1,
            "2026-11-23 08:30",
            "2026-11-23 08:40",
            train_type="HLB",  # private operator brand; product is in the line number
            line_number="RB90",
        ),
        _stop("888-2611140800-1", "D", "Dburg", 1, "2026-11-14 23:30", "2026-11-14 23:35"),
    ]
    return rows


def changes() -> list[dict[str, Any]]:
    d = "2026-11-10"
    return [
        _chg("111-2611100800-1", "A", f"{d} 08:05:00", None, f"{d} 08:03"),
        _chg("111-2611100800-2", "B", f"{d} 08:10:00", f"{d} 08:35", f"{d} 08:37"),
        _chg("111-2611100800-3", "C", f"{d} 08:12:00", f"{d} 09:05", f"{d} 09:07"),
        _chg("111-2611100800-2", "B", f"{d} 08:50:00", f"{d} 08:36", f"{d} 08:38"),
        _chg("111-2611100800-4", "D", f"{d} 08:55:00", f"{d} 09:36"),
        _chg("111-2611100800-2", "B", f"{d} 18:00:00", f"{d} 08:36", f"{d} 08:38"),
        _chg("111-2611100800-3", "C", f"{d} 18:00:01", f"{d} 09:07", f"{d} 09:08"),
        _chg("111-2611100800-4", "D", f"{d} 18:00:02", f"{d} 09:37"),
        _chg("222-2611100900-1", "E", f"{d} 09:40:00", f"{d} 10:04"),
        _chg("333-2611100700-1", "F", f"{d} 08:05:00", f"{d} 08:15"),
        _chg("333-2611100700-1", "F", f"{d} 18:00:03", f"{d} 08:16"),
        _chg("444-2611102300-1", "G", f"{d} 23:07:00", "2026-11-11 23:56"),
        _chg("444-2611102300-1", "G", "2026-11-11 10:00:00", "2026-11-11 00:12"),
        _chg("555-2611100800-1", "H", f"{d} 08:30:00", f"{d} 09:00"),
        _chg("555-2611100800-1", "H", f"{d} 18:00:04", f"{d} 09:00"),
        _chg("666-2611160800-1", "B", "2026-11-16 08:00:00", "2026-11-16 08:31"),
        _chg("666-2611160800-1", "B", "2026-11-16 18:00:00", "2026-11-16 08:31"),
        _chg("777-2611230800-1", "C", "2026-11-23 08:00:00", "2026-11-23 08:35"),
        _chg("777-2611230800-1", "C", "2026-11-23 18:00:00", "2026-11-23 08:40"),
        _chg("888-2611140800-1", "D", "2026-11-14 23:00:00", "2026-11-14 23:34"),
        _chg("888-2611140800-1", "D", "2026-11-15 06:00:00", "2026-11-14 23:35"),
    ]


def write_raw(root: Path, month: str = "2026-11") -> Path:
    """Write the synthetic month under ``root`` in the piebro layout and return ``root``."""
    for table, rows in (
        ("monthly_processed_data", stops()),
        ("monthly_processed_data_change", changes()),
    ):
        path = root / table / f"data-{month}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(rows), path)
    return root
