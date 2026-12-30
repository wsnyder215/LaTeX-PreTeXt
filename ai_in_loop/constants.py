import re

_SECTION_CMDS = ["chapter", "section", "subsection", "subsubsection"]
_SECTION_DEPTH = {cmd: i + 1 for i, cmd in enumerate(_SECTION_CMDS)}

_PRETEXT_DOC_TYPE_MAP = {
    "beamer":   "slideshow",
    "book":     "book",
    "amsbook":  "book",
    "article":  "article",
    "amsart":   "article",
    "memoir":   "book",
}

# Match literal regions and escaped characters before interpreting a percent sign.
_LATEX_TOKEN = re.compile(
    r"\\begin\{(?P<env>verbatim\*?|Verbatim|lstlisting|minted)\}.*?\\end\{(?P=env)\}"
    r"|\\verb\*?(?P<delimiter>[^\w\s])[^\r\n]*?(?P=delimiter)"
    r"|\\[%\\]|(?P<comment>%[^\r\n]*)",
    re.DOTALL,
)

# Packages PreTeXt has no natural analog for
_FLAGGED_PACKAGES = {
    "tikz", "pgfplots", "pgf", "forest",    # graphics → PreFigure territory
    "listings", "minted",                    # code listings
    "algorithm", "algorithmic", "algorithmicx",
    "xcolor",                                # fine in LaTeX, no direct PreTeXt equiv
    "hyperref",                              # PreTeXt handles links natively
    "natbib", "biblatex",                    # PreTeXt has its own bib system
}

CONTENT_FLAGS = {
    "source_needs_review",
    "docx_extraction_failed",
    "pptx_extraction_failed",
    "ipynb_extraction_failed",
    # structure_analyzer
    "unresolved_ref",
    "unresolved_include",
    "external_asset",
    "unresolved_cite",
    "missing_caption",
    "unsupported_nesting",
    "unknown_environment",
    "flagged_package_structural",
    # pretext_converter
    "malformed_xml",
    "unresolved_macro",
    "missing_title",
    "invalid_pretext_element",
    "incomplete_conversion",
    "pdf_requires_ocr",
    "pdf_complex_layout",
    "pdf_images_present",
    "pdf_drawings_present",
    "pdf_extraction_failed",
    "pdf_document_too_large",
    "input_too_large",
    "unsupported_input_format",
    "missing_pretext_output",
    "duplicate_xml_id",
    "unresolved_xref",
    "leftover_latex",
    "markdown_fence_detected",
    # normalization
    "deep_macro_nesting",
    # other
    "code_listing_detected",
    "algorithm_environment_detected",
    "bibliography_system_migration",
}

# Flags severe enough to escalate to human review
_FALLBACK_FLAGS = {
    "malformed_xml",
    "unsupported_nesting",
    "invalid_pretext_element",
    "algorithm_environment_detected",
    "pdf_requires_ocr",
    "pdf_complex_layout",
    "pdf_images_present",
    "pdf_drawings_present",
    "pdf_extraction_failed",
    "pdf_document_too_large",
    "input_too_large",
    "unsupported_input_format",
}

# Flags worth retrying (converter might do better with adjusted prompt)
_RETRY_FLAGS = {
    "unresolved_macro",
    "incomplete_conversion",
    "missing_title",
    "missing_pretext_output",
    "duplicate_xml_id",
    "unresolved_xref",
    "leftover_latex",
    "markdown_fence_detected",
}

# Flags owned by the validation node. These are replaced on each attempt so a
# successful repair can clear issues from the previous generated document.
_VALIDATION_FLAGS = {
    "malformed_xml",
    "missing_title",
    "invalid_pretext_element",
    "incomplete_conversion",
    "missing_pretext_output",
    "duplicate_xml_id",
    "unresolved_xref",
    "leftover_latex",
    "markdown_fence_detected",
}

_BAD_NESTING_PARENTS = {"figure", "table", "verbatim"}

_BAD_NESTING_CHILDREN = {"theorem", "lemma", "proof", "corollary", "definition"}
