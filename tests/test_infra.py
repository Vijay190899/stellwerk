"""Logging, categories, tracking, backfill and the command line."""

from __future__ import annotations

import io
import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from stellwerk import cli
from stellwerk import log as slog
from stellwerk.categories import train_category
from stellwerk.errors import ConfigurationError, UpstreamUnavailableError
from stellwerk.history import backfill as bf
from stellwerk.tracking import (
    RunStart,
    file_fingerprint,
    git_sha,
    hardware,
    package_versions,
    provenance,
    write_results,
)


@pytest.mark.parametrize(
    ("label", "expected"),
    [("ICE", "ICE"), ("ICE 23", "ICE"), ("IC", "IC"), ("ECE", "EC"), ("RE2", "RE"), ("MEX", "RE"),
     ("RB33", "RB"), ("S1", "S"), ("RS", "S"), ("NJ", "other"), ("82", "other"), (None, "other"),
     ("", "other")],
)  # fmt: skip
def test_train_category(label: str | None, expected: str) -> None:
    assert train_category(label) == expected


def test_json_logging_carries_run_id_and_extras() -> None:
    stream = io.StringIO()
    rid = slog.configure("test", run_id="r-1", stream=stream)
    logging.getLogger("x").info("hello", extra={"rows": 3})
    try:
        raise ValueError("bad")
    except ValueError:
        logging.getLogger("x").exception("failed")
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert rid == "r-1"
    assert lines[0] == {**lines[0], "msg": "hello", "run_id": "r-1", "component": "test", "rows": 3}
    assert "ValueError" in lines[1]["exc"]
    assert len(slog.new_run_id().split("-")) == 2


def test_tracking_helpers(tmp_path: Path) -> None:
    f = tmp_path / "x.bin"
    f.write_bytes(b"abc")
    assert (
        file_fingerprint(f)
        == "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert git_sha(tmp_path) == "unknown"
    assert hardware()["cpu_count"]
    assert "lightgbm" in package_versions()
    p = provenance("cmd", 1, {"d": "sha256:x"}, RunStart(git_sha="abc", t0=time.monotonic() - 1.24))
    assert p["git_sha"] == "abc" and p["seed"] == 1 and 1.2 <= p["wall_time_s"] < 2.0
    out = write_results(tmp_path / "r" / "a.json", {"a": 1})
    assert out.read_text().endswith("\n")


def fake_downloader(src_bytes: bytes = b"parquet") -> bf.Downloader:
    def download(
        *, repo_id: str, filename: str, repo_type: str, revision: str, local_dir: str
    ) -> str:
        path = Path(local_dir) / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(src_bytes)
        return str(path.resolve())  # absolute, like huggingface_hub (FAIL-001)

    return download


def test_backfill_relative_dir_and_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    recs = bf.backfill(["2026-11"], Path("raw"), downloader=fake_downloader())
    assert [r.table for r in recs] == list(bf.TABLES)
    manifest = json.loads((tmp_path / "raw" / "manifest.json").read_text())
    assert manifest["revision"] == bf.DEFAULT_REVISION and len(manifest["files"]) == 3
    bf.backfill(
        ["2026-10"], Path("raw"), tables=["monthly_processed_data"], downloader=fake_downloader()
    )
    manifest = json.loads((tmp_path / "raw" / "manifest.json").read_text())
    assert len(manifest["files"]) == 4  # merged, not overwritten


def test_backfill_validation_and_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        bf.validate_months(["2026-13"])
    with pytest.raises(ConfigurationError):
        bf.validate_months([])
    with pytest.raises(ConfigurationError):
        bf.backfill(["2026-11"], tmp_path, tables=["nope"], downloader=fake_downloader())

    def broken(**_: Any) -> str:
        raise ConnectionError("offline")

    with pytest.raises(UpstreamUnavailableError):
        bf.backfill(["2026-11"], tmp_path, downloader=broken)


def test_cli_rejects_short_interval(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["collect", "--interval", "5"])
    assert "at least 10" in capsys.readouterr().err


def test_cli_maps_project_errors_to_exit_code_2(tmp_path: Path) -> None:
    code = cli.main(
        [
            "--log-level",
            "ERROR",
            "build-dataset",
            "--months",
            "2026-11",
            "--raw",
            str(tmp_path / "none"),
            "--work",
            str(tmp_path / "w"),
        ]
    )
    assert code == 2


def test_cli_commands_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def record(name: str, result: object) -> Callable[..., object]:
        def fake(*_: object, **__: object) -> object:
            calls.append(name)
            return result

        return fake

    monkeypatch.setattr("stellwerk.history.backfill.backfill", record("backfill", []))
    monkeypatch.setattr("stellwerk.dataset.pipeline.run_inspect", record("inspect", tmp_path))
    monkeypatch.setattr("stellwerk.dataset.pipeline.run_build", record("build", tmp_path))
    monkeypatch.setattr("stellwerk.experiments.exp001.run", record("exp001", {}))
    monkeypatch.setattr("stellwerk.experiments.exp002.run", record("exp002", {}))
    monkeypatch.setattr("stellwerk.experiments.exp003.run", record("exp003", {}))
    monkeypatch.setattr("stellwerk.experiments.exp004.run", record("exp004", {}))
    monkeypatch.setattr(
        "stellwerk.experiments.exp003.reproduce_exp002", record("repro", {"pass": True})
    )
    monkeypatch.setattr("stellwerk.experiments.checks.db_exact", record("exact", {}))
    for argv in (
        ["backfill", "--months", "2026-11"],
        ["inspect", "--months", "2026-11"],
        ["build-dataset", "--months", "2026-11"],
        ["exp001", "--no-mlflow"],
        ["exp002"],
        ["exp003", "--no-mlflow"],
        ["exp004", "--datasets", "a.parquet", "b.parquet"],
        ["exp003-repro"],
        ["check-db-exact"],
    ):
        assert cli.main(["--log-level", "ERROR", *argv]) == 0
    assert calls == [
        "backfill",
        "inspect",
        "build",
        "exp001",
        "exp002",
        "exp003",
        "exp004",
        "repro",
        "exact",
    ]


def test_cli_collect_wires_everything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run `stellwerk collect` against mocked HTTP for one poll."""
    import httpx

    from tests.test_collector import make_feed, make_static_zip

    zips = tmp_path / "static"
    zips.mkdir()
    make_static_zip(
        zips / "rv_free.zip",
        [{"route_id": "r1", "route_short_name": "RE2", "route_type": "2", "agency_id": "a"}],
        [{"route_id": "r1", "trip_id": "t1"}],
    )
    (zips / "rv_free.etag").write_text('"z"')
    body = make_feed(ts=int(__import__("time").time()))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".zip"):
            return httpx.Response(304)
        return httpx.Response(200, content=body, headers={"ETag": '"f"'})

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)
    )
    monkeypatch.setattr(
        "stellwerk.collector.static_gtfs.STATIC_FEEDS", {"rv_free": "https://x.test/rv.zip"}
    )
    monkeypatch.setattr("stellwerk.collector.service.install_signal_handlers", lambda stop: None)
    code = cli.main(
        ["--log-level", "ERROR", "collect", "--out", str(tmp_path / "live"),
         "--static-dir", str(zips),
         "--duration", "0", "--metrics-port", "0", "--url", "https://x.test/rt.pb"]
    )  # fmt: skip
    assert code == 0
    summary = json.loads(next((tmp_path / "live" / "_runs").glob("*.json")).read_text())
    assert summary["rows_written"] == 2 and summary["polls"] == {"new": 1}
    out = tmp_path / "results" / "COLLECTOR.json"
    code = cli.main(
        ["--log-level", "ERROR", "archive-stats",
         "--root", str(tmp_path / "live" / "stop_time_updates"),
         "--runs", str(tmp_path / "live" / "_runs"), "--out", str(out)]
    )  # fmt: skip
    saved = json.loads(out.read_text())
    assert code == 0 and saved["archive"]["rows"] == 2 and len(saved["runs"]) == 1
