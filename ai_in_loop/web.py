"""Helpers used by the Streamlit interface."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict
from uuid import uuid4

from .config import Config
from .graph import convert_doc


SUPPORTED_UPLOAD_TYPES = ("tex", "pdf", "docx", "pptx", "ipynb")


class ConversionArtifact(TypedDict):
    """A completed conversion and the bytes needed for browser download."""

    input_name: str
    output_name: str
    output_path: str
    data: bytes
    mime_type: str
    status: str
    review_required: bool
    warnings: list[str]
    content_flags: list[str]


def convert_upload(
    filename: str,
    data: bytes,
    extra_instructions: str | None,
    cfg: Config,
) -> ConversionArtifact:
    """Convert one uploaded file and load its saved artifact for download."""
    safe_name = Path(filename.replace("\\", "/")).name
    suffix = Path(safe_name).suffix.lower()
    if suffix.lstrip(".") not in SUPPORTED_UPLOAD_TYPES:
        raise ValueError("Supported uploads: " + ", ".join("." + ext for ext in SUPPORTED_UPLOAD_TYPES))
    if not data:
        raise ValueError(f"{safe_name} is empty.")

    result = convert_doc(
        doc=data,
        extra_instructions=extra_instructions or None,
        doc_name=safe_name,
        cfg=cfg,
        output_dir=str(Path("outputs") / uuid4().hex),
    )

    status = result.get("status", "failed")
    output = result.get("output_path") or result.get("output")
    if not output:
        detail = (
            result.get("failure_reason")
            or (result.get("warnings", [])[-1] if result.get("warnings") else None)
            or "The workflow produced no output."
        )
        raise RuntimeError(detail)

    output_path = Path(output)
    if not output_path.is_file():
        raise RuntimeError(f"The workflow reported {output}, but the file was not found.")

    review_required = status == "review_required"
    return {
        "input_name": safe_name,
        "output_name": output_path.name,
        "output_path": str(output_path),
        "data": output_path.read_bytes(),
        "mime_type": "text/plain" if review_required else "application/xml",
        "status": status,
        "review_required": review_required,
        "warnings": list(result.get("warnings", [])),
        "content_flags": list(result.get("content_flags", [])),
    }
