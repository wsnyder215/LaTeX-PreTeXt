"""LangGraph workflow for converting source documents to PreTeXt XML."""

from __future__ import annotations

from functools import partial

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .config import Config
from .llm import get_llm
from .nodes import (
    route_by_input,
    unsupported_input,
    extraction_failure,
    latex_extractor,
    route_after_latex_extraction,
    pdf_extractor,
    structured_extractor,
    route_after_document_extraction,
    pdf_structure_analyzer,
    normalization,
    structure_analyzer,
    pretext_converter,
    validate_pretext,
    route_by_validation,
    output_builder,
    human_flag,
)
from .state import TextState



def build_graph(cfg: Config) -> CompiledStateGraph:
    """Build and compile the document conversion workflow."""
    # Set up LLM for nodes that need it
    llm = get_llm(cfg)

    # Create the graph with TextState
    graph = StateGraph(TextState)

    # Add nodes
    graph.add_node("latex_extractor", latex_extractor)
    graph.add_node("pdf_extractor", pdf_extractor)
    graph.add_node("structured_extractor", structured_extractor)
    graph.add_node("pdf_structure_analyzer", pdf_structure_analyzer)
    graph.add_node("unsupported_input", unsupported_input)
    graph.add_node("extraction_failure", extraction_failure)
    graph.add_node("normalization", normalization)
    graph.add_node("structure_analyzer", partial(structure_analyzer, llm=llm))
    graph.add_node("pretext_converter", partial(pretext_converter, llm=llm))
    graph.add_node("validate_pretext", validate_pretext)
    graph.add_node("output_builder", output_builder)
    graph.add_node("human_flag", human_flag)
    
    graph.add_edge("pdf_structure_analyzer", "pretext_converter")
    graph.add_edge("normalization", "structure_analyzer")
    graph.add_edge("structure_analyzer", "pretext_converter")
    graph.add_edge("pretext_converter", "validate_pretext")
    graph.add_edge("unsupported_input", END)
    graph.add_edge("extraction_failure", END)
    graph.add_edge("output_builder", END)
    graph.add_edge("human_flag", END)

    
    graph.add_conditional_edges(
        START,
        route_by_input,
        {
            "latex_extractor": "latex_extractor",
            "pdf_extractor": "pdf_extractor",
            "structured_extractor": "structured_extractor",
            "unsupported_input": "unsupported_input",
        },
    )
    graph.add_conditional_edges(
        "latex_extractor",
        route_after_latex_extraction,
        {
            "normalize": "normalization",
            "fallback": "human_flag",
            "failed": "extraction_failure",
        },
    )
    for extractor, next_node in (
        ("pdf_extractor", "pdf_structure_analyzer"),
        ("structured_extractor", "pretext_converter"),
    ):
        graph.add_conditional_edges(
            extractor, route_after_document_extraction,
            {"analyze": next_node, "fallback": "human_flag", "failed": "extraction_failure"},
        )
    graph.add_conditional_edges(
        "validate_pretext",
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
    output_dir: str = "outputs",
    max_retries: int | None = None,
) -> TextState:
    """Run a source document through the PreTeXt conversion graph."""
    graph = build_graph(cfg)

    initial_state: TextState = {
        "doc_name": doc_name,
        "input_path": doc_name,
        "input_format": None,
        "doc": doc,
        "doc_type": None,
        "doc_text": None,
        "extra_instructions": extra_instructions,
        "extracted_latex": None,
        "document_model": None,
        "extraction_status": None,
        "pretext_doc_type": None,
        "structural_notes": None,
        "pretext_source": None,
        "conversion_attempts": 0,
        "max_retries": cfg.max_retries if max_retries is None else max_retries,
        "max_latex_chars": cfg.max_latex_chars,
        "max_pdf_model_chars": cfg.max_pdf_model_chars,
        "max_document_model_chars": cfg.max_document_model_chars,
        "warnings": [],
        "content_flags": [],
        "issues": [],
        "validation_issues": [],
        "status": "running",
        "failure_reason": None,
        "output_dir": output_dir,
        "output_path": None,
        "output": None,
    }

    return graph.invoke(initial_state, {"recursion_limit": 12 + 2 * initial_state["max_retries"]})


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
