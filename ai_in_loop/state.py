"""State schema for the paper analyzer workflow.

This module defines the PaperState TypedDict that flows through the LangGraph
workflow. Each node reads from and writes to fields in this state.
"""

from typing import TypedDict


class PaperState(TypedDict, total=False):
    """State object that flows through the paper analyzer workflow.

    The workflow processes academic papers from arXiv URLs or DOIs,
    fetching metadata and optionally generating summaries when full text
    is available.

    Fields are organized into logical groups:
    - Input: What the user provided
    - Identifiers: Normalized paper identifiers
    - Metadata: Bibliographic information
    - Full text: Content for summarization
    - Links: URLs to paper resources
    - Output: Generated content and status
    """

    # === Input ===
    query_url: str  # Original URL/DOI from user

    # === Identifiers ===
    # ACTIVITY 1: Add a field here to track the input type ("arxiv" or "doi")
    identifier: str | None  # Normalized arXiv ID (e.g., "1706.03762") or DOI
    input_type : str | None
    # === Metadata (from APIs or LLM extraction) ===
    metadata: dict | None  # Contains: title, authors, venue, year, abstract

    # === Full text ===
    # ACTIVITY 1: Add a field here to store the open access URL from Unpaywall
    full_text: str | None  # Extracted PDF content (when available)
    full_text_url: str | None
    # === Links ===
    arxiv_link: str | None  # arXiv abstract page URL
    doi_link: str | None  # DOI resolver URL

    # === Output ===
    summary: str | None  # LLM-generated summary (only if full text available)
    warnings: list[str]  # Any issues encountered during processing
