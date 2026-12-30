# AI-in-the-Loop LaTeX-to-PreTeXt Converter

This project uses LangGraph and an LLM to convert source documents into
[PreTeXt](https://pretextbook.org/) XML. The workflow extracts document
content, analyzes its structure, asks a language model to perform the
conversion, validates the generated XML, and either writes the result or
creates a manual-review report.

The repository began as a paper-analyzer assignment template. Some internal
cleanup and broader validation work remain, but the active application is now
the document-to-PreTeXt converter described here.

## What can I upload?

| Source | Current support |
|---|---|
| LaTeX (`.tex`) | Converts a single source file. Detected chapter includes, external figures, and bibliography files produce a review report naming the dependencies. |
| PDF (`.pdf`) | Converts simple, single-column PDFs with selectable text. Detected scans, columns, embedded images, and vector drawings go to review. Password-protected or unreadable files fail with a reason. |
| Word (`.docx`) | Converts body paragraphs, headings, lists, links, native Word equations, tables, and footnotes/endnotes in reading order. Drawings, tracked edits, and content in headers, footers, or comments go to review. |
| PowerPoint (`.pptx`) | Converts decks to a reading handout with a section per slide. The model receives slide titles, text in saved shape order, list levels, tables, native equations, and speaker notes. Detected pictures, charts, diagrams, animations, hidden slides, and custom master artwork go to review. |
| Jupyter (`.ipynb`) | Reads version 4 notebooks, including Markdown with LaTeX, raw cells, code, and saved text, math, stream, and error outputs. Attachments, images, widgets, and HTML outputs go to review. Notebook code is read as text and never executed. |
| Older Word (`.doc`), PowerPoint (`.ppt`), other extensions | Unsupported. |

After setup, run `python -m streamlit run app.py` to open the uploader.
Configure Gemini to convert your own content. Offline demo mode produces fixed sample XML.
Before sharing a conversion with students, compare its headings, reading order, math,
and figure descriptions with the original.

## Features

- Converts individual source files through a LangGraph workflow.
- Supports single-file LaTeX, simple text PDFs, Word, PowerPoint, and Jupyter.
- Detects LaTeX document classes, packages, macros, sections, environments,
  references, and several potentially difficult constructs.
- Uses Gemini for semantic conversion when configured.
- Includes a deterministic mock model for offline workflow tests.
- Validates generated XML in a dedicated workflow node.
- Records structured issues and explicit `success`, `review_required`, or
  `failed` outcomes.
- Retries repairable validation issues within a configurable bound.
- Writes successful conversions as `.xml` files.
- Writes `.review.txt` reports when automatic conversion cannot be trusted.
- Supports single-file and batch CLI commands.
- Generates a PNG or Mermaid representation of the workflow graph.

## Workflow

```text
START
  |
  v
route_by_input
  |-- LaTeX -> latex_extractor -> normalization -> structure_analyzer --|
  |-- PDF -> pdf_extractor -> pdf_structure_analyzer -------------------|
  |-- Word, PowerPoint, Jupyter -> structured_extractor ----------------|
  `-- unsupported formats            -> failed --------------------------> END
                                                                        v
                                                               pretext_converter
                                |
                                v
                         validate_pretext
                                |
                                v
                      route_by_validation
                         |       |       |
                      pass    retry   fallback
                         |       |       |
                         v       |       v
                  output_builder |   human_flag
                         |       |       |
                         v       `-------+
                        END
```

The format-specific readers feed the shared conversion and validation workflow.
PDF support is intentionally narrow:
born-digital, single-column documents with embedded text and no images. Scans,
detected multi-column layouts, vector drawings, and image-bearing PDFs produce
a manual review report. Password-protected or unreadable PDFs fail at extraction.

### Main Components

| Component | Responsibility |
|---|---|
| `route_by_input` | Select an extraction path from the filename and content |
| Extractor nodes | Recover source content from the selected input format |
| `normalization` | Build a LaTeX manifest containing document class, packages, and macros |
| `structure_analyzer` | Identify LaTeX sections, environments, references, and conversion risks |
| `pdf_structure_analyzer` | Summarize page-aware blocks recovered from a simple PDF |
| `pretext_converter` | Ask the configured model to generate PreTeXt XML |
| `validate_pretext` | Normalize IDs and check XML, root/title structure, IDs, references, and obvious leftover LaTeX |
| `route_by_validation` | Choose success, bounded retry, or manual review |
| `output_builder` | Save a successful `.xml` conversion |
| `human_flag` | Save a review report with warnings and source context |

## Requirements

- Python 3.10 or newer
- The dependencies in `requirements.txt`
- A Gemini API key for meaningful document conversion

The deterministic mock model exercises the complete graph without making API
calls. Its output is intentionally fixed and should be used for development and
testing, not as a semantic conversion of the supplied document.

## Setup

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
```

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
```

Copy the example environment file:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Office uploads are limited to 4096 package parts and 64 MiB of uncompressed
package content. For larger files, export a chapter or a smaller slide deck.

## Configuration

To use Gemini, set the following values in `.env`:

```dotenv
USE_GEMINI=1
GEMINI_API_KEY=your-api-key
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TEMPERATURE=0.7
```

With `USE_GEMINI=0`, or when no API key is available, the application uses the
deterministic mock model.

| Variable | Default | Description |
|---|---|---|
| `USE_GEMINI` | `0` | Use Gemini when set to `1`, `true`, or `yes` |
| `GEMINI_API_KEY` | empty | Google AI Studio API key |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model used for conversion |
| `GEMINI_TEMPERATURE` | `0.7` | Model generation temperature |
| `GEMINI_THINKING_BUDGET` | `0` | Optional thinking budget for Gemini 2.5 models |
| `GEMINI_THINKING_LEVEL` | `none` | Optional thinking level for Gemini 3+ models |
| `MAX_LATEX_CHARS` | `15000` | Maximum LaTeX characters accepted by the current single-pass converter |
| `MAX_PDF_MODEL_CHARS` | `60000` | Maximum serialized PDF model size accepted in one conversion |
| `MAX_DOCUMENT_MODEL_CHARS` | `60000` | Maximum serialized Word, PowerPoint, or notebook content per conversion. Larger lessons go to review. |
| `MAX_RETRIES` | `1` | Additional validation-driven repair attempts |

Never commit `.env` or API keys.

## Usage

### Convert One File

```bash
python -m ai_in_loop.cli convert inputs/basic_proof.tex
```

Convert a simple born-digital PDF:

```bash
python -m ai_in_loop.cli convert inputs/basic_proof.pdf
```

Show workflow warnings and model information:

```bash
python -m ai_in_loop.cli convert inputs/basic_proof.tex --verbose
```

Provide additional conversion guidance:

```bash
python -m ai_in_loop.cli convert inputs/basic_proof.tex \
  --extra-instructions "Preserve theorem numbering and labels"
```

Choose an output directory and retry limit:

```bash
python -m ai_in_loop.cli convert inputs/basic_proof.tex \
  --output-dir converted \
  --max-retries 1
```

The default output location is `outputs/`. A successful conversion produces:

```text
outputs/basic_proof.xml
```

If the workflow cannot safely complete the conversion, it produces:

```text
outputs/basic_proof.review.txt
```

Oversized inputs are not silently truncated. Until structural chunking is
implemented, they produce a review report without calling the model.

CLI exit codes are:

- `0`: validated XML was written;
- `1`: input, extraction, output, or internal failure;
- `2`: a manual-review artifact was written.

### Batch Conversion

Convert every `.tex` file in `inputs/`:

```bash
python -m ai_in_loop.cli batch
```

Use another input directory or file pattern:

```bash
python -m ai_in_loop.cli batch \
  --input-dir path/to/documents \
  --output-dir path/to/converted \
  --pattern "*.tex" \
  --verbose
```

The batch summary distinguishes successful XML outputs, manual-review outputs,
and failed files. The current batch default targets `.tex`; use `--pattern` to
select another supported extension, such as `--pattern "*.pptx"`. Use `--pattern "*"`
for a directory containing a mixture of supported files. Within a batch, same-stem inputs receive
separate directories under `by-source/` named for the relative source paths.

### Streamlit Interface

Launch the browser interface from the repository root:

```bash
streamlit run app.py
```

The app accepts one or more `.tex`, `.pdf`, `.docx`, `.pptx`, or `.ipynb` files. Every successful conversion
has its own directory under `outputs/` so uploads with identical names stay
separate. The latest batch keeps its XML downloads, review reports, and any file
errors visible while you use the page. The interface uses the same `.env`
model settings as the CLI.

### Visualize the Graph

```bash
python -m ai_in_loop.cli visualize workflow.png
```

PNG rendering may require network access to the Mermaid rendering service. If
rendering fails, the command writes a Mermaid `.mmd` file instead.

### Render Generated PreTeXt

The `render/project.ptx` manifest and `scripts/render_pretext.py` helper provide
HTML and PDF build targets for generated XML files. Install the optional renderer
with `python -m pip install -r render/requirements.txt` in the project virtual environment.

```bash
source .venv/bin/activate
```

Build the default `outputs/basic_proof.xml` as HTML:

```bash
python scripts/render_pretext.py outputs/basic_proof.xml
```

New XML downloads include the outer `<pretext>` element. The helper also wraps
older files that begin directly with `<article>` or `<book>`. The entry page is written to
`render/build/html/index.html`.

To serve the built HTML locally:

```bash
cd render
pretext view web --no-launch
```

Open the URL printed by that command in VS Code's **Simple Browser**. Keep the
LaTeX Workshop PDF preview in another editor group for side-by-side comparison.
The command must remain running while the page is open.

If PreTeXt reports that a server is already running but its URL does not load,
restart it on a known port:

```bash
cd render
pretext view web --no-launch --restart-server --port 8128
```

Then open `http://localhost:8128/` with the VS Code command
**Simple Browser: Show**. If the virtual environment is not activated, run
`../.venv/bin/pretext` from the `render/` directory. A stale entry in
`~/.ptx/running_servers` can remain after an interrupted terminal session; only
remove the entry after confirming that its recorded process is no longer
running.

To render a different generated file, pass its path:

```bash
python scripts/render_pretext.py outputs/another_document.xml
```

For PDF output:

```bash
python scripts/render_pretext.py outputs/basic_proof.xml --format pdf
```

PDF builds require a working TeX installation. HTML builds are generally the
quickest way to inspect generated PreTeXt.

## Validation and Routing

After model conversion, `validate_pretext` parses the generated XML and records
machine-readable issues separately from extraction and source-analysis
findings. Current checks cover XML well-formedness with parser locations,
expected root and title structure, duplicate IDs, unresolved local references,
and obvious leftover LaTeX.

Possible outcomes:

- **Pass:** Save the generated XML.
- **Retry:** Run another conversion attempt, within `MAX_RETRIES`, with
  repairable validation issues included in the prompt.
- **Fallback:** Generate a manual-review report.

Examples of fallback conditions include malformed XML, unsupported nesting, or
oversized single-pass input. Review reports preserve the best generated XML
candidate when one exists.

Validation is currently a basic structural check. Full validation against the
official PreTeXt schema and build tooling is planned.

## Testing

Run the complete test suite:

```bash
python -m pytest -q
```

The default suite runs offline. It creates Word documents, presentations, and notebooks,
checks the extracted source, and exercises the upload, CLI, validation, and review paths.
To also test source-specific XML from your configured Gemini account, run
`RUN_LIVE_GEMINI=1 python -m pytest -q tests/test_structured_conversions.py -k live_gemini`.
These three optional checks send only generated test fixtures. PDF fixtures are generated in memory so a clean checkout does not
depend on ignored build artifacts. The included LaTeX smoke fixture is:

```text
inputs/basic_proof.tex
```

It contains article metadata, a section, a theorem and proof, display math, and
a label/reference pair.

## Project Layout

```text
ai_in_loop/
  cli.py          Command-line interface
  config.py       Environment-based configuration
  graph.py        LangGraph construction and entry point
  llm.py          Gemini and deterministic mock model setup
  nodes.py        Extraction, analysis, conversion, validation, and output nodes
  state.py        Shared workflow state schema
inputs/
  basic_proof.tex Minimal conversion fixture
outputs/          Generated XML and review reports
tests/            Workflow and CLI tests
TODO.md           Design considerations and development roadmap
```

## Current Scope

- The simplest single-file LaTeX workflow is functional.
- Multi-file LaTeX projects using `\input` or `\include` are detected and
  sent to review with the names of the dependencies.
- Large documents need a future structural chunking and assembly strategy;
  current size limits route them to review rather than silently dropping text.
- XML validation does not yet guarantee full PreTeXt schema compliance.
- Complex graphics, bibliographies, algorithms, custom environments, and some
  package-specific behavior may require review.
- Generated files default to `outputs/`; both single and batch conversion can
  select another output directory.

## Intermediate Representation Direction

The current implementation intentionally uses cleaned LaTeX for `.tex` inputs
and ordered document models for PDFs, Word files, slide decks, and notebooks.

The intended users are educators and researchers converting existing
publications and instructional material with minimal manual cleanup. Those
sources may eventually include LaTeX projects, PDFs, word-processing files,
slides, notebooks, figures, bibliographies, exercises, and other structured
assets. The project has therefore not yet committed to cleaned LaTeX as the
universal intermediate representation. A future decision should be based on
representative source collections and fidelity requirements; a format-neutral
document model remains a strong candidate, but is not required for the current
single-file milestone.

See [TODO.md](TODO.md) for the detailed architecture and feature roadmap.

## Privacy

When Gemini is enabled, extracted content (including speaker notes and saved
notebook outputs) is sent to the configured external
model provider. Use the mock mode for offline graph testing, and do not submit
sensitive documents without considering the provider's data-handling terms.
