"""Pipeline orchestration: run_dir lifecycle, metadata, and stage dispatch.

This module is the single entry point called by the CLI.  It owns:
  - generating the run_id
  - creating the standardised run_dir tree
  - computing the input SHA-256
  - writing run_metadata.json
  - re-initialising logging to write to the run's log file
  - dispatching to pipeline stages (ingest in Week 1; more in later weeks)
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ratefiling.config import AppConfig

log = logging.getLogger("ratefiling.pipeline")

# Sub-directories created under every run_dir.
_RUN_SUBDIRS = ("logs", "pages", "tables")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def compute_sha256(path: Path, chunk_size: int = 1 << 20) -> str:
    """Stream-compute the SHA-256 hex digest of a file.

    Inputs:
        path: File to hash.
        chunk_size: Read chunk in bytes (default 1 MiB).

    Returns:
        Lowercase hex digest string.
    """
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def create_run_dir(out_dir: Path, run_id: str) -> Path:
    """Create ``<out_dir>/<run_id>/`` and its standard sub-directories.

    Inputs:
        out_dir: Root output directory (must already exist or be creatable).
        run_id:  UUID string used as the run directory name.

    Returns:
        Resolved Path to the newly created run_dir.
    """
    run_dir = out_dir / run_id
    for sub in _RUN_SUBDIRS:
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    return run_dir


def write_run_metadata(
    run_dir: Path,
    run_id: str,
    input_path: Path,
    sha256: str,
    config: AppConfig,
) -> Path:
    """Serialise run identity + config snapshot to ``run_dir/run_metadata.json``.

    Inputs:
        run_dir:    Destination run directory (must exist).
        run_id:     UUID string for this run.
        input_path: Resolved path to the source PDF.
        sha256:     Hex digest of the source PDF.
        config:     AppConfig used for this run.

    Returns:
        Path to the written file.

    Artifacts written:
        ``run_dir/run_metadata.json``
    """
    meta = {
        "run_id": run_id,
        "input_file": input_path.name,
        "input_path": str(input_path),
        "sha256": sha256,
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "config_snapshot": config.model_dump(),
    }
    out_path = run_dir / "run_metadata.json"
    out_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log.info("run_metadata written path=%s", out_path)
    return out_path


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def run_pipeline(
    input_pdf: Path,
    out_dir: Path,
    config: AppConfig,
    debug: bool = False,
) -> Path:
    """Execute the full pipeline for a single PDF.

    Inputs:
        input_pdf: Resolved absolute path to the source PDF.
        out_dir:   Root output directory; run_dir is created inside it.
        config:    Merged AppConfig for this run (ocr_mode already applied).
        debug:     If True, sets log level to DEBUG for all stages.

    Returns:
        Path to the run_dir that was created.

    Artifacts written:
        ``run_dir/run_metadata.json``
        ``run_dir/logs/run.log``
    """
    from ratefiling.logging_config import setup_logging
    from ratefiling.pdf.ingest import ingest_pdf

    run_id = str(uuid.uuid4())
    run_dir = create_run_dir(out_dir, run_id)

    # Re-initialise logging with the permanent run_id and file destination.
    setup_logging(run_id=run_id, log_dir=run_dir / "logs", debug=debug)

    log.info("pipeline_start run_id=%s input=%s ocr_mode=%s", run_id, input_pdf.name, config.ocr_mode)

    sha256 = compute_sha256(input_pdf)
    log.info("input_hash sha256=%s", sha256)

    write_run_metadata(
        run_dir=run_dir,
        run_id=run_id,
        input_path=input_pdf,
        sha256=sha256,
        config=config,
    )

    # --- Stage 1: ingest — per-page text extraction + OCR dispatch ----------
    try:
        ingest_pdf(input_pdf=input_pdf, run_dir=run_dir, config=config, run_id=run_id)
    except RuntimeError as exc:
        # ingest already logged the root cause; record pipeline-level failure.
        log.error("pipeline_stage_failed stage=ingest reason=%s", exc)
        raise

    log.info("pipeline_complete run_dir=%s", run_dir)
    return run_dir
