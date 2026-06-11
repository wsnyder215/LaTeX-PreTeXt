from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage
from typer.testing import CliRunner

from ai_in_loop.cli import app
from ai_in_loop.config import Config
from ai_in_loop.graph import convert_doc
from ai_in_loop.llm import MockChatModel
from ai_in_loop.nodes import pretext_converter, route_by_validation, set_llm


REPO_ROOT = Path(__file__).resolve().parents[1]
BASIC_PROOF = REPO_ROOT / "inputs" / "basic_proof.tex"


def _mock_config() -> Config:
    return Config(
        use_gemini=False,
        gemini_api_key=None,
        gemini_model="gemini-2.5-flash",
        temperature=0.0,
        thinking_level=None,
        thinking_budget=0,
        api_email="test@example.edu",
    )


def test_basic_latex_document_reaches_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    result = convert_doc(
        doc=BASIC_PROOF.read_text(encoding="utf-8"),
        extra_instructions=None,
        doc_name=str(BASIC_PROOF),
        cfg=_mock_config(),
    )

    output_path = tmp_path / result["output"]
    assert result["doc_name"] == str(BASIC_PROOF)
    assert result["conversion_attempts"] == 1
    assert result["content_flags"] == []
    assert output_path.exists()
    assert output_path.read_text(encoding="utf-8").startswith(
        '<?xml version="1.0" encoding="UTF-8"?>'
    )


def test_malformed_xml_is_classified_as_fallback():
    class MalformedModel:
        def invoke(self, messages):
            return AIMessage(content="<article><p>broken</article>")

    set_llm(MalformedModel())
    try:
        result = pretext_converter(
            {
                "extracted_latex": r"\documentclass{article}\begin{document}x\end{document}",
                "pretext_doc_type": "article",
                "latex_manifest": {"doc_class": "article", "packages": []},
                "content_flags": [],
                "warnings": [],
                "conversion_attempts": 0,
                "max_retries": 1,
            }
        )
    finally:
        set_llm(MockChatModel())

    assert "malformed_xml" in result["content_flags"]
    assert route_by_validation(result) == "fallback"


def test_retryable_flags_are_bounded():
    retry_state = {
        "content_flags": ["missing_title"],
        "conversion_attempts": 1,
        "max_retries": 1,
    }
    exhausted_state = {
        **retry_state,
        "conversion_attempts": 2,
    }

    assert route_by_validation(retry_state) == "retry"
    assert route_by_validation(exhausted_state) == "fallback"


def test_retryable_document_reaches_review_after_one_retry(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    latex = r"""
\documentclass{article}
\usepackage{listings}
\begin{document}
\section{Code}
\begin{lstlisting}
print("hello")
\end{lstlisting}
\end{document}
"""

    result = convert_doc(
        doc=latex,
        extra_instructions=None,
        doc_name="code_example.tex",
        cfg=_mock_config(),
    )

    assert result["conversion_attempts"] == 2
    assert "code_listing_detected" in result["content_flags"]
    assert result["output"] == "outputs/code_example.review.txt"
    assert (tmp_path / result["output"]).exists()


def test_cli_convert_works_with_mock_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    result = CliRunner().invoke(app, ["convert", str(BASIC_PROOF)])

    assert result.exit_code == 0, result.output
    assert (tmp_path / "outputs" / "basic_proof.xml").exists()
    assert "Output saved to: outputs/basic_proof.xml" in result.output
