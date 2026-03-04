"""Week 2 tests — PDF text extraction and OCR dispatch.

All tests use PDFs built in-memory with PyMuPDF so the test suite
has no external file dependencies.

Naming convention
-----------------
  _make_text_pdf(path, text)   → native-text PDF PyMuPDF can extract from
  _make_blank_pdf(path)        → one blank page (no text layer)
"""

from __future__ import annotations

import json
from pathlib import Path

import fitz  # PyMuPDF — already a required dep; safe to import in tests
import pytest

from ratefiling.config import AppConfig
from ratefiling.models import PageResult, PagesManifest
from ratefiling.pdf.ingest import _decide_method, ingest_pdf


# ---------------------------------------------------------------------------
# PDF factory helpers
# ---------------------------------------------------------------------------


def _make_text_pdf(path: Path, text: str = "Hello World rate filing test page.") -> None:
    """Write a single-page native-text PDF to path."""
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 100), text)
    doc.save(str(path))
    doc.close()


def _make_blank_pdf(path: Path) -> None:
    """Write a single-page PDF with no text layer to path."""
    doc = fitz.open()
    doc.new_page()
    doc.save(str(path))
    doc.close()


def _make_multipage_pdf(path: Path, num_pages: int = 3) -> None:
    """Write a multi-page native-text PDF to path."""
    doc = fitz.open()
    for i in range(num_pages):
        page = doc.new_page()
        page.insert_text((50, 100), f"This is page {i + 1} of the rate filing.")
    doc.save(str(path))
    doc.close()


def _default_config(**overrides) -> AppConfig:
    """Return an AppConfig with OCR off (safe for CI without Tesseract)."""
    return AppConfig(ocr_mode="off", **overrides)


# ---------------------------------------------------------------------------
# Unit tests for _decide_method
# ---------------------------------------------------------------------------


class TestDecideMethod:
    """The method-selection function is a pure function — easy to test exhaustively."""

    def test_off_always_pymupdf(self):
        assert _decide_method("hello world", "off", tess_available=True, threshold=50) == "pymupdf"
        assert _decide_method("", "off", tess_available=False, threshold=50) == "pymupdf"

    def test_on_tesseract_when_available(self):
        assert _decide_method("hello", "on", tess_available=True, threshold=50) == "tesseract"

    def test_on_falls_back_to_pymupdf_when_no_tess(self):
        assert _decide_method("hello", "on", tess_available=False, threshold=50) == "pymupdf"

    def test_auto_rich_page_uses_pymupdf(self):
        long_text = "x" * 100
        assert _decide_method(long_text, "auto", tess_available=True, threshold=50) == "pymupdf"

    def test_auto_sparse_page_uses_tesseract_when_available(self):
        sparse_text = "hi"
        assert _decide_method(sparse_text, "auto", tess_available=True, threshold=50) == "tesseract"

    def test_auto_blank_no_tess_returns_none(self):
        assert _decide_method("", "auto", tess_available=False, threshold=50) == "none"

    def test_auto_sparse_no_tess_uses_pymupdf(self):
        # Some text exists but below threshold and no Tesseract — use what we have.
        assert _decide_method("hi", "auto", tess_available=False, threshold=50) == "pymupdf"


# ---------------------------------------------------------------------------
# Integration tests for ingest_pdf
# ---------------------------------------------------------------------------


def test_text_extracted_from_native_pdf(tmp_path: Path):
    """ingest_pdf extracts non-empty text from a native-text PDF."""
    pdf = tmp_path / "native.pdf"
    _make_text_pdf(pdf, "Rate filing document page one.")
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    config = _default_config()
    results = ingest_pdf(pdf, run_dir, config, run_id="test-run")

    assert len(results) == 1
    assert results[0].method == "pymupdf"
    assert results[0].text_len > 0
    assert results[0].confidence == 1.0
    assert results[0].ocr_attempted is False


def test_page_txt_files_written(tmp_path: Path):
    """ingest_pdf writes page_0001.txt … page_000N.txt under pages/."""
    pdf = tmp_path / "multi.pdf"
    _make_multipage_pdf(pdf, num_pages=3)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    ingest_pdf(pdf, run_dir, _default_config(), run_id="test-run")

    for n in range(1, 4):
        txt = run_dir / "pages" / f"page_{n:04d}.txt"
        assert txt.is_file(), f"Missing {txt.name}"
        assert txt.stat().st_size > 0, f"{txt.name} is empty"


def test_pages_json_written(tmp_path: Path):
    """ingest_pdf writes pages/pages.json after processing."""
    pdf = tmp_path / "sample.pdf"
    _make_text_pdf(pdf)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    ingest_pdf(pdf, run_dir, _default_config(), run_id="test-run-42")

    pages_json = run_dir / "pages" / "pages.json"
    assert pages_json.is_file()

    data = json.loads(pages_json.read_text(encoding="utf-8"))
    assert data["run_id"] == "test-run-42"
    assert data["total_pages"] == 1
    assert len(data["pages"]) == 1


def test_pages_json_validates_as_model(tmp_path: Path):
    """pages.json must deserialise into a valid PagesManifest."""
    pdf = tmp_path / "sample.pdf"
    _make_multipage_pdf(pdf, num_pages=2)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    ingest_pdf(pdf, run_dir, _default_config(), run_id="model-test")

    pages_json = run_dir / "pages" / "pages.json"
    manifest = PagesManifest.model_validate_json(pages_json.read_text(encoding="utf-8"))

    assert manifest.total_pages == 2
    assert len(manifest.pages) == 2
    for page_result in manifest.pages:
        assert isinstance(page_result, PageResult)
        assert page_result.confidence >= 0.0
        assert page_result.confidence <= 1.0


def test_ocr_never_attempted_when_mode_off(tmp_path: Path):
    """With ocr_mode='off', ocr_attempted is False for every page."""
    pdf = tmp_path / "sample.pdf"
    _make_multipage_pdf(pdf, num_pages=2)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    results = ingest_pdf(pdf, run_dir, AppConfig(ocr_mode="off"), run_id="test")

    assert all(r.ocr_attempted is False for r in results)


def test_blank_page_without_tesseract_is_method_none(tmp_path: Path):
    """A blank page with no Tesseract available → method='none', confidence=0."""
    pdf = tmp_path / "blank.pdf"
    _make_blank_pdf(pdf)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    # Point tesseract_cmd at a non-existent binary so _tesseract_available → False.
    config = AppConfig(ocr_mode="auto", tesseract_cmd="nonexistent_tesseract_xyz")
    results = ingest_pdf(pdf, run_dir, config, run_id="test")

    assert results[0].method == "none"
    assert results[0].confidence == 0.0
    assert results[0].text_len == 0


def test_max_pages_limits_output(tmp_path: Path):
    """max_pages=1 on a 3-page PDF produces exactly 1 PageResult and 1 txt file."""
    pdf = tmp_path / "multi.pdf"
    _make_multipage_pdf(pdf, num_pages=3)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    config = _default_config(max_pages=1)
    results = ingest_pdf(pdf, run_dir, config, run_id="test")

    assert len(results) == 1
    txt_files = list((run_dir / "pages").glob("page_*.txt"))
    assert len(txt_files) == 1

    # pages.json still records the true total_pages
    data = json.loads((run_dir / "pages" / "pages.json").read_text())
    assert data["total_pages"] == 3
    assert len(data["pages"]) == 1


def test_page_numbering_is_one_based(tmp_path: Path):
    """Page files use 1-based numbering; page_index in results is 0-based."""
    pdf = tmp_path / "multi.pdf"
    _make_multipage_pdf(pdf, num_pages=2)
    run_dir = tmp_path / "run"
    (run_dir / "pages").mkdir(parents=True)

    results = ingest_pdf(pdf, run_dir, _default_config(), run_id="test")

    assert results[0].page_index == 0
    assert results[0].page_number == 1
    assert results[1].page_index == 1
    assert results[1].page_number == 2
    assert (run_dir / "pages" / "page_0001.txt").is_file()
    assert (run_dir / "pages" / "page_0002.txt").is_file()
