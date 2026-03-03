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

I added both an input_type field and a full_text_url field. 

### How does your find_full_text discover open access URLs?

Once it gets the DOI from either the doi link or provided metadata, it queries Unpaywall (through the fetch_unpaywall(doi)["oa_url"]) function call

### How do your routing functions decide which path to take?

These details can be seen primarily in route_by_fulltext() and rout_no_fulltext() functions- the ...by_fulltext one is called first, and calls the "full_text_url" key on the state to see if such a url exists. if it does, the text is fetched through the fetch_full_text() function. Otherwise, route_no_fulltext() checks it further to see if at least meta data exists and includes a title. If so, it routes to format_citation_only(). Otherwise, it routes to partial_result_warning(). 

### What nodes and edges did you add to the graph? How does it differ from the starter workflow?

I added a find_full_text node, a partial_result_warning node, and a format_citation_only node. For edges, there are now edges from summarize to end, from format_citation_only to end, from partial_result_warning to end, and from fetch_metadata_apis to find_full_text. Thus, the main difference from the starter workflow is in the more nuanced error handling when the text is unable to be retrieved. In the new version, 3 different cases are tackled, in contrast with the first one.

### How did your final visualization compare to your hand-drawn diagram?

They were the same, except that I did not think to include the old nodes that are no longer attached to anything (I have not deleted them, so they still exist) in my hand-drawn diagram.

### Did you encounter any issues? How did you resolve them?

Not so far, surprisingly. I did initially implement the three branched routing system at the end differently in the tree by having each route be called separately, but read the instructions a little more carefully and saw that the first routing function should probably call the second one when needed instead.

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

(.venv) wsnyder_93@Wyatt:~/projects/math395/a7-workflows-cli-wsnyder215$ pytest tests/test_paper_starter.py -v
============================================================================================================================ test session starts =============================================================================================================================
platform linux -- Python 3.13.11, pytest-8.4.2, pluggy-1.6.0 -- /home/wsnyder_93/projects/math395/a7-workflows-cli-wsnyder215/.venv/bin/python
cachedir: .pytest_cache
rootdir: /home/wsnyder_93/projects/math395/a7-workflows-cli-wsnyder215
configfile: pyproject.toml
plugins: langsmith-0.7.7, anyio-4.12.1
collected 30 items                                                                                                                                                                                                                                                           

tests/test_paper_starter.py::TestArXivParsing::test_extract_arxiv_id_from_abs_url PASSED                                                                                                                                                                               [  3%]
tests/test_paper_starter.py::TestArXivParsing::test_extract_arxiv_id_from_pdf_url PASSED                                                                                                                                                                               [  6%]
tests/test_paper_starter.py::TestArXivParsing::test_extract_arxiv_id_with_version PASSED                                                                                                                                                                               [ 10%]
tests/test_paper_starter.py::TestArXivParsing::test_extract_arxiv_id_bare PASSED                                                                                                                                                                                       [ 13%]
tests/test_paper_starter.py::TestArXivParsing::test_extract_arxiv_id_old_format PASSED                                                                                                                                                                                 [ 16%]
tests/test_paper_starter.py::TestArXivParsing::test_extract_arxiv_id_invalid PASSED                                                                                                                                                                                    [ 20%]
tests/test_paper_starter.py::TestDOIParsing::test_extract_doi_from_doi_org_url PASSED                                                                                                                                                                                  [ 23%]
tests/test_paper_starter.py::TestDOIParsing::test_extract_doi_from_dx_doi_org_url PASSED                                                                                                                                                                               [ 26%]
tests/test_paper_starter.py::TestDOIParsing::test_extract_doi_bare PASSED                                                                                                                                                                                              [ 30%]
tests/test_paper_starter.py::TestDOIParsing::test_extract_doi_invalid PASSED                                                                                                                                                                                           [ 33%]
tests/test_paper_starter.py::TestParseInputNode::test_parse_arxiv_url PASSED                                                                                                                                                                                           [ 36%]
tests/test_paper_starter.py::TestParseInputNode::test_parse_invalid_url PASSED                                                                                                                                                                                         [ 40%]
tests/test_paper_starter.py::TestFetchMetadataNode::test_fetch_metadata_no_identifier PASSED                                                                                                                                                                           [ 43%]
tests/test_paper_starter.py::TestFetchMetadataNode::test_fetch_metadata_with_arxiv PASSED                                                                                                                                                                              [ 46%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_arxiv_semantic_scholar_succeeds PASSED                                                                                                                                                                        [ 50%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_arxiv_fallback_to_arxiv_api PASSED                                                                                                                                                                            [ 53%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_arxiv_all_apis_fail PASSED                                                                                                                                                                                    [ 56%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_doi_semantic_scholar_succeeds PASSED                                                                                                                                                                          [ 60%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_doi_fallback_to_crossref PASSED                                                                                                                                                                               [ 63%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_doi_all_apis_fail PASSED                                                                                                                                                                                      [ 66%]
tests/test_paper_starter.py::TestMetadataFallbacks::test_crossref_partial_data_preserves_ss_fields PASSED                                                                                                                                                              [ 70%]
tests/test_paper_starter.py::TestRouteByMetadata::test_route_with_metadata PASSED                                                                                                                                                                                      [ 73%]
tests/test_paper_starter.py::TestRouteByMetadata::test_route_without_metadata PASSED                                                                                                                                                                                   [ 76%]
tests/test_paper_starter.py::TestRouteByMetadata::test_route_with_empty_metadata PASSED                                                                                                                                                                                [ 80%]
tests/test_paper_starter.py::TestOutputFormatting::test_format_json_basic PASSED                                                                                                                                                                                       [ 83%]
tests/test_paper_starter.py::TestOutputFormatting::test_format_markdown_basic PASSED                                                                                                                                                                                   [ 86%]
tests/test_paper_starter.py::TestWorkflowExecution::test_full_workflow_arxiv PASSED                                                                                                                                                                                    [ 90%]
tests/test_paper_starter.py::TestCLI::test_cli_help PASSED                                                                                                                                                                                                             [ 93%]
tests/test_paper_starter.py::TestCLI::test_analyze_command_exists PASSED                                                                                                                                                                                               [ 96%]
tests/test_paper_starter.py::TestCLI::test_analyze_with_mock PASSED                                                                                                                                                                                                    [100%]

============================================================================================================================= 30 passed in 2.19s =============================================================================================================================
(.venv) wsnyder_93@Wyatt:~/projects/math395/a7-workflows-cli-wsnyder215$ pytest tests/test_paper_full.py -v
============================================================================================================================ test session starts =============================================================================================================================
platform linux -- Python 3.13.11, pytest-8.4.2, pluggy-1.6.0 -- /home/wsnyder_93/projects/math395/a7-workflows-cli-wsnyder215/.venv/bin/python
cachedir: .pytest_cache
rootdir: /home/wsnyder_93/projects/math395/a7-workflows-cli-wsnyder215
configfile: pyproject.toml
plugins: langsmith-0.7.7, anyio-4.12.1
collected 18 items                                                                                                                                                                                                                                                           

tests/test_paper_full.py::TestDOIInputParsing::test_parse_doi_url PASSED                                                                                                                                                                                               [  5%]
tests/test_paper_full.py::TestDOIInputParsing::test_parse_bare_doi PASSED                                                                                                                                                                                              [ 11%]
tests/test_paper_full.py::TestDOIInputParsing::test_parse_arxiv_sets_input_type PASSED                                                                                                                                                                                 [ 16%]
tests/test_paper_full.py::TestStateFields::test_input_type_field_exists PASSED                                                                                                                                                                                         [ 22%]
tests/test_paper_full.py::TestStateFields::test_full_text_url_field_exists PASSED                                                                                                                                                                                      [ 27%]
tests/test_paper_full.py::TestFindFullTextNode::test_find_full_text_with_unpaywall PASSED                                                                                                                                                                              [ 33%]
tests/test_paper_full.py::TestFindFullTextNode::test_find_full_text_fallback_to_arxiv PASSED                                                                                                                                                                           [ 38%]
tests/test_paper_full.py::TestRouteByFulltext::test_route_by_fulltext_signature PASSED                                                                                                                                                                                 [ 44%]
tests/test_paper_full.py::TestRouteByFulltext::test_route_by_fulltext_with_url PASSED                                                                                                                                                                                  [ 50%]
tests/test_paper_full.py::TestRouteByFulltext::test_route_by_fulltext_without_url_has_metadata PASSED                                                                                                                                                                  [ 55%]
tests/test_paper_full.py::TestRouteByFulltext::test_route_by_fulltext_without_url_no_metadata PASSED                                                                                                                                                                   [ 61%]
tests/test_paper_full.py::TestBranchNodes::test_format_citation_only PASSED                                                                                                                                                                                            [ 66%]
tests/test_paper_full.py::TestBranchNodes::test_partial_result_warning PASSED                                                                                                                                                                                          [ 72%]
tests/test_paper_full.py::TestCLIOutputFlag::test_output_flag_exists PASSED                                                                                                                                                                                            [ 77%]
tests/test_paper_full.py::TestCLIOutputFlag::test_output_flag_writes_file PASSED                                                                                                                                                                                       [ 83%]
tests/test_paper_full.py::TestGraphConditionalEdges::test_graph_has_find_full_text_node PASSED                                                                                                                                                                         [ 88%]
tests/test_paper_full.py::TestGraphConditionalEdges::test_graph_has_fulltext_conditional_edge PASSED                                                                                                                                                                   [ 94%]
tests/test_paper_full.py::TestWorkflowWithDOI::test_workflow_with_doi_input PASSED                                                                                                                                                                                     [100%]

============================================================================================================================= 18 passed in 1.69s =============================================================================================================================
(.venv) wsnyder_93@Wyatt:~/projects/math395/a7-workflows-cli-wsnyder215$ 
