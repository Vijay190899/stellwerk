"""Structured JSON logging with a per-run ``run_id``.

Every pipeline and collector run calls :func:`configure` once. All records are then emitted as
one JSON object per line on stderr, carrying ``run_id``, ``component`` and any ``extra`` fields,
so that ``jq`` or Loki can filter a single run.
"""

from __future__ import annotations

import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from typing import Any, TextIO

_RESERVED = frozenset(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


def new_run_id() -> str:
    """Return a short, sortable run identifier: UTC timestamp plus 8 random hex characters."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{uuid.uuid4().hex[:8]}"


class JsonFormatter(logging.Formatter):
    """Render a log record as a single JSON line."""

    def __init__(self, run_id: str, component: str) -> None:
        super().__init__()
        self.run_id = run_id
        self.component = component

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "run_id": self.run_id,
            "component": self.component,
            "msg": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure(
    component: str,
    run_id: str | None = None,
    level: str = "INFO",
    stream: TextIO | None = None,
) -> str:
    """Install the JSON formatter on the root logger and return the run id in use."""
    rid = run_id or new_run_id()
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter(rid, component))
    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level.upper())
    # Third-party clients are chatty at INFO; keep their warnings only.
    for noisy in ("httpx", "httpx2", "httpcore", "urllib3", "huggingface_hub", "filelock"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return rid
