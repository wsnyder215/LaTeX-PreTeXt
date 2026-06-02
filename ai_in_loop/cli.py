"""CLI for the LaTeX-to-PreTeXt converter workflow.

This module provides commands for converting LaTeX files to PreTeXt XML format.

Usage:
    python -m ai_in_loop.cli convert <input_file> [--extra-instructions "hints"] [--verbose]
    python -m ai_in_loop.cli batch [--input-dir inputs] [--output-dir outputs] [--verbose]
    python -m ai_in_loop.cli visualize [output_path]

Workflow:
    1. Input file is read and decoded (bytes or text)
    2. Routed to appropriate extractor (latex_extractor, pdf_extractor, etc.)
    3. LaTeX extracted and normalized
    4. Document structure analyzed
    5. Converted to PreTeXt XML via LLM
    6. Validated and routed based on content flags:
       - pass → saved as .xml in outputs/
       - retry → re-attempted with adjusted prompt
       - fallback → saved as .review.txt with manual review notes
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from .config import Config
from .graph import analyze_paper, get_graph_image, get_graph_mermaid
from .output import format_output

console = Console()
app = typer.Typer(help="LaTeX-to-PreTeXt Converter CLI")


@app.command()
def convert(
    input_file: str = typer.Argument(
        ...,
        help="Path to LaTeX file to convert (e.g., article.tex or /path/to/file.tex)",
    ),
    extra_instructions: Optional[str] = typer.Option(
        None,
        "--extra-instructions",
        "-x",
        help="Optional instructions for the converter (e.g., 'Preserve all custom commands')",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Show detailed progress information",
    ),
) -> None:
    """Convert a LaTeX file to PreTeXt XML format.

    Reads the input LaTeX file, analyzes its structure, and converts it to 
    PreTeXt XML. Output is saved to outputs/ folder.

    Exit codes:
        0 - Success (XML or review file created)
        1 - Error (file not found, conversion failed, etc.)

    Examples:
        # Basic conversion
        python -m ai_in_loop.cli convert article.tex

        # With verbose output
        python -m ai_in_loop.cli convert article.tex --verbose

        # With conversion hints
        python -m ai_in_loop.cli convert article.tex -x "Keep all theorem numbering"

        # From another directory
        python -m ai_in_loop.cli convert /path/to/thesis.tex --verbose
    """
    load_dotenv()
    cfg = Config.from_env()

    # Validate input file exists
    input_path = Path(input_file)
    if not input_path.exists():
        console.print(f"[red]Error: Input file not found: {input_path}[/red]")
        raise typer.Exit(code=1)

    if not input_path.is_file():
        console.print(f"[red]Error: Path is not a file: {input_path}[/red]")
        raise typer.Exit(code=1)

    if verbose:
        console.print(f"[dim]Converting: {input_path}[/dim]")
        console.print(f"[dim]Using LLM: {'Gemini' if cfg.use_gemini else 'Mock'}[/dim]")
        if extra_instructions:
            console.print(f"[dim]Extra instructions: {extra_instructions}[/dim]")

    # Read input file
    try:
        with open(input_path, "rb") as f:
            doc_bytes = f.read()
        # Try to decode as UTF-8, fall back to latin-1
        try:
            doc_content = doc_bytes.decode("utf-8")
        except UnicodeDecodeError:
            doc_content = doc_bytes.decode("latin-1")
    except Exception as e:
        console.print(f"[red]Error reading file: {e}[/red]")
        raise typer.Exit(code=1)

    # Run the conversion workflow
    if verbose:
        console.print("[dim]Running workflow...[/dim]")

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console if verbose else None,
        ) as progress:
            if verbose:
                progress.add_task("Converting...", total=None)
            
            result = analyze_paper(
                doc=doc_content,
                extra_instructions=extra_instructions,
                doc_name=str(input_path),
                cfg=cfg,
            )
    except Exception as e:
        console.print(f"[red]Error during conversion: {e}[/red]")
        if verbose:
            console.print_exception()
        raise typer.Exit(code=1)

    # Report results
    if verbose:
        warnings = result.get("warnings", [])
        if warnings:
            console.print(f"[yellow]Warnings: {len(warnings)}[/yellow]")
            for w in warnings[:5]:  # Show first 5 warnings
                console.print(f"[yellow]  - {w}[/yellow]")
            if len(warnings) > 5:
                console.print(f"[yellow]  ... and {len(warnings) - 5} more[/yellow]")

    # Report output location
    output_file = result.get("output")
    if output_file:
        console.print(f"[green]✓ Output saved to: {output_file}[/green]")
    else:
        console.print("[red]✗ Conversion did not produce output[/red]")
        raise typer.Exit(code=1)


@app.command()
def batch(
    input_dir: str = typer.Option(
        "inputs",
        "--input-dir",
        "-i",
        help="Directory containing LaTeX files to convert",
    ),
    output_dir: str = typer.Option(
        "outputs",
        "--output-dir",
        "-o",
        help="Directory to save converted XML files",
    ),
    pattern: str = typer.Option(
        "*.tex",
        "--pattern",
        "-p",
        help="Glob pattern for files to process (e.g., '*.tex', 'ch*.tex')",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Show detailed progress for each file",
    ),
) -> None:
    """Batch convert all LaTeX files in a directory.

    Processes all files matching the pattern in input_dir and saves
    converted XML files (or review reports) to output_dir.

    Examples:
        # Convert all .tex files from inputs/ to outputs/
        python -m ai_in_loop.cli batch

        # Convert specific files
        python -m ai_in_loop.cli batch --pattern "chapter*.tex"

        # Custom directories
        python -m ai_in_loop.cli batch -i /tmp/latex -o /tmp/xml --verbose

        # Verbose output for debugging
        python -m ai_in_loop.cli batch --verbose
    """
    load_dotenv()
    cfg = Config.from_env()

    # Validate input directory exists
    input_path = Path(input_dir)
    if not input_path.exists():
        console.print(f"[red]Error: Input directory not found: {input_path}[/red]")
        raise typer.Exit(code=1)

    if not input_path.is_dir():
        console.print(f"[red]Error: Path is not a directory: {input_path}[/red]")
        raise typer.Exit(code=1)

    # Find files to process
    files_to_process = sorted(input_path.glob(pattern))

    if not files_to_process:
        console.print(f"[yellow]No files found matching pattern '{pattern}' in {input_path}[/yellow]")
        raise typer.Exit(code=0)

    console.print(f"[dim]Found {len(files_to_process)} file(s) to process[/dim]")
    console.print(f"[dim]Using LLM: {'Gemini' if cfg.use_gemini else 'Mock'}[/dim]")

    # Process each file
    success_count = 0
    error_count = 0
    fallback_count = 0

    for input_file in files_to_process:
        file_status = "[dim]→[/dim]" if not verbose else ""
        console.print(f"{file_status} Converting: {input_file.name}", end=" ")

        try:
            # Read file
            with open(input_file, "rb") as f:
                doc_bytes = f.read()
            try:
                doc_content = doc_bytes.decode("utf-8")
            except UnicodeDecodeError:
                doc_content = doc_bytes.decode("latin-1")

            # Run conversion
            result = analyze_paper(
                doc=doc_content,
                extra_instructions=None,
                doc_name=str(input_file),
                cfg=cfg,
            )

            output_file = result.get("output")
            if output_file:
                console.print("[green]✓[/green]")
                if "review" in output_file.lower():
                    fallback_count += 1
                    if verbose:
                        console.print(f"  [yellow]→ Fallback: requires manual review[/yellow]")
                else:
                    success_count += 1
            else:
                console.print("[red]✗[/red]")
                if verbose:
                    console.print(f"  [red]→ No output file produced[/red]")
                error_count += 1

        except Exception as e:
            console.print("[red]✗[/red]")
            if verbose:
                console.print(f"  [red]Error: {e}[/red]")
            error_count += 1

    # Summary
    console.print()
    console.print("[dim]" + "=" * 60 + "[/dim]")
    console.print(f"[green]Successful: {success_count}[/green]")
    if fallback_count > 0:
        console.print(f"[yellow]Fallback (review needed): {fallback_count}[/yellow]")
    if error_count > 0:
        console.print(f"[red]Failed: {error_count}[/red]")
    console.print("[dim]" + "=" * 60 + "[/dim]")


@app.command()
def visualize(
    output_path: str = typer.Argument(
        "workflow.png",
        help="Path to save the workflow visualization",
    ),
) -> None:
    """Generate a visualization of the workflow graph.

    Creates a PNG image showing the workflow structure with nodes and edges.

    Example:
        python -m ai_in_loop.cli visualize workflow.png
    """
    load_dotenv()
    cfg = Config.from_env()

    console.print(f"[dim]Generating workflow visualization...[/dim]")

    image_bytes = get_graph_image(cfg, output_path)

    if image_bytes:
        console.print(f"[green]Visualization saved to: {output_path}[/green]")
        return

    # PNG failed (usually SSL/network issue reaching mermaid.ink API).
    # Fall back to saving Mermaid text that can be rendered at mermaid.live.
    console.print("[yellow]PNG generation failed (see error above).[/yellow]")
    console.print("[yellow]Falling back to Mermaid text diagram...[/yellow]")

    mermaid_path = str(Path(output_path).with_suffix(".mmd"))
    mermaid_text = get_graph_mermaid(cfg)

    if mermaid_text:
        Path(mermaid_path).write_text(mermaid_text, encoding="utf-8")
        console.print(f"[green]Mermaid diagram saved to: {mermaid_path}[/green]")
        console.print("[dim]To render as PNG:[/dim]")
        console.print("[dim]  1. Open https://mermaid.live[/dim]")
        console.print("[dim]  2. Paste the contents of the .mmd file[/dim]")
        console.print("[dim]  3. Download the PNG from the right panel[/dim]")
    else:
        console.print("[red]Error: Could not generate visualization.[/red]")
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
