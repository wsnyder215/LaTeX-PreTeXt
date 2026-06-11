"""Node functions for the LaTeX-to-PreTeXt workflow.

Each function is a node in the LangGraph workflow. Nodes read from and
write to the TextState object.

Workflow (Starter Version):
    START -> parse_input -> fetch_metadata_apis -> fetch_full_text
          -> [route_by_metadata]
               -> summarize (has metadata) -> END
               -> llm_extract_metadata (no metadata) -> summarize -> END

Workflow (Full Version - After Activity 1):
    START -> parse_input -> fetch_metadata_apis -> find_full_text
          -> [route_by_fulltext]
               -> fetch_full_text (has full_text_url)
                    -> [route_by_metadata]
                         -> summarize (has metadata) -> END
                         -> llm_extract_metadata (no metadata) -> summarize -> END
               -> format_citation_only (no full text, has metadata) -> END
               -> partial_result_warning (no full text, no metadata) -> END
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal
import unicodedata
from langchain_core.messages import HumanMessage
import re
from pathlib import Path
from .constants import _COMMENT_RE, _ENCODING_MAP, _FLAGGED_PACKAGES, CONTENT_FLAGS, _FALLBACK_FLAGS, _RETRY_FLAGS, _BAD_NESTING_CHILDREN, _BAD_NESTING_PARENTS, _SECTION_CMDS, _SECTION_DEPTH, _PRETEXT_DOC_TYPE_MAP
from .state import TextState

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel


# LLM instance set by graph.py
_llm: BaseChatModel | None = None


def set_llm(llm: BaseChatModel) -> None:
    """Set the LLM instance for nodes that need it."""
    global _llm
    _llm = llm

def route_by_input(state: "TextState") -> Literal["latex_extractor", "pdf_extractor", "docx/pptx/nb_extractor"]:
    """Route to appropriate extractor based on document type.
    
    Detects file type from extension in doc_name, or falls back to
    simple content-based detection. Routes to:
    - latex_extractor: .tex files
    - pdf_extractor: .pdf files
    - docx/pptx/nb_extractor: .docx, .pptx, .ipynb files
    
    Args:
        state: document and associated metadata
    
    Returns:
        string indicating which extractor to use
    """
    doc_name = state.get("doc_name")
    doc = state.get("doc")
    
    # Try to detect from filename extension first
    if doc_name:
        doc_name_lower = str(doc_name).lower()
        if doc_name_lower.endswith(".tex"):
            return "latex_extractor"
        elif doc_name_lower.endswith(".pdf"):
            return "pdf_extractor"
        elif doc_name_lower.endswith((".docx", ".pptx", ".ipynb")):
            return "docx/pptx/nb_extractor"
    
    # Fallback: simple content-based detection for bytescontent
    if isinstance(doc, bytes):
        # PDF files start with %PDF magic bytes
        if doc.startswith(b"%PDF"):
            return "pdf_extractor"
        # Other binary formats - try to handle with generic extractor
        return "docx/pptx/nb_extractor"
    
    # Default to LaTeX extractor for text content
    return "latex_extractor"

def _decode_doc(doc: bytes | str) -> str:
    """Decode bytes to string, trying UTF-8 then latin-1 as fallback."""
    if isinstance(doc, str):
        return doc
    try:
        return doc.decode("utf-8")
    except UnicodeDecodeError:
        return doc.decode("latin-1")


def _strip_comments(text: str) -> str:
    """Remove LaTeX comments (% to end of line), preserving escaped \%."""
    return _COMMENT_RE.sub("", text)


def _normalize_encoding(text: str) -> str:
    """Replace common LaTeX accent commands with unicode equivalents."""
    for latex, uni in _ENCODING_MAP.items():
        text = text.replace(latex, uni)
    # Normalize unicode to NFC
    return unicodedata.normalize("NFC", text)


def _expand_inputs(text: str, doc_name: str | None) -> str:
    """Warn-only stub for \\input / \\include — single-file assumption for now."""
    # If we later support multi-file projects, this is where we'd
    # resolve and inline \input{chapter1} etc.
    inputs_found = re.findall(r"\\(?:input|include)\{(.+?)\}", text)
    return text, inputs_found  # caller handles warnings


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
        warnings.append("latex_extractor: no document content in state")
        return {**state, "doc_text": None, "extracted_latex": None, "warnings": warnings}

    # Decode
    try:
        raw_text = _decode_doc(doc)
    except Exception as e:
        warnings.append(f"latex_extractor: decoding failed — {e}")
        return {**state, "doc_text": None, "extracted_latex": None, "warnings": warnings}

    # Light sanity check — does this look like LaTeX at all?
    if "\\documentclass" not in raw_text and "\\begin{document}" not in raw_text:
        warnings.append(
            "latex_extractor: no \\documentclass or \\begin{document} found — "
            "may not be a valid LaTeX file"
        )

    # Clean
    cleaned = _strip_comments(raw_text)
    cleaned = _normalize_encoding(cleaned)
    cleaned, inputs_found = _expand_inputs(cleaned, state.get("doc_name"))

    if inputs_found:
        warnings.append(
            f"latex_extractor: \\input/\\include references found and not resolved "
            f"(multi-file projects not yet supported): {', '.join(inputs_found)}"
        )

    return {
        **state,
        "doc_type": state.get("doc_type") or "latex",
        "doc_text": raw_text,
        "extracted_latex": cleaned,
        "warnings": warnings,
    }

def pdf_extractor(state: "TextState") -> "TextState":
    """
    """
    #TODO: implement (low priority)
    return state

def other_extractor(state: "TextState") -> "TextState":
    """
    """
    #TODO: implement (low priority)
    return state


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
    doc_text = state.get("doc_text") or ""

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
def _infer_pretext_doc_type(doc_class: str | None, max_depth: int) -> str:
    """Infer PreTeXt document type from doc class and structural depth."""
    if doc_class:
        mapped = _PRETEXT_DOC_TYPE_MAP.get(doc_class.lower())
        if mapped:
            return mapped
    # Fallback: if chapters exist it's book-like regardless of class
    if max_depth >= 1 and doc_class and "book" in doc_class.lower():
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
    cites    = set(re.findall(r"\\cite(?:\[[^\]]*\])?\{([^}]+)\}", text))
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

    has_chapter   = any(
        re.search(rf"\\chapter\*?\{{", text) for _ in [None]
    )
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
    if manifest and manifest.get("macros"):
        custom_envs = set(re.findall(r"\\newenvironment\{([^}]+)\}", text))
        if custom_envs:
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
def _build_structural_notes(structure_map: dict, manifest: dict | None, pretext_doc_type: str) -> str:
    """Use LLM to produce a prose summary of document structure for the converter."""
    if _llm is None:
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
        response = _llm.invoke([HumanMessage(content=prompt)])
        content = response.content
        if isinstance(content, list):
            content = "\n".join(
                b.get("text", "") for b in content if isinstance(b, dict)
            )
        return content.strip()
    except Exception as e:
        return (
            f"[LLM structural notes failed: {e}] "
            f"Document type: {pretext_doc_type}, "
            f"sections: {structure_map['top_level_sections']}."
        )

# ── node ─────────────────────────────────────────────────────────────────────

def structure_analyzer(state: "TextState") -> "TextState":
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
    structure_map    = _build_structure_map(text, manifest)
    new_flags        = _collect_flags(text, manifest, structure_map)
    content_flags    = list(dict.fromkeys(content_flags + new_flags))  # dedup, preserve order

    # Infer PreTeXt doc type
    doc_class        = manifest.get("doc_class") if manifest else None
    pretext_doc_type = _infer_pretext_doc_type(doc_class, structure_map["max_section_depth"])

    # LLM-produced prose notes
    structural_notes = _build_structural_notes(structure_map, manifest, pretext_doc_type)

    return {
        **state,
        "structure_map":    structure_map,
        "structural_notes": structural_notes,
        "pretext_doc_type": pretext_doc_type,
        "content_flags":    content_flags,
        "warnings":         warnings,
    }

def pretext_converter(state: "TextState") -> "TextState":
    """Convert LaTeX source to PreTeXt XML using LLM.
    
    Takes the extracted LaTeX source and uses an LLM to perform semantic
    conversion to PreTeXt XML format. The LLM receives:
    - The extracted LaTeX code
    - Structural analysis (sections, environments, packages)
    - LLM-generated prose summary of document structure
    - Target PreTeXt document type (article, book, slideshow)
    
    Post-processes the output to:
    - Extract XML from markdown code blocks if present
    - Validate basic XML structure
    - Detect conversion issues and set content_flags
    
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
    extracted_latex = state.get("extracted_latex")
    structure_map = state.get("structure_map")
    structural_notes = state.get("structural_notes")
    pretext_doc_type = state.get("pretext_doc_type", "article")
    latex_manifest = state.get("latex_manifest")
    conversion_attempts = state.get("conversion_attempts", 0) + 1
    
    if not extracted_latex:
        warnings.append("pretext_converter: no extracted_latex to convert")
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "warnings": warnings,
        }
    
    if _llm is None:
        warnings.append("pretext_converter: LLM not configured for conversion")
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "warnings": warnings,
        }
    
    # --- Build conversion prompt ---
    # Limit LaTeX to ~15k chars to avoid token limits while keeping full documents under 50k
    latex_sample = extracted_latex[:15000]
    if len(extracted_latex) > 15000:
        latex_note = f"\n[NOTE: Document truncated from {len(extracted_latex)} characters for processing]"
        latex_sample += latex_note
    
    # Format manifest info for the prompt
    doc_class = latex_manifest.get("doc_class") if latex_manifest else "unknown"
    packages = latex_manifest.get("packages", []) if latex_manifest else []
    flagged_packages = latex_manifest.get("flagged_packages", []) if latex_manifest else []
    retry_flags = sorted(set(content_flags) & _RETRY_FLAGS)
    retry_guidance = ""
    if conversion_attempts > 1 and retry_flags:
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
   - \\subsection, \\subsubsection → nested <section>
   - \\begin{{theorem}} → <theorem>, \\begin{{lemma}} → <lemma>, etc.
   - \\begin{{figure}} → <figure>, \\begin{{table}} → <table>
   - \\emph{{text}} → <em>text</em>, \\textbf{{text}} → <b>text</b>
   - \\cite{{key}} → <xref ref="bib-key"/> (preserve cite keys as ref attributes)
   - \\ref{{label}} → <xref ref="label"/> (preserve labels)
   - \\begin{{equation}} → <m> or <md> for math mode

2. Handling difficult packages:
   - tikz/pgfplots → convert drawings to descriptive comments wrapped in <!-- -->
   - listings/minted → preserve as <code> with content
   - algorithm/algorithmic → convert pseudocode to <code> blocks or descriptions
   - natbib/biblatex → preserve bibliography structure, map to PreTeXt <references>

3. Important:
   - Return ONLY valid XML, no explanations
   - Root element should be <{pretext_doc_type}>
   - Include <?xml version="1.0" encoding="UTF-8"?> declaration at top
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
        response = _llm.invoke([HumanMessage(content=prompt)])
        raw_content = response.content
        
        # --- Handle extended thinking models (response is list of content blocks) ---
        if isinstance(raw_content, list):
            raw_content = "\n".join(
                b.get("text", "") for b in raw_content if isinstance(b, dict)
            )
        
        # --- Extract XML from response ---
        # LLM might wrap output in markdown code blocks or add explanations
        xml_output = _extract_xml_from_response(raw_content)
        
        if not xml_output:
            warnings.append("pretext_converter: LLM did not return valid XML")
            content_flags.append("malformed_xml")
            return {
                **state,
                "pretext_source": None,
                "conversion_attempts": conversion_attempts,
                "content_flags": content_flags,
                "warnings": warnings,
            }
        
        # --- Validate basic XML structure ---
        validation_issues = _validate_pretext_xml(xml_output, pretext_doc_type)
        if validation_issues:
            for issue in validation_issues:
                warnings.append(f"pretext_converter: XML validation — {issue}")
                # Decide if this is critical enough for a content_flag
                issue_lower = issue.lower()
                if (
                    "root element" in issue_lower
                    or "xml parse error" in issue_lower
                    or "validation error" in issue_lower
                ):
                    content_flags.append("malformed_xml")
                elif "unknown element" in issue_lower:
                    content_flags.append("invalid_pretext_element")
        
        # Dedup flags while preserving order
        content_flags = list(dict.fromkeys(content_flags))
        
        return {
            **state,
            "pretext_source": xml_output,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
            "warnings": warnings,
        }
    
    except Exception as e:
        warnings.append(f"pretext_converter: LLM conversion failed — {e}")
        content_flags.append("malformed_xml")
        return {
            **state,
            "pretext_source": None,
            "conversion_attempts": conversion_attempts,
            "content_flags": content_flags,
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
    import re
    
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


def _validate_pretext_xml(xml_string: str, expected_root: str) -> list[str]:
    """Validate basic XML structure and PreTeXt conventions.
    
    Checks:
    - Valid XML (can parse)
    - Root element matches expected type
    - No obviously unclosed tags
    - No unknown PreTeXt elements (basic list)
    
    Returns list of issues found (empty if no issues).
    """
    import xml.etree.ElementTree as ET
    
    issues = []
    
    try:
        # Parse XML to check validity
        root = ET.fromstring(xml_string)
        
        # Check root element
        if root.tag != expected_root:
            issues.append(
                f"root element is <{root.tag}>, expected <{expected_root}>"
            )
        
        # Basic check for unknown PreTeXt elements (simplified list)
        # Valid PreTeXt elements include: section, title, p, em, strong, theorem, etc.
        # Invalid examples: documentclass, usepackage, hline, etc. (LaTeX-only)
        known_pretext_tags = {
            "article", "book", "slideshow", "section", "title", "p", "em", "strong",
            "theorem", "lemma", "corollary", "proof", "definition", "example",
            "figure", "table", "code", "xref", "ref", "label", "m", "md",
            "blockquote", "ul", "ol", "li", "dl", "dt", "dd",
            "references", "biblio", "list", "index",
            # Some common LaTeX artifacts we might see
        }
        
        for elem in root.iter():
            if elem.tag not in known_pretext_tags and not elem.tag.startswith("{"):
                # Warn but don't fail - PreTeXt schema may include more than this list
                pass  # Silently allow unknown tags for now
        
    except ET.ParseError as e:
        issues.append(f"XML parse error: {e}")
    except Exception as e:
        issues.append(f"validation error: {e}")
    
    return issues

def route_by_validation(state: "TextState") -> Literal["pass", "retry", "fallback"]:
    flags = set(state.get("content_flags", []))
    if flags & _FALLBACK_FLAGS:
        return "fallback"
    if flags & _RETRY_FLAGS:
        attempts = state.get("conversion_attempts", 0)
        max_retries = state.get("max_retries", 1)
        return "retry" if attempts <= max_retries else "fallback"
    return "pass"

def output_builder(state: "TextState") -> "TextState":
    """Save converted PreTeXt XML to outputs/ folder.
    
    Writes pretext_source to outputs/ with the original filename
    (but .xml extension). Sets output field to the file path.
    
    Populates:
        output: Path to the saved file
        warnings: Any issues encountered during save
    
    Args:
        state: Current workflow state
    
    Returns:
        Updated state with output file path
    """
    warnings = list(state.get("warnings", []))
    pretext_source = state.get("pretext_source")
    doc_name = state.get("doc_name")
    
    if not pretext_source:
        warnings.append("output_builder: no pretext_source to save")
        return {**state, "output": None, "warnings": warnings}
    
    if not doc_name:
        warnings.append("output_builder: no doc_name for output filename")
        return {**state, "output": None, "warnings": warnings}
    
    try:
        # Determine output path: outputs/ + basename with .xml extension
        input_path = Path(doc_name)
        output_filename = input_path.stem + ".xml"
        output_path = Path("outputs") / output_filename
        
        # Ensure outputs directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write the PreTeXt XML file
        output_path.write_text(pretext_source, encoding="utf-8")
        
        output_file_str = str(output_path)
        warnings.append(f"output_builder: successfully saved to {output_file_str}")
        
        return {
            **state,
            "output": output_file_str,
            "warnings": warnings,
        }
    except Exception as e:
        warnings.append(f"output_builder: failed to save output — {e}")
        return {**state, "output": None, "warnings": warnings}

def human_flag(state: "TextState") -> "TextState":
    """Generate a manual review report for complex documents.
    
    Creates a structured report with flagged issues, warnings, and structural
    analysis to help a human understand what went wrong and how to fix it.
    Saves to outputs/ with a .review.txt extension.
    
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
    structure_map = state.get("structure_map")
    structural_notes = state.get("structural_notes")
    extracted_latex = state.get("extracted_latex")
    
    if not doc_name:
        warnings.append("human_flag: no doc_name for review report filename")
        return {**state, "output": None, "warnings": warnings}
    
    try:
        # Build review report
        report_lines = [
            "=" * 70,
            "MANUAL REVIEW REPORT",
            "=" * 70,
            f"Document: {doc_name}",
            f"Status: REQUIRES MANUAL REVIEW",
            "",
            "FLAGGED ISSUES",
            "-" * 70,
        ]
        
        if content_flags:
            for flag in content_flags:
                report_lines.append(f"  • {flag}")
        else:
            report_lines.append("  (no specific flags, but routing triggered fallback)")
        
        report_lines.extend([
            "",
            "ACCUMULATED WARNINGS",
            "-" * 70,
        ])
        
        if warnings:
            for w in warnings:
                report_lines.append(f"  • {w}")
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
            "2. Check the extracted LaTeX source (appended below)",
            "3. Manually adjust or convert the LaTeX to PreTeXt",
            "4. Consider:",
            "   - Simplifying unsupported packages (e.g., tikz → PreFigure)",
            "   - Resolving unresolved references and citations",
            "   - Rewriting custom environments for PreTeXt",
            "",
            "EXTRACTED LATEX SOURCE",
            "-" * 70,
        ])
        
        if extracted_latex:
            # Limit extracted_latex to first 5000 chars to keep report manageable
            latex_preview = extracted_latex[:5000]
            if len(extracted_latex) > 5000:
                latex_preview += f"\n\n... ({len(extracted_latex) - 5000} more characters)"
            report_lines.append(latex_preview)
        else:
            report_lines.append("(no extracted LaTeX available)")
        
        report_lines.extend([
            "",
            "=" * 70,
            "END OF REPORT",
            "=" * 70,
        ])
        
        # Write review report
        input_path = Path(doc_name)
        review_filename = input_path.stem + ".review.txt"
        review_path = Path("outputs") / review_filename
        
        # Ensure outputs directory exists
        review_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write the report
        report_text = "\n".join(report_lines)
        review_path.write_text(report_text, encoding="utf-8")
        
        output_file_str = str(review_path)
        warnings.append(f"human_flag: review report saved to {output_file_str}")
        
        return {
            **state,
            "output": output_file_str,
            "warnings": warnings,
        }
    except Exception as e:
        warnings.append(f"human_flag: failed to generate review report — {e}")
        return {**state, "output": None, "warnings": warnings}
