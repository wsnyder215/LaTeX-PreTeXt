"""Node functions for the source-to-PreTeXt workflow."""

from __future__ import annotations

from collections import Counter
import json
import os
import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from xml.etree import ElementTree

from langchain_core.messages import HumanMessage

from .constants import (
    CONTENT_FLAGS,
    _LATEX_TOKEN,
    _FALLBACK_FLAGS,
    _FLAGGED_PACKAGES,
    _PRETEXT_DOC_TYPE_MAP,
    _RETRY_FLAGS,
    _SECTION_DEPTH,
    _VALIDATION_FLAGS,
)
from .llm import get_text
from .notebook_extraction import extract_notebook
from .office_extraction import extract_docx, extract_pptx
from .pdf_extraction import extract_pdf_document, flatten_pdf_text
from .pretext_xml import XML_ID, normalize_xml_ids
from .state import TextState, WorkflowIssue

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel


# Default for direct node callers. Each compiled graph binds its own model.
_llm: BaseChatModel | None = None


def set_llm(llm: BaseChatModel) -> None:
    """Set the LLM instance for nodes that need it."""
    global _llm
    _llm = llm


def _issue(
    code: str,
    severity: Literal["info", "warning", "error"],
    message: str,
    node: str,
    *,
    retryable: bool = False,
    source_location: str | None = None,
) -> WorkflowIssue:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "node": node,
        "retryable": retryable,
        "source_location": source_location,
    }


def _append_issue(state: "TextState", issue: WorkflowIssue) -> list[WorkflowIssue]:
    issues = list(state.get("issues", []))
    issues.append(issue)
    return issues


STRUCTURED_READERS = {"docx": extract_docx, "pptx": extract_pptx, "ipynb": extract_notebook}

_FORMAT_GUIDANCE = {
    "docx": "Use headings and outline levels to nest sections. Preserve run order, emphasis, links, "
            "list levels and numbering, table rows and spans, and footnote/endnote references and bodies. "
            "Translate Office Math equation trees to equivalent TeX in PreTeXt math elements.",
    "pptx": "Make a readable article with one titled section per slide in the supplied order. "
            "Use slide numbers for missing titles. Preserve text-box order, list levels, tables, links, "
            "and equations. Label speaker notes separately within the corresponding slide section.",
    "ipynb": "Preserve cell order. Convert Markdown headings, lists, links, and TeX math to semantic "
             "PreTeXt. Preserve raw material, code indentation and line breaks verbatim. Put saved outputs "
             "after their code and distinguish streams, results, and errors. MIME representations of a "
             "result are alternatives. Do not execute, simulate, correct, or invent code or outputs.",
}


def _detect_input_format(state: "TextState") -> str:
    """Detect the supported input format using extension and content markers."""
    doc_name = str(state.get("doc_name") or "")
    suffix = Path(doc_name).suffix.lower()
    doc = state.get("doc")

    if suffix[1:] in STRUCTURED_READERS:
        return suffix[1:]
    if isinstance(doc, bytes) and doc.startswith(b"%PDF"):
        return "pdf"
    if suffix == ".tex":
        return "latex"
    if suffix == ".pdf":
        return "unsupported"
    if suffix:
        return "unsupported"

    if isinstance(doc, bytes):
        return "unsupported"
    if isinstance(doc, str) and (
        "\\documentclass" in doc or "\\begin{document}" in doc
    ):
        return "latex"
    return "unsupported"


def route_by_input(
    state: "TextState",
) -> Literal["latex_extractor", "pdf_extractor", "structured_extractor", "unsupported_input"]:
    """Select the extractor for the source format."""
    input_format = _detect_input_format(state)
    if input_format in STRUCTURED_READERS:
        return "structured_extractor"
    if input_format == "latex":
        return "latex_extractor"
    if input_format == "pdf":
        return "pdf_extractor"
    return "unsupported_input"


def unsupported_input(state: "TextState") -> "TextState":
    """Terminate unsupported formats with an explicit failed status."""
    input_format = _detect_input_format(state)
    message = "The input format is unsupported or does not match its file extension."
    issue = _issue(
        "unsupported_input_format",
        "error",
        message,
        "unsupported_input",
    )
    return {
        **state,
        "input_format": input_format,
        "doc_type": input_format,
        "status": "failed",
        "failure_reason": message,
        "content_flags": list(
            dict.fromkeys(state.get("content_flags", []) + ["unsupported_input_format"])
        ),
        "issues": _append_issue(state, issue),
        "output": None,
        "output_path": None,
    }


def extraction_failure(state: "TextState") -> "TextState":
    """Terminate an extractor failure without pretending conversion succeeded."""
    reason = state.get("failure_reason") or "Source extraction failed."
    return {
        **state,
        "status": "failed",
        "failure_reason": reason,
        "output": None,
        "output_path": None,
    }

def _decode_doc(doc: bytes | str) -> str:
    """Decode bytes to string, trying UTF-8 then latin-1 as fallback."""
    if isinstance(doc, str):
        return doc
    try:
        return doc.decode("utf-8-sig")
    except UnicodeDecodeError:
        return doc.decode("latin-1")


def _latex_text(text: str, *, for_analysis: bool = False) -> str:
    """Strip comments, preserving literal code in the source sent for conversion."""
    def replace(match: re.Match) -> str:
        if match["comment"] is not None:
            return ""
        if for_analysis:
            if match["env"]:
                return rf"\begin{{{match['env']}}}\end{{{match['env']}}}"
            return " "
        return match[0]

    return _LATEX_TOKEN.sub(replace, text)


def latex_extractor(state: "TextState") -> "TextState":
    """Extract and lightly clean LaTeX source from doc.

    Reads raw doc (bytes or str), decodes it, strips comments,
    normalizes encoding artifacts, and flags any \\input/\\include
    references that would require multi-file resolution.

    Populates:
        doc_text:       raw decoded source, unchanged
        extracted_latex: cleaned source ready for normalization
        doc_type:       set to "latex" if not already set
        warnings:       any issues encountered

    Args:
        state: Current workflow state

    Returns:
        Updated state
    """
    warnings = list(state.get("warnings", []))
    doc = state.get("doc")

    if not doc:
        message = "The LaTeX file is empty."
        warnings.append(message)
        issue = _issue(
            "latex_extraction_failed",
            "error",
            message,
            "latex_extractor",
        )
        return {
            **state,
            "input_format": "latex",
            "doc_type": "latex",
            "doc_text": None,
            "extracted_latex": None,
            "extraction_status": "failed",
            "failure_reason": message,
            "issues": _append_issue(state, issue),
            "warnings": warnings,
        }

    # Decode
    try:
        raw_text = _decode_doc(doc)
    except Exception as e:
        message = f"latex_extractor: decoding failed - {e}"
        warnings.append(message)
        issue = _issue(
            "latex_extraction_failed",
            "error",
            message,
            "latex_extractor",
        )
        return {
            **state,
            "input_format": "latex",
            "doc_type": "latex",
            "doc_text": None,
            "extracted_latex": None,
            "extraction_status": "failed",
            "failure_reason": message,
            "issues": _append_issue(state, issue),
            "warnings": warnings,
        }

    # Light sanity check — does this look like LaTeX at all?
    if "\\documentclass" not in raw_text and "\\begin{document}" not in raw_text:
        warnings.append(
            "latex_extractor: no \\documentclass or \\begin{document} found — "
            "may not be a valid LaTeX file"
        )

    # Clean
    cleaned = _latex_text(raw_text)
    if not cleaned.strip() or "\x00" in raw_text:
        message = "The LaTeX file contains no readable source. Upload a text .tex file."
        issue = _issue("latex_extraction_failed", "error", message, "latex_extractor")
        return {
            **state,
            "input_format": "latex",
            "doc_type": "latex",
            "extraction_status": "failed",
            "failure_reason": message,
            "issues": _append_issue(state, issue),
            "warnings": warnings + [message],
        }

    analysis_text = _latex_text(raw_text, for_analysis=True)
    include_matches = re.findall(
        r"\\(?:input|include|subfile)\b\s*(?:\{([^}]+)\}|([^\s{}\\]+))", analysis_text
    )
    included_files = [braced or bare for braced, bare in include_matches]
    external_assets = re.findall(
        r"\\(?:includegraphics\*?|bibliography|addbibresource)\s*(?:\[[^\]]*\]\s*)?\{([^}]+)\}",
        analysis_text,
    )
    if included_files or external_assets:
        issues = list(state.get("issues", []))
        flags = list(state.get("content_flags", []))
        for code, files, guidance in (
            ("unresolved_include", included_files, "Combine these included files into one LaTeX source"),
            ("external_asset", external_assets, "Review these external figures or bibliography files"),
        ):
            if files:
                message = f"{guidance}: {', '.join(files)}."
                flags.append(code)
                issues.append(_issue(code, "warning", message, "latex_extractor"))
                warnings.append(message)
        return {
            **state,
            "input_format": "latex",
            "doc_type": "latex",
            "doc_text": raw_text,
            "extracted_latex": cleaned,
            "extraction_status": "review_required",
            "content_flags": flags,
            "issues": issues,
            "warnings": warnings,
        }

    return {
        **state,
        "input_format": "latex",
        "doc_type": state.get("doc_type") or "latex",
        "doc_text": raw_text,
        "extracted_latex": cleaned,
        "extraction_status": "success",
        "warnings": warnings,
    }


def route_after_latex_extraction(
    state: "TextState",
) -> Literal["normalize", "fallback", "failed"]:
    """Route successfully decoded LaTeX onward or terminate extraction failure."""
    if state.get("extraction_status") == "review_required":
        return "fallback"
    return "normalize" if state.get("extraction_status") == "success" else "failed"


def pdf_extractor(state: "TextState") -> "TextState":
    """Extract a simple born-digital PDF into a page-aware document model."""
    warnings = list(state.get("warnings", []))
    content_flags = list(state.get("content_flags", []))
    issues = list(state.get("issues", []))
    doc = state.get("doc")

    if not isinstance(doc, bytes):
        message = "pdf_extractor: PDF input was not preserved as bytes"
        warnings.append(message)
        content_flags.append("pdf_extraction_failed")
        issue = _issue(
            "pdf_extraction_failed",
            "error",
            message,
            "pdf_extractor",
        )
        return {
            **state,
            "input_format": "pdf",
            "doc_type": "pdf",
            "extraction_status": "failed",
            "failure_reason": message,
            "content_flags": list(dict.fromkeys(content_flags)),
            "issues": _append_issue(state, issue),
            "warnings": warnings,
        }

    try:
        document_model, extraction_warnings = extract_pdf_document(doc)
        warnings.extend(extraction_warnings)
        capabilities = document_model["capabilities"]
        if not capabilities["embedded_text"]:
            content_flags.append("pdf_requires_ocr")
            issues.append(
                _issue(
                    "pdf_requires_ocr",
                    "error",
                    "The PDF has no selectable body text and may require OCR.",
                    "pdf_extractor",
                    retryable=False,
                )
            )
        if not capabilities["simple_layout"]:
            content_flags.append("pdf_complex_layout")
            issues.append(
                _issue(
                    "pdf_complex_layout",
                    "error",
                    "The PDF appears to use a multi-column or complex layout.",
                    "pdf_extractor",
                    retryable=False,
                )
            )
        if capabilities["has_images"]:
            content_flags.append("pdf_images_present")
            issues.append(
                _issue(
                    "pdf_images_present",
                    "error",
                    "The PDF contains images that the initial extractor cannot preserve.",
                    "pdf_extractor",
                    retryable=False,
                )
            )

        if capabilities["has_drawings"]:
            content_flags.append("pdf_drawings_present")
            issues.append(_issue(
                "pdf_drawings_present", "warning",
                "Check diagrams, tables, or math drawn with vector graphics against the source PDF.",
                "pdf_extractor",
            ))

        review_required = bool(
            {"pdf_requires_ocr", "pdf_complex_layout", "pdf_images_present", "pdf_drawings_present"}
            & set(content_flags)
        )
        return {
            **state,
            "input_format": "pdf",
            "doc_type": "pdf",
            "doc_text": flatten_pdf_text(document_model),
            "document_model": document_model,
            "extraction_status": (
                "review_required" if review_required else "success"
            ),
            "content_flags": list(dict.fromkeys(content_flags)),
            "issues": issues,
            "warnings": warnings,
        }
    except Exception as exc:
        message = f"PDF extraction failed. {exc}"
        warnings.append(message)
        content_flags.append("pdf_extraction_failed")
        issue = _issue(
            "pdf_extraction_failed",
            "error",
            message,
            "pdf_extractor",
        )
        return {
            **state,
            "input_format": "pdf",
            "doc_type": "pdf",
            "doc_text": None,
            "document_model": None,
            "extraction_status": "failed",
            "failure_reason": message,
            "content_flags": list(dict.fromkeys(content_flags)),
            "issues": _append_issue(state, issue),
            "warnings": warnings,
        }


def structured_extractor(state: TextState) -> TextState:
    """Read Office or notebook content without invoking a model or executing source."""
    fmt = _detect_input_format(state)
    base = {**state, "input_format": fmt, "doc_type": fmt, "pretext_doc_type": "article"}
    try:
        model, findings = STRUCTURED_READERS[fmt](state["doc"])
        if not model.get("title"):
            model["fallback_title"] = Path(state.get("doc_name") or fmt).stem
        source = json.dumps(model, ensure_ascii=False, separators=(",", ":"))
    except Exception as exc:
        reason = f"Could not read the {fmt.upper()} file. {exc}"
        code = f"{fmt}_extraction_failed"
        return {
            **base, "extraction_status": "failed", "failure_reason": reason,
            "issues": _append_issue(state, _issue(code, "error", reason, "structured_extractor")),
            "content_flags": [*state.get("content_flags", []), code],
            "warnings": [*state.get("warnings", []), reason],
        }

    issues = [_issue("source_needs_review", "warning", message, "structured_extractor")
              for message in findings]
    limit = state.get("max_document_model_chars", 60000)
    if len(source) > limit:
        message = f"The extracted {fmt.upper()} has {len(source)} characters. Split the file into smaller lessons (limit {limit})."
        issues.append(_issue("input_too_large", "warning", message, "structured_extractor"))
    return {
        **base, "document_model": model, "doc_text": source,
        "extraction_status": "review_required" if issues else "success",
        "issues": [*state.get("issues", []), *issues],
        "content_flags": list(dict.fromkeys([*state.get("content_flags", []), *(i["code"] for i in issues)])),
        "warnings": [*state.get("warnings", []), *(i["message"] for i in issues)],
    }


def route_after_document_extraction(
    state: "TextState",
) -> Literal["analyze", "fallback", "failed"]:
    """Route extracted documents onward or stop for review or extraction failure."""
    extraction_status = state.get("extraction_status")
    if extraction_status == "success":
        return "analyze"
    if extraction_status == "review_required":
        return "fallback"
    return "failed"


# Retain the original entry point for callers routing PDF extraction results.
route_after_pdf_extraction = route_after_document_extraction


def pdf_structure_analyzer(state: "TextState") -> "TextState":
    """Summarize the deterministic structure recovered from a simple PDF."""
    model = state.get("document_model") or {}
    blocks = [
        block
        for page in model.get("pages", [])
        for block in page.get("blocks", [])
    ]
    sections = [
        re.sub(r"^\s*\d+(?:\.\d+)*\s*", "", block["text"]).strip()
        for block in blocks
        if block.get("kind") == "heading"
    ]
    environments = list(
        dict.fromkeys(
            block["kind"]
            for block in blocks
            if block.get("kind") in {
                "theorem",
                "proof",
                "display_math",
                "mixed_math",
            }
        )
    )
    structure_map = {
        "top_level_sections": sections,
        "environments": environments,
        "has_bibliography": False,
        "has_appendix": False,
        "max_section_depth": 1 if sections else 0,
        "page_count": model.get("page_count", 0),
        "block_count": len(blocks),
    }
    structural_notes = (
        f"Born-digital PDF with {structure_map['page_count']} page(s) and "
        f"{structure_map['block_count']} extracted blocks. "
        f"Sections: {', '.join(sections) or 'none detected'}. "
        f"Detected content types: {', '.join(environments) or 'paragraphs only'}. "
        "Reading order follows the PDF block order and should be preserved."
    )
    return {
        **state,
        "structure_map": structure_map,
        "structural_notes": structural_notes,
        "pretext_doc_type": "article",
    }


def _pdf_conversion_view(document_model: dict) -> dict:
    """Return the compact semantic subset needed by the conversion model."""
    def compact_spans(spans: list[dict]) -> list[dict]:
        compact: list[dict] = []
        for span in spans:
            style = {
                key: span[key] for key in ("bold", "italic", "math")
            }
            if compact and all(compact[-1][key] == value for key, value in style.items()):
                compact[-1]["text"] = compact[-1]["text"] + span["text"]
            else:
                compact.append({"text": span["text"], **style})
        return compact

    return {
        "format": "pdf",
        "metadata": document_model.get("metadata", {}),
        "page_count": document_model.get("page_count", 0),
        "pages": [
            {
                "number": page["number"],
                "blocks": [
                    {
                        "kind": block["kind"],
                        "text": block["text"],
                        "lines": [
                            {
                                "text": line["text"],
                                "spans": compact_spans(line["spans"]),
                            }
                            for line in block["lines"]
                        ],
                    }
                    for block in page["blocks"]
                ],
            }
            for page in document_model.get("pages", [])
        ],
    }

def normalization(state: "TextState") -> "TextState":
    """Analyze the LaTeX preamble to produce a dialect manifest.

    Extracts:
    - Document class (article, beamer, amsbook, etc.)
    - All loaded packages
    - Custom macro definitions (\\newcommand / \\renewcommand)
    - Packages flagged as having no PreTeXt analog

    Args:
        state: Current workflow state, expects doc_text to be set

    Returns:
        Updated state with latex_manifest populated
    """
    warnings = list(state.get("warnings", []))
    doc_text = _latex_text(state.get("extracted_latex") or "", for_analysis=True)

    # --- Document class ---
    doc_class = None
    cls_match = re.search(r"\\documentclass(?:\[.*?\])?\{(.+?)\}", doc_text)
    if cls_match:
        doc_class = cls_match.group(1).strip()
    else:
        warnings.append("normalization: could not detect document class")

    # --- Packages ---
    # Handles \usepackage{pkg} and \usepackage[opts]{pkg1,pkg2}
    packages: list[str] = []
    for m in re.finditer(r"\\usepackage(?:\[.*?\])?\{(.+?)\}", doc_text, re.DOTALL):
        for pkg in m.group(1).split(","):
            pkg = pkg.strip()
            if pkg:
                packages.append(pkg)

    # --- Macros ---
    # Captures \newcommand{\name}[n]{def} and \newcommand{\name}{def}
    macros: dict[str, dict] = {}
    macro_pattern = re.compile(
        r"\\(?:new|renew)command\*?\s*"   # \newcommand or \renewcommand
        r"\{?(\\[a-zA-Z]+)\}?"            # \macroname (with or without braces)
        r"(?:\[(\d)\])?"                  # optional arg count [n]
        r"\{((?:[^{}]|\{[^{}]*\})*)\}",   # definition (one level of nesting)
        re.DOTALL
    )
    for m in macro_pattern.finditer(doc_text):
        name, nargs, definition = m.group(1), m.group(2), m.group(3)
        macros[name] = {
            "args": int(nargs) if nargs else 0,
            "def": definition.strip(),
        }

    # --- Flag problematic packages ---
    flagged = [p for p in packages if p in _FLAGGED_PACKAGES]
    if flagged:
        warnings.append(
            f"normalization: packages with no PreTeXt analog detected: {', '.join(flagged)}"
        )

    manifest = {
        "doc_class": doc_class,
        "packages": packages,
        "macros": macros,
        "flagged_packages": flagged,
    }

    return {
        **state,
        "latex_manifest": manifest,
        "warnings": warnings,
    }

# (helper)
def _infer_pretext_doc_type(doc_class: str | None, has_chapters: bool) -> str:
    """Infer PreTeXt document type from doc class and structural depth."""
    if doc_class:
        mapped = _PRETEXT_DOC_TYPE_MAP.get(doc_class.lower())
        if mapped:
            return mapped
    # Fallback: if chapters exist it's book-like regardless of class
    if has_chapters or (doc_class and "book" in doc_class.lower()):
        return "book"
    return "article"

# (helper)
def _find_sections(text: str) -> tuple[list[str], int]:
    """Return ordered list of section titles and max depth found."""
    sections = []
    max_depth = 0
    pattern = re.compile(
        r"\\(chapter|section|subsection|subsubsection)\*?\{([^}]*)\}"
    )
    for m in pattern.finditer(text):
        cmd, title = m.group(1), m.group(2).strip()
        depth = _SECTION_DEPTH[cmd]
        max_depth = max(max_depth, depth)
        sections.append(title)
    return sections, max_depth

# (helper)
def _find_environments(text: str) -> list[str]:
    """Return unique environment names from \\begin{...} calls."""
    return list(dict.fromkeys(  # preserves order, deduplicates
        re.findall(r"\\begin\{([a-zA-Z*]+)\}", text)
    ))

# (helper)
def _check_refs(text: str) -> bool:
    """Return True if any \\ref or \\eqref has no matching \\label."""
    labels = set(re.findall(r"\\label\{([^}]+)\}", text))
    refs   = set(re.findall(r"\\(?:eq)?ref\{([^}]+)\}", text))
    return bool(refs - labels)

# (helper)
def _check_cites(text: str) -> bool:
    """Return True if any \\cite key has no matching \\bibitem."""
    bibitems = set(re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", text))
    cites = {key.strip() for group in re.findall(r"\\cite(?:\[[^\]]*\])?\{([^}]+)\}", text) for key in group.split(",")}
    # If bibitems is empty they're probably using a .bib file — don't flag
    if not bibitems:
        return False
    return bool(cites - bibitems)

# (helper)
def _check_missing_captions(text: str) -> bool:
    """Return True if any figure or table environment has no \\caption."""
    pattern = re.compile(
        r"\\begin\{(figure|table)\*?\}(.*?)\\end\{\1\*?\}",
        re.DOTALL
    )
    for m in pattern.finditer(text):
        if "\\caption" not in m.group(2):
            return True
    return False

# (helper)
def _check_bad_nesting(text: str) -> bool:
    """Return True if theorem-like environments appear inside figure/table."""
    pattern = re.compile(
        r"\\begin\{(figure|table)\*?\}(.*?)\\end\{\1\*?\}",
        re.DOTALL
    )
    child_pattern = re.compile(
        r"\\begin\{(theorem|lemma|proof|corollary|definition)\}"
    )
    for m in pattern.finditer(text):
        if child_pattern.search(m.group(2)):
            return True
    return False

# (helper)
def _build_structure_map(text: str, manifest: dict | None) -> dict:
    """Run all deterministic checks and return a structure_map dict."""
    sections, max_depth = _find_sections(text)
    environments        = _find_environments(text)

    has_bib       = bool(
        re.search(r"\\bibliography\{|\\begin\{thebibliography\}", text)
    )
    has_appendix  = bool(re.search(r"\\appendix", text))

    return {
        "top_level_sections":  sections,
        "environments":        environments,
        "has_bibliography":    has_bib,
        "has_appendix":        has_appendix,
        "max_section_depth":   max_depth,
        "has_chapters":        max_depth >= 1 and bool(
            re.search(r"\\chapter", text)
        ),
    }

# (helper)
def _collect_flags(text: str, manifest: dict | None, structure_map: dict) -> list[str]:
    """Run all flag checks and return list of applicable flag strings."""
    flags = []
    envs = set(structure_map["environments"])

    if _check_refs(text):
        flags.append("unresolved_ref")
    if _check_cites(text):
        flags.append("unresolved_cite")
    if _check_missing_captions(text):
        flags.append("missing_caption")
    if _check_bad_nesting(text):
        flags.append("unsupported_nesting")

    # Custom environments from manifest
    if re.search(r"\\newenvironment\{", text):
        flags.append("unknown_environment")

    # Package-driven flags
    flagged_pkgs = set(manifest.get("flagged_packages", [])) if manifest else set()
    if flagged_pkgs & {"tikz", "pgf", "pgfplots", "forest"}:
        if any(e in envs for e in {"tikzpicture", "pgfpicture"}):
            flags.append("flagged_package_structural")
    if flagged_pkgs & {"listings", "minted"}:
        flags.append("code_listing_detected")
    if flagged_pkgs & {"algorithm", "algorithmic", "algorithmicx"}:
        flags.append("algorithm_environment_detected")
    if flagged_pkgs & {"natbib", "biblatex"}:
        flags.append("bibliography_system_migration")

    # Validate against known vocabulary
    unknown = [f for f in flags if f not in CONTENT_FLAGS]
    if unknown:
        raise ValueError(f"structure_analyzer produced unknown flags: {unknown}")

    return flags

# (helper)
def _build_structural_notes(structure_map: dict, manifest: dict | None, pretext_doc_type: str, llm: BaseChatModel | None) -> str:
    """Use LLM to produce a prose summary of document structure for the converter."""
    if llm is None:
        # Fallback: produce a minimal structured string without LLM
        return (
            f"Document type: {pretext_doc_type}. "
            f"Sections: {', '.join(structure_map['top_level_sections']) or 'none detected'}. "
            f"Environments: {', '.join(structure_map['environments']) or 'none'}. "
            f"Has bibliography: {structure_map['has_bibliography']}. "
            f"Has appendix: {structure_map['has_appendix']}."
        )

    prompt = f"""You are helping prepare a LaTeX-to-PreTeXt conversion. 
Based on the structural analysis below, write a concise paragraph (5-8 sentences) 
summarizing the document's organization for a converter. Focus on:
- What kind of document this is and its overall shape
- What major content types appear (theorems, figures, code, etc.)
- Any structural features that need special handling in PreTeXt
- The target PreTeXt document type and why it fits

Structural analysis:
- Target PreTeXt type: {pretext_doc_type}
- Document class: {manifest.get('doc_class') if manifest else 'unknown'}
- Top-level sections: {structure_map['top_level_sections'] or ['none detected']}
- Max section depth: {structure_map['max_section_depth']}
- Environments found: {structure_map['environments']}
- Has bibliography: {structure_map['has_bibliography']}
- Has appendix: {structure_map['has_appendix']}
- Flagged packages: {manifest.get('flagged_packages', []) if manifest else []}

Write only the summary paragraph, no preamble."""

    try:
        response = llm.invoke([HumanMessage(content=prompt)])
        return get_text(response)
    except Exception as e:
        return (
            f"[LLM structural notes failed: {e}] "
            f"Document type: {pretext_doc_type}, "
            f"sections: {structure_map['top_level_sections']}."
        )

# ── node ─────────────────────────────────────────────────────────────────────

def structure_analyzer(state: "TextState", *, llm: BaseChatModel | None = None) -> "TextState":
    """Analyze document structure and produce manifest for the converter.

    Runs deterministic regex checks first, then uses the LLM to produce
    prose structural notes. Populates:
        structure_map:    structured dict of document features
        structural_notes: prose summary for the converter prompt
        pretext_doc_type: target PreTeXt root type
        content_flags:    structural issues found

    Args:
        state: Current workflow state

    Returns:
        Updated state
    """
    warnings     = list(state.get("warnings", []))
    content_flags = list(state.get("content_flags", []))
    text         = state.get("extracted_latex") or ""
    manifest     = state.get("latex_manifest")

    if not text:
        warnings.append("structure_analyzer: no extracted_latex in state, skipping")
        return {**state, "warnings": warnings}

    # Deterministic analysis
    analysis_text = _latex_text(text, for_analysis=True)
    structure_map    = _build_structure_map(analysis_text, manifest)
    new_flags        = _collect_flags(analysis_text, manifest, structure_map)
    content_flags    = list(dict.fromkeys(content_flags + new_flags))  # dedup, preserve order

    # Infer PreTeXt doc type
    doc_class        = manifest.get("doc_class") if manifest else None
    pretext_doc_type = _infer_pretext_doc_type(doc_class, structure_map["has_chapters"])

    # LLM-produced prose notes
    notes_model = llm if llm is not None else _llm
    if len(text) > state.get("max_latex_chars", 15000):
        notes_model = None
    structural_notes = _build_structural_notes(structure_map, manifest, pretext_doc_type, notes_model)

    return {
        **state,
        "structure_map":    structure_map,
        "structural_notes": structural_notes,
        "pretext_doc_type": pretext_doc_type,
        "content_flags":    content_flags,
        "warnings":         warnings,
    }

def pretext_converter(state: "TextState", *, llm: BaseChatModel | None = None) -> "TextState":
    """Convert LaTeX source to PreTeXt XML using LLM.
    
    Takes the extracted LaTeX source and uses an LLM to perform semantic
    conversion to PreTeXt XML format. The LLM receives:
    - The extracted LaTeX code
    - Structural analysis (sections, environments, packages)
    - LLM-generated prose summary of document structure
    - Target PreTeXt document type (article, book, slideshow)
    
    Post-processes the response only enough to extract the candidate XML.
    Validation is owned by the separate ``validate_pretext`` node.
    
    Populates:
        pretext_source: Converted PreTeXt XML
        content_flags: Issues found during or after conversion
        warnings: Any processing issues
    
    Args:
        state: Current workflow state
    
    Returns:
        Updated state with pretext_source and content_flags
    """
    warnings = list(state.get("warnings", []))
    content_flags = list(state.get("content_flags", []))
    issues = list(state.get("issues", []))
    extracted_latex = state.get("extracted_latex")
    document_model = state.get("document_model")
    doc_type = state.get("doc_type") or "latex"
    structural_notes = state.get("structural_notes")
    pretext_doc_type = state.get("pretext_doc_type") or "article"
    latex_manifest = state.get("latex_manifest")
    conversion_attempts = state.get("conversion_attempts", 0)
    max_latex_chars = state.get("max_latex_chars", 15000)
    max_pdf_model_chars = state.get("max_pdf_model_chars", 60000)
    
    if doc_type != "latex" and not document_model:
        message = f"pretext_converter: no extracted {doc_type} document model to convert"
        warnings.append(message)
        issues.append(
            _issue(
                "missing_pretext_output",
                "error",
                message,
                "pretext_converter",
                retryable=False,
            )
        )
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "issues": issues,
            "warnings": warnings,
        }

    if doc_type == "latex" and not extracted_latex:
        message = "pretext_converter: no extracted_latex to convert"
        warnings.append(message)
        issues.append(
            _issue(
                "missing_pretext_output",
                "error",
                message,
                "pretext_converter",
                retryable=False,
            )
        )
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "issues": issues,
            "warnings": warnings,
        }

    if doc_type == "latex" and len(extracted_latex) > max_latex_chars:
        message = (
            f"LaTeX input has {len(extracted_latex)} characters, exceeding the "
            f"single-pass limit of {max_latex_chars}; chunking is not implemented."
        )
        warnings.append(f"pretext_converter: {message}")
        content_flags.append("input_too_large")
        issues.append(
            _issue(
                "input_too_large",
                "error",
                message,
                "pretext_converter",
                retryable=False,
            )
        )
        return {
            **state,
            "pretext_source": None,
            "content_flags": list(dict.fromkeys(content_flags)),
            "issues": issues,
            "warnings": warnings,
        }
    
    llm = llm if llm is not None else _llm
    if llm is None:
        message = "pretext_converter: LLM not configured for conversion"
        warnings.append(message)
        issues.append(
            _issue(
                "missing_pretext_output",
                "error",
                message,
                "pretext_converter",
                retryable=False,
            )
        )
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "issues": issues,
            "warnings": warnings,
        }
    
    # --- Build conversion prompt ---
    retry_flags = [
        issue["code"]
        for issue in state.get("validation_issues", [])
        if issue.get("retryable")
    ]
    retry_guidance = ""
    if conversion_attempts > 0 and retry_flags:
        retry_guidance = (
            "\nRETRY GUIDANCE:\n"
            f"- Previous attempt still had these issues: {', '.join(retry_flags)}\n"
            "- Return a complete replacement document that resolves these issues.\n"
        )

    extra_instructions = state.get("extra_instructions")
    instruction_guidance = ""
    if extra_instructions:
        instruction_guidance = (
            "\nUSER-PROVIDED CONVERSION HINTS:\n"
            f"{extra_instructions}\n"
        )
    
    if doc_type == "pdf":
        model_json = json.dumps(
            _pdf_conversion_view(document_model), ensure_ascii=False, indent=2
        )
        if len(model_json) > max_pdf_model_chars:
            message = (
                f"PDF document model has {len(model_json)} characters, exceeding "
                f"the single-pass limit of {max_pdf_model_chars}; chunking is not "
                "implemented."
            )
            warnings.append(f"pretext_converter: {message}")
            content_flags.append("pdf_document_too_large")
            issues.append(
                _issue(
                    "pdf_document_too_large",
                    "error",
                    message,
                    "pretext_converter",
                    retryable=False,
                )
            )
            return {
                **state,
                "pretext_source": None,
                "conversion_attempts": conversion_attempts,
                "content_flags": list(dict.fromkeys(content_flags)),
                "issues": issues,
                "warnings": warnings,
            }

        prompt = f"""You are a PDF-to-PreTeXt conversion expert. Convert the extracted, page-aware PDF document model below to valid PreTeXt XML.

DOCUMENT METADATA:
- Target PreTeXt type: {pretext_doc_type}
- Document structure: {structural_notes or 'not analyzed'}
{instruction_guidance}{retry_guidance}

CONVERSION GUIDELINES:
1. Reconstruct semantics from block kinds, text, font information, and reading order:
   - title -> document title
   - author -> author metadata when clearly identified
   - heading -> section with title; remove printed section numbers
   - theorem -> theorem with a statement
   - proof -> proof
   - display_math -> md, with one mrow per displayed line
   - mixed_math -> preserve its prose and place displayed equation lines in md
   - paragraph -> p

2. Accessibility and fidelity:
   - Preserve every meaningful extracted block in page order
   - Preserve mathematical symbols and expressions exactly; do not invent missing notation
   - Use inline m elements only where spans clearly identify mathematical text
   - Omit repeated headers, footers, and printed page numbers
   - Do not infer citations, labels, links, or alt text absent from the model
   - The initial PDF branch supports simple, single-column, born-digital documents only

3. XML requirements:
   - Return ONLY valid XML, no explanations or markdown fences
   - Use a <pretext> root containing one <{pretext_doc_type}> document with a title
   - Include <?xml version="1.0" encoding="UTF-8"?> at top
   - Every xml:id must be an XML NCName using letters, digits, periods,
     underscores, and hyphens only; never use colons
   - Ensure every tag is properly closed

Extracted PDF document model:
```json
{model_json}
```

Return the complete PreTeXt XML document:"""
    elif doc_type in STRUCTURED_READERS:
        prompt = f"""You are a {doc_type.upper()}-to-PreTeXt conversion expert.
Convert the supplied structured source to a complete PreTeXt document.
Use a <pretext> root containing one <article> document with a non-empty title. Use the source
title or first heading when available, otherwise use fallback_title.
{_FORMAT_GUIDANCE[doc_type]}
Preserve all educational content, including inline and display LaTeX math. Use <m> for inline
math and <me> or <md> for displays. Escape XML text and attributes. Return only well-formed XML.
{instruction_guidance}{retry_guidance}
Extracted source (JSON):
{state["doc_text"]}

Return the complete PreTeXt XML document:"""
    else:
        latex_sample = extracted_latex

        doc_class = latex_manifest.get("doc_class") if latex_manifest else "unknown"
        packages = latex_manifest.get("packages", []) if latex_manifest else []
        flagged_packages = (
            latex_manifest.get("flagged_packages", []) if latex_manifest else []
        )

        prompt = f"""You are a LaTeX-to-PreTeXt conversion expert. Your task is to convert the LaTeX source code below to valid PreTeXt XML.

DOCUMENT METADATA:
- Target PreTeXt type: {pretext_doc_type}
- LaTeX document class: {doc_class}
- Packages used: {', '.join(packages) if packages else 'none detected'}
- Packages with no PreTeXt equivalent: {', '.join(flagged_packages) if flagged_packages else 'none'}
- Document structure: {structural_notes or 'not analyzed'}
{instruction_guidance}{retry_guidance}

CONVERSION GUIDELINES:
1. LaTeX structures → PreTeXt equivalents:
   - \\documentclass{{article}} → <article>
   - \\documentclass{{book}}/\\chapter → <book>
   - \\section{{Title}} → <section><title>Title</title>
   - \\subsection, \\subsubsection → <subsection> and <subsubsection>
   - \\begin{{theorem}} → <theorem>, \\begin{{lemma}} → <lemma>, etc.
   - \\begin{{figure}} → <figure>, \\begin{{table}} → <table>
   - \\emph{{text}} → <em>text</em>, \\textbf{{text}} → <b>text</b>
   - \\cite{{key}} → <xref ref="bib-key"/> (preserve cite keys as ref attributes)
   - \\ref{{label}} → <xref ref="label"/> (preserve labels)
   - \\begin{{equation}} → <men> for a numbered display equation

2. Handling difficult packages:
   - tikz/pgfplots → convert drawings to descriptive comments wrapped in <!-- -->
   - listings/minted → preserve as <code> with content
   - algorithm/algorithmic → convert pseudocode to <code> blocks or descriptions
   - natbib/biblatex → preserve bibliography structure, map to PreTeXt <references>

3. Important:
   - Return ONLY valid XML, no explanations
   - Use a <pretext> root containing one <{pretext_doc_type}> document with a title
   - Include <?xml version="1.0" encoding="UTF-8"?> declaration at top
   - Every xml:id must be an XML NCName: use letters, digits, periods, underscores,
     and hyphens only; do not use colons (example: thm-sum-even)
   - When changing an xml:id, use the exact same value in matching ref attributes
   - Preserve all text content from the original document
   - If you cannot convert something, wrap it in <!-- CONVERSION NOTE: ... --> comments
   - Ensure all tags are properly closed
   - Use UTF-8 encoding for special characters

LaTeX source to convert:
```latex
{latex_sample}
```

Return the complete PreTeXt XML document:"""

    try:
        # Call LLM for conversion
        conversion_attempts += 1
        response = llm.invoke([HumanMessage(content=prompt)])
        xml_output = _extract_xml_from_response(get_text(response))

        if not xml_output:
            message = "pretext_converter: model did not return an XML candidate"
            warnings.append(message)
            issues.append(
                _issue(
                    "missing_pretext_output",
                    "error",
                    message,
                    "pretext_converter",
                    retryable=True,
                )
            )
            return {
                **state,
                "pretext_source": None,
                "conversion_attempts": conversion_attempts,
                "content_flags": content_flags,
                "issues": issues,
                "warnings": warnings,
            }
        
        return {
            **state,
            "pretext_source": xml_output,
            "last_candidate": xml_output,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "issues": issues,
            "warnings": warnings,
        }
    
    except Exception as e:
        message = f"pretext_converter: model conversion failed - {e}"
        warnings.append(message)
        issues.append(
            _issue(
                "missing_pretext_output",
                "error",
                message,
                "pretext_converter",
                retryable=True,
            )
        )
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "issues": issues,
            "warnings": warnings,
        }


# --- Helper functions for XML extraction and validation ---

def _extract_xml_from_response(response: str) -> str | None:
    """Extract XML from LLM response, handling markdown code blocks and explanations.
    
    The LLM might return:
    - Raw XML
    - XML wrapped in ```xml ... ``` markdown code blocks
    - Mixed explanations + XML
    
    This function attempts to find and extract valid XML.
    """
    if response.lstrip().startswith("<"):
        return response.strip()
    
    # Try to find XML wrapped in markdown code blocks first
    # Pattern: ```xml ... ``` or ```...
    markdown_match = re.search(
        r"```(?:xml)?\s*\n?(.*?)\n?```",
        response,
        re.DOTALL
    )
    if markdown_match:
        xml = markdown_match.group(1).strip()
        if xml.startswith("<?xml") or xml.startswith("<"):
            return xml
    
    # Try to find raw XML (starts with <?xml or <)
    # Look for the first < and find matching root close tag
    if "<?xml" in response:
        xml_start = response.index("<?xml")
        # Extract from <?xml to end, assuming it's the XML
        xml = response[xml_start:].strip()
        # Find the end of the root tag
        if "<" in xml:
            return xml
    elif "<" in response:
        # Find the first tag
        tag_start = response.index("<")
        xml = response[tag_start:].strip()
        # Basic cleanup: remove any trailing text after likely root close
        # This is fragile, but better than nothing
        return xml
    
    return None


def validate_pretext(state: "TextState") -> "TextState":
    """Validate the latest XML candidate independently from model conversion."""
    warnings = list(state.get("warnings", []))
    content_flags = [
        flag
        for flag in state.get("content_flags", [])
        if flag not in _VALIDATION_FLAGS
    ]
    all_issues = [
        issue
        for issue in state.get("issues", [])
        if issue.get("node") != "validate_pretext"
    ]
    validation_issues: list[WorkflowIssue] = []
    xml_string = state.get("pretext_source")
    expected_root = state.get("pretext_doc_type") or "article"

    def add(
        code: str,
        message: str,
        *,
        retryable: bool,
        source_location: str | None = None,
    ) -> None:
        validation_issues.append(
            _issue(
                code,
                "error",
                message,
                "validate_pretext",
                retryable=retryable,
                source_location=source_location,
            )
        )
        content_flags.append(code)
        warnings.append(f"validate_pretext: {message}")

    if not xml_string:
        # A deliberate pre-conversion fallback (for example oversized input)
        # already has a more useful issue and should not be mislabeled as XML.
        if not (set(content_flags) & _FALLBACK_FLAGS):
            add(
                "missing_pretext_output",
                "No generated PreTeXt XML was available to validate.",
                retryable=state.get("conversion_attempts", 0) > 0,
            )
        return {
            **state,
            "content_flags": list(dict.fromkeys(content_flags)),
            "validation_issues": validation_issues,
            "issues": all_issues + validation_issues,
            "warnings": warnings,
        }

    # Files and downloads are written as UTF-8 regardless of the model's declaration.
    xml_string = re.sub(
        r"""^(<\?xml\s+[^?]*?encoding\s*=\s*)(["'])[^"']+\2""",
        r'\1"UTF-8"', xml_string, count=1,
    )
    try:
        root = ElementTree.fromstring(xml_string)
    except ElementTree.ParseError as exc:
        line, column = getattr(exc, "position", (None, None))
        location = (
            f"line {line}, column {column}"
            if line is not None and column is not None
            else None
        )
        add(
            "malformed_xml",
            f"XML parse error: {exc}",
            retryable=False,
            source_location=location,
        )
        return {
            **state,
            "content_flags": list(dict.fromkeys(content_flags)),
            "validation_issues": validation_issues,
            "issues": all_issues + validation_issues,
            "warnings": warnings,
        }

    normalized_xml, replacements = normalize_xml_ids(xml_string)
    if replacements:
        xml_string = normalized_xml
        root = ElementTree.fromstring(xml_string)
        for old_id, new_id in replacements.items():
            warnings.append(
                f"validate_pretext: normalized invalid xml:id "
                f"{old_id!r} to {new_id!r}"
            )

    if root.tag == "pretext":
        documents = [child for child in root if child.tag != "docinfo"]
        document = documents[0] if len(documents) == 1 else None
    else:
        document = root
        if root.tag == expected_root:
            # Older prompts and callers produce a bare article or book.
            parser = ElementTree.XMLParser(target=ElementTree.TreeBuilder(insert_comments=True, insert_pis=True))
            wrapper = ElementTree.Element("pretext")
            wrapper.append(ElementTree.fromstring(xml_string, parser=parser))
            xml_string = '<?xml version="1.0" encoding="UTF-8"?>\n' + ElementTree.tostring(wrapper, encoding="unicode") + "\n"

    if document is None or document.tag != expected_root:
        add(
            "malformed_xml",
            f"Expected one <{expected_root}> document inside <pretext>.",
            retryable=False,
        )

    direct_title = document.find("title") if document is not None else None
    if direct_title is None or not "".join(direct_title.itertext()).strip():
        add(
            "missing_title",
            f"The <{expected_root}> document has no non-empty direct <title>.",
            retryable=True,
        )

    ids: list[str] = [
        value
        for elem in root.iter()
        if (value := elem.get(XML_ID))
    ]
    duplicate_ids = sorted(value for value, count in Counter(ids).items() if count > 1)
    if duplicate_ids:
        add(
            "duplicate_xml_id",
            "Duplicate xml:id values: " + ", ".join(duplicate_ids),
            retryable=True,
        )

    id_set = set(ids)
    unresolved_refs = sorted(
        {
            ref
            for elem in root.iter()
            for attr in ("ref", "first", "last")
            for ref in re.findall(r"[^,\s]+", elem.get(attr, ""))
            if "#" not in ref
            and "://" not in ref
            and ref not in id_set
        }
    )
    if unresolved_refs:
        add(
            "unresolved_xref",
            "Unresolved local ref values: " + ", ".join(unresolved_refs),
            retryable=True,
        )

    # Math and code legitimately contain TeX commands or literal Markdown.
    literal_tags = {"m", "me", "men", "md", "mdn", "c", "cd", "pre", "program", "code", "input", "output"}

    def prose(elem: ElementTree.Element):
        if elem.tag not in literal_tags:
            yield elem.text or ""
            for child in elem:
                yield from prose(child)
                yield child.tail or ""

    prose_text = "\n".join(prose(root))
    if "```" in prose_text:
        add("markdown_fence_detected", "Generated prose contains a Markdown code fence.", retryable=True)

    if re.search(
        r"\\(?:documentclass|usepackage|begin|end|chapter|section|subsection)\b",
        prose_text,
    ):
        add(
            "leftover_latex",
            "Generated XML contains unconverted LaTeX structural commands.",
            retryable=True,
        )

    forbidden_tags = {
        "documentclass",
        "usepackage",
        "begin",
        "end",
        "hline",
    }
    found_forbidden = sorted(
        {
            elem.tag.rsplit("}", 1)[-1]
            for elem in root.iter()
            if elem.tag.rsplit("}", 1)[-1] in forbidden_tags
        }
    )
    if found_forbidden:
        add(
            "invalid_pretext_element",
            "LaTeX-only elements remain in the XML: "
            + ", ".join(found_forbidden),
            retryable=False,
        )

    return {
        **state,
        "pretext_source": xml_string,
        "content_flags": list(dict.fromkeys(content_flags)),
        "validation_issues": validation_issues,
        "issues": all_issues + validation_issues,
        "warnings": warnings,
    }


def route_by_validation(state: "TextState") -> Literal["pass", "retry", "fallback"]:
    flags = set(state.get("content_flags", []))
    if flags & _FALLBACK_FLAGS:
        return "fallback"

    if "validation_issues" in state:
        validation_issues = state.get("validation_issues", [])
        errors = [
            issue
            for issue in validation_issues
            if issue.get("severity") == "error"
        ]
        if not errors:
            return "pass"
        retryable = any(issue.get("retryable") for issue in errors)
        attempts = state.get("conversion_attempts", 0)
        max_retries = state.get("max_retries", 1)
        return "retry" if retryable and attempts <= max_retries else "fallback"

    # Compatibility for callers that construct pre-validation state directly.
    if flags & _RETRY_FLAGS:
        attempts = state.get("conversion_attempts", 0)
        max_retries = state.get("max_retries", 1)
        return "retry" if attempts <= max_retries else "fallback"
    return "pass"


def _atomic_write_text(path: Path, content: str) -> None:
    """Write text through a sibling temporary file, then replace atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _artifact_path(state: "TextState", suffix: str) -> Path | None:
    doc_name = state.get("doc_name")
    if not doc_name:
        return None
    output_dir = Path(state.get("output_dir") or "outputs")
    return output_dir / f"{Path(doc_name).stem}{suffix}"


def output_builder(state: "TextState") -> "TextState":
    """Atomically save validated PreTeXt XML to the requested output directory."""
    warnings = list(state.get("warnings", []))
    pretext_source = state.get("pretext_source")
    
    if not pretext_source:
        message = "output_builder: no pretext_source to save"
        warnings.append(message)
        return {
            **state,
            "status": "failed",
            "failure_reason": message,
            "output": None,
            "output_path": None,
            "warnings": warnings,
        }

    output_path = _artifact_path(state, ".xml")
    if output_path is None:
        message = "output_builder: no doc_name for output filename"
        warnings.append(message)
        return {
            **state,
            "status": "failed",
            "failure_reason": message,
            "output": None,
            "output_path": None,
            "warnings": warnings,
        }
    
    try:
        _atomic_write_text(output_path, pretext_source)
        output_file_str = str(output_path)
        
        return {
            **state,
            "status": "success",
            "failure_reason": None,
            "output_path": output_file_str,
            "output": output_file_str,
            "warnings": warnings,
        }
    except Exception as e:
        message = f"output_builder: failed to save output - {e}"
        warnings.append(message)
        return {
            **state,
            "status": "failed",
            "failure_reason": message,
            "output": None,
            "output_path": None,
            "warnings": warnings,
        }

def human_flag(state: "TextState") -> "TextState":
    """Generate a manual review report for complex documents.
    
    Creates a structured report with flagged issues, warnings, and structural
    analysis to help a human understand what went wrong and how to fix it.
    Saves to the requested output directory with a .review.txt extension.
    
    Populates:
        output: Path to the review report file
        warnings: Any issues encountered during report generation
    
    Args:
        state: Current workflow state
    
    Returns:
        Updated state with review report path
    """
    warnings = list(state.get("warnings", []))
    doc_name = state.get("doc_name")
    content_flags = state.get("content_flags", [])
    issues = state.get("issues", [])
    structure_map = state.get("structure_map")
    structural_notes = state.get("structural_notes")
    extracted_latex = state.get("extracted_latex")
    extracted_source = extracted_latex or state.get("doc_text")
    source_label = (
        "EXTRACTED PDF TEXT"
        if state.get("doc_type") == "pdf"
        else f"EXTRACTED {(state.get('doc_type') or 'latex').upper()} SOURCE"
    )
    
    if state.get("doc_type") in STRUCTURED_READERS and state.get("document_model"):
        extracted_source = json.dumps(state["document_model"], ensure_ascii=False, indent=2)

    if not doc_name:
        message = "human_flag: no doc_name for review report filename"
        warnings.append(message)
        return {
            **state,
            "status": "failed",
            "failure_reason": message,
            "output": None,
            "output_path": None,
            "warnings": warnings,
        }
    
    try:
        # Build review report
        report_lines = [
            "=" * 70,
            "MANUAL REVIEW REPORT",
            "=" * 70,
            f"Document: {doc_name}",
            "Status: REQUIRES MANUAL REVIEW",
            "",
            "FLAGGED ISSUES",
            "-" * 70,
        ]
        
        if content_flags:
            for flag in content_flags:
                report_lines.append(f"  - {flag}")
        else:
            report_lines.append("  (no specific flags, but routing triggered fallback)")

        if issues:
            report_lines.extend([
                "",
                "ISSUE DETAILS",
                "-" * 70,
            ])
            for issue in issues:
                location = (
                    f" ({issue['source_location']})"
                    if issue.get("source_location")
                    else ""
                )
                report_lines.append(
                    f"  - [{issue.get('severity', 'warning')}] "
                    f"{issue.get('code', 'unknown')}: "
                    f"{issue.get('message', '')}{location}"
                )
        
        report_lines.extend([
            "",
            "ACCUMULATED WARNINGS",
            "-" * 70,
        ])
        
        if warnings:
            for w in warnings:
                report_lines.append(f"  - {w}")
        else:
            report_lines.append("  (no warnings)")
        
        # Structural analysis
        report_lines.extend([
            "",
            "STRUCTURAL ANALYSIS",
            "-" * 70,
        ])
        
        if structural_notes:
            report_lines.append(structural_notes)
        
        if structure_map:
            report_lines.extend([
                "",
                f"Sections found: {len(structure_map.get('top_level_sections', []))}",
                f"Max section depth: {structure_map.get('max_section_depth', 0)}",
                f"Has bibliography: {structure_map.get('has_bibliography', False)}",
                f"Has appendix: {structure_map.get('has_appendix', False)}",
                f"Environments: {', '.join(structure_map.get('environments', [])) or '(none)'}",
            ])
        
        report_lines.extend([
            "",
            "NEXT STEPS FOR MANUAL CONVERSION",
            "-" * 70,
            "1. Review the flagged issues above",
            "2. Check the extracted source content (appended below)",
            "3. Manually adjust or convert the source to PreTeXt",
            *(
                ["For PDF files, use an editable source when available. Check reading order, equations, and figures against the original."]
                if state.get("doc_type") == "pdf"
                else ["Check the reported locations, equations, notes, and media against the original file."]
            ),
            "",
            source_label,
            "-" * 70,
        ])
        
        if extracted_source:
            source_preview = extracted_source[:5000]
            if len(extracted_source) > 5000:
                source_preview += (
                    f"\n\n... ({len(extracted_source) - 5000} more characters)"
                )
            report_lines.append(source_preview)
        else:
            report_lines.append("(no extracted source content available)")

        candidate = state.get("pretext_source") or state.get("last_candidate")
        if candidate:
            report_lines.extend([
                "",
                "BEST GENERATED PRETEXT CANDIDATE",
                "-" * 70,
                candidate,
            ])
        
        report_lines.extend([
            "",
            "=" * 70,
            "END OF REPORT",
            "=" * 70,
        ])
        
        review_path = _artifact_path(state, ".review.txt")
        if review_path is None:
            raise ValueError("no document name was available")
        report_text = "\n".join(report_lines)
        _atomic_write_text(review_path, report_text)
        
        output_file_str = str(review_path)
        
        return {
            **state,
            "status": "review_required",
            "failure_reason": None,
            "output_path": output_file_str,
            "output": output_file_str,
            "warnings": warnings,
        }
    except Exception as e:
        message = f"human_flag: failed to generate review report - {e}"
        warnings.append(message)
        return {
            **state,
            "status": "failed",
            "failure_reason": message,
            "output": None,
            "output_path": None,
            "warnings": warnings,
        }
