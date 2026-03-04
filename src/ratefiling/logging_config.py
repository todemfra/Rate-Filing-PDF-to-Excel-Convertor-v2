"""Structured JSON-line logging for ratefiling.

Every log record is emitted as a single JSON object that always includes
run_id, making it trivially greppable and ingestible by log aggregators.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path


class _JsonFormatter(logging.Formatter):
    """Formats log records as JSON lines; always stamps run_id."""

    def __init__(self, run_id: str) -> None:
        super().__init__()
        self._run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "run_id": self._run_id,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload)


def setup_logging(
    run_id: str,
    log_dir: Path | None = None,
    debug: bool = False,
) -> logging.Logger:
    """Configure structured logging for a run; safe to call multiple times.

    Inputs:
        run_id: Unique identifier embedded in every log record.
        log_dir: If provided, a FileHandler writes to ``log_dir/run.log``.
                 The directory is created if it does not exist.
        debug: If True, sets level to DEBUG; otherwise INFO.

    Returns:
        The ``ratefiling`` logger (all child loggers propagate to it).

    Artifacts written:
        ``log_dir/run.log`` (if log_dir is not None).
    """
    level = logging.DEBUG if debug else logging.INFO
    formatter = _JsonFormatter(run_id=run_id)

    root = logging.getLogger("ratefiling")
    root.setLevel(level)
    # Clear existing handlers so repeated calls (bootstrap → real run) are safe.
    root.handlers.clear()
    root.propagate = False

    # Console handler → stderr so stdout stays clean for piping.
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    # File handler (added once run_dir is known).
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_dir / "run.log", encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    return root
