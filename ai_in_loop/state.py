"""State schema for the LaTeX → PreTeXt converter workflow."""

from typing import TypedDict


class TextState(TypedDict, total=False):

    # === Input ===
    doc: bytes | str | None       # Raw file content (bytes for PDF/docx, str for .tex)
    doc_name: str | None          # Original filename, used for output naming
    doc_type: str | None          # Detected type: "latex", "pdf", "docx", "pptx", "notebook"
    extra_instructions: str | None  # Optional user-provided conversion hints

    # === Extraction ===
    doc_text: str | None          # Raw text pulled from the document
    extracted_latex: str | None   # Cleaned LaTeX source (after extraction + light cleanup)

    # === Normalization (latex_extractor path only) ===
    latex_manifest: dict | None
    # Shape:
    # {
    #   "doc_class": str | None,          e.g. "article", "beamer", "amsbook"
    #   "packages": list[str],            all \usepackage calls
    #   "macros": dict[str, dict],        \newcommand definitions
    #   "flagged_packages": list[str],    packages with no PreTeXt analog
    # }

    # === Structure Analysis ===
    structural_notes: str | None  # LLM-produced notes on document organization
    pretext_doc_type: str | None  # Target PreTeXt root type: "book", "article", "slideshow"
    structure_map: dict | None
    # Shape:
    # {
    #   "top_level_sections": list[str],     section titles in order
    #   "environments": list[str],           unique environment names found (theorem, figure, etc.)
    #   "has_bibliography": bool,
    #   "has_appendix": bool,
    #   "max_section_depth": int,            1=section only, 2=subsection, 3=subsubsection
    # }
    
    # === Conversion ===
    pretext_source: str | None    # The converted PreTeXt XML output
    conversion_attempts: int      # Total calls made to the converter node
    max_retries: int              # Additional conversion attempts allowed

    # === Validation & Output ===
    content_flags: list[str]      # Issues found during validation (drives retry/fallback routing)
    warnings: list[str]           # Non-fatal issues accumulated across all nodes
    output: str | None            # Final deliverable (may equal pretext_source, or be a report)
