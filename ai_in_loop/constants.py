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

_COMMENT_RE = re.compile(r"(?<!\\)%.*$", re.MULTILINE)

# Common LaTeX encoding artifacts → unicode
_ENCODING_MAP = {
    r"\'e": "é", r"\`e": "è", r'\\"e': "ë", r"\^e": "ê",
    r"\'a": "á", r"\`a": "à", r'\\"a': "ä", r"\^a": "â",
    r"\'o": "ó", r"\`o": "ò", r'\\"o': "ö", r"\^o": "ô",
    r"\'u": "ú", r"\`u": "ù", r'\\"u': "ü", r"\^u": "û",
    r"\'i": "í", r"\`i": "ì", r'\\"i': "ï",
    r"\~n": "ñ",  r"\~a": "ã",
    r"---": "\u2014", r"--": "\u2013",  # em/en dashes
    r"``": "\u201c", r"''": "\u201d",   # curly quotes
}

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
    # structure_analyzer
    "unresolved_ref",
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
}

# Flags worth retrying (converter might do better with adjusted prompt)
_RETRY_FLAGS = {
    "unresolved_macro",
    "incomplete_conversion",
    "missing_title",
     "code_listing_detected",
    "bibliography_system_migration",

}

_BAD_NESTING_PARENTS = {"figure", "table", "verbatim"}

_BAD_NESTING_CHILDREN = {"theorem", "lemma", "proof", "corollary", "definition"}
