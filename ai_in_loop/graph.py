"""LangGraph workflow for paper analysis.

This module defines the graph structure for the paper analyzer workflow.
The starter version implements a linear workflow with one conditional edge.
Students extend it to add full-text availability routing.

Starter Workflow:
    START -> parse_input -> fetch_metadata_apis -> fetch_full_text
          -> [route_by_metadata]
               -> summarize (has metadata) -> END
               -> llm_extract_metadata (no metadata) -> summarize -> END

Full Workflow (After Activity 1):
    START -> parse_input -> fetch_metadata_apis -> find_full_text
          -> [route_by_fulltext]
               -> fetch_full_text (has full_text_url)
                    -> [route_by_metadata]
                         -> summarize (has metadata) -> END
                         -> llm_extract_metadata (no metadata) -> summarize -> END
               -> format_citation_only (no full text, has metadata) -> END
               -> partial_result_warning (no full text, no metadata) -> END
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .config import Config
from .llm import get_llm
from .nodes import (
    fetch_full_text,
    fetch_metadata_apis,
    find_full_text,
    format_citation_only,
    llm_extract_metadata,
    parse_input,
    partial_result_warning,
    route_by_fulltext,
    route_by_metadata,
    route_no_fulltext,
    set_llm,
    summarize,
)
from .state import PaperState

if TYPE_CHECKING:
    pass


def build_graph(cfg: Config) -> CompiledStateGraph:
    """Build and compile the paper analyzer workflow graph.

    The starter version implements:
    - Linear flow: parse -> fetch_metadata -> fetch_full_text
    - One conditional edge for metadata routing

    ACTIVITY 1: Extend this to add:
    - find_full_text node between fetch_metadata_apis and fetch_full_text
    - Conditional edge based on full_text_url availability
    - Branch nodes for no-full-text cases

    Args:
        cfg: Configuration object with LLM settings

    Returns:
        Compiled LangGraph application ready for invocation
    """
    # Set up LLM for nodes that need it
    llm = get_llm(cfg)
    set_llm(llm)

    # Create the graph with PaperState
    graph = StateGraph(PaperState)

    # Add nodes
    graph.add_node("parse_input", parse_input)
    graph.add_node("fetch_metadata_apis", fetch_metadata_apis)
    graph.add_node("fetch_full_text", fetch_full_text)
    graph.add_node("llm_extract_metadata", llm_extract_metadata)
    graph.add_node("summarize", summarize)
    graph.add_node("find_full_text", find_full_text)
    graph.add_node("partial_result_warning", partial_result_warning)
    graph.add_node("format_citation_only", format_citation_only)

    # ACTIVITY 1: Add new nodes based on your hand-drawn graph

    # Add edges for starter workflow
    graph.add_edge(START, "parse_input")
    graph.add_edge("parse_input", "fetch_metadata_apis")
    graph.add_edge("fetch_metadata_apis", "find_full_text")
    graph.add_edge("summarize", END)
    graph.add_edge("format_citation_only", END)
    graph.add_edge("partial_result_warning", END)

    # ACTIVITY 1: Modify the edge above and add conditional routing based on your graph

    # Conditional edge: route based on metadata availability
    graph.add_conditional_edges(
        "fetch_full_text",
        route_by_metadata,
        {
            "summarize": "summarize",
            "llm_extract_metadata": "llm_extract_metadata",
        },
    )
    graph.add_conditional_edges(
        "find_full_text",
        route_by_fulltext,
        {
            "fetch_full_text": "fetch_full_text",
            "summarize": "summarize",
            "format_citation_only": "format_citation_only",
            "partial_result_warning": "partial_result_warning",
        },
    )
    

    # After LLM extraction, proceed to summarize
    graph.add_edge("llm_extract_metadata", "summarize")

    # End after summarize
    graph.add_edge("summarize", END)

    # ACTIVITY 1: Add edges to END for terminal nodes in your graph

    return graph.compile()


def analyze_paper(url: str, cfg: Config) -> PaperState:
    """Analyze a paper from an arXiv URL or DOI.

    Main entry point for paper analysis. Builds the graph and runs it
    with the provided URL.

    Args:
        url: arXiv URL or DOI to analyze
        cfg: Configuration object

    Returns:
        Final PaperState with analysis results
    """
    graph = build_graph(cfg)

    # Initialize state with the query URL
    initial_state: PaperState = {
        "query_url": url,
        "identifier": None,
        "input_type": None,
        "metadata": None,
        "full_text_url": None,
        "full_text": None,
        "arxiv_link": None,
        "doi_link": None,
        "summary": None,
        "warnings": [],
    }

    # Run the graph
    result = graph.invoke(initial_state)

    return result


def get_graph_image(cfg: Config, output_path: str | None = None) -> bytes | None:
    """Generate a visualization of the workflow graph.

    Uses LangGraph's built-in visualization to create a PNG image
    of the workflow structure.

    Args:
        cfg: Configuration object
        output_path: Optional path to save the image

    Returns:
        PNG image bytes, or None if visualization fails
    """
    try:
        graph = build_graph(cfg)
        image_bytes = graph.get_graph().draw_mermaid_png()

        if output_path:
            with open(output_path, "wb") as f:
                f.write(image_bytes)

        return image_bytes

    except Exception as e:
        import sys

        print(f"PNG generation failed: {e}", file=sys.stderr)
        return None


def get_graph_mermaid(cfg: Config) -> str | None:
    """Generate Mermaid text for the workflow graph (no network call).

    Fallback when draw_mermaid_png() fails (e.g. SSL/network issues).
    Output can be pasted into https://mermaid.live to render visually.
    """
    try:
        graph = build_graph(cfg)
        return graph.get_graph().draw_mermaid()
    except Exception:
        return None
