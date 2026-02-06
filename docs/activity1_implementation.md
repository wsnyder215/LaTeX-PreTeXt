# Activity 1: Extend the Paper Analyzer

In this activity, you'll extend the starter paper analyzer workflow to support DOI inputs and add conditional routing based on full-text availability.

## Background

The starter code provides a working paper analyzer that:
- Parses arXiv URLs
- Fetches metadata from Semantic Scholar and arXiv APIs
- Extracts full text from arXiv PDFs
- Generates summaries using an LLM

You'll extend it to:
- Support DOI inputs (not just arXiv URLs)
- Check for open access full text via Unpaywall
- Route papers differently based on full-text availability

## Implementation Tasks

Follow these steps in order:

### Step 0: Generate "Before" Visualization
Before making any changes, capture the starter workflow:
```bash
python -m ai_in_loop.cli visualize workflow_before.png
```
You'll compare this with your "after" visualization at the end of this activity.

### Step 1: Extend State
Edit `ai_in_loop/state.py`:
- Add the `input_type` field (type: `str | None`) in the Identifiers section
- Add the `full_text_url` field (type: `str | None`) in the Full text section

Look at the existing fields for the pattern to follow.

### Step 2: Implement DOI Parsing
Edit `ai_in_loop/nodes.py`:

**In `parse_input()`:**
- Uncomment `"input_type": "arxiv"` in the arXiv return statement
- Uncomment the DOI parsing block (the `doi = extract_doi(...)` section)
- Uncomment `"input_type": None` in the fallback return statement
- Verify parsing works: `python -c "from ai_in_loop.tools import extract_doi; print(extract_doi('https://doi.org/10.1038/nature12373'))"`
  - Should print: `10.1038/nature12373`

**In `fetch_metadata_apis()`:**
- Find the line `is_arxiv = state.get("arxiv_link") is not None`
- Replace it with `is_arxiv = state.get("input_type") == "arxiv"` (uncomment this line and comment out or delete the old one)

### Step 3: Implement the find_full_text Node Function
Edit `ai_in_loop/nodes.py`. In the `find_full_text()` function, replace the placeholder `return state` with this code, filling in the `___` gaps:

```python
    warnings = list(state.get("warnings", []))
    full_text_url = None

    # Try to get DOI for Unpaywall lookup
    doi = None
    doi_link = ___  # Get doi_link from state
    if doi_link:
        doi = ___  # Extract DOI from the link

    # Query Unpaywall if we have a DOI
    if doi:
        unpaywall_data = ___  # Call fetch_unpaywall with the DOI
        if unpaywall_data and unpaywall_data.get("oa_url"):
            full_text_url = unpaywall_data["oa_url"]

    # Fall back to arXiv PDF if no Unpaywall result
    if not full_text_url:
        arxiv_link = state.get("arxiv_link")
        if arxiv_link:
            arxiv_id = extract_arxiv_id(arxiv_link)
            if arxiv_id:
                full_text_url = get_arxiv_pdf_url(arxiv_id)

    return {
        **state,
        "full_text_url": full_text_url,
        "warnings": warnings,
    }
```

**Hints for the gaps:**
1. Use `state.get()` to return the DOI link from state
2. Use `extract_doi()` to parse the DOI from the URL
3. Use `fetch_unpaywall()` to query the Unpaywall API using the DOI

**Also in `fetch_full_text()`:**
- Delete the starter code block and uncomment the replacement block (follow the comments in the code)

### Step 4: Implement Routing Functions
Edit `ai_in_loop/nodes.py`. Look at `route_by_metadata()` as an example - it checks if metadata exists and returns one of two route names.

**Implement `route_no_fulltext()`:**
- Uses the same pattern as `route_by_metadata()` (check metadata, return a route name)
- If metadata exists and has a title → return `"format_citation_only"`
- Otherwise → return `"partial_result_warning"`

**Implement `route_by_fulltext()`:**
- If `full_text_url` is set in state → return `"fetch_full_text"`
- Otherwise → delegate to `route_no_fulltext(state)` to decide between the other two routes

**Verify your routing functions:**
```bash
pytest tests/test_paper_full.py::TestRouteByFulltext -v
```
All 4 tests should pass before moving on. If tests fail, the error messages will show what your function returned vs. what was expected.

### Step 5: Update Graph

**First, draw the full workflow graph by hand** based on the diagrams in the README. Use circles or rounded boxes for nodes, and diamonds for conditional routing points. This will help you understand the structure before writing code. (Use the diagrams from the course slides as a reference for notation.)

Then edit `ai_in_loop/graph.py` to match your diagram:

- **Add the new nodes** to the graph using `add_node()` - use the exact names from the README documentation (the imports are already there)
- **Modify edges** to connect the nodes according to your diagram. Look carefully at how the starter code connects nodes - you'll need to change the edge from `fetch_metadata_apis` to go to your new node instead of directly to `fetch_full_text`.
- **Add the conditional edge** from `find_full_text` using `route_by_fulltext`. This routing function can return three different destinations (it delegates to `route_no_fulltext` internally for two of them). Look at how the starter code uses `add_conditional_edges()` with `route_by_metadata` for the pattern.
- **Add edges to END** for the new terminal nodes
- In `analyze_paper()`, add `input_type` and `full_text_url` to the `initial_state` dict (these correspond to the state fields you added in Step 1)
- Test the workflow with different paper types

### Step 6: Add CLI --output Flag
Edit `ai_in_loop/cli.py`:
- Uncomment the `--output` option
- Uncomment the file writing code

## Generate "After" Visualization

After implementing all steps, generate the extended workflow visualization:

```bash
python -m ai_in_loop.cli visualize workflow_after.png
```

Compare this with `workflow_before.png` from Step 0 to see how the graph changed. Also compare with your hand-drawn diagram from Step 5 to verify your implementation matches your design.

---

## Your Implementation Notes

### What state fields did you add?

REPLACE_ME

### How does your find_full_text discover open access URLs?

REPLACE_ME

### How do your routing functions decide which path to take?

REPLACE_ME

### What nodes and edges did you add to the graph? How does it differ from the starter workflow?

REPLACE_ME

### How did your final visualization compare to your hand-drawn diagram?

REPLACE_ME

### Did you encounter any issues? How did you resolve them?

REPLACE_ME

---

## Verification

Run the tests to verify your implementation:

```bash
# Starter tests (should still pass)
pytest tests/test_paper_starter.py -v

# Full tests (should now pass after Activity 1)
pytest tests/test_paper_full.py -v
```

### Test Results

REPLACE_ME
