"""CLI entry points for ratefiling.

Commands
--------
doctor  — checks system dependencies; exits nonzero on critical failures.
parse   — parses a rate filing PDF and writes structured outputs.

Entry point (pyproject.toml):
    ratefiling = "ratefiling.cli:app"
"""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="ratefiling",
    help="Rate Filing PDF to Excel Converter.",
    no_args_is_help=True,
    add_completion=False,
)


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


@app.command()
def doctor() -> None:
    """Check system dependencies and print actionable status.

    Checks (critical = exits 1 on failure):
      - Python version >= 3.11  [critical]
      - Tesseract on PATH        [warning only — parse --ocr off still works]
      - PyMuPDF importable       [critical]
      - pdfplumber importable    [warning]
      - openpyxl importable      [critical]
    """
    console = Console()
    err_console = Console(stderr=True)
    issues: list[str] = []

    table = Table(title="ratefiling doctor", show_header=True, header_style="bold cyan")
    table.add_column("Check", style="bold", min_width=20)
    table.add_column("Status", min_width=8)
    table.add_column("Details")

    # Python version --------------------------------------------------------
    major, minor = sys.version_info.major, sys.version_info.minor
    if (major, minor) >= (3, 11):
        table.add_row("Python version", "[green]OK[/green]", f"{major}.{minor}")
    else:
        table.add_row(
            "Python version",
            "[red]FAIL[/red]",
            f"{major}.{minor} — requires >=3.11",
        )
        issues.append(f"Python >=3.11 required (found {major}.{minor})")

    # Tesseract (warning only) ----------------------------------------------
    tess = shutil.which("tesseract")
    if tess:
        table.add_row("Tesseract", "[green]OK[/green]", tess)
    else:
        table.add_row(
            "Tesseract",
            "[yellow]WARN[/yellow]",
            "Not found on PATH — OCR unavailable. "
            "Install: https://github.com/UB-Mannheim/tesseract/wiki",
        )

    # PyMuPDF (critical) ----------------------------------------------------
    try:
        import fitz  # noqa: F401, PLC0415

        table.add_row("PyMuPDF (fitz)", "[green]OK[/green]", "importable")
    except ImportError:
        table.add_row("PyMuPDF (fitz)", "[red]FAIL[/red]", "pip install PyMuPDF")
        issues.append("PyMuPDF not installed")

    # pdfplumber (warning) --------------------------------------------------
    try:
        import pdfplumber  # noqa: F401, PLC0415

        table.add_row("pdfplumber", "[green]OK[/green]", "importable")
    except ImportError:
        table.add_row("pdfplumber", "[yellow]WARN[/yellow]", "pip install pdfplumber")

    # openpyxl (critical) ---------------------------------------------------
    try:
        import openpyxl  # noqa: F401, PLC0415

        table.add_row("openpyxl", "[green]OK[/green]", "importable")
    except ImportError:
        table.add_row("openpyxl", "[red]FAIL[/red]", "pip install openpyxl")
        issues.append("openpyxl not installed")

    console.print(table)

    if issues:
        err_console.print(f"\n[red]Critical failures ({len(issues)}):[/red]")
        for issue in issues:
            err_console.print(f"  • {issue}")
        raise typer.Exit(code=1)

    console.print("\n[green]All critical checks passed.[/green]")


# ---------------------------------------------------------------------------
# parse
# ---------------------------------------------------------------------------

_OcrChoice = Annotated[
    str,
    typer.Option(
        "--ocr",
        help="OCR mode: auto | on | off.  auto = OCR only pages with no extractable text.",
        show_default=True,
    ),
]


@app.command()
def parse(
    input_pdf: Annotated[
        Path,
        typer.Argument(help="Path to the input PDF file."),
    ],
    out: Annotated[
        Path,
        typer.Option("--out", help="Root output directory."),
    ] = Path("out"),
    ocr: _OcrChoice = "auto",
    debug: Annotated[
        bool,
        typer.Option("--debug/--no-debug", help="Enable DEBUG-level logging."),
    ] = False,
) -> None:
    """Parse a rate filing PDF and produce structured outputs.

    Creates a unique run directory under OUT, writes run_metadata.json
    (SHA-256, timestamp, config snapshot), then runs pipeline stages.

    Artifacts written (Week 1):
        OUT/<run_id>/run_metadata.json
        OUT/<run_id>/logs/run.log
    """
    from ratefiling.config import load_config
    from ratefiling.logging_config import setup_logging
    from ratefiling.pipeline.run import run_pipeline

    console = Console()
    err_console = Console(stderr=True)

    # Input validation ------------------------------------------------------
    if not input_pdf.exists():
        err_console.print(f"[red]Error:[/red] Input file not found: {input_pdf}")
        raise typer.Exit(code=1)

    if input_pdf.suffix.lower() != ".pdf":
        err_console.print(
            f"[red]Error:[/red] Input must be a .pdf file; got: {input_pdf.name}"
        )
        raise typer.Exit(code=1)

    if ocr not in ("auto", "on", "off"):
        err_console.print(
            f"[red]Error:[/red] --ocr must be auto | on | off; got: {ocr!r}"
        )
        raise typer.Exit(code=1)

    # Bootstrap logging — console only until run_dir exists.
    # run_pipeline re-initialises with the real run_id + file handler.
    setup_logging(run_id=str(uuid.uuid4()), debug=debug)

    # Load config then apply CLI override -----------------------------------
    config = load_config()
    config = config.model_copy(update={"ocr_mode": ocr})

    # Ensure output root exists ---------------------------------------------
    out.mkdir(parents=True, exist_ok=True)

    # Delegate all work to the pipeline -------------------------------------
    run_dir = run_pipeline(
        input_pdf=input_pdf.resolve(),
        out_dir=out.resolve(),
        config=config,
        debug=debug,
    )

    console.print(f"\n[green]Done.[/green]  Run directory: {run_dir}")
    console.print(f"  Metadata : {run_dir / 'run_metadata.json'}")
    console.print(f"  Log      : {run_dir / 'logs' / 'run.log'}")
