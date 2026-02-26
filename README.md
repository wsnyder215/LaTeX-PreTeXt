[![Review Assignment Due Date](https://classroom.github.com/assets/deadline-readme-button-22041afd0340ce965d47ae6ef1cefeee28c7c493a6346c4f15d667ab976d596c.svg)](https://classroom.github.com/a/hslUktTh)
# AI-in-the-Loop - A7: Paper Analyzer Workflow

This assignment builds a paper analyzer using LangGraph that fetches paper metadata from academic APIs, finds full text when available, and generates summaries using an LLM.

## What You'll Build

A workflow that:
1. Accepts an arXiv URL or DOI as input
2. Fetches metadata from Semantic Scholar, CrossRef, and arXiv APIs
3. Discovers open access full text via Unpaywall
4. Extracts text from PDFs
5. Generates a summary using an LLM
6. Outputs structured citation information and analysis

## Starter vs Full Version

### Starter Workflow

The **starter code** provides a working workflow for arXiv papers with one conditional branch:

```
START -> parse_input -> fetch_metadata_apis -> fetch_full_text
      -> [route_by_metadata]
           -> summarize (has metadata) -> END
           -> llm_extract_metadata (no metadata) -> summarize -> END
```

**Starter Nodes:**

| Node | Purpose | State Fields Updated |
|------|---------|---------------------|
| `parse_input` | Extract arXiv ID from URL | `identifier`, `arxiv_link` |
| `fetch_metadata_apis` | Fetch from Semantic Scholar, CrossRef, arXiv | `metadata`, `doi_link`, `arxiv_link` |
| `fetch_full_text` | Download and extract PDF text (arXiv only) | `full_text` |
| `llm_extract_metadata` | Use LLM to extract metadata from text | `metadata` |
| `summarize` | Generate summary using LLM | `summary` |

**Starter Routing Functions:**

| Function | After Node | Purpose | Routes To |
|----------|------------|---------|-----------|
| `route_by_metadata` | `fetch_full_text` | Check if metadata was fetched | `"summarize"` or `"llm_extract_metadata"` |

**Example Flow (Starter - arXiv paper):**
```
Input: "https://arxiv.org/abs/1706.03762"
  -> parse_input: identifier="1706.03762", arxiv_link="https://arxiv.org/abs/1706.03762"
  -> fetch_metadata_apis: metadata={title: "Attention Is All You Need", ...}, doi_link="https://doi.org/10.48550/arXiv.1706.03762"
  -> fetch_full_text: full_text="Abstract\n\nThe dominant sequence..."
  -> [route_by_metadata]: has metadata? YES
  -> summarize: summary="This paper introduces the Transformer..."
  -> END
```

---

### Full Workflow (After Activity 1)

You'll extend it to support DOI inputs and conditional routing based on full-text availability:

```
START -> parse_input -> fetch_metadata_apis -> find_full_text
      -> [route_by_fulltext]
           -> fetch_full_text (has full_text_url)
                -> [route_by_metadata]
                     -> summarize (has metadata) -> END
                     -> llm_extract_metadata (no metadata) -> summarize -> END
           -> format_citation_only (no full text, has metadata) -> END
           -> partial_result_warning (no full text, no metadata) -> END
```

**Full Version Nodes:**

| Node | Purpose | State Fields Updated |
|------|---------|---------------------|
| `parse_input` | Extract arXiv ID or DOI from URL | `input_type`, `identifier`, `arxiv_link` or `doi_link` |
| `fetch_metadata_apis` | Fetch from Semantic Scholar, CrossRef, arXiv | `metadata`, `doi_link`, `arxiv_link` |
| `find_full_text` | Query Unpaywall for open access URL | `full_text_url` |
| `fetch_full_text` | Download and extract PDF text | `full_text` |
| `llm_extract_metadata` | Use LLM to extract metadata from text | `metadata` |
| `summarize` | Generate summary using LLM | `summary` |
| `format_citation_only` | Set message when no full text available | `summary` |
| `partial_result_warning` | Add warning when no data available | `warnings` |

**Full Version Routing Functions:**

| Function | After Node | Purpose | Routes To |
|----------|------------|---------|-----------|
| `route_by_fulltext` | `find_full_text` | Check if open access URL found | `"fetch_full_text"`, `"format_citation_only"`, or `"partial_result_warning"` |
| `route_no_fulltext` | (helper) | When no full text, check metadata | `"format_citation_only"` or `"partial_result_warning"` |
| `route_by_metadata` | `fetch_full_text` | Check if metadata was fetched | `"summarize"` or `"llm_extract_metadata"` |

> **Note:** `route_no_fulltext` is a helper function called internally by `route_by_fulltext` - it does not require its own conditional edge in the graph. Only `route_by_fulltext` and `route_by_metadata` are used with `add_conditional_edges()`.

**Example Flow (Full - arXiv paper with full text):**
```
Input: "https://arxiv.org/abs/1706.03762"
  -> parse_input: input_type="arxiv", identifier="1706.03762"
  -> fetch_metadata_apis: metadata={...}, doi_link="https://doi.org/10.48550/arXiv.1706.03762"
  -> find_full_text: full_text_url="https://arxiv.org/pdf/1706.03762.pdf"
  -> [route_by_fulltext]: has full_text_url? YES
  -> fetch_full_text: full_text="Abstract\n\nThe dominant sequence..."
  -> [route_by_metadata]: has metadata? YES
  -> summarize: summary="This paper introduces the Transformer..."
  -> END
```

**Example Flow (Full - DOI paper with OA version):**
```
Input: "https://doi.org/10.1038/nature12373"
  -> parse_input: input_type="doi", identifier="10.1038/nature12373"
  -> fetch_metadata_apis: metadata={title: "Nanometre-scale thermometry...", ...}, arxiv_link="https://arxiv.org/abs/1304.1068"
  -> find_full_text: full_text_url="https://www.nature.com/articles/nature12373.pdf" (from Unpaywall)
  -> [route_by_fulltext]: has full_text_url? YES
  -> fetch_full_text: full_text="Sensitive probing of temperature..."
  -> [route_by_metadata]: has metadata? YES
  -> summarize: summary="This paper addresses nanoscale thermometry..."
  -> END
```

**Example Flow (Full - paywalled DOI, citation only):**
```
Input: "https://doi.org/10.1016/some-paywalled-paper"
  -> parse_input: input_type="doi", identifier="10.1016/some-paywalled-paper"
  -> fetch_metadata_apis: metadata={title: "...", authors: [...], ...}
  -> find_full_text: full_text_url=None (no OA version available)
  -> [route_by_fulltext]: has full_text_url? NO -> [route_no_fulltext]: has metadata? YES
  -> format_citation_only: summary="Full text not available. Citation information provided above."
  -> END
```

**Example Flow (Full - invalid input):**
```
Input: "not-a-valid-url"
  -> parse_input: input_type=None, identifier=None, warnings=["Could not parse..."]
  -> fetch_metadata_apis: metadata=None
  -> find_full_text: full_text_url=None
  -> [route_by_fulltext]: has full_text_url? NO -> [route_no_fulltext]: has metadata? NO
  -> partial_result_warning: warnings=["Could not retrieve paper metadata or full text"]
  -> END
```

## Recommended Python

- **Python 3.13.x** (course standard)

## First-Time Setup

### 1) Create + activate a venv

**macOS / Linux**
```bash
python3.13 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell)**
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2) Install deps

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### 3) Configure Gemini

1. Copy `.env.example` to `.env`
2. Set `GEMINI_API_KEY=...` (from Google AI Studio)
3. Set `USE_GEMINI=1`

Without Gemini configured, the code uses a mock LLM for testing.

### 4) Verify setup

```bash
pytest tests/test_paper_starter.py -q
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762"
```

**Note:** Only run the starter tests initially. The full test suite (`pytest -q`) includes Activity 1 tests that will fail until you complete the assignment.

## Returning to Work

Activate your venv before working:

**macOS / Linux**
```bash
source .venv/bin/activate
```

**Windows (PowerShell)**
```powershell
.\.venv\Scripts\Activate.ps1
```

---

## Assignment Activities

### Activity 1: Extend the Workflow

Add DOI support and conditional routing to the paper analyzer.

1. Open `docs/activity1_implementation.md`
2. Follow the implementation tasks
3. Run tests to verify your extensions

**What you'll implement:**
- `input_type` and `full_text_url` state fields
- DOI parsing in `parse_input()`
- `find_full_text()` node using Unpaywall API
- `route_by_fulltext()` routing function
- Conditional edges in the graph
- `--output` CLI flag

### Activity 2: Exploration and Refinement

Test your extended analyzer with different paper types.

1. Open `docs/activity2_exploration.md`
2. Test with arXiv papers, DOI papers, and paywalled papers
3. Document your findings and any refinements

### AI Dev Log Entry

1. Open `docs/ai_dev_log.md`
2. Complete Entry 7 for this week

---

## Submission (A7)

Complete all required files:

| File | Description |
|------|-------------|
| `ai_in_loop/state.py` | Extended state with new fields |
| `ai_in_loop/nodes.py` | Implemented nodes and routing functions |
| `ai_in_loop/graph.py` | Extended graph with conditional edges |
| `ai_in_loop/cli.py` | CLI with --output flag |
| `docs/activity1_implementation.md` | Document your implementation |
| `docs/activity2_exploration.md` | Document your testing and exploration |
| `docs/ai_dev_log.md` | Add Entry 7 reflecting on this week |

Then verify your submission:

```bash
python tests/verify_submission.py
```

If that prints `Submission Verification: OK`, you're good to submit.

---

## CLI Commands

The CLI provides two commands:

- **`analyze`** - Process a paper from an arXiv URL or DOI
  - `--format`, `-f`: Output format (`json` or `markdown`, default: `markdown`)
  - `--verbose`, `-v`: Show detailed progress information
  - `--output`, `-o`: Write output to file instead of stdout (Activity 1)

- **`visualize`** - Generate a PNG image of the workflow graph

```bash
# Analyze a paper (arXiv URL)
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762"

# Analyze a paper (DOI) - after Activity 1
python -m ai_in_loop.cli analyze "https://doi.org/10.1038/nature12373"

# Output as JSON
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762" --format json

# Show verbose progress
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762" --verbose

# Write output to file - after Activity 1
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762" --format json --output result.json

# Generate workflow visualization
python -m ai_in_loop.cli visualize workflow.png
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `USE_GEMINI` | `0` | Set to `1` to use Gemini API |
| `GEMINI_API_KEY` | - | Required when USE_GEMINI=1 |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Model to use |
| `GEMINI_TEMPERATURE` | `0.7` | Temperature for generation |
| `API_EMAIL` | `student@example.edu` | Your email for API identification (Unpaywall, CrossRef) |
| `SEMANTIC_SCHOLAR_API_KEY` | - | Optional API key for higher rate limits |

---

## APIs Used

The paper analyzer uses these academic APIs:

| API | Purpose |
|-----|---------|
| [Semantic Scholar](https://api.semanticscholar.org/) | Primary metadata source, published DOIs |
| [CrossRef](https://api.crossref.org/) | DOI metadata (fallback) |
| [arXiv](https://arxiv.org/help/api/) | arXiv paper metadata (fallback) |
| [Unpaywall](https://unpaywall.org/products/api) | Open access full text links |

No API keys are required for basic usage, but rate limits apply.

---

## How the Workflow Works

### Metadata Fetching

The workflow fetches paper metadata using a cascading API strategy:

1. **Semantic Scholar** is tried first (primary source)
   - Returns title, authors, venue, year, abstract
   - Often includes published DOI for arXiv preprints
   - Provides external IDs (arXiv ID, DOI, etc.)

2. **CrossRef enhancement** (when DOI is available)
   - If Semantic Scholar succeeds and returns a DOI, CrossRef is queried
   - CrossRef data is publisher-provided and authoritative for published papers
   - CrossRef values replace Semantic Scholar values when present (title, authors, venue, year, abstract)

3. **Fallback sources** (when Semantic Scholar fails)
   - For arXiv papers: arXiv API
   - For DOI papers: CrossRef

This strategy ensures we get the best available metadata: Semantic Scholar's comprehensive coverage combined with CrossRef's authoritative publisher data when available.

### Full-Text Discovery and Routing

**Starter Code (arXiv only):**
```
parse_input -> fetch_metadata_apis -> fetch_full_text -> [has_metadata?] -> ...
```
- Only handles arXiv URLs
- Always attempts to fetch full text from arXiv PDF
- No `input_type` or `full_text_url` state fields

**Full Code (after Activity 1):**
```
parse_input -> fetch_metadata_apis -> find_full_text -> [route_by_fulltext] -> ...
```
- Handles both arXiv URLs and DOIs
- `find_full_text` queries Unpaywall for open access PDFs
- Three-way routing based on full-text availability:
  - **Full text available** → fetch and summarize
  - **No full text, has metadata** → citation-only output
  - **No full text, no metadata** → warning about incomplete results

The routing uses two functions that work together:
- `route_by_fulltext()` - checks if `full_text_url` exists
- `route_no_fulltext()` - when no full text, checks if metadata exists

This allows the workflow to gracefully handle paywalled papers (metadata only) and invalid inputs (warning).

---

## Testing

```bash
# Run all tests
pytest

# Run starter tests only
pytest tests/test_paper_starter.py -v

# Run full tests (tests Activity 1 extensions)
pytest tests/test_paper_full.py -v

# Verify submission requirements
python tests/verify_submission.py
```
