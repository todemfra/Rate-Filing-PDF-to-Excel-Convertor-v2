"""PDF ingest stage: detect page count and basic document metadata.

Week 1 scope: open the PDF with PyMuPDF, log page count, and return.
Full per-page text extraction and OCR dispatch arrive in Week 2.

No artifacts are written in Week 1; the pages/ directory is reserved
for Week 2 output (pages/*.txt and pages.json).
"""

from __future__ import annotations

import logging
from pathlib import Path

from ratefiling.config import AppConfig

log = logging.getLogger("ratefiling.pdf.ingest")


def ingest_pdf(
    input_pdf: Path,
    run_dir: Path,
    config: AppConfig,
) -> None:
    """Open the PDF and log basic metadata.

    Inputs:
        input_pdf: Path to the source PDF file.
        run_dir:   Active run directory (``pages/`` sub-dir already exists).
        config:    AppConfig controlling OCR mode, DPI, etc.

    Artifacts written:
        None in Week 1 (placeholder for Week 2 page extraction).
    """
    try:
        import fitz  # PyMuPDF  # noqa: PLC0415

        doc = fitz.open(str(input_pdf))
        page_count = len(doc)
        doc.close()
        log.info(
            "ingest_complete page_count=%d ocr_mode=%s dpi=%d",
            page_count,
            config.ocr_mode,
            config.dpi,
        )
    except Exception as exc:  # noqa: BLE001
        # Non-fatal in Week 1; full error handling arrives with text extraction.
        log.warning("ingest_warning reason=%s input=%s", exc, input_pdf.name)
        log.info("ingest_skipped page_count=unknown")
