"""State schema for the source-to-PreTeXt converter workflow."""

from typing import Literal, TypedDict


WorkflowStatus = Literal["running", "success", "review_required", "failed"]
IssueSeverity = Literal["info", "warning", "error"]


class WorkflowIssue(TypedDict, total=False):
    """Machine-readable issue produced by one workflow node."""

    code: str
    severity: IssueSeverity
    message: str
    node: str
    retryable: bool
    source_location: str | None


class TextState(TypedDict, total=False):

    # === Input ===
    doc: bytes | str | None       # Raw file content (bytes for PDF/docx, str for .tex)
    doc_name: str | None          # Original filename, used for output naming
    input_path: str | None        # Original path when the input came from disk
    input_format: str | None      # Detected format, including "unsupported"
    doc_type: str | None          # Detected type: "latex", "pdf", "docx", "pptx", "notebook"
    extra_instructions: str | None  # Optional user-provided conversion hints
    output_dir: str               # Directory where workflow artifacts are written

    # === Extraction ===
    doc_text: str | None          # Raw text pulled from the document
    extracted_latex: str | None   # Cleaned LaTeX source (after extraction + light cleanup)
    document_model: dict | None   # Format-neutral blocks produced by non-LaTeX extractors
    extraction_status: str | None # "success", "review_required", or "failed"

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
    last_candidate: str | None   # Retain a candidate if a later repair call fails
    conversion_attempts: int      # Total calls made to the converter node
    max_retries: int              # Additional conversion attempts allowed
    max_latex_chars: int          # Single-pass LaTeX conversion size limit
    max_document_model_chars: int  # Single-pass Office and notebook limit
    max_pdf_model_chars: int      # Serialized PDF model size limit

    # === Validation & Output ===
    content_flags: list[str]      # Issues found during validation (drives retry/fallback routing)
    warnings: list[str]           # Non-fatal issues accumulated across all nodes
    issues: list[WorkflowIssue]   # All machine-readable workflow issues
    validation_issues: list[WorkflowIssue]  # Issues from the latest validation attempt
    status: WorkflowStatus
    failure_reason: str | None
    output_path: str | None       # Canonical path to the generated artifact
    output: str | None            # Final deliverable (may equal pretext_source, or be a report)
