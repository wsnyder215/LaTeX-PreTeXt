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
    route_by_input,
    latex_extractor,
    pdf_extractor,
    other_extractor,
    normalization,
    structure_analyzer,
    pretext_converter,
    route_by_validation,
    output_builder,
    human_flag,
)
from .state import PaperState

if TYPE_CHECKING:
    pass


def build_graph(cfg: Config) -> CompiledStateGraph:
    """Build and compile the paper analyzer workflow graph.

    The starter version implements:
    - Linear flow: parse -> fetch_metadata -> fetch_full_text
    - One conditional edge for metadata routing

    Extend this to add:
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
    graph.add_node("latex_extractor", latex_extractor)
    graph.add_node("pdf_extractor", pdf_extractor)
    graph.add_node("other_extractor", other_extractor)
    graph.add_node("normalization", normalization)
    graph.add_node("structure_analyzer", structure_analyzer)
    graph.add_node("pretext_converter", pretext_converter)
    graph.add_node("output_builder", output_builder)
    graph.add_node("human_flag", human_flag)
    
    # Add edges for starter workflow
    graph.add_edge("latex_extractor", "normalization")
    graph.add_edge("pdf_extractor", "normalization")
    graph.add_edge("other_extractor", "normalization")
    graph.add_edge("normalization", "structure_analyzer")
    graph.add_edge("structure_analyzer", "pretext_converter")
    graph.add_edge("output_builder", END)
    graph.add_edge("human_flag", END)

    
    # Conditional edge: route based on metadata availability
    graph.add_conditional_edges(
        START,
        route_by_input,
        {
            "latex_extractor": "latex_extractor",
            "pdf_extractor": "pdf_extractor",
            "docx/pptx/nb_extractor": "other_extractor"
        },
    )
    graph.add_conditional_edges(
        "pretext_converter",
        route_by_validation,
        {
            "pass": "output_builder",
            "retry": "pretext_converter", # a little unclear if this is the best route
            "fallback": "human_flag"
        },
    )
    return graph.compile()


def analyze_paper(doc, extra_instructions: str | None, url: str, cfg: Config) -> PaperState:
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
        "doc_name": None,
        "doc": doc,
        "doc_type": None,
        "doc_text": None,
        "extra_instructions": extra_instructions,
        "extracted_latex": None,
        "expanded_latex": None,
        "pretext_doc_type": None,
        "structural_notes": None,
        "warnings": [],
        "content_flags": [],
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
