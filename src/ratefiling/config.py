"""Configuration loading and Pydantic models for ratefiling.

Config is loaded from a YAML file (default: configs/base.yaml relative to
the project root) and validated by AppConfig.  All fields have safe defaults
so the system runs without any YAML present.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

# Resolved at import time; works for both editable-install and direct execution.
_DEFAULT_CONFIG_PATH: Path = (
    Path(__file__).resolve().parent.parent.parent / "configs" / "base.yaml"
)


class AppConfig(BaseModel):
    """Top-level application configuration.

    All fields are optional with sensible defaults so the system is runnable
    without any external config file.
    """

    ocr_mode: Literal["auto", "on", "off"] = "auto"
    """auto = use OCR only on pages with no extractable text."""

    tesseract_cmd: str | None = None
    """Override path to the tesseract binary; None = rely on PATH."""

    dpi: int = Field(default=300, ge=72, le=600)
    """Render DPI for page images used by OCR."""

    pages_subdir: str = "pages"
    tables_subdir: str = "tables"
    logs_subdir: str = "logs"

    max_pages: int | None = None
    """Process at most this many pages; None = no limit."""

    min_text_chars_for_native: int = Field(default=50, ge=0)
    """In auto OCR mode, pages with fewer native characters than this threshold
    are treated as scanned and dispatched to Tesseract.  Raising this value
    makes the pipeline more aggressive about OCR; lowering it trusts PyMuPDF
    more.  0 = always trust native text regardless of length."""


def load_config(path: Path | None = None) -> AppConfig:
    """Load AppConfig from a YAML file, falling back to defaults.

    Inputs:
        path: Optional explicit path to a YAML config file.
              If None, tries ``configs/base.yaml`` from the project root.
              If the file does not exist, all defaults are used.

    Returns:
        Validated AppConfig instance.
    """
    resolved = path if path is not None else _DEFAULT_CONFIG_PATH
    if resolved.exists():
        raw: dict = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
        return AppConfig.model_validate(raw)
    return AppConfig()
