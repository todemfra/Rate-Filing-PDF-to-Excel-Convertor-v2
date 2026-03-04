"""PDF ingest stage: per-page text extraction with OCR dispatch.

For every page in the document this stage:
  1. Calls PyMuPDF to extract the native text layer.
  2. Counts how many characters were found (``char_count_native``).
  3. Decides which extraction method to use (see ``_decide_method``).
  4. Runs Tesseract OCR if the decision requires it.
  5. Writes the final text to  pages/page_NNNN.txt  (1-based, zero-padded).
  6. Builds a PageResult provenance record for every page.
  7. Writes the complete PagesManifest to  pages/pages.json.

Method-decision rules (ocr_mode from AppConfig)
------------------------------------------------
  off   → always use PyMuPDF text (even if empty)
  on    → always use Tesseract   (fall back to PyMuPDF if Tesseract missing)
  auto  → use PyMuPDF if char_count_native >= min_text_chars_for_native;
           otherwise try Tesseract; if Tesseract missing and page is blank
           → method = "none"

Artifacts written
-----------------
  run_dir/pages/page_0001.txt  …  page_NNNN.txt   (one per processed page)
  run_dir/pages/pages.json                          (PagesManifest)
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from ratefiling.config import AppConfig
from ratefiling.models import PageResult, PagesManifest

log = logging.getLogger("ratefiling.pdf.ingest")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _tesseract_available(config: AppConfig) -> bool:
    """Return True if the Tesseract binary is locatable."""
    cmd = config.tesseract_cmd or "tesseract"
    return shutil.which(cmd) is not None


def _decide_method(
    native_text: str,
    ocr_mode: str,
    tess_available: bool,
    threshold: int,
) -> str:
    """Choose the extraction method for one page.

    Inputs:
        native_text:   Text returned by PyMuPDF (may be empty).
        ocr_mode:      "off" | "on" | "auto"
        tess_available: Whether the Tesseract binary was found.
        threshold:     Minimum native chars to consider a page as text-based.

    Returns:
        One of: "pymupdf" | "tesseract" | "none"

    Think of this as a decision function:
        f(native_len, ocr_mode, tess_available) → method
    """
    native_len = len(native_text.strip())

    if ocr_mode == "off":
        # User explicitly disabled OCR — always use whatever PyMuPDF gave us.
        return "pymupdf"

    if ocr_mode == "on":
        # User explicitly enabled OCR — always OCR if we can.
        return "tesseract" if tess_available else "pymupdf"

    # --- auto mode ---
    # If PyMuPDF found enough text, trust it.
    if native_len >= threshold:
        return "pymupdf"

    # Page is sparse or blank — try OCR.
    if tess_available:
        return "tesseract"

    # Tesseract not available.
    # If there is at least some native text, use it (better than nothing).
    # If the page is completely blank, record it honestly as "none".
    return "pymupdf" if native_len > 0 else "none"


def _write_manifest(pages_dir: Path, manifest: PagesManifest) -> None:
    """Serialise PagesManifest to pages_dir/pages.json."""
    out = pages_dir / "pages.json"
    out.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    log.info("pages_manifest written path=%s", out)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def ingest_pdf(
    input_pdf: Path,
    run_dir: Path,
    config: AppConfig,
    run_id: str = "",
) -> list[PageResult]:
    """Extract text from every page of a PDF and write provenance artifacts.

    Inputs:
        input_pdf: Path to the source PDF.
        run_dir:   Active run directory (``pages/`` sub-dir already exists).
        config:    AppConfig controlling ocr_mode, dpi, max_pages, etc.
        run_id:    Run identifier embedded in pages.json.

    Returns:
        List of PageResult — one per processed page.

    Artifacts written:
        ``run_dir/pages/page_0001.txt``  …  ``page_NNNN.txt``
        ``run_dir/pages/pages.json``
    """
    import fitz  # PyMuPDF — imported here to keep module-level imports light.

    from ratefiling.pdf.ocr import TesseractUnavailableError, ocr_page
    from ratefiling.pdf.text_extract import extract_native_text

    pages_dir = run_dir / config.pages_subdir
    results: list[PageResult] = []

    tess_ok = _tesseract_available(config)
    if config.ocr_mode != "off" and not tess_ok:
        log.warning(
            "tesseract_not_found ocr_mode=%s — OCR unavailable for this run",
            config.ocr_mode,
        )

    # ------------------------------------------------------------------
    # Open the PDF
    # ------------------------------------------------------------------
    try:
        doc = fitz.open(str(input_pdf))
    except Exception as exc:  # noqa: BLE001
        log.error("pdf_open_failed input=%s reason=%s", input_pdf.name, exc)
        # Write an empty manifest so downstream stages always find pages.json.
        _write_manifest(
            pages_dir,
            PagesManifest(run_id=run_id, total_pages=0, ocr_mode=config.ocr_mode, pages=[]),
        )
        raise RuntimeError(f"Cannot open PDF '{input_pdf.name}': {exc}") from exc

    total_pages = len(doc)
    limit = min(total_pages, config.max_pages) if config.max_pages else total_pages
    log.info(
        "ingest_start total_pages=%d processing=%d ocr_mode=%s",
        total_pages,
        limit,
        config.ocr_mode,
    )

    # ------------------------------------------------------------------
    # Process each page
    # ------------------------------------------------------------------
    for idx in range(limit):
        page = doc[idx]
        page_num = idx + 1  # 1-based

        text = ""
        confidence = 0.0
        ocr_attempted = False
        error: str | None = None
        method_str = "none"

        try:
            # Step 1: native text
            native_text = extract_native_text(page)
            native_len = len(native_text)

            # Step 2: decide method
            method_str = _decide_method(
                native_text,
                config.ocr_mode,
                tess_ok,
                config.min_text_chars_for_native,
            )

            # Step 3: extract
            if method_str == "tesseract":
                ocr_attempted = True
                try:
                    text, confidence = ocr_page(page, config)
                except TesseractUnavailableError as exc:
                    log.warning(
                        "ocr_unavailable page=%d reason=%s — falling back to native text",
                        page_num,
                        exc,
                    )
                    text = native_text
                    confidence = 1.0 if len(native_text.strip()) > 0 else 0.0
                    method_str = "pymupdf"
                except Exception as exc:  # noqa: BLE001
                    log.warning(
                        "ocr_error page=%d reason=%s — falling back to native text",
                        page_num,
                        exc,
                    )
                    text = native_text
                    confidence = 0.5  # partial — OCR failed, native may be sparse
                    method_str = "pymupdf"
                    error = str(exc)

            elif method_str == "pymupdf":
                text = native_text
                confidence = 1.0

            else:  # "none"
                text = ""
                confidence = 0.0

        except Exception as exc:  # noqa: BLE001
            # Unexpected error at the page level — log it but continue.
            log.error("page_extraction_failed page=%d reason=%s", page_num, exc)
            native_len = 0
            method_str = "error"
            error = str(exc)

        # Step 4: write page text file
        txt_path = pages_dir / f"page_{page_num:04d}.txt"
        txt_path.write_text(text, encoding="utf-8")

        result = PageResult(
            page_index=idx,
            page_number=page_num,
            method=method_str,
            text_len=len(text),
            char_count_native=native_len,
            confidence=confidence,
            ocr_attempted=ocr_attempted,
            error=error,
        )
        results.append(result)

        log.debug(
            "page_done page=%d method=%s text_len=%d confidence=%.3f",
            page_num,
            method_str,
            len(text),
            confidence,
        )

    doc.close()

    # Step 5: write manifest
    _write_manifest(
        pages_dir,
        PagesManifest(
            run_id=run_id,
            total_pages=total_pages,
            ocr_mode=config.ocr_mode,
            pages=results,
        ),
    )

    log.info(
        "ingest_complete pages_processed=%d pages_dir=%s",
        len(results),
        pages_dir,
    )
    return results
