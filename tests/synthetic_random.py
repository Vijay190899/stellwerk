"""A seeded, piebro-shaped random month for regression tests of the feature build.

``tests/synthetic.py`` pins individual rules with a handful of rides. This module generates a few
hundred rides with the structure that matters for the features: snapshot runs three times a day
in which every station is queried once (so several trains are pending at the same station and
time), delays that grow along a ride, departures already observed in earlier runs, cancelled
arrivals, operator brands in ``train_type`` and rides on train, validation and test days.

The generator is frozen: the golden digests in ``tests/test_features.py`` were recorded from it
with the dataset builder as it was before the feature module existed. Changing it invalidates
them.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SEED = 20261230
N_STATIONS = 24
RUN_HOURS = (6, 13, 21)
DAYS = (3, 4, 10, 14, 15, 16, 21, 22, 23, 28)
TYPES = (("ICE", None), ("IC", None), ("RE", "RE5"), ("RB", "RB33"), ("S", "S1"), ("HLB", "RB90"))


def _minute(dt: datetime) -> datetime:
    return dt.replace(second=0, microsecond=0)


def generate(seed: int = SEED) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(stops, changes)`` rows in the piebro column layout."""
    rng = np.random.default_rng(seed)
    stations = [f"80{i:06d}" for i in range(1, N_STATIONS + 1)]
    stops: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    ride_no = 0
    for day in DAYS:
        base = datetime(2026, 11, day)
        runs = [base + timedelta(hours=h) for h in RUN_HOURS]
        for _ in range(30):
            ride_no += 1
            train_type, line = TYPES[int(rng.integers(len(TYPES)))]
            n_stops = int(rng.integers(3, 10))
            route = rng.choice(len(stations), size=n_stops, replace=False)
            start = base + timedelta(minutes=int(rng.integers(5 * 60, 22 * 60)))
            ride = f"{1000 + ride_no}-{start:%y%m%d%H%M}"
            delay = float(rng.integers(-1, 4))
            planned = start
            for idx in range(1, n_stops + 1):
                eva = stations[int(route[idx - 1])]
                pa_t = None if idx == 1 else planned
                dwell = int(rng.integers(1, 4))
                pd_t = None if idx == n_stops else planned + timedelta(minutes=dwell)
                delay = max(-2.0, delay + float(rng.normal(0.8, 2.0)))
                fa = None if pa_t is None else _minute(pa_t + timedelta(minutes=delay))
                fd = None if pd_t is None else _minute(pd_t + timedelta(minutes=delay + 0.5))
                cancelled = bool(rng.random() < 0.03)
                sid = f"{ride}-{idx}"
                stops.append(
                    {
                        "id": sid,
                        "eva": eva,
                        "station_name": f"Station {eva[-3:]}",
                        "train_type": train_type,
                        "train_number": str(ride_no),
                        "line_number": line,
                        "train_line_station_num": idx,
                        "arrival_planned_time": pa_t,
                        "arrival_change_time": fa,
                        "departure_planned_time": pd_t,
                        "departure_change_time": fd,
                        "arrival_is_canceled": cancelled,
                        "departure_is_canceled": False,
                        "is_additional_stop": bool(rng.random() < 0.02),
                        "is_replacement_train": bool(rng.random() < 0.02),
                    }
                )
                event = fd or fa
                assert event is not None
                for r_i, run in enumerate([*runs, base + timedelta(days=1, hours=6)]):
                    ts = run + timedelta(seconds=int(stations.index(eva)) * 7 + r_i)
                    if ts < event - timedelta(hours=5) or rng.random() < 0.25:
                        continue
                    seen = ts >= event
                    noise = 0 if seen else int(rng.integers(-3, 4))
                    ca = None if fa is None else fa + timedelta(minutes=noise)
                    cd = None if fd is None else fd + timedelta(minutes=noise)
                    if not seen and ca is not None and ca <= ts:
                        ca = _minute(ts) + timedelta(minutes=1)
                    changes.append(
                        {
                            "id": sid,
                            "eva": eva,
                            "snapshot_timestamp": ts,
                            "arrival_change_time": ca,
                            "departure_change_time": cd,
                            "arrival_cancellation_time": None,
                        }
                    )
                planned = (pd_t or planned) + timedelta(minutes=int(rng.integers(4, 30)))
    return stops, changes


def write_raw(root: Path, month: str = "2026-11", seed: int = SEED) -> Path:
    """Write the random month under ``root`` in the piebro layout and return ``root``."""
    stop_rows, change_rows = generate(seed)
    for table, rows in (
        ("monthly_processed_data", stop_rows),
        ("monthly_processed_data_change", change_rows),
    ):
        path = root / table / f"data-{month}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(rows), path)
    return root
