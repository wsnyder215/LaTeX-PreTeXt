"""LangGraph workflow for converting source documents to PreTeXt XML."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .config import Config
from .llm import get_llm
from .nodes import (
    set_llm,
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
from .state import TextState



def build_graph(cfg: Config) -> CompiledStateGraph:
    """Build and compile the document conversion workflow."""
    # Set up LLM for nodes that need it
    llm = get_llm(cfg)
    set_llm(llm)

    # Create the graph with TextState
    graph = StateGraph(TextState)

    # Add nodes
    graph.add_node("latex_extractor", latex_extractor)
    graph.add_node("pdf_extractor", pdf_extractor)
    graph.add_node("other_extractor", other_extractor)
    graph.add_node("normalization", normalization)
    graph.add_node("structure_analyzer", structure_analyzer)
    graph.add_node("pretext_converter", pretext_converter)
    graph.add_node("output_builder", output_builder)
    graph.add_node("human_flag", human_flag)
    
    graph.add_edge("latex_extractor", "normalization")
    graph.add_edge("pdf_extractor", "normalization")
    graph.add_edge("other_extractor", "normalization")
    graph.add_edge("normalization", "structure_analyzer")
    graph.add_edge("structure_analyzer", "pretext_converter")
    graph.add_edge("output_builder", END)
    graph.add_edge("human_flag", END)

    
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
            "retry": "pretext_converter",
            "fallback": "human_flag",
        },
    )
    return graph.compile()


def convert_doc(
    doc: bytes | str,
    extra_instructions: str | None,
    doc_name: str,
    cfg: Config,
) -> TextState:
    """Run a source document through the PreTeXt conversion graph."""
    graph = build_graph(cfg)

    initial_state: TextState = {
        "doc_name": doc_name,
        "doc": doc,
        "doc_type": None,
        "doc_text": None,
        "extra_instructions": extra_instructions,
        "extracted_latex": None,
        "pretext_doc_type": None,
        "structural_notes": None,
        "pretext_source": None,
        "conversion_attempts": 0,
        "max_retries": 1,
        "warnings": [],
        "content_flags": [],
        "output": None,
    }

    return graph.invoke(initial_state)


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
