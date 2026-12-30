# CLI Guide - LaTeX-to-PreTeXt Converter

For current upload support, model settings, and exit codes, see the [project README](README.md).

## Overview

The updated CLI has been completely refactored for file-based workflow. Instead of processing paper URLs from arXiv/DOI, it now:
- **Reads LaTeX files** from disk
- **Converts them to PreTeXt XML**
- **Saves outputs** to the outputs/ folder

Three commands are available:
1. **`convert`** - Single file conversion
2. **`batch`** - Batch process multiple files
3. **`visualize`** - Generate workflow diagram

---

## Quick Start

### Prerequisites

1. **Virtual environment activated:**
   ```powershell
   # Windows
   .\.venv\Scripts\Activate.ps1

   # macOS/Linux
   source .venv/bin/activate
   ```

2. **Dependencies installed:**
   ```bash
   pip install -r requirements.txt
   pip install -e .
   ```

3. **.env configured** (optional, for Gemini LLM):
   ```
   USE_GEMINI=1
   GEMINI_API_KEY=your-key-here
   ```
   Without this, the system uses a mock LLM for testing.

---

## Command: `convert`

**Purpose:** Convert a single LaTeX file to PreTeXt XML

### Basic Usage

```bash
python -m ai_in_loop.cli convert article.tex
```

### Full Syntax

```bash
python -m ai_in_loop.cli convert <input_file> [OPTIONS]
```

### Arguments

| Argument | Description |
|----------|-------------|
| `<input_file>` | Path to LaTeX file (relative or absolute) |

### Options

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--verbose` | `-v` | False | Show detailed progress and warnings |
| `--extra-instructions` | `-x` | None | Custom hints for converter (e.g., "Preserve all macros") |
| `--help` | | | Show help message |

### Examples

```bash
# Basic conversion (file in current directory)
python -m ai_in_loop.cli convert article.tex

# Verbose output with progress information
python -m ai_in_loop.cli convert article.tex --verbose

# With custom conversion hints
python -m ai_in_loop.cli convert thesis.tex -x "Keep all theorem numbering"

# From another directory
python -m ai_in_loop.cli convert /home/user/latex/paper.tex

# Combination
python -m ai_in_loop.cli convert paper.tex -v -x "Preserve custom environments"
```

### Output

**On Success:**
```
✓ Output saved to: outputs\article.xml
```

**On Fallback (requires manual review):**
```
✓ Output saved to: outputs\article.review.txt
```

**On Error:**
```
Error: Input file not found: nonexistent.tex
```

### Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success (XML or review file created) |
| 1 | Error (file not found, conversion failed, etc.) |

---

## Command: `batch`

**Purpose:** Convert all LaTeX files in a directory

### Basic Usage

```bash
python -m ai_in_loop.cli batch
```

This processes all `*.tex` files from `inputs/` and saves results to `outputs/`.

### Full Syntax

```bash
python -m ai_in_loop.cli batch [OPTIONS]
```

### Options

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--input-dir` | `-i` | inputs | Directory containing LaTeX files |
| `--output-dir` | `-o` | outputs | Directory to save results (auto-created) |
| `--pattern` | `-p` | *.tex | Glob pattern for files to process |
| `--verbose` | `-v` | False | Show detailed progress for each file |
| `--help` | | | Show help message |

### Examples

```bash
# Convert all .tex files from default inputs/ to outputs/
python -m ai_in_loop.cli batch

# Convert with verbose output
python -m ai_in_loop.cli batch --verbose

# Convert specific file pattern
python -m ai_in_loop.cli batch --pattern "chapter*.tex"

# Convert files from custom directories
python -m ai_in_loop.cli batch -i /tmp/latex -o /tmp/xml

# Combine options
python -m ai_in_loop.cli batch -i ./latex_src -o ./xml_out -p "*.tex" -v
```

### Output

**Summary format:**
```
Found 3 file(s) to process
Using LLM: Mock (or Gemini if configured)
→ Converting: chapter1.tex ✓
→ Converting: chapter2.tex ✓
→ Converting: appendix.tex ✓
============================================================
Successful: 2
Fallback (review needed): 1
Failed: 0
============================================================
```

**Verbose output per file:**
```
→ Converting: chapter1.tex ✓
  → Successfully converted to XML
→ Converting: complex.tex ✓
  → Fallback: requires manual review
→ Converting: broken.tex ✗
  → Error: Decoding failed
```

---

## Command: `visualize`

**Purpose:** Generate a PNG diagram of the workflow graph

### Basic Usage

```bash
python -m ai_in_loop.cli visualize
```

### Full Syntax

```bash
python -m ai_in_loop.cli visualize [OUTPUT_PATH]
```

### Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `OUTPUT_PATH` | workflow.png | Path to save PNG image |

### Examples

```bash
# Save to default location
python -m ai_in_loop.cli visualize

# Save to custom path
python -m ai_in_loop.cli visualize /tmp/workflow.png

# Save to current directory with custom name
python -m ai_in_loop.cli visualize workflow_diagram.png
```

### Output

```
Generating workflow visualization...
Visualization saved to: workflow.png
```

**If PNG generation fails** (e.g., network issue):
```
PNG generation failed (see error above).
Falling back to Mermaid text diagram...
Mermaid diagram saved to: workflow.mmd

To render as PNG:
  1. Open https://mermaid.live
  2. Paste the contents of the .mmd file
  3. Download the PNG from the right panel
```

---

## Workflow Structure

When you run `convert` or `batch`, the file goes through this pipeline:

```
START
  ↓
route_by_input [Detect file type]
  ├→ latex_extractor (for .tex files)
  ├→ pdf_extractor (for .pdf files)
  └→ unsupported_input (for .docx, .pptx, .ipynb)
  ↓
normalization [Extract packages, macros, doc class]
  ↓
structure_analyzer [Find sections, environments, detect issues]
  ↓
pretext_converter [LLM converts LaTeX → PreTeXt XML]
  ↓
route_by_validation [Check conversion quality]
  ├→ output_builder [Save .xml file] (pass)
  ├→ pretext_converter [Retry] (retry)
  └→ human_flag [Generate .review.txt] (fallback)
  ↓
END
```

### Output Files

**Successful conversion** (`outputs/article.xml`):
```xml
<?xml version="1.0" encoding="UTF-8"?>
<article>
  <section>
    <title>Introduction</title>
    <p>...</p>
  </section>
  ...
</article>
```

**Fallback case** (`outputs/article.review.txt`):
```
======================================================================
MANUAL REVIEW REPORT
======================================================================
Document: article.tex
Status: REQUIRES MANUAL REVIEW

FLAGGED ISSUES
----------------------------------------------------------------------
  • unsupported_nesting
  • code_listing_detected

ACCUMULATED WARNINGS
----------------------------------------------------------------------
  • (various processing warnings)

STRUCTURAL ANALYSIS
----------------------------------------------------------------------
(LLM-generated summary of document structure)

NEXT STEPS FOR MANUAL CONVERSION
----------------------------------------------------------------------
1. Review the flagged issues above
2. Check the extracted LaTeX source...
```

---

## Troubleshooting

### Error: "Input file not found"
```bash
# Solution: Use correct relative or absolute path
python -m ai_in_loop.cli convert ./inputs/article.tex
python -m ai_in_loop.cli convert /full/path/to/article.tex
```

### Error: "LLM not configured"
```bash
# Solution: Set up Gemini in .env or use Mock LLM
# The workflow continues with Mock LLM if GEMINI not configured
```

### Batch processing: No files found
```bash
# Solution: Check pattern and directory
python -m ai_in_loop.cli batch --verbose  # Shows which files it's looking for
python -m ai_in_loop.cli batch --pattern "*.tex" --verbose
```

### Very slow processing
- Mock LLM is slower than Gemini (add 5-10 sec per file)
- Configure Gemini in .env for faster processing
- Use `--verbose` to see progress

### PNG visualization fails
- Network issue reaching mermaid.ink
- Falls back to `.mmd` file (Mermaid text format)
- Render at https://mermaid.live

---

## Architecture Details

### How File Content is Passed

1. **File is read** as bytes
2. **Decoded** to text (UTF-8, fallback to latin-1)
3. **Passed to workflow** as `doc_name` and `doc` parameters
4. **Router decides** which extractor to use based on extension/content

### State Flow

```python
TextState = {
    "doc": bytes | str,              # Raw input
    "doc_name": str,                  # Filename for output naming
    "doc_type": str,                  # "latex", "pdf", etc.
    "extracted_latex": str,           # Cleaned LaTeX source
    "latex_manifest": dict,           # Packages, macros, doc class
    "structure_map": dict,            # Sections, environments, flags
    "pretext_source": str,            # Final XML output
    "output": str,                    # Path where file was saved
    "warnings": list[str],            # All issues encountered
    "content_flags": list[str],       # Routing decision flags
}
```

### Content Flags (Routing)

**Fallback flags** (triggers manual review):
- `malformed_xml` - Invalid XML structure
- `unsupported_nesting` - Problematic nested environments
- `invalid_pretext_element` - Unknown PreTeXt tags
- `algorithm_environment_detected` - Complex algorithmic content

**Retry flags** (attempts conversion again):
- `unresolved_macro` - LLM couldn't resolve custom commands
- `incomplete_conversion` - Partial conversion detected
- `missing_title` - No document title found
- `code_listing_detected` - Complex code blocks
- `bibliography_system_migration` - Custom bibliography

---

## Configuration

### .env File

Create `.env` in project root (copy from `.env.example`):

```
# Use Gemini API (much faster than Mock)
USE_GEMINI=1
GEMINI_API_KEY=your-api-key-here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TEMPERATURE=0.7

# Email for API identification
API_EMAIL=student@example.edu
```

### Without Configuration

- Workflow still runs with Mock LLM
- Slower (Mock takes ~10-20 sec per file)
- No API calls made
- Useful for testing workflow structure

---

## Common Workflows

### Testing with a Single File

```bash
# Test file: article.tex in inputs/
python -m ai_in_loop.cli convert inputs/article.tex --verbose

# Check outputs/
ls outputs/
# Should see: article.xml or article.review.txt
```

### Batch Converting a Chapter-Based Thesis

```bash
# Process only chapter files
python -m ai_in_loop.cli batch --pattern "chapter*.tex" --verbose

# Check results
ls outputs/
# Should see: chapter01.xml, chapter02.xml, etc.
```

### Processing with Custom Hints

```bash
# Convert with preservation instructions
python -m ai_in_loop.cli convert thesis.tex -x "Keep all theorem and proof environments intact"

# Helps LLM preserve complex custom structures
```

### Visualizing the Workflow

```bash
# Generate diagram
python -m ai_in_loop.cli visualize workflow.png

# If network issues, use Mermaid:
python -m ai_in_loop.cli visualize workflow.mmd
# Then open at https://mermaid.live
```

---

## Summary

| Task | Command |
|------|---------|
| Convert one file | `convert article.tex` |
| Convert batch | `batch` (or `batch --pattern "*.tex"`) |
| Show progress | Add `--verbose` to any command |
| Add hints | `convert article.tex -x "...hints..."` |
| Visualize workflow | `visualize` |
| Custom directories | `batch -i /in -o /out` |
| Get help | `convert --help` (or any command) |
