# Rate Filing PDF to Excel Converter

A production-grade system for ingesting DFS-style rate filing PDFs (mixed native + scanned),
extracting structured data, running regulatory validations, and outputting a regulator-usable
Excel workbook with a complete audit trail (provenance + confidence scores).

---

## Quickstart (Windows)

### 1. Prerequisites

| Requirement | Notes |
|---|---|
| Python 3.11+ | `py --version` to check |
| Tesseract OCR | Optional — only needed for scanned PDFs. See below. |

### 2. Create a virtual environment and install

```cmd
py -m venv .venv
.venv\Scripts\activate
py -m pip install -e .
```

### 3. Verify your environment

```cmd
ratefiling doctor
```

`doctor` checks Python version, Tesseract, and all required packages. It prints a
status table and exits `1` if any critical dependency is missing.

### 4. Parse a PDF

```cmd
ratefiling parse sample.pdf --out out --ocr off --debug
```

This creates `out/<run_id>/` containing:

```
out/
  <run_id>/
    run_metadata.json   ← SHA-256, timestamp, config snapshot
    logs/
      run.log           ← structured JSON-line log (run_id on every line)
    pages/              ← (Week 2: per-page text files)
    tables/             ← (Week 4: extracted table CSVs)
```

---

## CLI Reference

### `ratefiling doctor`

Checks system dependencies and prints a status table.

| Check | Severity | Notes |
|---|---|---|
| Python >= 3.11 | Critical | Exits 1 on failure |
| Tesseract on PATH | Warning | `--ocr off` workflows still work without it |
| PyMuPDF | Critical | Core PDF rendering |
| pdfplumber | Warning | Used for table heuristics |
| openpyxl | Critical | Excel output |

### `ratefiling parse <PDF> --out <DIR> --ocr auto|on|off --debug`

| Option | Default | Description |
|---|---|---|
| `--out` | `out` | Root output directory |
| `--ocr` | `auto` | `auto` = OCR only pages with no text; `on` = always OCR; `off` = never OCR |
| `--debug` | off | Enables DEBUG-level logging |

---

## Tesseract (External Dependency)

Tesseract is an open-source OCR engine required for processing scanned PDFs.
It is **not** installed by `pip install -e .` — it must be installed separately.

**Windows installer:**
https://github.com/UB-Mannheim/tesseract/wiki

After installation, add the Tesseract directory to your `PATH`, then verify:

```cmd
ratefiling doctor
```

If Tesseract is not installed, `--ocr off` and `--ocr auto` (on native-text PDFs)
still work correctly.

---

## Configuration

Edit `configs/base.yaml` to change defaults without modifying code:

```yaml
ocr_mode: auto     # auto | on | off
dpi: 300           # render DPI for OCR (72–600)
max_pages: null    # null = no limit
```

---

## Development

### Run tests

```cmd
py -m pytest -q
py -m pytest --cov=ratefiling -q
```

### Project structure

```
src/ratefiling/
  __init__.py
  cli.py              ← Typer commands (doctor, parse)
  config.py           ← AppConfig (Pydantic) + YAML loader
  logging_config.py   ← Structured JSON-line logging
  pipeline/
    run.py            ← Orchestration: run_dir, metadata, stage dispatch
  pdf/
    ingest.py         ← PDF ingest stage (page count; Week 2: text extraction)
configs/
  base.yaml           ← Default configuration
tests/
  test_cli.py
```

---

## Weekly Milestones

| Week | Milestone |
|---|---|
| 1 | Foundation: CLI, logging, config, run_dir, metadata ✓ |
| 2 | PDF text extraction + OCR dispatch |
| 3 | Header field extraction + audit.json |
| 4 | Table detection (pdfplumber / Camelot) |
| 5 | Regulatory validation rules engine |
| 6 | Excel output (output.xlsx) |
| 7 | Confidence scoring + provenance |
| 8 | Scanned PDF hardening |
| 9 | Section mapping |
| 10 | Streamlit UI |
| 11 | PyInstaller packaging |
| 12 | Hardening + full test coverage |
