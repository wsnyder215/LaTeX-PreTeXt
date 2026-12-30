"""Exercise real Office packages and saved notebooks, including all public entry points."""

from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from docx import Document
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from langchain_core.messages import AIMessage
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
import pytest
from typer.testing import CliRunner

from ai_in_loop import graph
from ai_in_loop.cli import app
from ai_in_loop.config import Config
from ai_in_loop.notebook_extraction import extract_notebook
from ai_in_loop.office_extraction import extract_docx, extract_pptx
from ai_in_loop.web import convert_upload


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setenv("USE_GEMINI", "0")
    return Config.from_env()


def save(document):
    out = BytesIO()
    document.save(out)
    return out.getvalue()


def image_file():
    stream = BytesIO()
    Image.new("RGB", (8, 8), "white").save(stream, format="PNG")
    stream.seek(0)
    return stream


def word_file():
    doc = Document()
    doc.core_properties.title = "Surveying"
    doc.add_heading("Measure a slope", level=1)
    p = doc.add_paragraph("Rise & run: ")
    p.add_run("résumé").bold = True
    link = parse_xml(f'<w:hyperlink {nsdecls("w", "r")}><w:r><w:t>Reference</w:t></w:r></w:hyperlink>')
    link.set(qn("r:id"), doc.part.relate_to("https://example.edu/lesson", RT.HYPERLINK, is_external=True))
    p._p.append(link)
    p._p.append(parse_xml(f'<m:oMath {nsdecls("m")}><m:f><m:num><m:r><m:t>x</m:t></m:r></m:num>'
                          '<m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>'))
    doc.add_paragraph("Measure twice.", "List Number")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0]._tr.get_or_add_trPr().append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    table.cell(0, 0).text = "Rise"
    table.cell(0, 1).text = "Run"
    p = doc.add_paragraph("Check the units.")
    p._p.append(parse_xml(f'<w:r {nsdecls("w")}><w:footnoteReference w:id="7"/></w:r>'))
    notes_xml = (f'<w:footnotes {nsdecls("w")}><w:footnote w:id="7"><w:p><w:r>'
                 '<w:t>Units are metres.</w:t></w:r></w:p></w:footnote></w:footnotes>')
    part = Part(PackURI("/word/footnotes.xml"),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                notes_xml.encode(), doc.part.package)
    doc.part.relate_to(part, RT.FOOTNOTES)
    return save(doc)


def slides_file():
    deck = Presentation()
    deck.core_properties.title = "Surveying"
    first = deck.slides.add_slide(deck.slide_layouts[1])
    first.shapes.title.text = "Measure a slope"
    body = first.placeholders[1].text_frame
    body.text = "Compare rise and run."
    bullet = body.add_paragraph()
    bullet.level = 1
    run = bullet.add_run()
    run.text = "Reference"
    run.hyperlink.address = "https://example.edu/lesson"
    first.notes_slide.notes_text_frame.text = "Ask about negative slopes."
    second = deck.slides.add_slide(deck.slide_layouts[5])
    second.shapes.title.text = "Worked example"
    table = second.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(3), Inches(2)).table
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 0).text = "Distance"
    table.cell(1, 0).text = "2 m"
    return save(deck)


def notebook_file():
    return json.dumps({
        "nbformat": 4, "nbformat_minor": 5,
        "metadata": {"language_info": {"name": "python"}, "title": "Surveying"},
        "cells": [
            {"cell_type": "markdown", "id": "intro", "metadata": {},
             "source": ["# Measure a slope\n", "Use $m=2$ and $$y=mx$$."]},
            {"cell_type": "code", "id": "code", "metadata": {}, "execution_count": 7,
             "source": "if True:\n    print('résumé <2>')", "outputs": [
                 {"output_type": "stream", "name": "stdout", "text": ["résumé <2>", "\n"]},
                 {"output_type": "execute_result", "execution_count": 7, "metadata": {},
                  "data": {"text/latex": "$2x$", "text/plain": "2*x"}},
                 {"output_type": "error", "ename": "ValueError", "evalue": "example",
                  "traceback": ["ValueError: example"]}]},
            {"cell_type": "raw", "id": "raw", "metadata": {}, "source": "Lab instructions"},
        ]}).encode()


SOURCES = {"docx": word_file, "pptx": slides_file, "ipynb": notebook_file}


def test_word_order_math_lists_links_tables_and_notes():
    model, warnings = extract_docx(word_file())
    assert warnings == []
    title, p, item, table, end = model["blocks"]
    assert title["style"] == "Heading 1" and title["outlineLvl"] == "0"
    assert p["content"][:3] == [
        "Rise & run: ", {"style": {"b": "true"}, "content": ["résumé"]},
        {"kind": "link", "target": "https://example.edu/lesson", "content": ["Reference"]}]
    equation = ElementTree.fromstring(p["content"][3]["xml"])
    assert equation.findtext(".//{*}num/{*}r/{*}t") == "x"
    assert equation.findtext(".//{*}den/{*}r/{*}t") == "2"
    assert model["numbering"][item["numId"]]["0"]["numFmt"] == "decimal"
    assert table["header_rows"] == [1]
    assert [c["blocks"][0]["content"] for c in table["rows"][0]] == [["Rise"], ["Run"]]
    assert end["content"][-1] == {"kind": "footnoteReference", "target": "7"}
    assert model["footnotes"]["7"][0]["content"] == ["Units are metres."]


def test_slides_use_saved_order_keep_notes_and_merge_spans():
    deck = Presentation(BytesIO(slides_file()))
    ids = deck.slides._sldIdLst
    ids.insert(0, ids[-1])  # presentation order now differs from slide part numbering
    model, warnings = extract_pptx(save(deck))
    assert warnings == []
    first, second = model["slides"]
    assert first["blocks"][0]["paragraphs"][0]["content"] == ["Worked example"]
    merged = first["blocks"][1]["rows"][0]
    assert len(merged) == 1 and merged[0]["colspan"] == 2
    assert second["speaker_notes"][0]["content"] == ["Ask about negative slopes."]
    assert second["blocks"][1]["paragraphs"][1] == {
        "level": 1, "content": [{"text": "Reference", "link": "https://example.edu/lesson"}]}


def test_notebook_source_and_saved_outputs_keep_order_and_whitespace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    nb = json.loads(notebook_file())
    nb["cells"][1]["source"] += "\nopen('execution-marker', 'w').close()"
    model, warnings = extract_notebook(json.dumps(nb))
    assert not Path("execution-marker").exists()
    assert warnings == [] and model["language"] == "python"
    md, code, raw = model["cells"]
    assert md["source"] == "# Measure a slope\nUse $m=2$ and $$y=mx$$."
    assert code["source"] == nb["cells"][1]["source"] and code["execution_count"] == 7
    stream, value, error = code["outputs"]
    assert stream["text"] == "résumé <2>\n"
    assert value["text/latex"] == "$2x$" and value["text/plain"] == "2*x"
    assert error["name"] == "ValueError" and raw["source"] == "Lab instructions"


@pytest.mark.parametrize("fmt", SOURCES)
def test_source_reaches_model_and_validated_download(fmt, tmp_path, monkeypatch, cfg):
    monkeypatch.chdir(tmp_path)
    calls = []

    class RecordingModel:
        def invoke(self, messages):
            prompt = messages[-1].content
            source = prompt.split("Extracted source (JSON):\n", 1)[1].split("\n\nReturn the complete", 1)[0]
            calls.append((prompt, json.loads(source)))
            if len(calls) == 1:
                return AIMessage(content="<article><p>Missing title</p></article>")
            return AIMessage(content='<pretext><article><title>Surveying</title><p>Measure a slope</p></article></pretext>')

    monkeypatch.setattr(graph, "get_llm", lambda config: RecordingModel())
    download = convert_upload(f"Week 1.{fmt.upper()}", SOURCES[fmt](), "Keep the examples.", cfg)
    assert len(calls) == 2
    assert calls[0][1] == calls[1][1] and calls[0][1]["format"] == fmt
    for prompt, _ in calls:
        assert "Measure a slope" in prompt and "Keep the examples." in prompt
    assert "RETRY GUIDANCE" in calls[-1][0]
    assert download["status"] == "success" and download["mime_type"] == "application/xml"
    assert ElementTree.fromstring(download["data"]).findtext("article/title") == "Surveying"
    assert Path(download["output_path"]).read_bytes() == download["data"]


@pytest.mark.parametrize("fmt", SOURCES)
def test_cli_convert_accepts_new_formats(fmt, tmp_path, cfg):
    source = tmp_path / ("lesson." + fmt)
    source.write_bytes(SOURCES[fmt]())
    result = CliRunner().invoke(app, ["convert", str(source), "-o", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert ElementTree.parse(tmp_path / "lesson.xml").find("article/title") is not None


@pytest.mark.parametrize("fmt", SOURCES)
def test_rich_content_produces_located_review_without_model_call(fmt, tmp_path, cfg):
    if fmt == "docx":
        doc = Document()
        doc.add_picture(image_file())
        data, location = save(doc), "Document body"
    elif fmt == "pptx":
        deck = Presentation()
        deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_picture(image_file(), 0, 0)
        data, location = save(deck), "Slide 1"
    else:
        nb = json.loads(notebook_file())
        nb["cells"][1]["outputs"][1]["data"]["image/png"] = "BINARY_PAYLOAD"
        data, location = json.dumps(nb), "Cell 2, output 2"
    result = graph.convert_doc(data, None, f"visual.{fmt}", cfg, str(tmp_path))
    assert result["status"] == "review_required" and result["conversion_attempts"] == 0
    report = Path(result["output_path"]).read_text()
    assert location in report and f"EXTRACTED {fmt.upper()} SOURCE" in report
    assert "BINARY_PAYLOAD" not in report


@pytest.mark.parametrize("fmt", SOURCES)
def test_oversize_material_goes_to_review(fmt, tmp_path, cfg):
    result = graph.convert_doc(SOURCES[fmt](), None, f"lesson.{fmt}",
                               replace(cfg, max_document_model_chars=100), str(tmp_path))
    assert result["status"] == "review_required" and result["conversion_attempts"] == 0
    assert "input_too_large" in result["content_flags"]


@pytest.mark.parametrize(("name", "data"), [
    ("renamed.docx", slides_file()), ("renamed.pptx", word_file()),
    ("wrong.docx", b"%PDF-invalid"), ("invalid.ipynb", b"broken json"),
    ("old.ipynb", b'{"nbformat":3,"worksheets":[]}'),
    ("empty.ipynb", b'{"nbformat":4,"cells":[]}'),
    ("wrong-cell.ipynb", b'{"nbformat":4,"cells":[{"cell_type":"markdown","source":[5]}]}'),
    ("wrong-output.ipynb", b'{"nbformat":4,"cells":[{"cell_type":"code","source":"1","outputs":{}}]}'),
    ("empty.docx", save(Document())), ("empty.pptx", save(Presentation())),
])
def test_malformed_and_mismatched_inputs_fail_cleanly(name, data, tmp_path, cfg):
    result = graph.convert_doc(data, None, name, cfg, str(tmp_path))
    assert result["status"] == result["extraction_status"] == "failed"
    assert result["failure_reason"] and result["conversion_attempts"] == 0
    assert result["output_path"] is None and not list(tmp_path.iterdir())


def test_batch_continues_across_all_new_formats(tmp_path, cfg):
    src = tmp_path / "lessons"
    src.mkdir()
    for fmt, source in SOURCES.items():
        (src / ("lesson." + fmt)).write_bytes(source())
    (src / "broken.pptx").write_bytes(b"Invalid")
    output = tmp_path / "converted"
    result = CliRunner().invoke(app, ["batch", "-i", str(src), "-o", str(output), "-p", "*"])
    assert result.exit_code == 1 and "Successful: 3" in result.output
    assert len(list(output.rglob("lesson.xml"))) == 3


def test_slide_native_math_and_grouped_text():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    text = group.shapes.add_textbox(0, 0, Inches(3), Inches(1))
    text.text = "Ratio:"
    text.text_frame.paragraphs[0]._p.append(parse_xml(
        f'<a14:m xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" {nsdecls("m")}>'
        '<m:oMath><m:f><m:num><m:r><m:t>rise</m:t></m:r></m:num>'
        '<m:den><m:r><m:t>run</m:t></m:r></m:den></m:f></m:oMath></a14:m>'))
    model, warnings = extract_pptx(save(deck))
    assert warnings == []
    intro, formula = model["slides"][0]["blocks"][0]["paragraphs"][0]["content"]
    assert intro == "Ratio:"
    eq = ElementTree.fromstring(formula["xml"])
    assert eq.findtext(".//{*}num/{*}r/{*}t") == "rise"
    assert eq.findtext(".//{*}den/{*}r/{*}t") == "run"


@pytest.mark.parametrize("source, has_media", [
    ("![Graph][plot]\n\n[plot]: figures/slope.png", True),
    ("<img src='graph.png' alt='slope'>", True),
    ("Example syntax: `![alt](plot.png)`", False),
])
def test_notebook_markdown_media_detection(source, has_media):
    nb = json.loads(notebook_file())
    nb["cells"][0]["source"] = source
    _, warnings = extract_notebook(json.dumps(nb))
    assert bool(warnings) == has_media


def test_notebook_attachment_is_flagged_without_including_payload():
    nb = json.loads(notebook_file())
    nb["cells"][0]["attachments"] = {"x.png": {"image/png": "UNNEEDED_PAYLOAD"}}
    model, warnings = extract_notebook(json.dumps(nb))
    assert "Cell 1" in warnings[0]
    assert "UNNEEDED_PAYLOAD" not in json.dumps(model)


def test_oversized_office_package_is_rejected_before_parsing(tmp_path, cfg):
    stream = BytesIO()
    with ZipFile(stream, "w") as package:
        for n in range(4097):
            package.writestr(str(n), "")
    result = graph.convert_doc(stream.getvalue(), None, "lesson.pptx", cfg, str(tmp_path))
    assert result["status"] == "failed" and "4096" in result["failure_reason"]


def test_word_image_alt_text_and_location_reach_review_report(tmp_path, cfg):
    doc = Document()
    doc.add_heading("Shapes", 1)
    doc.add_picture(image_file())._inline.docPr.set("descr", "Three equal sectors of a disk")
    result = graph.convert_doc(save(doc), None, "geometry.docx", cfg, str(tmp_path))
    report = Path(result["output_path"]).read_text()
    assert result["status"] == "review_required"
    assert "Three equal sectors of a disk" in report and "block 2" in report


def test_browser_mixed_structured_batch(monkeypatch, tmp_path, cfg):
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(tmp_path)
    files = []
    for fmt, create in SOURCES.items():
        upload = BytesIO(create())
        upload.name = f"week-one.{fmt}"
        files.append(upload)
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: files)
    page = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=20)
    page.button[0].click().run(timeout=20)
    assert not page.exception and not page.error
    results = page.session_state["last_batch"]["results"]
    assert [r["name"] for r in results] == [upload.name for upload in files]
    assert len({r["artifact"]["output_path"] for r in results}) == 3
    assert len(page.get("download_button")) == 3
    for result in results:
        assert result["artifact"]["status"] == "success"


@pytest.mark.parametrize(("fmt", "expected_text"), [
    ("docx", "Measure twice"), ("pptx", "negative slopes"), ("ipynb", "Lab instructions")
])
def test_live_gemini_preserves_lesson_content(fmt, expected_text, tmp_path):
    """Opt-in provider integration; only these generated fixture files are sent."""
    if os.getenv("RUN_LIVE_GEMINI") != "1":
        pytest.skip("Set RUN_LIVE_GEMINI=1 to exercise configured Gemini with generated fixtures.")
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    config = Config.from_env()
    assert config.use_gemini and config.gemini_api_key, "Live checks require an enabled Gemini model and API key."
    result = graph.convert_doc(SOURCES[fmt](), None, f"surveying.{fmt}", config, str(tmp_path))
    assert result["status"] == "success", result["warnings"]
    article = ElementTree.parse(result["output_path"]).find("article")
    assert article is not None and expected_text in "".join(article.itertext())
    if fmt == "docx":
        assert article.find(".//tabular") is not None
        assert any(article.findall(".//" + tag) for tag in ("m", "me", "men", "md", "mdn"))
    elif fmt == "pptx":
        assert len(article.findall("section")) == 2
    else:
        assert any("print(" in "".join(block.itertext())
                   for tag in ("program", "pre", "cd") for block in article.iter(tag))
