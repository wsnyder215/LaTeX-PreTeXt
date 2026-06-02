# CLI Update Summary

## What Changed

### Old CLI (Paper Analyzer)
- Command: `analyze <arxiv-url-or-doi>`
- Fetched papers from arXiv/DOI APIs
- Generated summaries using LLM

### New CLI (LaTeX Converter)
- Commands: `convert`, `batch`, `visualize`
- Reads LaTeX files from disk
- Converts to PreTeXt XML
- Saves outputs to outputs/ folder

---

## Three Main Commands

### 1. CONVERT (Single File)

```bash
python -m ai_in_loop.cli convert article.tex
python -m ai_in_loop.cli convert article.tex --verbose
python -m ai_in_loop.cli convert article.tex -x "Preserve theorems"
```

**Flow:**
1. Reads file from disk
2. Runs through workflow pipeline
3. Saves result to `outputs/article.xml` (or `.review.txt` if fallback)

**Exit codes:**
- `0` = Success
- `1` = Error

---

### 2. BATCH (Multiple Files)

```bash
python -m ai_in_loop.cli batch
python -m ai_in_loop.cli batch --verbose
python -m ai_in_loop.cli batch -i ./latex -o ./xml --pattern "*.tex"
```

**Flow:**
1. Finds all matching files in `inputs/` (or specified dir)
2. Processes each one
3. Shows summary: `✓ Successful: 2, ✓ Fallback: 1, ✗ Failed: 0`

**Defaults:**
- Input: `inputs/`
- Output: `outputs/`
- Pattern: `*.tex`

---

### 3. VISUALIZE (Workflow Diagram)

```bash
python -m ai_in_loop.cli visualize
python -m ai_in_loop.cli visualize workflow.png
```

**Output:**
- PNG image of the workflow graph
- Falls back to `.mmd` (Mermaid) if network issue
- Can render `.mmd` at https://mermaid.live

---

## File Handling

### Input
- **Source:** Any file on disk (`.tex`, `.pdf`, etc.)
- **Reading:** Binary read, decoded as UTF-8 (fallback: latin-1)
- **Passed to workflow:** `doc` (content) + `doc_name` (filename)

### Output
- **Successful:** `outputs/filename.xml` (PreTeXt XML)
- **Fallback:** `outputs/filename.review.txt` (manual review report)
- **Auto-created:** outputs/ directory created if it doesn't exist

---

## Key Features

### Routing
- File type detected from extension (`.tex` → latex_extractor, etc.)
- Falls back to magic byte detection (e.g., `%PDF` for PDF files)

### Content Flags
- **Fallback:** malformed_xml, unsupported_nesting, invalid_pretext_element, algorithm_environment_detected
- **Retry:** unresolved_macro, incomplete_conversion, missing_title, code_listing_detected, bibliography_system_migration
- **Pass:** No critical issues, output saved

### Error Handling
- File validation (exists, is file)
- Graceful fallback if LLM not configured
- Comprehensive warnings captured throughout pipeline

---

## Example Use Cases

### Single File
```bash
# Convert one article
python -m ai_in_loop.cli convert my_article.tex --verbose

# Output:
# Converting: C:\path\to\my_article.tex
# Using LLM: Gemini (or Mock if not configured)
# Running workflow...
# ✓ Output saved to: outputs\my_article.xml
```

### Batch Processing Thesis Chapters
```bash
# Prepare: Put all chapter files in inputs/
#   inputs/chapter01.tex
#   inputs/chapter02.tex
#   inputs/chapter03.tex

# Convert all
python -m ai_in_loop.cli batch --verbose

# Output:
# Found 3 file(s) to process
# → Converting: chapter01.tex ✓
# → Converting: chapter02.tex ✓
# → Converting: chapter03.tex ✓
# ============================================================
# Successful: 2
# Fallback (review needed): 1
# Failed: 0
```

### With Custom Hints
```bash
# Help LLM preserve complex structures
python -m ai_in_loop.cli convert complex_paper.tex \
  -x "Preserve all theorem numbering and all custom proof environments"
```

### Processing Complex Files
```bash
# Show all issues and progress
python -m ai_in_loop.cli convert paper_with_tikz.tex --verbose

# Output shows:
# - What was extracted
# - Which packages were flagged
# - Why it went to fallback
# - Path to review report for manual fixes
```

---

## Verbose Output Explanation

### Without --verbose
```bash
$ python -m ai_in_loop.cli convert article.tex
✓ Output saved to: outputs\article.xml
```

### With --verbose
```bash
$ python -m ai_in_loop.cli convert article.tex --verbose
Converting: article.tex
Using LLM: Mock
Extra instructions: None
Running workflow...
Warnings: 2
  - normalization: could not detect document class
  - structure_analyzer: no extracted_latex in state, skipping
✓ Output saved to: outputs\article.xml
```

---

## How to Run (Step by Step)

1. **Activate virtual environment:**
   ```bash
   # Windows
   .\.venv\Scripts\Activate.ps1
   
   # Mac/Linux
   source .venv/bin/activate
   ```

2. **Put LaTeX file in inputs/ or specify path:**
   ```bash
   python -m ai_in_loop.cli convert inputs/article.tex
   ```

3. **Or use batch for multiple files:**
   ```bash
   # All files auto-processed from inputs/
   python -m ai_in_loop.cli batch
   ```

4. **Check results:**
   ```bash
   ls outputs/
   ```

5. **Optional: See workflow diagram:**
   ```bash
   python -m ai_in_loop.cli visualize
   ```

---

## Architecture

### State Management
Everything tracked in `TextState` dict:
- Input files → `doc`, `doc_name`
- Extracted content → `extracted_latex`, `doc_text`
- Analysis → `structure_map`, `latex_manifest`, `pretext_doc_type`
- Output → `pretext_source`, `output` (file path)
- Issues → `warnings`, `content_flags`

### Node Pipeline
```
route_by_input → extractor → normalization → structure_analyzer 
  → pretext_converter → route_by_validation → (output_builder | human_flag) → END
```

### LLM Integration
- **Structured prompt** with conversion rules
- **Multiple input sources**: LaTeX, structure analysis, prose summary
- **Extraction**: XML from markdown code blocks or raw
- **Validation**: Basic XML parsing + element checking
- **Fallback**: Manual review report generation

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| File not found | Use correct path: `convert inputs/article.tex` |
| Batch finds 0 files | Check pattern: `batch --pattern "*.tex" --verbose` |
| Slow processing | Configure Gemini in .env for faster LLM |
| PNG fails | Use `.mmd` fallback, render at mermaid.live |
| LLM not configured | Workflow uses Mock LLM (slower but works) |
| XML validation errors | Check .review.txt for manual fixes needed |

---

## Key Differences from Paper Analyzer

| Feature | Old | New |
|---------|-----|-----|
| **Input** | URLs (arXiv/DOI) | Files (disk) |
| **Main task** | Summarize papers | Convert LaTeX → XML |
| **Output** | Text summary | XML or review report |
| **Commands** | analyze, visualize | convert, batch, visualize |
| **Output format** | markdown/json | .xml or .review.txt |
| **File handling** | API fetches | Local file I/O |

---

## Quick Reference

```bash
# Single file
python -m ai_in_loop.cli convert article.tex -v

# Batch (all files in inputs/)
python -m ai_in_loop.cli batch -v

# With hints
python -m ai_in_loop.cli convert article.tex -x "Keep all theorems"

# Custom paths
python -m ai_in_loop.cli batch -i ./tex -o ./xml

# Show workflow
python -m ai_in_loop.cli visualize

# Get help
python -m ai_in_loop.cli convert --help
python -m ai_in_loop.cli batch --help
python -m ai_in_loop.cli visualize --help
```
