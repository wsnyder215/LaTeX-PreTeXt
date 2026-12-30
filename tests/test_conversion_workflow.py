from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree

import fitz
from langchain_core.messages import AIMessage
from typer.testing import CliRunner

from ai_in_loop.cli import app
from ai_in_loop.config import Config
from ai_in_loop.graph import convert_doc
from ai_in_loop.llm import MockChatModel
from ai_in_loop.nodes import (
    pretext_converter,
    route_by_validation,
    set_llm,
    validate_pretext,
)
from ai_in_loop.pretext_xml import normalize_xml_ids
from ai_in_loop.web import convert_upload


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


def _basic_proof_pdf_bytes() -> bytes:
    """Build a tracked, deterministic PDF fixture without generated repo files."""
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_textbox(
        fitz.Rect(50, 50, 562, 90),
        "A Basic Proof About Even Integers",
        fontname="hebo",
        fontsize=18,
        align=1,
    )
    page.insert_textbox(
        fitz.Rect(50, 95, 562, 120),
        "Example Author",
        fontname="helv",
        fontsize=12,
        align=1,
    )
    page.insert_text(
        (72, 170),
        "1 A Simple Result",
        fontname="hebo",
        fontsize=14,
    )
    page.insert_textbox(
        fitz.Rect(72, 190, 540, 240),
        "Recall that an integer is even if it can be written as twice another integer.",
        fontname="helv",
        fontsize=11,
    )
    page.insert_textbox(
        fitz.Rect(72, 250, 540, 300),
        "Theorem 1. The sum of two even integers is even.",
        fontname="hebo",
        fontsize=11,
    )
    page.insert_textbox(
        fitz.Rect(72, 310, 540, 390),
        "Proof. Let a and b be even integers. Then a + b is even.",
        fontname="helv",
        fontsize=11,
    )
    data = document.tobytes()
    document.close()
    return data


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
    assert result["input_format"] == "latex"
    assert result["status"] == "success"
    assert result["conversion_attempts"] == 1
    assert result["content_flags"] == []
    assert output_path.exists()
    assert output_path.read_text(encoding="utf-8").startswith(
        '<?xml version="1.0" encoding="UTF-8"?>'
    )


def test_basic_pdf_document_reaches_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    result = convert_doc(
        doc=_basic_proof_pdf_bytes(),
        extra_instructions=None,
        doc_name="basic_proof.pdf",
        cfg=_mock_config(),
    )

    model = result["document_model"]
    kinds = [
        block["kind"]
        for page in model["pages"]
        for block in page["blocks"]
    ]
    assert result["doc_type"] == "pdf"
    assert result["status"] == "success"
    assert result["extraction_status"] == "success"
    assert result["conversion_attempts"] == 1
    assert result["content_flags"] == []
    assert model["capabilities"]["embedded_text"] is True
    assert "title" in kinds
    assert "heading" in kinds
    assert "theorem" in kinds
    assert "proof" in kinds
    assert (tmp_path / result["output"]).exists()


def test_pdf_without_embedded_text_routes_to_review(tmp_path, monkeypatch):
    document = fitz.open()
    document.new_page()
    pdf_bytes = document.tobytes()
    document.close()
    monkeypatch.chdir(tmp_path)

    result = convert_doc(
        doc=pdf_bytes,
        extra_instructions=None,
        doc_name="scan.pdf",
        cfg=_mock_config(),
    )

    assert result["extraction_status"] == "review_required"
    assert result["status"] == "review_required"
    assert result["conversion_attempts"] == 0
    assert "pdf_requires_ocr" in result["content_flags"]
    assert result["output"] == "outputs/scan.review.txt"
    report = (tmp_path / result["output"]).read_text(encoding="utf-8")
    assert "EXTRACTED PDF TEXT" in report


def test_pdf_converter_receives_compact_semantic_model():
    class CapturingModel:
        prompt = ""

        def invoke(self, messages):
            self.prompt = str(messages[-1].content)
            return AIMessage(
                content=(
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    "<article><title>PDF</title><p>Content</p></article>"
                )
            )

    model = CapturingModel()
    set_llm(model)
    try:
        from ai_in_loop.nodes import pdf_extractor, pdf_structure_analyzer

        state = pdf_extractor(
            {
                "doc": _basic_proof_pdf_bytes(),
                "doc_name": "basic_proof.pdf",
                "warnings": [],
                "content_flags": [],
            }
        )
        state = pdf_structure_analyzer(state)
        result = pretext_converter(
            {
                **state,
                "conversion_attempts": 0,
                "max_retries": 1,
            }
        )
    finally:
        set_llm(MockChatModel())

    assert result["pretext_source"] is not None
    assert "PDF-to-PreTeXt conversion expert" in model.prompt
    assert "A Basic Proof About Even Integers" in model.prompt
    assert '"kind": "theorem"' in model.prompt
    assert '"bbox"' not in model.prompt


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

    result = validate_pretext(result)
    assert "malformed_xml" in result["content_flags"]
    issue = result["validation_issues"][0]
    assert issue["node"] == "validate_pretext"
    assert issue["source_location"].startswith("line ")
    assert route_by_validation(result) == "fallback"


def test_invalid_xml_ids_and_references_are_normalized():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <theorem xml:id="thm:sum-even"/>
  <p><xref ref="thm:sum-even"/></p>
</article>
"""

    normalized, replacements = normalize_xml_ids(xml)

    assert replacements == {"thm:sum-even": "thm-sum-even"}
    assert 'xml:id="thm-sum-even"' in normalized
    assert 'ref="thm-sum-even"' in normalized
    assert "thm:sum-even" not in normalized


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


def test_validation_issues_can_be_cleared_by_a_repaired_candidate():
    invalid = validate_pretext(
        {
            "pretext_source": "<article><p>Missing title</p></article>",
            "pretext_doc_type": "article",
            "content_flags": [],
            "issues": [],
            "warnings": [],
            "conversion_attempts": 1,
            "max_retries": 1,
        }
    )

    assert "missing_title" in invalid["content_flags"]
    assert route_by_validation(invalid) == "retry"

    repaired = validate_pretext(
        {
            **invalid,
            "pretext_source": (
                "<article><title>Repaired</title><p>Content</p></article>"
            ),
            "conversion_attempts": 2,
        }
    )

    assert repaired["validation_issues"] == []
    assert "missing_title" not in repaired["content_flags"]
    assert route_by_validation(repaired) == "pass"


def test_source_analysis_flags_do_not_force_a_retry(tmp_path, monkeypatch):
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

    assert result["conversion_attempts"] == 1
    assert "code_listing_detected" in result["content_flags"]
    assert result["status"] == "success"
    assert result["output"] == "outputs/code_example.xml"
    assert (tmp_path / result["output"]).exists()


def test_custom_output_directory_is_honored(tmp_path):
    output_dir = tmp_path / "custom-output"

    result = convert_doc(
        doc=BASIC_PROOF.read_text(encoding="utf-8"),
        extra_instructions=None,
        doc_name=str(BASIC_PROOF),
        cfg=_mock_config(),
        output_dir=str(output_dir),
    )

    expected = output_dir / "basic_proof.xml"
    assert result["status"] == "success"
    assert result["output_path"] == str(expected)
    assert expected.exists()


def test_invalid_word_package_has_explicit_failed_status(tmp_path):
    result = convert_doc(
        doc=b"PK\x03\x04not-a-real-docx",
        extra_instructions=None,
        doc_name="lecture.docx",
        cfg=_mock_config(),
        output_dir=str(tmp_path),
    )

    assert result["status"] == "failed"
    assert result["input_format"] == "docx"
    assert result["output_path"] is None
    assert "Could not read the DOCX" in result["failure_reason"]
    assert "docx_extraction_failed" in result["content_flags"]


def test_pdf_magic_bytes_override_an_unhelpful_extension(tmp_path):
    result = convert_doc(
        doc=_basic_proof_pdf_bytes(),
        extra_instructions=None,
        doc_name="publication.bin",
        cfg=_mock_config(),
        output_dir=str(tmp_path),
    )

    assert result["input_format"] == "pdf"
    assert result["status"] == "success"
    assert result["output_path"] == str(tmp_path / "publication.xml")


def test_invalid_pdf_fails_at_extraction_with_a_reason(tmp_path):
    result = convert_doc(
        doc=b"%PDF-not-a-valid-document",
        extra_instructions=None,
        doc_name="broken.pdf",
        cfg=_mock_config(),
        output_dir=str(tmp_path),
    )

    assert result["status"] == "failed"
    assert result["extraction_status"] == "failed"
    assert result["output_path"] is None
    assert "extraction failed" in result["failure_reason"]


def test_oversized_latex_routes_to_review_without_truncation(tmp_path):
    config = replace(_mock_config(), max_latex_chars=100)
    latex = (
        r"\documentclass{article}\begin{document}\section{Long}"
        + ("Content " * 40)
        + r"\end{document}"
    )

    result = convert_doc(
        doc=latex,
        extra_instructions=None,
        doc_name="long.tex",
        cfg=config,
        output_dir=str(tmp_path),
    )

    assert result["status"] == "review_required"
    assert result["conversion_attempts"] == 0
    assert "input_too_large" in result["content_flags"]
    assert result["output_path"] == str(tmp_path / "long.review.txt")
    report = (tmp_path / "long.review.txt").read_text(encoding="utf-8")
    assert "chunking is not implemented" in report


def test_cli_convert_works_with_mock_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    result = CliRunner().invoke(app, ["convert", str(BASIC_PROOF)])

    assert result.exit_code == 0, result.output
    assert (tmp_path / "outputs" / "basic_proof.xml").exists()
    assert "Output saved to: outputs/basic_proof.xml" in result.output


def test_cli_convert_preserves_pdf_bytes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    pdf_path = tmp_path / "basic_proof.pdf"
    pdf_path.write_bytes(_basic_proof_pdf_bytes())

    result = CliRunner().invoke(app, ["convert", str(pdf_path)])

    assert result.exit_code == 0, result.output
    assert (tmp_path / "outputs" / "basic_proof.xml").exists()


def test_cli_convert_honors_output_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    output_dir = tmp_path / "xml"

    result = CliRunner().invoke(
        app,
        ["convert", str(BASIC_PROOF), "--output-dir", str(output_dir)],
    )

    assert result.exit_code == 0, result.output
    assert (output_dir / "basic_proof.xml").exists()


def test_cli_review_required_uses_distinct_exit_code(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    monkeypatch.setenv("MAX_LATEX_CHARS", "100")
    source = tmp_path / "long.tex"
    source.write_text(
        r"\documentclass{article}\begin{document}"
        + ("Long content. " * 30)
        + r"\end{document}",
        encoding="utf-8",
    )

    result = CliRunner().invoke(app, ["convert", str(source)])

    assert result.exit_code == 2
    assert (tmp_path / "outputs" / "long.review.txt").exists()
    assert "Manual review required" in result.output


def test_batch_continues_after_failure_and_honors_output_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    input_dir = tmp_path / "inputs"
    output_dir = tmp_path / "converted"
    input_dir.mkdir()
    (input_dir / "good.tex").write_text(
        BASIC_PROOF.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (input_dir / "unsupported.docx").write_bytes(b"PK\x03\x04not-a-real-docx")

    result = CliRunner().invoke(
        app,
        [
            "batch",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--pattern",
            "*",
        ],
    )

    assert result.exit_code == 1
    assert (output_dir / "good.xml").exists()
    assert not (tmp_path / "outputs" / "good.xml").exists()
    assert "Successful: 1" in result.output
    assert "Failed: 1" in result.output


def test_uploaded_latex_is_saved_and_returned_for_download(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    artifact = convert_upload(
        filename="../basic_proof.tex",
        data=BASIC_PROOF.read_bytes(),
        extra_instructions="Preserve theorem labels",
        cfg=_mock_config(),
    )

    output_path = tmp_path / artifact["output_path"]
    assert artifact["input_name"] == "basic_proof.tex"
    assert artifact["output_name"] == "basic_proof.xml"
    assert artifact["mime_type"] == "application/xml"
    assert artifact["status"] == "success"
    assert artifact["review_required"] is False
    assert output_path.exists()
    assert artifact["data"] == output_path.read_bytes()


def test_upload_rejects_unsupported_file_type():
    try:
        convert_upload(
            filename="notes.txt",
            data=b"hello",
            extra_instructions=None,
            cfg=_mock_config(),
        )
    except ValueError as exc:
        assert "Supported uploads" in str(exc)
    else:
        raise AssertionError("Unsupported upload should have raised ValueError")


def test_batch_preserves_both_sources_with_same_stem(tmp_path, monkeypatch):
    monkeypatch.setenv("USE_GEMINI", "0")
    source = tmp_path / "inputs"
    source.mkdir()
    (source / "lesson.tex").write_bytes(BASIC_PROOF.read_bytes())
    (source / "lesson.pdf").write_bytes(_basic_proof_pdf_bytes())
    (source / "subdir").mkdir()
    destination = tmp_path / "outputs"

    result = CliRunner().invoke(app, ["batch", "-i", str(source), "-o", str(destination), "-p", "*"])

    assert result.exit_code == 0, result.output
    assert len(list(destination.rglob("lesson.xml"))) == 2


def test_same_name_uploads_keep_independent_outputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = convert_upload("lesson.tex", br"\input{week-one}", None, _mock_config())
    second = convert_upload("lesson.tex", br"\input week-two", None, _mock_config())

    assert first["review_required"] and second["review_required"]
    assert first["output_path"] != second["output_path"]
    assert b"week-one" in first["data"] and b"week-two" in second["data"]
    for artifact in (first, second):
        assert Path(artifact["output_path"]).read_bytes() == artifact["data"]


def test_graphs_keep_their_own_model(tmp_path, monkeypatch):
    from ai_in_loop import graph

    class NamedModel:
        def __init__(self, title):
            self.title = title

        def invoke(self, messages):
            return AIMessage(content=f"<article><title>{self.title}</title><p>Lesson</p></article>")

    models = iter([NamedModel("First"), NamedModel("Second")])
    monkeypatch.setattr(graph, "get_llm", lambda cfg: next(models))
    first, second = (graph.build_graph(_mock_config()) for _ in range(2))
    state = {"doc_name": "lesson.tex", "doc": BASIC_PROOF.read_bytes(), "output_dir": str(tmp_path)}
    for compiled, title in [(first, "First"), (second, "Second")]:
        result = compiled.invoke(state)
        assert result["status"] == "success"
        root = ElementTree.parse(result["output_path"]).getroot()
        assert root.tag == "pretext" and root.findtext("article/title") == title


def test_oversized_latex_never_invokes_model(tmp_path, monkeypatch):
    from ai_in_loop import graph

    calls = []

    class CountingModel:
        def invoke(self, messages):
            calls.append(messages)
            return AIMessage(content="Unexpected call")

    monkeypatch.setattr(graph, "get_llm", lambda cfg: CountingModel())
    cfg = replace(_mock_config(), max_latex_chars=40)
    result = convert_doc(BASIC_PROOF.read_bytes(), None, "large.tex", cfg, str(tmp_path))

    assert result["status"] == "review_required"
    assert calls == []


def test_latex_comments_and_code_keep_their_meaning(tmp_path):
    latex = r"""% \documentclass{book}
\documentclass{article}
\begin{document}
Keep 50\% and \verb|50% off|. % comment
\begin{verbatim}
printf("%s", "--option"); \input{example}
\end{verbatim}
\end{document}
"""
    result = convert_doc(latex, None, "code.tex", _mock_config(), str(tmp_path))
    assert result["status"] == "success"
    assert result["pretext_doc_type"] == "article"
    assert '% comment' not in result["extracted_latex"]
    assert r'\verb|50% off|' in result["extracted_latex"]
    assert 'printf("%s", "--option")' in result["extracted_latex"]


def test_blank_tex_is_a_failure(tmp_path):
    result = convert_doc(b"  % just a comment\n", None, "blank.tex", _mock_config(), str(tmp_path))
    assert result["status"] == "failed" and result["output_path"] is None


def test_pdf_with_drawn_diagram_requires_review(tmp_path):
    with fitz.open(stream=_basic_proof_pdf_bytes(), filetype="pdf") as pdf:
        pdf[0].draw_circle((210, 420), 30)
        data = pdf.tobytes()
    result = convert_doc(data, None, "diagram.pdf", _mock_config(), str(tmp_path))
    assert result["status"] == "review_required"
    assert "pdf_drawings_present" in result["content_flags"]
    assert result["conversion_attempts"] == 0


def test_pdf_with_aligned_columns_requires_review(tmp_path):
    with fitz.open() as pdf:
        page = pdf.new_page()
        for row in range(4):
            for x in (40, 320):
                page.insert_text((x, 50 + 15 * row), "Read this column in order.")
        data = pdf.tobytes()
    result = convert_doc(data, None, "columns.pdf", _mock_config(), str(tmp_path))
    assert result["status"] == "review_required"
    assert "pdf_complex_layout" in result["content_flags"]


def test_valid_math_code_and_reference_ranges_pass():
    source = r"""<pretext><article><title>Worked example</title>
    <p xml:id="ex:one">First</p><p xml:id="ex:two">Second</p>
    <p><m>\begin{matrix}1\end{matrix}</m> and <c>\section</c></p>
    <p><xref first="ex:one" last="ex:two"/> and <xref ref="ex:one, ex:two"/></p>
    </article></pretext>"""
    result = validate_pretext({"pretext_source": source})
    assert route_by_validation(result) == "pass"
    assert 'first="ex-one" last="ex-two"' in result["pretext_source"]
    assert 'ref="ex-one, ex-two"' in result["pretext_source"]


def test_duplicate_invalid_ids_remain_ambiguous():
    source = '<article><title>Test</title><p xml:id="a:b"/><p xml:id="a:b"/></article>'
    result = validate_pretext({"pretext_source": source})
    assert "duplicate_xml_id" in result["content_flags"]
    assert route_by_validation(result) == "retry"


def test_external_figure_is_named_in_review_report(tmp_path):
    source = br"\documentclass{article}\begin{document}\includegraphics[width=3cm]{slope.pdf}\end{document}"
    result = convert_doc(source, None, "diagram.tex", _mock_config(), str(tmp_path))
    assert result["status"] == "review_required"
    assert result["conversion_attempts"] == 0
    assert "slope.pdf" in result["warnings"][-1]


def test_malformed_and_unsupported_formats_stop_before_conversion(tmp_path):
    for suffix in ("docx", "pptx", "ipynb", "doc", "ppt"):
        result = convert_doc(b"example", None, f"lesson.{suffix}", _mock_config(), str(tmp_path))
        expected = suffix if suffix in {"docx", "pptx", "ipynb"} else "unsupported"
        assert result["input_format"] == expected
        assert result["status"] == "failed" and result["output_path"] is None
    assert not list(tmp_path.iterdir())


def test_short_text_only_pdf_converts(tmp_path):
    with fitz.open() as pdf:
        pdf.new_page().insert_text((60, 60), "Quiz: Find the slope.")
        data = pdf.tobytes()
    result = convert_doc(data, None, "quiz.pdf", _mock_config(), str(tmp_path))
    assert result["status"] == "success"
    assert "Quiz: Find the slope." in result["doc_text"]


def test_failed_repair_keeps_previous_candidate_in_report(tmp_path, monkeypatch):
    from ai_in_loop import graph

    class NoRepairModel:
        def invoke(self, messages):
            prompt = str(messages[-1].content)
            if "RETRY GUIDANCE" in prompt:
                raise RuntimeError("Model unavailable")
            return AIMessage(content="<article><p>Original draft</p></article>")

    monkeypatch.setattr(graph, "get_llm", lambda cfg: NoRepairModel())
    result = convert_doc(BASIC_PROOF.read_bytes(), None, "lesson.tex", _mock_config(), str(tmp_path))
    assert result["status"] == "review_required"
    assert result["conversion_attempts"] == 2
    assert "Original draft" in Path(result["output_path"]).read_text(encoding="utf-8")


def test_download_encoding_matches_xml_declaration():
    source = '<?xml version="1.0" encoding="ISO-8859-1"?><pretext><article><title>École</title><p>Résumé</p></article></pretext>'
    result = validate_pretext({"pretext_source": source})
    assert route_by_validation(result) == "pass"
    assert ElementTree.fromstring(result["pretext_source"].encode()).findtext("article/title") == "École"
