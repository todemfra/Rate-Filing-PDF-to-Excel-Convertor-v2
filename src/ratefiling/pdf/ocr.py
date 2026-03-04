"""OCR dispatch: render a PDF page to an image and run Tesseract.

Flow
----
1. Render the page to a PIL Image at ``config.dpi`` using PyMuPDF's renderer.
2. Pass the image to pytesseract.image_to_data() to get per-word confidences.
3. Compute mean confidence from words Tesseract is sure about (conf >= 0).
4. Return (text, confidence).

Confidence semantics
--------------------
Tesseract reports per-word confidence as an integer 0–100.
We filter out –1 (unknown / non-word tokens) and compute the mean,
then divide by 100 to get a float in [0.0, 1.0].
An empty page with no detected words returns confidence = 0.0.

Error handling
--------------
If Tesseract is not installed, ``TesseractUnavailableError`` is raised.
Callers (ingest.py) catch this and fall back to native text.
"""

from __future__ import annotations

import logging

from ratefiling.config import AppConfig

log = logging.getLogger("ratefiling.pdf.ocr")


class TesseractUnavailableError(RuntimeError):
    """Raised when Tesseract is not installed or not locatable on PATH."""


def render_page_to_image(page: object, dpi: int) -> object:  # returns PIL.Image
    """Render a PDF page to a PIL Image at the given DPI.

    Inputs:
        page: An open ``fitz.Page`` object.
        dpi:  Pixels-per-inch for rendering (higher = better OCR, slower).

    Returns:
        ``PIL.Image.Image`` in RGB mode.

    Higher DPI (300+) gives Tesseract more pixels per character to work with.
    300 DPI is the standard minimum for good OCR quality.
    """
    import io

    from PIL import Image

    # get_pixmap renders the page to a raster image.
    # PyMuPDF accepts dpi= directly (added in v1.18).
    pixmap = page.get_pixmap(dpi=dpi)  # type: ignore[attr-defined]

    # tobytes("png") encodes to PNG in memory — no temp files needed.
    img_bytes = pixmap.tobytes("png")
    return Image.open(io.BytesIO(img_bytes)).convert("RGB")


def ocr_page(page: object, config: AppConfig) -> tuple[str, float]:
    """Render a PDF page and run Tesseract OCR on it.

    Inputs:
        page:   An open ``fitz.Page`` object.
        config: AppConfig with ``dpi`` and optional ``tesseract_cmd`` override.

    Returns:
        ``(text, confidence)`` where:
          - ``text``       is the full extracted string (may include newlines)
          - ``confidence`` is in [0.0, 1.0]

    Raises:
        TesseractUnavailableError: if pytesseract is not installed or Tesseract
                                   binary is not found.

    Artifacts written:
        None — this function is purely computational.
    """
    try:
        import pytesseract
    except ImportError:
        raise TesseractUnavailableError(
            "pytesseract is not installed — run: pip install pytesseract"
        ) from None

    # Allow config to override the tesseract binary path (useful on Windows
    # where Tesseract is often installed outside of PATH).
    if config.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = config.tesseract_cmd

    image = render_page_to_image(page, dpi=config.dpi)

    try:
        # image_to_data returns a dict with per-token metadata including 'conf'.
        data = pytesseract.image_to_data(
            image,
            output_type=pytesseract.Output.DICT,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise TesseractUnavailableError(str(exc)) from exc

    # Compute mean confidence.
    # Tesseract uses –1 for non-word tokens (spaces, separators); we ignore those.
    valid_confs: list[float] = [
        float(c) for c in data["conf"] if isinstance(c, (int, float)) and c >= 0
    ]
    confidence = (sum(valid_confs) / len(valid_confs)) / 100.0 if valid_confs else 0.0

    # image_to_string runs Tesseract a second time to get the plain-text output.
    # This is slightly inefficient; Week 8 will consolidate into one call.
    text: str = pytesseract.image_to_string(image)

    log.debug(
        "ocr_result page=%s words=%d confidence=%.3f",
        getattr(page, "number", "?"),
        len(valid_confs),
        confidence,
    )
    return text, round(confidence, 4)
