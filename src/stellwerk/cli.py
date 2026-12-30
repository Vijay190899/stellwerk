"""Command-line entry point: ``stellwerk <command>``.

Each command configures JSON logging with a fresh ``run_id`` and maps project errors to a
non-zero exit code with the error kind in the last log line.
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from stellwerk import log as slog
from stellwerk.errors import StellwerkError

log = logging.getLogger("stellwerk.cli")

Handler = Callable[[argparse.Namespace, str], int]


def _cmd_collect(args: argparse.Namespace, run_id: str) -> int:
    import httpx

    from stellwerk.collector.feed import USER_AGENT, FeedClient, RetryPolicy
    from stellwerk.collector.metrics import CollectorMetrics
    from stellwerk.collector.records import LIVE_SCHEMA
    from stellwerk.collector.service import Collector, CollectorConfig, install_signal_handlers
    from stellwerk.collector.sink import HourlyParquetSink
    from stellwerk.collector.static_gtfs import RailTripIndex, ensure_static

    out_dir: Path = args.out
    metrics = CollectorMetrics()
    if args.metrics_port:
        metrics.serve(args.metrics_port, args.metrics_addr)
    timeout = httpx.Timeout(args.http_timeout, connect=10.0)
    with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as http:
        zips = ensure_static(args.static_dir, http)
        index = RailTripIndex.from_zips(zips)

        def on_write(_path: Path, rows: int) -> None:
            metrics.rows_written.inc(rows)
            metrics.files_written.inc()

        sink = HourlyParquetSink(
            out_dir / "stop_time_updates",
            LIVE_SCHEMA,
            run_id,
            flush_interval_s=args.flush_interval,
            on_write=on_write,
        )
        config = CollectorConfig(
            out_dir=out_dir,
            poll_interval_s=args.interval,
            max_feed_age_s=args.max_feed_age,
            duration_s=args.duration,
        )
        collector = Collector(
            config,
            FeedClient(http, url=args.url, retry=RetryPolicy(max_attempts=args.max_attempts)),
            index,
            sink,
            metrics,
            run_id,
        )
        stop = threading.Event()
        install_signal_handlers(stop)
        log.info("collector starting", extra={"config": vars(args), "rail_trips": len(index)})
        summary = collector.run(stop)
    log.info("collector summary", extra=summary.to_json())
    return 0


def _cmd_backfill(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.history.backfill import backfill

    records = backfill(args.months, args.out, revision=args.revision)
    log.info("backfill done", extra={"files": len(records), "run_id": run_id})
    return 0


def _command_line() -> str:
    return "stellwerk " + " ".join(sys.argv[1:])


def _cmd_archive_stats(args: argparse.Namespace, run_id: str) -> int:
    import json

    from stellwerk.collector.archive import summarise
    from stellwerk.tracking import RunStart, provenance, write_results

    run_start = RunStart.now()
    payload: dict[str, object] = {"archive": summarise(args.root, args.gap_threshold)}
    if args.runs.exists():
        payload["runs"] = [json.loads(p.read_text()) for p in sorted(args.runs.glob("*.json"))]
    payload["provenance"] = provenance(_command_line(), 0, {}, run_start)
    if args.out is not None:
        write_results(args.out, payload)
    print(json.dumps(payload["archive"], indent=1))
    log.info("archive summarised", extra={"run_id": run_id, "out": str(args.out)})
    return 0


def _cmd_golden(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.features import golden

    payload = golden.run(
        args.months,
        args.raw,
        args.work,
        args.results,
        args.reference,
        args.out,
        _command_line(),
        memory_limit=args.memory_limit,
        threads=args.threads,
    )
    log.info("golden test done", extra={"identical": payload["identical"], "run_id": run_id})
    return 0 if payload["identical"] else 1


def _cmd_parity(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.features import parity

    payload = parity.run(args.archive, args.static, args.work, args.out, _command_line())
    log.info("parity test done", extra={"identical": payload["identical"], "run_id": run_id})
    return 0 if payload["identical"] else 1


def _cmd_backfill_raw(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.history import raw

    records = raw.backfill_days(args.days, args.out, revision=args.revision)
    log.info("raw backfill done", extra={"files": len(records), "run_id": run_id})
    return 0


def _cmd_parse_raw(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.history import raw
    from stellwerk.history.tables import connect

    con = connect(memory_limit="1GB", threads=2)
    parsed = raw.parse_day(con, args.raw, args.day, args.out)
    log.info("raw day parsed", extra={"counts": parsed.counts, "run_id": run_id})
    return 0


def _cmd_exp005(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp005

    exp005.run(
        [str(p) for p in args.processed],
        args.raw,
        args.parsed,
        args.static,
        args.dataset,
        args.dataset_record,
        args.results,
        args.work,
        args.day,
        _command_line(),
        track=not args.no_mlflow,
    )
    log.info("EXP-005 done", extra={"run_id": run_id})
    return 0


def _cmd_exp006(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp006

    exp006.run(
        [str(p) for p in args.processed],
        args.raw,
        args.parsed,
        args.static,
        args.archive,
        args.run,
        args.probe,
        args.results,
        args.work,
        args.day,
        _command_line(),
    )
    log.info("EXP-006 done", extra={"run_id": run_id})
    return 0


def _cmd_exp005_followup(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp005

    exp005.followup(
        [str(p) for p in args.processed],
        args.raw,
        args.parsed,
        args.static,
        args.dataset,
        args.dataset_record,
        args.results,
        args.work,
        args.day,
        _command_line(),
    )
    log.info("EXP-005 follow-up done", extra={"run_id": run_id})
    return 0


def _cmd_inspect(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.dataset.pipeline import run_inspect

    path = run_inspect(args.raw, args.months, args.work, args.results, _command_line())
    log.info("inspection written", extra={"path": str(path), "run_id": run_id})
    return 0


def _cmd_build(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.dataset.pipeline import run_build

    path = run_build(args.raw, args.months, args.work, args.results, _command_line())
    log.info("dataset written", extra={"path": str(path), "run_id": run_id})
    return 0


def _cmd_exp001(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp001

    exp001.run(
        args.dataset,
        args.results,
        n_boot=args.n_boot,
        command=_command_line(),
        track=not args.no_mlflow,
    )
    log.info("EXP-001 done", extra={"run_id": run_id})
    return 0


def _cmd_exp002(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp002

    exp002.run(
        args.dataset,
        args.results,
        n_boot=args.n_boot,
        command=_command_line(),
        track=not args.no_mlflow,
    )
    log.info("EXP-002 done", extra={"run_id": run_id})
    return 0


def _cmd_exp003(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp003

    exp003.run(
        args.datasets,
        args.results,
        args.predictions,
        n_boot=args.n_boot,
        command=_command_line(),
        track=not args.no_mlflow,
    )
    log.info("EXP-003 done", extra={"run_id": run_id})
    return 0


def _cmd_exp003_repro(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp003

    out = exp003.reproduce_exp002(args.dataset, args.results, command=_command_line())
    log.info("EXP-003 reproduction check", extra={"run_id": run_id, "pass": out["pass"]})
    return 0 if out["pass"] else 1


def _cmd_exp004(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import exp004

    exp004.run(
        args.datasets,
        args.results,
        args.predictions,
        n_boot=args.n_boot,
        command=_command_line(),
        track=not args.no_mlflow,
    )
    log.info("EXP-004 done", extra={"run_id": run_id})
    return 0


def _cmd_check_db_exact(args: argparse.Namespace, run_id: str) -> int:
    from stellwerk.experiments import checks

    checks.db_exact(args.datasets, args.results, command=_command_line())
    log.info("DB exactness check written", extra={"run_id": run_id})
    return 0


def _add_cv_commands(sub: Any) -> None:
    """EXP-003, EXP-004, the EXP-002 reproduction check and the DB-exactness check."""
    cv_months = [f"data/work/snapshots-2026-{m}.parquet" for m in ("09", "10", "11")]
    for name, handler, text in (
        (
            "exp003",
            _cmd_exp003,
            "EXP-003: does the gain over DB hold from Sep to Nov? (blocked CV)",
        ),
        ("exp004", _cmd_exp004, "EXP-004: LightGBM without DB's forecast, on EXP-003's folds"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("--datasets", type=Path, nargs="+", default=[Path(x) for x in cv_months])
        p.add_argument(
            "--predictions",
            type=Path,
            default=Path("data/work/exp003-predictions.parquet"),
            help="EXP-003 writes its per-row test predictions here; EXP-004 reads them",
        )
        p.add_argument("--results", type=Path, default=Path("results"))
        p.add_argument("--n-boot", type=int, default=1000)
        p.add_argument("--no-mlflow", action="store_true")
        p.set_defaults(handler=handler)

    r = sub.add_parser(
        "exp003-repro", help="check that EXP-003's last fold reproduces EXP-002's seed-0 model"
    )
    r.add_argument("--dataset", type=Path, default=Path("data/work/snapshots-2026-11.parquet"))
    r.add_argument("--results", type=Path, default=Path("results"))
    r.set_defaults(handler=_cmd_exp003_repro)

    c = sub.add_parser(
        "check-db-exact", help="how often DB's forecast already equals its later reported delay"
    )
    months = [f"data/work/snapshots-2026-{m}.parquet" for m in ("09", "10", "11")]
    c.add_argument("--datasets", type=Path, nargs="+", default=[Path(x) for x in months])
    c.add_argument("--results", type=Path, default=Path("results"))
    c.set_defaults(handler=_cmd_check_db_exact)


def _add_feature_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """``golden`` and ``parity``: the checks of the source-neutral feature module (ADR-0012)."""
    g = sub.add_parser(
        "golden", help="rebuild datasets and compare them bit for bit with main's builds"
    )
    g.add_argument("--months", nargs="+", required=True)
    g.add_argument("--raw", type=Path, default=Path("data/raw/piebro"))
    g.add_argument("--work", type=Path, default=Path("data/work/golden"))
    g.add_argument("--results", type=Path, default=Path("results"))
    g.add_argument("--reference", type=Path, default=None, help="dir with main's builds")
    g.add_argument("--out", type=Path, default=Path("results/GOLDEN-FEATURES.json"))
    g.add_argument("--memory-limit", default="1500MB")
    g.add_argument("--threads", type=int, default=2)
    g.set_defaults(handler=_cmd_golden)

    q = sub.add_parser("parity", help="replay the live archive through both feature adapters")
    q.add_argument("--archive", type=Path, default=Path("data/live/stop_time_updates"))
    q.add_argument(
        "--static",
        type=Path,
        nargs="+",
        default=[
            Path("data/raw/gtfs_static/fv_free.zip"),
            Path("data/raw/gtfs_static/rv_free.zip"),
        ],
    )
    q.add_argument("--work", type=Path, default=Path("data/work/parity"))
    q.add_argument("--out", type=Path, default=Path("results/PARITY-2026-12-17.json"))
    q.set_defaults(handler=_cmd_parity)


def _add_mapping_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Raw DB days and the station and ride mappings (ADR-0012, EXP-005, EXP-006)."""
    from datetime import date

    from stellwerk.history.raw import RAW_REVISION

    day = date.fromisoformat
    r = sub.add_parser("backfill-raw", help="download piebro's raw API archive for single days")
    r.add_argument("--days", type=day, nargs="+", required=True, help="YYYY-MM-DD ...")
    r.add_argument("--out", type=Path, default=Path("data/raw/piebro_raw"))
    r.add_argument("--revision", default=RAW_REVISION)
    r.set_defaults(handler=_cmd_backfill_raw)

    p = sub.add_parser("parse-raw", help="parse one raw day: DB plan, changes, StaDa stations")
    p.add_argument("--day", type=day, required=True)
    p.add_argument("--raw", type=Path, default=Path("data/raw/piebro_raw"))
    p.add_argument("--out", type=Path, default=Path("data/work/mapping"))
    p.set_defaults(handler=_cmd_parse_raw)

    static = [Path("data/raw/gtfs_static/fv_free.zip"), Path("data/raw/gtfs_static/rv_free.zip")]
    for name, handler, text, default_day in (
        ("exp005", _cmd_exp005, "EXP-005: station map EVA to GTFS, coverage and precision",
         date(2026, 12, 17)),
        ("exp005-followup", _cmd_exp005_followup,
         "EXP-005 amendment 1: the served map, checked again on another day", date(2026, 12, 18)),
    ):  # fmt: skip
        e = sub.add_parser(name, help=text)
        e.add_argument(
            "--processed",
            type=Path,
            nargs="+",
            default=[Path("data/raw/piebro/monthly_processed_data/data-2026-11.parquet")],
        )
        e.add_argument("--raw", type=Path, default=Path("data/raw/piebro_raw"))
        e.add_argument("--parsed", type=Path, default=Path("data/work/mapping"))
        e.add_argument("--static", type=Path, nargs="+", default=static)
        e.add_argument("--dataset", type=Path, default=Path("data/work/snapshots-2026-11.parquet"))
        e.add_argument("--dataset-record", type=Path, default=Path("results/DATASET-2026-11.json"))
        e.add_argument("--results", type=Path, default=Path("results"))
        e.add_argument("--work", type=Path, default=Path("data/work/mapping"))
        e.add_argument("--day", type=day, default=default_day)
        e.add_argument("--no-mlflow", action="store_true")
        e.set_defaults(handler=handler)

    x = sub.add_parser("exp006", help="EXP-006: ride mapping DB to gtfs.de, day and live overlap")
    x.add_argument(
        "--processed",
        type=Path,
        nargs="+",
        default=[Path("data/raw/piebro/monthly_processed_data/data-2026-11.parquet")],
    )
    x.add_argument("--raw", type=Path, default=Path("data/raw/piebro_raw"))
    x.add_argument("--parsed", type=Path, default=Path("data/work/mapping"))
    x.add_argument("--static", type=Path, nargs="+", default=static)
    x.add_argument("--archive", type=Path, default=Path("data/live/stop_time_updates"))
    x.add_argument("--run", default="20261217T215718Z-efc1113c", help="collector run id")
    x.add_argument("--probe", type=Path, default=Path("data/live/probe/sample.pb"))
    x.add_argument("--results", type=Path, default=Path("results"))
    x.add_argument("--work", type=Path, default=Path("data/work/mapping"))
    x.add_argument("--day", type=day, default=date(2026, 12, 17))
    x.set_defaults(handler=_cmd_exp006)


def build_parser() -> argparse.ArgumentParser:
    from stellwerk.collector.feed import FEED_URL
    from stellwerk.history.backfill import DEFAULT_REVISION

    parser = argparse.ArgumentParser(prog="stellwerk", description=__doc__)
    parser.add_argument("--log-level", default="INFO")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("collect", help="poll the gtfs.de GTFS-RT feed and archive rail updates")
    c.add_argument("--out", type=Path, default=Path("data/live"))
    c.add_argument("--static-dir", type=Path, default=Path("data/raw/gtfs_static"))
    c.add_argument("--url", default=FEED_URL)
    c.add_argument("--interval", type=float, default=30.0, help="seconds between polls (>= 10)")
    c.add_argument("--duration", type=float, default=None, help="stop after N seconds")
    c.add_argument("--max-feed-age", type=float, default=300.0)
    c.add_argument("--flush-interval", type=float, default=300.0)
    c.add_argument("--max-attempts", type=int, default=5)
    c.add_argument("--http-timeout", type=float, default=60.0)
    c.add_argument("--metrics-port", type=int, default=9108, help="0 disables /metrics")
    c.add_argument("--metrics-addr", default="127.0.0.1")
    c.set_defaults(handler=_cmd_collect)

    a = sub.add_parser("archive-stats", help="health summary of the live archive (gaps, rows)")
    a.add_argument("--root", type=Path, default=Path("data/live/stop_time_updates"))
    a.add_argument("--runs", type=Path, default=Path("data/live/_runs"))
    a.add_argument("--gap-threshold", type=float, default=300.0)
    a.add_argument("--out", type=Path, default=None, help="also write a results JSON here")
    a.set_defaults(handler=_cmd_archive_stats)

    _add_feature_commands(sub)
    _add_mapping_commands(sub)

    b = sub.add_parser("backfill", help="download monthly history from Hugging Face")
    b.add_argument("--months", nargs="+", required=True, help="YYYY-MM ...")
    b.add_argument("--out", type=Path, default=Path("data/raw/piebro"))
    b.add_argument("--revision", default=DEFAULT_REVISION)
    b.set_defaults(handler=_cmd_backfill)

    for name, handler, text in (
        ("inspect", _cmd_inspect, "check the snapshot semantics of the history (ADR-0005)"),
        ("build-dataset", _cmd_build, "build the leakage-safe forecast-snapshot dataset"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("--months", nargs="+", required=True)
        p.add_argument("--raw", type=Path, default=Path("data/raw/piebro"))
        p.add_argument("--work", type=Path, default=Path("data/work"))
        p.add_argument("--results", type=Path, default=Path("results"))
        p.set_defaults(handler=handler)

    for name, handler, text in (
        ("exp001", _cmd_exp001, "EXP-001: how good is DB's own forecast?"),
        ("exp002", _cmd_exp002, "EXP-002: can a tabular model beat it?"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("--dataset", type=Path, default=Path("data/work/snapshots-2026-11.parquet"))
        p.add_argument("--results", type=Path, default=Path("results"))
        p.add_argument("--n-boot", type=int, default=1000)
        p.add_argument("--no-mlflow", action="store_true")
        p.set_defaults(handler=handler)

    _add_cv_commands(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "interval", 30.0) < 10:
        parser.error("--interval must be at least 10 s (the feed refreshes every 10 s)")
    run_id = slog.configure(component=f"stellwerk.{args.command}", level=args.log_level)
    handler: Handler = args.handler
    try:
        return handler(args, run_id)
    except StellwerkError as exc:
        log.error("command failed", extra={"kind": exc.kind, "error": str(exc)})
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
