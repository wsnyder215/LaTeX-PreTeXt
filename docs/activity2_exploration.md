# Activity 2: Exploration and Refinement

In this activity, you'll test your extended paper analyzer with real papers and refine the prompts based on your observations.

## Test Results

Test your extended analyzer with different paper types:

### Test 1: arXiv Paper with Published Version

Example: "Attention Is All You Need"
```bash
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762" --verbose
```

**Result:**

REPLACE_ME

**Did it find the published DOI and venue?**

REPLACE_ME

### Test 2: arXiv-Only Paper

Find an arXiv paper that hasn't been published elsewhere.

**Paper URL:**

REPLACE_ME

**Result:**

REPLACE_ME

**What full-text URL was used?**

REPLACE_ME

### Test 3: DOI Paper (No Open Access)

Find a DOI for a paper without open access full text. Try searching for a recent paper from a paywalled journal (e.g., Elsevier, Wiley, Springer) that doesn't have a preprint version.

**Paper DOI you tested:**

REPLACE_ME

**Command you ran:**

REPLACE_ME

**Result:**

REPLACE_ME

**How did the workflow handle the lack of full text?**

REPLACE_ME

### Compare Results

Use the `--output` flag you implemented in Activity 1 to save results from two different paper types:

```bash
# Save arXiv paper result (has full text)
python -m ai_in_loop.cli analyze "https://arxiv.org/abs/1706.03762" --format json --output arxiv_result.json

# Save paywalled paper result (no full text) - use your DOI from Test 3
python -m ai_in_loop.cli analyze "<your-doi-here>" --format json --output paywalled_result.json
```

**Compare the two JSON files. What fields are different?**

REPLACE_ME

---

## Refinements

Based on your testing, consider these refinements:

### Summary Quality

Run the analyzer on a paper you're familiar with.

**Is the summary accurate and useful?**

REPLACE_ME

**What prompt changes might improve the summary?**

REPLACE_ME

### Metadata Extraction

When API metadata is unavailable, the LLM extracts it from the PDF.

**Did you encounter any papers where metadata extraction was needed?**

REPLACE_ME

**If so, was the extraction accurate?**

REPLACE_ME

### Error Handling

**Did you encounter any errors or warnings during testing?**

REPLACE_ME

**How might the error messages be improved?**

REPLACE_ME

---

## Optional: Prompt Refinement

If you made changes to the prompts in `ai_in_loop/nodes.py`, describe them here:

### Summary Prompt Changes

(No changes required, but document any you made)

### Metadata Extraction Prompt Changes

(No changes required, but document any you made)

---

## Reflection

### What was the most challenging part of this assignment?

REPLACE_ME

### What did you learn about building LLM workflows?

REPLACE_ME

### How might you extend this paper analyzer further?

REPLACE_ME
