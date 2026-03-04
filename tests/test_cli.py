"""Week 1 CLI tests.

Tests verify:
  - --help exits 0
  - doctor runs without crashing (exit 0 or 1, never an unhandled exception)
  - parse creates run_metadata.json with required fields
  - parse creates the expected directory structure
  - parse exits nonzero for missing or non-PDF inputs
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from ratefiling.cli import app

runner = CliRunner()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_minimal_pdf(path: Path) -> None:
    """Write a structurally minimal PDF to *path*.

    The cross-reference offsets are approximate; PyMuPDF will recover the
    file gracefully.  The ingest stage's try/except handles any warnings.
    """
    path.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\n"
        b"xref\n0 4\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"trailer<</Size 4/Root 1 0 R>>\n"
        b"startxref\n190\n%%EOF\n"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_help_exits_zero():
    """--help must exit 0."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0


def test_help_mentions_commands():
    """--help output mentions both subcommands."""
    result = runner.invoke(app, ["--help"])
    assert "doctor" in result.output
    assert "parse" in result.output


def test_doctor_does_not_crash():
    """doctor must exit 0 or 1 — never an unhandled exception."""
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code in (0, 1), (
        f"Unexpected exit code {result.exit_code}\n"
        f"stdout: {result.output}\n"
        f"exception: {result.exception}"
    )
    assert result.exception is None, f"Unhandled exception: {result.exception}"


def test_parse_creates_run_metadata(tmp_path: Path):
    """parse must create run_metadata.json under --out."""
    pdf = tmp_path / "sample.pdf"
    _make_minimal_pdf(pdf)
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app,
        ["parse", str(pdf), "--out", str(out_dir), "--ocr", "off"],
    )

    assert result.exit_code == 0, (
        f"parse exited {result.exit_code}\n"
        f"stdout: {result.output}\n"
        f"exception: {result.exception}"
    )

    metadata_files = list(out_dir.rglob("run_metadata.json"))
    assert len(metadata_files) == 1, f"Expected 1 run_metadata.json, found: {metadata_files}"

    meta = json.loads(metadata_files[0].read_text(encoding="utf-8"))
    assert "run_id" in meta
    assert meta["run_id"] != ""
    assert "sha256" in meta
    assert len(meta["sha256"]) == 64  # hex SHA-256
    assert "timestamp" in meta
    assert "config_snapshot" in meta
    assert meta["input_file"] == "sample.pdf"


def test_parse_run_dir_structure(tmp_path: Path):
    """parse must create logs/, pages/, and tables/ under the run directory."""
    pdf = tmp_path / "sample.pdf"
    _make_minimal_pdf(pdf)
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app,
        ["parse", str(pdf), "--out", str(out_dir), "--ocr", "off"],
    )
    assert result.exit_code == 0

    run_dirs = [d for d in out_dir.iterdir() if d.is_dir()]
    assert len(run_dirs) == 1, f"Expected exactly 1 run dir, found: {run_dirs}"
    run_dir = run_dirs[0]

    for subdir in ("logs", "pages", "tables"):
        assert (run_dir / subdir).is_dir(), f"Missing subdirectory: {subdir}"

    assert (run_dir / "run_metadata.json").is_file()


def test_parse_log_file_created(tmp_path: Path):
    """parse must write logs/run.log inside the run directory."""
    pdf = tmp_path / "sample.pdf"
    _make_minimal_pdf(pdf)
    out_dir = tmp_path / "out"

    runner.invoke(app, ["parse", str(pdf), "--out", str(out_dir), "--ocr", "off"])

    log_files = list(out_dir.rglob("run.log"))
    assert len(log_files) == 1


def test_parse_log_contains_run_id(tmp_path: Path):
    """Every line in run.log must contain the run_id."""
    pdf = tmp_path / "sample.pdf"
    _make_minimal_pdf(pdf)
    out_dir = tmp_path / "out"

    runner.invoke(app, ["parse", str(pdf), "--out", str(out_dir), "--ocr", "off"])

    meta = json.loads(next(out_dir.rglob("run_metadata.json")).read_text(encoding="utf-8"))
    run_id = meta["run_id"]

    log_file = next(out_dir.rglob("run.log"))
    for line in log_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        assert record["run_id"] == run_id, f"run_id missing from log line: {line}"


def test_parse_missing_pdf_exits_nonzero(tmp_path: Path):
    """parse must exit nonzero when the input PDF does not exist."""
    result = runner.invoke(
        app,
        ["parse", str(tmp_path / "nonexistent.pdf"), "--out", str(tmp_path / "out")],
    )
    assert result.exit_code != 0


def test_parse_non_pdf_exits_nonzero(tmp_path: Path):
    """parse must exit nonzero when the input file is not a .pdf."""
    txt = tmp_path / "file.txt"
    txt.write_text("not a pdf", encoding="utf-8")

    result = runner.invoke(
        app,
        ["parse", str(txt), "--out", str(tmp_path / "out")],
    )
    assert result.exit_code != 0


def test_parse_sha256_is_deterministic(tmp_path: Path):
    """Parsing the same file twice must produce the same SHA-256."""
    pdf = tmp_path / "sample.pdf"
    _make_minimal_pdf(pdf)
    out_dir = tmp_path / "out"

    runner.invoke(app, ["parse", str(pdf), "--out", str(out_dir), "--ocr", "off"])
    runner.invoke(app, ["parse", str(pdf), "--out", str(out_dir), "--ocr", "off"])

    metadata_files = sorted(out_dir.rglob("run_metadata.json"))
    assert len(metadata_files) == 2

    sha_values = {
        json.loads(f.read_text(encoding="utf-8"))["sha256"]
        for f in metadata_files
    }
    assert len(sha_values) == 1, f"SHA-256 was not deterministic: {sha_values}"
