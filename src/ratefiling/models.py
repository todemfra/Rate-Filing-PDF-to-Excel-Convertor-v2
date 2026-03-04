"""Shared Pydantic models for ratefiling pipeline artifacts.

These types flow through every pipeline stage and are serialised to JSON
as audit / provenance records.  Adding fields here (with defaults) is
backward-compatible with previously-written JSON files.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PageResult(BaseModel):
    """Provenance + content record for one PDF page.

    Every field is either directly measurable or derived from a measurable
    quantity — nothing is subjective.  'confidence' is:
      - 1.0  for native PyMuPDF text (the PDF text layer is authoritative)
      - 0.0  for pages with no text and no OCR
      - mean Tesseract word-confidence / 100  for OCR pages  (range 0–1)
    """

    page_index: int
    """0-based position in the document."""

    page_number: int
    """1-based page label (= page_index + 1 for most documents)."""

    method: Literal["pymupdf", "tesseract", "none", "error"]
    """Extraction method actually used for the final text."""

    text_len: int
    """Character count of the final extracted text."""

    char_count_native: int
    """Character count returned by PyMuPDF before any OCR decision."""

    confidence: float = Field(ge=0.0, le=1.0)
    """Confidence in extracted text accuracy, in [0.0, 1.0]."""

    ocr_attempted: bool
    """True if Tesseract was invoked for this page (even if it then failed)."""

    error: str | None = None
    """Non-None when method='error'; contains the exception message."""


class PagesManifest(BaseModel):
    """Summary of all pages processed in one ingest run.

    Written to run_dir/pages/pages.json after ingest completes.
    """

    run_id: str
    total_pages: int
    """Total page count in the document (may exceed len(pages) if max_pages set)."""

    ocr_mode: str
    pages: list[PageResult]
