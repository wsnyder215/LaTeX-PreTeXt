"""Streamlit interface for the document-to-PreTeXt workflow."""

from __future__ import annotations

import streamlit as st
from dotenv import load_dotenv

from ai_in_loop.config import Config
from ai_in_loop.web import SUPPORTED_UPLOAD_TYPES, convert_upload

load_dotenv()
st.set_page_config(page_title="Convert teaching materials to PreTeXt")
st.title("Convert teaching materials to PreTeXt")
st.write(
    "Upload a Word document, PowerPoint deck, Jupyter notebook, single-file LaTeX document, or text PDF. "
    "Slide speaker notes and saved notebook outputs are included."
)

cfg = Config.from_env()
demo = not (cfg.use_gemini and cfg.gemini_api_key)
if demo:
    st.info(
        "Demo mode produces the same sample XML for each eligible file. "
        "To convert your own content, set USE_GEMINI=1 and GEMINI_API_KEY in .env "
        "and restart the app."
    )
else:
    st.caption(f"Conversion sends extracted content and your guidance to Google Gemini ({cfg.gemini_model}).")

uploaded_files = st.file_uploader(
    "Choose files (.docx, .pptx, .ipynb, .tex, .pdf)",
    type=list(SUPPORTED_UPLOAD_TYPES),
    accept_multiple_files=True,
    help="For a multi-file LaTeX project, combine the chapters first. "
         "For scans or illustrated PDFs, use the original LaTeX source when available.",
)
with st.expander("Add conversion guidance (optional)"):
    guidance = st.text_area(
        "What should the converter pay particular attention to?",
        placeholder="For example, preserve exercise numbers and theorem labels.",
    )

if st.button("Run demo" if demo else "Convert files", type="primary", disabled=not uploaded_files):
    results = []
    progress = st.progress(0, text="Starting…")
    for index, upload in enumerate(uploaded_files):
        progress.progress(
            index / len(uploaded_files),
            text=f"Processing {index + 1} of {len(uploaded_files)} · {upload.name}",
        )
        try:
            artifact = convert_upload(upload.name, upload.getvalue(), guidance.strip() or None, cfg)
            results.append({"name": artifact["input_name"], "artifact": artifact})
        except Exception as exc:
            results.append({"name": upload.name, "error": str(exc)})
    progress.empty()
    st.session_state.last_batch = {"demo": demo, "results": results}

batch = st.session_state.get("last_batch")
if batch:
    st.header("Latest results")
    results = batch["results"]
    failed = sum("error" in result for result in results)
    review = sum(result["artifact"]["review_required"] for result in results if "artifact" in result)
    ready = len(results) - failed - review
    ready_label = "demo samples" if batch["demo"] else "converted"
    st.write(f"{ready} {ready_label} · {review} need review · {failed} failed")
    if ready and not batch["demo"]:
        st.write("Before sharing with students, compare headings, math, and reading order with the original.")

    for index, result in enumerate(results):
        with st.container(border=True):
            st.text(result["name"])
            if "error" in result:
                st.error(result["error"])
                continue

            artifact = result["artifact"]
            if artifact["review_required"]:
                st.warning("Manual review needed. The report gives the reasons and includes source context.")
                label = "Download review report"
            elif batch["demo"]:
                label = "Download demo XML"
            else:
                label = "Download PreTeXt XML"

            flags = [flag.replace("_", " ") for flag in artifact["content_flags"]]
            if flags and not artifact["review_required"]:
                st.write("Check " + ", ".join(flags) + ".")
            if artifact["review_required"] and not artifact["warnings"]:
                st.write(", ".join(flags))
            if artifact["warnings"]:
                with st.expander("Conversion notes", expanded=artifact["review_required"]):
                    for warning in artifact["warnings"]:
                        st.text(warning)
            st.download_button(
                f"{label} · {artifact['output_name']}",
                data=artifact["data"],
                file_name=artifact["output_name"],
                mime=artifact["mime_type"],
                key=f"download-{index}",
            )
