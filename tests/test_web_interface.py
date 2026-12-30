from io import BytesIO
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest


def test_mixed_batch_keeps_distinct_results_across_reruns(tmp_path, monkeypatch):
    app_file = Path(__file__).resolve().parents[1] / "app.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USE_GEMINI", "0")
    # Inject at the uploader boundary to also exercise older Streamlit releases
    # whose AppTest cannot set a file uploader value.
    files = []

    def uploader(*args, **kwargs):
        assert set(kwargs["type"]) == {"tex", "pdf", "pptx", "docx", "ipynb"}
        return files

    monkeypatch.setattr(st, "file_uploader", uploader)
    page = AppTest.from_file(str(app_file)).run(timeout=15)
    assert page.button[0].disabled
    for name, data in [
        ("quiz.tex", br"\documentclass{article}\begin{document}Quiz\end{document}"),
        ("book.tex", br"\input{lesson}"),
        ("broken.pdf", b"%PDF-broken"),
    ]:
        upload = BytesIO(data)
        upload.name = name
        files.append(upload)
    page.run()
    page.button[0].click().run(timeout=15)

    for _ in range(2):
        assert not page.exception
        assert len(page.error) == 1
        downloads = page.get("download_button")
        assert [item.proto.label for item in downloads] == [
            "Download demo XML · quiz.xml", "Download review report · book.review.txt"
        ]
        page.text_area[0].set_value("Keep exercise numbers.").run()
