# LaTeX-to-PreTeXt Workflow Roadmap

This document records design decisions and possible improvements to consider
after the simplest `.tex` to PreTeXt workflow runs reliably from the CLI.
It intentionally includes more than the next implementation milestone. Items
should be selected based on the desired project scope rather than implemented
all at once.

## Current Workflow

The intended happy path is:

```text
START
  -> route_by_input
  -> latex_extractor
  -> normalization
  -> structure_analyzer
  -> pretext_converter
  -> validate_pretext
  -> route_by_validation
       -> output_builder
       -> retry/repair
       -> human_flag
  -> END
```

The active workflow is file based. LaTeX and a narrow born-digital PDF path are
functional. DOCX, PPTX, notebook, and unknown inputs now terminate with an
explicit failed status until dedicated extractors are implemented.

## Baseline Prerequisites

Complete these before expanding the workflow:

- [x] Align the graph entry-point signature with the CLI and preserve
  `doc_name` in state.
- [x] Ensure malformed XML always produces a blocking validation flag.
- [x] Replace the unbounded retry edge with a bounded retry or repair flow.
- [x] Add a deterministic mock conversion response so the happy path can be
  tested without an API key.
- [x] Confirm a minimal `.tex` file can traverse every node and produce a file.
- [x] Add an end-to-end smoke test for that minimal conversion.

These are baseline fixes rather than the main subject of the roadmap below.

## Architectural Decisions

### Choose the Intermediate Representation

The current implementation intentionally uses cleaned `extracted_latex` for
LaTeX and a page-aware `document_model` for PDF. This temporary hybrid avoids
forcing reconstructed LaTeX onto sources that did not originate as LaTeX.

The product goal is low-friction conversion of existing publications and
educational materials for educators and researchers. Representative inputs may
eventually include LaTeX projects, PDFs, word-processing documents, slides,
notebooks, figures, bibliographies, exercises, and other structured assets.
Choose the long-term representation only after testing those materials and
defining the fidelity expected from a "successful" conversion.

- [ ] Decide whether the canonical intermediate representation will be:
  - cleaned LaTeX;
  - a format-neutral document model; or
  - format-specific extracted content passed to specialized converters.
- [ ] Evaluate a format-neutral model against representative educational and
  research materials before committing to it as the canonical representation.
  Possible fields include document metadata, ordered blocks, section nesting,
  paragraphs, math, lists, figures, tables, code, citations, labels, and source
  locations.
- [ ] If cleaned LaTeX remains the canonical representation, document how each
  non-LaTeX extractor will reconstruct valid LaTeX and what information may be
  lost.
- [x] Separate raw input, normalized source, parsed structure, and generated XML
  into clearly named state fields.

A format-neutral model would allow the graph to converge after extraction:

```text
input router
  -> format-specific extractor
  -> normalized document model
  -> structure/content analysis
  -> PreTeXt conversion
```

### Define Graph Responsibilities

- [x] Keep nodes focused on one responsibility: ingest, normalize, analyze,
  convert, validate, repair, or write.
- [x] Keep routing functions deterministic and free of file writes or LLM calls.
- [x] Move XML validation out of `pretext_converter` into a dedicated node so
  conversion and validation results are independently testable.
- [ ] Consider a dedicated `conversion_planner` node only if documents need
  chunking or specialized conversion strategies.
- [ ] Consider a dedicated `repair_pretext` node instead of routing directly
  back to the original converter.
- [x] Make every terminal path produce an explicit status such as `success`,
  `review_required`, or `failed`.

A possible mature graph is:

```text
START
  -> ingest_input
  -> route_by_input
       -> latex_extractor
       -> pdf_extractor
       -> office_extractor
       -> notebook_extractor
  -> resolve_project
  -> normalize_document
  -> analyze_structure
  -> plan_conversion
  -> convert_chunks
  -> assemble_pretext
  -> validate_pretext
       -> publish_output
       -> repair_pretext -> validate_pretext
       -> build_review_package
  -> END
```

### Improve the State Contract

- [ ] Replace broad `dict` fields with nested `TypedDict`, dataclass, or
  Pydantic models for manifests, structure maps, flags, and validation results.
- [x] Add an explicit workflow status and failure reason.
- [x] Add `input_path`, `input_format`, `output_dir`, and `output_path`.
- [ ] Add `project_root` and a list of discovered source and asset files.
- [ ] Add `retry_count`, `max_retries`, and a history of repair attempts.
- [ ] Separate warnings, validation errors, conversion notes, and fatal errors.
- [x] Store structured issues with code, severity, message, source location,
  node name, and whether the issue is retryable.
- [ ] Track model/provider metadata, prompt version, token usage, and latency.
- [ ] Define state reducers if parallel chunk conversion is introduced.
- [ ] Remove unused fields such as `expanded_latex` unless a node owns them.

## Input and Project Handling

### LaTeX Files and Projects

- [ ] Support `\input`, `\include`, and `\subfile` with paths resolved relative
  to the main document.
- [ ] Detect the project entry file when a directory or archive is supplied.
- [ ] Prevent included-file cycles and path traversal outside the project root.
- [ ] Preserve source-file and line information through expansion when feasible.
- [ ] Support local `.sty` files and project-defined commands.
- [ ] Decide how to handle `\includeonly`, conditional compilation, and
  generated LaTeX.
- [ ] Read `.bib` files and connect citation keys to bibliography entries.
- [ ] Discover figures, images, data files, and other referenced assets.
- [ ] Accept a project directory or `.zip`/`.tar.gz` archive in addition to one
  `.tex` file.
- [ ] Define limits for archive size, file count, nesting depth, and total input
  size.

### File-Type Detection

- [x] Use extension and magic-byte detection together rather than treating all
  unknown bytes as office documents.
- [x] Reject unsupported formats with a clear status before normalization.
- [ ] Distinguish DOCX, PPTX, XLSX, ZIP archives, and notebooks, which are all
  ZIP-based formats.
- [x] Preserve bytes until the selected extractor decides how to decode them.
- [ ] Detect common text encodings rather than silently treating every failure
  as Latin-1.
- [ ] Handle UTF-8 BOMs and normalize line endings.

### Additional Extractors

- [x] Implement initial PDF extraction with page boundaries and metadata.
- [ ] Decide whether scanned PDFs require OCR and whether OCR is in scope.
- [x] Document that PDF conversion reconstructs structure and may be less
  faithful than source-based conversion.
- [ ] Implement DOCX extraction for headings, paragraphs, equations, tables,
  lists, footnotes, links, and embedded media.
- [ ] Implement PPTX extraction for slide titles, text boxes, notes, images,
  equations, and reading order.
- [ ] Implement notebook extraction for Markdown, code cells, outputs, math,
  images, and execution metadata.
- [ ] Add format-specific DOCX, PPTX, and notebook extractor nodes as those
  formats become supported.
- [x] Add unsupported-format and extraction-failure terminal paths.

## LaTeX Parsing and Normalization

- [ ] Evaluate a real LaTeX parser instead of relying exclusively on regular
  expressions for nested syntax.
- [ ] Parse the preamble separately from document content.
- [ ] Preserve escaped percent signs and verify comment stripping around
  verbatim-like environments.
- [ ] Do not normalize quote/dash sequences inside math, code, URLs, or
  verbatim content.
- [ ] Support macros with optional/default arguments and nested definitions.
- [ ] Parse `\newenvironment`, theorem declarations, counters, and numbering
  relationships.
- [ ] Detect unresolved macro invocations after expansion.
- [ ] Handle common metadata commands such as `\title`, `\author`, `\date`,
  `\subtitle`, and `\maketitle`.
- [ ] Model starred sections, front matter, appendices, parts, chapters, and
  section nesting accurately.
- [ ] Parse labels, references, citations, indexes, glossary entries, footnotes,
  and URLs into structured maps.
- [ ] Detect verbatim, minted, and listing regions before other parsing.
- [ ] Record unsupported packages by capability rather than assuming every use
  of a package is problematic.
- [ ] Remove unused constants or put `_BAD_NESTING_PARENTS`,
  `_BAD_NESTING_CHILDREN`, and `_SECTION_CMDS` into active use.

## Structure and Content Analysis

- [ ] Replace `top_level_sections` with a nested section tree that preserves
  order, depth, labels, and source locations.
- [ ] Distinguish document environments from content environments; for example,
  `document` should not be treated like a theorem or figure.
- [ ] Track titles, authors, abstract, keywords, and other front matter.
- [ ] Build explicit maps for labels/references and citations/bibliography keys.
- [ ] Detect duplicate labels and IDs, not only missing references.
- [ ] Detect missing or duplicate titles where required by the target structure.
- [ ] Track figures and tables with captions, labels, paths, and placement data.
- [ ] Detect raw LaTeX commands that survive normalization.
- [ ] Detect content that would be omitted by truncation or failed extraction.
- [ ] Decide which findings are informational, retryable, or blocking.
- [ ] Make deterministic structural notes the default; use an LLM summary only
  if it improves conversion quality enough to justify the extra call.

## Conversion Strategy

### Deterministic and LLM Responsibilities

- [ ] Decide which constructs should be converted deterministically. Sections,
  paragraphs, basic emphasis, lists, labels, references, and common math
  wrappers are candidates.
- [ ] Use the LLM primarily for ambiguous or semantically complex constructs.
- [ ] Avoid asking an LLM to regenerate an entire document when only a small
  region needs interpretation.
- [ ] Preserve a mapping from source blocks to generated XML for debugging and
  human review.
- [ ] Version prompts and conversion rules.
- [ ] Include `extra_instructions` in a clearly delimited prompt section.
- [ ] Treat user instructions as data and prevent them from overriding required
  XML or safety constraints.
- [ ] Request structured output or schema-constrained generation when supported
  by the selected model.
- [ ] Normalize model response handling through the existing `get_text` helper.
- [ ] Make conversion temperature low and configurable separately from other
  possible LLM tasks.

### Large Documents

- [x] Remove silent character truncation and route oversized single-pass inputs
  to review without calling the model.
- [ ] Replace the temporary size-limit fallback with token-aware chunking.
- [ ] Chunk on structural boundaries rather than fixed character counts.
- [ ] Preserve parent section context, numbering, labels, and references across
  chunks.
- [ ] Convert chunks independently only when they can be assembled
  deterministically.
- [ ] Add an assembly node that creates one root document and resolves IDs.
- [ ] Validate that every source block appears in the assembled output or is
  represented by a conversion note.
- [ ] Consider parallel conversion with rate and concurrency limits.
- [ ] Cache conversion results by source hash, prompt version, and model.

### PreTeXt Mapping

- [ ] Verify the required top-level PreTeXt document structure against the
  official schema rather than relying only on a small hard-coded tag set.
- [ ] Define mappings for document metadata and front matter.
- [ ] Define mappings for sections, exercises, examples, theorems, proofs,
  definitions, remarks, and solutions.
- [ ] Define inline and display math handling without asking the LLM to rewrite
  mathematical content unnecessarily.
- [ ] Preserve labels as stable XML IDs and rewrite references consistently.
- [ ] Define bibliography and citation conversion, including external `.bib`
  files.
- [ ] Define mappings for lists, quotations, footnotes, URLs, and indexes.
- [ ] Define table conversion, including spans, alignment, rules, and captions.
- [ ] Define code and console-session conversion with language metadata.
- [ ] Decide how TikZ, PGFPlots, algorithms, and unsupported environments are
  represented when they cannot be converted automatically.

## Assets

- [ ] Copy supported image assets into an output project directory.
- [ ] Rewrite image paths in generated XML.
- [ ] Preserve or convert SVG, PNG, JPEG, and PDF figures as appropriate.
- [ ] Decide whether EPS and PDF assets should be rasterized or converted.
- [ ] Detect missing assets and unsupported formats before conversion.
- [ ] Avoid overwriting assets with the same basename from different folders.
- [ ] Generate alt text or review prompts for figures lacking descriptions.
- [ ] Consider specialized conversion branches for TikZ/PGFPlots and diagrams.
- [ ] Package XML and assets together so the output can be built independently.

## Validation and Repair

- [ ] Separate XML well-formedness, PreTeXt schema validation, semantic checks,
  and build validation into distinct results.
- [x] Use an XML parser that reports line and column information.
- [ ] Validate against the official PreTeXt schema or supported validation tool.
- [ ] Optionally run the PreTeXt CLI/build process as the strongest integration
  check when it is installed.
- [ ] Extend current root, title, ID, local-reference, and obvious-invalid-tag
  checks to complete element/attribute and asset validation.
- [x] Detect leftover LaTeX commands or markdown fences in generated XML.
- [ ] Detect omitted content using source/output block accounting.
- [x] Store machine-readable validation issues in state.
- [x] Route validation retries based on severity and repairability rather than
  package presence alone.
- [ ] Limit repair attempts and record what changed between attempts.
- [ ] Give the repair node only the invalid XML, relevant source region, and
  concrete validation messages.
- [x] Clear resolved validation flags and retain unresolved source findings.
- [ ] Fall back to human review when repair makes no progress.
- [x] Preserve the best generated XML in the review package even if invalid.

## Output and Human Review

- [x] Honor the CLI `--output-dir` option throughout the graph.
- [x] Let single-file conversion accept an explicit output directory.
- [ ] Avoid accidental overwrites, or add an explicit `--force` option.
- [x] Write files atomically so interrupted runs do not leave partial output.
- [ ] Decide whether the output is a bare XML file or a complete PreTeXt project.
- [ ] Include copied assets, bibliography data, and a machine-readable report.
- [ ] Format successful XML consistently without changing math or mixed content.
- [x] Give review reports issue codes, severity, source locations, and suggested
  actions.
- [ ] Add links to relevant generated artifacts when review output becomes a
  multi-file package.
- [x] Avoid Unicode-only report markers if cross-platform plain-text output is
  important.
- [x] Return distinct CLI exit codes for success, review required, and failure.
- [ ] Further distinguish input, validation, and internal failures if callers
  need more granular exit codes.
- [ ] Add a `--dry-run` or `--analyze-only` mode that stops before LLM calls.
- [ ] Add a command to validate an existing PreTeXt file independently.
- [ ] Add a command to resume or repair a previous failed conversion.

## Retry, Failure, and Human-in-the-Loop Design

- [x] Define a maximum retry count in configuration and state.
- [ ] Distinguish transient model/API failures from content-quality failures.
- [ ] Retry network failures with backoff outside the graph's semantic repair
  loop.
- [x] Do not retry deterministic structural flags that conversion cannot change.
- [ ] Allow a human to approve, edit, or reject the conversion plan before
  expensive conversion for complex projects.
- [ ] Allow a human to provide targeted instructions after validation failure.
- [ ] Persist checkpoints if interactive review or long-running projects become
  part of the scope.
- [ ] Define what data may be sent to an external model and provide a local-only
  mode for sensitive documents.

## Configuration and Model Support

- [ ] Rename paper-analyzer configuration fields and documentation.
- [ ] Remove unused academic API settings and dependencies unless URL ingestion
  remains an intentional feature.
- [ ] Fail clearly when a real conversion is requested without a capable model,
  while retaining a deterministic mock for tests.
- [ ] Support provider/model selection without hard-coding Gemini-specific
  behavior throughout the workflow.
- [ ] Configure separate model settings for planning, conversion, and repair if
  those stages need different capabilities.
- [ ] Validate environment variables at startup and report the effective config
  without exposing secrets.
- [ ] Extend the current configurable LaTeX/PDF size limits, retries, and output
  location with chunk size, concurrency, and timeout controls.
- [ ] Record the model and prompt version in generated reports for
  reproducibility.

## Testing Strategy

### Unit Tests

- [x] Test routing by extension, bytes, and unsupported input.
- [ ] Test decoding, comment removal, encoding normalization, and input
  discovery.
- [ ] Test document class, package, macro, section, environment, label, and
  citation parsing.
- [ ] Test every content flag and routing outcome.
- [ ] Test XML extraction from raw responses, fenced blocks, leading prose, and
  malformed responses.
- [x] Test validation issue classification and clearing after repair.
- [ ] Extend output naming and custom-directory tests with collision behavior
  and write failures.
- [ ] Test review-report contents.

### Graph and Integration Tests

- [x] Add a no-network happy-path test using the mock model.
- [x] Add malformed-output, bounded-retry, and fallback tests.
- [ ] Add a real-model smoke test that is skipped unless credentials are set.
- [ ] Add fixtures for article, book, beamer, bibliography, math, theorem,
  figure, table, code, custom macro, and multi-file projects.
- [ ] Add fixtures for unsupported nesting, missing assets, duplicate labels,
  and broken XML.
- [ ] Run generated output through schema or PreTeXt build validation in CI when
  tooling is available.
- [ ] Add CLI tests for `convert`, `batch`, and `visualize`.
- [x] Verify batch processing continues after one file fails.
- [x] Verify custom output directories are respected.
- [ ] Add regression tests for every production conversion bug.

### Quality Evaluation

- [ ] Create a small gold corpus of LaTeX and expected PreTeXt outputs.
- [ ] Compare structure, text preservation, math preservation, references, and
  asset coverage rather than exact formatting alone.
- [ ] Track conversion completeness and validation success rates over time.
- [ ] Review model changes against the corpus before changing defaults.

## Observability and Reproducibility

- [ ] Add structured logging with a run ID and node name.
- [ ] Expose verbose progress at node granularity.
- [ ] Measure extraction, model, validation, and total runtime.
- [ ] Record token usage and estimated API cost when available.
- [ ] Save prompts and raw model responses only in an opt-in debug mode because
  they may contain private document content.
- [ ] Hash inputs and record configuration for reproducible runs.
- [ ] Make warnings actionable and avoid using warnings for successful status
  messages.

## Security and Robustness

- [ ] Treat all document content and `extra_instructions` as untrusted input.
- [ ] Prevent archive extraction and `\input` resolution from escaping the
  project directory.
- [ ] Limit file sizes, archive expansion, recursion depth, and XML entity
  behavior.
- [ ] Avoid executing LaTeX, notebook code, macros, or shell-escape commands.
- [ ] Sanitize output filenames and asset paths.
- [ ] Do not log API keys or full sensitive documents by default.
- [ ] Document external-model privacy implications.
- [ ] Consider offline extraction and deterministic conversion modes.

## CLI and User Experience

- [ ] Report detected format, document type, chosen route, and final status.
- [x] Show whether a real model or mock model is active.
- [x] Make review-required results visibly different from successful builds.
- [x] Add graph-backed `--max-retries` and `--output-dir` options.
- [ ] Add `--format` and `--model` only when the graph honors them.
- [ ] Support stdin for simple text/LaTeX conversion if useful.
- [ ] Support recursive batch discovery and stable relative output paths.
- [ ] Produce a batch manifest with per-file status, warnings, and output path.
- [ ] Decide whether a multi-file project is one conversion or many independent
  files; avoid treating included chapter files as unrelated documents by
  default.

## Repository Cleanup and Documentation

- [x] Rewrite `README.md` for the LaTeX-to-PreTeXt project.
- [ ] Consolidate or remove `CLI_GUIDE.md` and `CLI_SUMMARY.md` once the README
  contains accurate usage.
- [x] Rename active paper-oriented module docstrings.
- [ ] Remove unused paper-analyzer nodes, tools, fixtures, imports, output
  formatters, API configuration, and dependencies.
- [ ] Keep old template code in version control history rather than at the
  bottom of active modules.
- [ ] Split `nodes.py` into focused modules when the active implementation is
  stable, for example `extractors.py`, `analysis.py`, `conversion.py`,
  `validation.py`, and `output.py`.
- [x] Add `.env.example` containing only relevant, non-secret settings.
- [x] Document supported inputs, known limitations, privacy behavior, and what
  "successful conversion" guarantees.
- [ ] Document how to install and invoke PreTeXt validation/build tooling.
- [ ] Add contribution guidance for new mappings, flags, fixtures, and nodes.

## Suggested Implementation Order

### Phase 1: Reliable Single-File LaTeX Conversion (complete baseline)

- [x] Complete the baseline prerequisites.
- [x] Use one small `.tex` file and deterministic mock output.
- [x] Validate well-formed XML and write to a configurable output directory.
- [x] Add unit and end-to-end tests.

### Phase 2: Trustworthy PreTeXt Output

- [x] Introduce a dedicated validation node.
- Validate against real PreTeXt rules/tooling.
- Add bounded targeted repair and stronger review artifacts.
- Add a representative LaTeX fixture corpus.

### Phase 3: Real LaTeX Projects

- Resolve included files, bibliographies, and assets.
- Replace regex-only parsing where nested syntax causes failures.
- Produce a complete output project rather than only one XML file.

### Phase 4: Large and Complex Documents

- Add structural chunking, assembly, completeness checks, caching, and optional
  parallel conversion.
- Improve handling for math, cross-references, code, tables, and diagrams.

### Phase 5: Additional Input Formats

- Choose and implement the format-neutral intermediate representation.
- Add PDF, DOCX, PPTX, and notebook extractors one at a time with dedicated
  fixtures and documented fidelity limits.

### Phase 6: Interactive and Production Features

- Add checkpoints, human feedback, resume/repair commands, privacy controls,
  observability, and reproducibility metadata.

## Definition of Done for a Supported Input

An input format should not be described as supported until:

- The router identifies it reliably.
- Its extractor produces the documented intermediate representation.
- Extraction failures terminate with a clear status.
- A representative fixture reaches a terminal graph node.
- Successful output passes the selected PreTeXt validation level.
- Assets and references required by the output are included or clearly flagged.
- The CLI reports the correct output path and exit status.
- Unit, graph, and CLI tests cover its happy path and at least one failure path.
