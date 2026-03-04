"""Native text extraction from a PDF page using PyMuPDF.

PyMuPDF reads the text layer that is embedded in the PDF by the program
that created it (Word, InDesign, a scanner's OCR engine, etc.).  For
truly scanned pages this layer is absent and get_text() returns an empty
string or only whitespace.

This module has one job: call get_text() and return the result.
All decisions about what to do with sparse or empty text live in ingest.py.
"""

from __future__ import annotations

import logging

log = logging.getLogger("ratefiling.pdf.text_extract")


def extract_native_text(page: object) -> str:  # page: fitz.Page
    """Extract the text layer from a single PDF page via PyMuPDF.

    Inputs:
        page: An open ``fitz.Page`` object (typed as ``object`` to avoid a
              top-level fitz import; fitz is imported in ingest.py).

    Returns:
        Raw text string.  May be empty or near-empty for scanned pages.
        Never raises — exceptions are logged and an empty string returned.
    """
    try:
        # "text" mode returns plain text preserving line breaks.
        # Other modes ("html", "dict", "blocks") are richer but heavier;
        # we will use "dict" in Week 7 when we need bounding boxes.
        text: str = page.get_text("text")  # type: ignore[attr-defined]
        return text
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "native_text_extraction_failed page=%s reason=%s",
            getattr(page, "number", "?"),
            exc,
        )
        return ""
