"""Verify A7 submission requirements.

This script checks that all required files exist and contain expected content.
Students can run this before submitting to ensure their work is complete.
"""

from __future__ import annotations

from pathlib import Path


REQUIRED_FILES = [
    Path("docs/ai_dev_log.md"),
    Path("docs/activity1_implementation.md"),
    Path("docs/activity2_exploration.md"),
    Path("ai_in_loop/state.py"),
    Path("ai_in_loop/nodes.py"),
    Path("ai_in_loop/graph.py"),
]

PLACEHOLDER_TOKENS = [
    "REPLACE_ME",
]

# Required fields for ai_dev_log.md
DEV_LOG_REQUIRED_FIELDS = [
    "**Date:**",
    "**Goal:**",
    "**Tool used:**",
    "**Changes Made:**",
    "**Result:**",
]

# Required sections for activity1_implementation.md
ACTIVITY1_SECTIONS = [
    "## Background",
    "## Implementation Tasks",
    "## Your Implementation Notes",
]

# Required sections for activity2_exploration.md
ACTIVITY2_SECTIONS = [
    "## Test Results",
    "## Refinements",
]

# Minimum content lengths per file
MIN_LENGTHS = {
    "docs/ai_dev_log.md": 100,
    "docs/activity1_implementation.md": 400,
    "docs/activity2_exploration.md": 400,
}


def check_file(
    path: Path,
    min_length: int = 50,
    required_fields: list[str] | None = None,
) -> list[str]:
    """Check a file for basic requirements and optional required fields.

    Args:
        path: Path to file to check
        min_length: Minimum content length required
        required_fields: Optional list of field markers that must be present

    Returns:
        List of problems found (empty if all checks pass)
    """
    problems: list[str] = []

    if not path.exists():
        problems.append(f"Missing required file: {path}")
        return problems

    text = path.read_text(encoding="utf-8").strip()

    if len(text) < min_length:
        problems.append(f"{path} looks too short ({len(text)} chars, need {min_length}) - did you fill it in?")

    # Check for required fields if specified
    if required_fields:
        for field in required_fields:
            if field not in text:
                problems.append(f"{path} missing required section: {field}")

    # Check for placeholders
    for token in PLACEHOLDER_TOKENS:
        if token in text:
            problems.append(f"{path} still contains placeholder token '{token}'")
            break

    return problems


def check_activity1_code() -> list[str]:
    """Check that Activity 1 code extensions are implemented."""
    problems: list[str] = []

    # Check state.py for input_type and full_text_url fields
    state_path = Path("ai_in_loop/state.py")
    if state_path.exists():
        code = state_path.read_text(encoding="utf-8")
        if "input_type" not in code or "# ACTIVITY 1" in code.split("input_type")[0]:
            problems.append("state.py: input_type field not implemented (still commented out)")
        if "full_text_url" not in code or "# ACTIVITY 1" in code.split("full_text_url")[0]:
            problems.append("state.py: full_text_url field not implemented (still commented out)")
    else:
        problems.append("Missing ai_in_loop/state.py")

    # Check nodes.py for DOI parsing and routing
    nodes_path = Path("ai_in_loop/nodes.py")
    if nodes_path.exists():
        code = nodes_path.read_text(encoding="utf-8")
        # Check if DOI parsing is implemented (not just commented)
        if 'extract_doi(query_url)' not in code or code.count('# doi = extract_doi') > 0:
            problems.append("nodes.py: DOI parsing not implemented in parse_input")
        # Check if route_by_fulltext is implemented (calls route_no_fulltext)
        if 'route_no_fulltext(state)' not in code:
            problems.append("nodes.py: route_by_fulltext not delegating to route_no_fulltext")
    else:
        problems.append("Missing ai_in_loop/nodes.py")

    # Check graph.py for find_full_text node
    graph_path = Path("ai_in_loop/graph.py")
    if graph_path.exists():
        code = graph_path.read_text(encoding="utf-8")
        # Check if find_full_text node is added (not commented)
        if 'graph.add_node("find_full_text"' not in code:
            problems.append("graph.py: find_full_text node not added")
    else:
        problems.append("Missing ai_in_loop/graph.py")

    return problems


def check_cli_output_flag() -> list[str]:
    """Check that --output CLI flag is implemented."""
    problems: list[str] = []

    cli_path = Path("ai_in_loop/cli.py")
    if cli_path.exists():
        code = cli_path.read_text(encoding="utf-8")
        # Check if --output option is not commented out
        if '"--output"' not in code or '# output:' in code:
            problems.append("cli.py: --output flag not implemented")
    else:
        problems.append("Missing ai_in_loop/cli.py")

    return problems


def main() -> int:
    problems: list[str] = []

    for f in REQUIRED_FILES:
        file_key = str(f)
        min_len = MIN_LENGTHS.get(file_key, 50)

        if f.name == "ai_dev_log.md":
            problems.extend(check_file(f, min_length=min_len, required_fields=DEV_LOG_REQUIRED_FIELDS))
        elif f.name == "activity1_implementation.md":
            problems.extend(check_file(f, min_length=min_len, required_fields=ACTIVITY1_SECTIONS))
        elif f.name == "activity2_exploration.md":
            problems.extend(check_file(f, min_length=min_len, required_fields=ACTIVITY2_SECTIONS))
        elif f.suffix == ".py":
            # Just check existence for Python files
            if not f.exists():
                problems.append(f"Missing required file: {f}")
        else:
            problems.extend(check_file(f, min_length=min_len))

    # Check for Activity 1 code implementation
    problems.extend(check_activity1_code())

    # Check for CLI --output flag
    problems.extend(check_cli_output_flag())

    if problems:
        print("Submission Verification: PROBLEMS FOUND")
        print()
        for p in problems:
            print(f"  - {p}")
        print()
        print(f"Found {len(problems)} issue(s). Please fix and try again.")
        return 1

    print("Submission Verification: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
