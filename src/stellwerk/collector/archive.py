"""Health summary of the live archive (``stellwerk archive-stats``).

Answers the stage-0 gate question "did the collector archive without gaps?" from the Parquet
files themselves, not from the collector's own counters: rows, files, bytes, polls with at least
one change, the largest gap between such polls, and per-category volumes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from stellwerk.errors import ConfigurationError


def summarise(root: Path, gap_threshold_s: float = 300.0) -> dict[str, Any]:
    """Summarise every Parquet part under ``root`` (Hive-partitioned by date and hour)."""
    files = sorted(p for p in root.rglob("*.parquet") if not p.name.startswith("."))
    if not files:
        raise ConfigurationError(f"no Parquet files under {root}")
    con = duckdb.connect()
    con.execute("SET enable_progress_bar=false")
    con.execute("SET TimeZone='UTC'")
    src = f"read_parquet({[str(f) for f in files]!r}, hive_partitioning=false)"

    def one(sql: str) -> tuple[Any, ...]:
        rows = con.execute(sql).fetchall()
        return tuple(rows[0]) if rows else ()

    rows, trips, polls, first, last = one(
        f"SELECT count(*), count(DISTINCT trip_id), count(DISTINCT poll_ts), "
        f"min(poll_ts), max(poll_ts) FROM {src}"
    )
    (max_gap,) = one(
        f"""
        SELECT coalesce(max(gap), 0) FROM (
            SELECT epoch(poll_ts) - epoch(lag(poll_ts) OVER (ORDER BY poll_ts)) AS gap
            FROM (SELECT DISTINCT poll_ts FROM {src})
        )
        """
    )
    (gaps_over,) = one(
        f"""
        SELECT count(*) FROM (
            SELECT epoch(poll_ts) - epoch(lag(poll_ts) OVER (ORDER BY poll_ts)) AS gap
            FROM (SELECT DISTINCT poll_ts FROM {src})
        ) WHERE gap > {float(gap_threshold_s)}
        """
    )
    by_category = {
        str(r[0]): int(r[1])
        for r in con.execute(
            f"SELECT category, count(*) FROM {src} GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall()
    }
    delay = one(
        f"""
        SELECT quantile_cont(arrival_delay_s / 60.0, 0.5),
               quantile_cont(arrival_delay_s / 60.0, 0.9),
               quantile_cont(arrival_delay_s / 60.0, 0.99),
               avg((stop_relationship = 'SKIPPED')::INT)
        FROM {src}
        """
    )
    return {
        "files": len(files),
        "bytes": sum(f.stat().st_size for f in files),
        "rows": int(rows),
        "distinct_trips": int(trips),
        "polls_with_changes": int(polls),
        "first_poll": str(first),
        "last_poll": str(last),
        "max_gap_between_polls_s": float(max_gap),
        f"gaps_over_{int(gap_threshold_s)}s": int(gaps_over),
        "rows_by_category": by_category,
        "arrival_delay_min_p50_p90_p99": [float(x) if x is not None else None for x in delay[:3]],
        "skipped_share": float(delay[3]) if delay[3] is not None else 0.0,
    }
