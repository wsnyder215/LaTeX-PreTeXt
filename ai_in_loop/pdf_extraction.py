"""Narrow, layout-aware extraction for born-digital PDF documents."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any

import fitz


_LIGATURES = str.maketrans(
    {
        "\ufb00": "ff",
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\ufb03": "ffi",
        "\ufb04": "ffl",
    }
)


def _clean_text(text: str) -> str:
    text = text.translate(_LIGATURES)
    return unicodedata.normalize("NFC", re.sub(r"[ \t]+", " ", text)).strip()


def _line_from_raw(raw_line: dict[str, Any]) -> dict[str, Any] | None:
    spans = []
    for raw_span in raw_line.get("spans", []):
        text = unicodedata.normalize("NFC", raw_span.get("text", "").translate(_LIGATURES))
        if not text:
            continue
        font = raw_span.get("font", "")
        flags = int(raw_span.get("flags", 0))
        spans.append(
            {
                "text": text,
                "font": font,
                "size": round(float(raw_span.get("size", 0)), 2),
                "bold": "bold" in font.lower() or bool(flags & 16),
                "italic": "italic" in font.lower() or bool(flags & 2),
                "math": any(marker in font.upper() for marker in ("MATH", "CMMI", "CMSY")),
                "bbox": [round(float(value), 2) for value in raw_span.get("bbox", ())],
            }
        )

    if not spans:
        return None

    text = _clean_text("".join(span["text"] for span in spans))
    return {
        "text": text,
        "bbox": [round(float(value), 2) for value in raw_line.get("bbox", ())],
        "spans": spans,
    }


def _looks_like_two_columns(blocks: list[dict[str, Any]], page_width: float) -> bool:
    # MuPDF can group aligned lines from both columns in a single block.
    lines = [line for block in blocks for line in block["lines"] if line["text"]]
    left = [line for line in lines if line["bbox"][2] < page_width * 0.53]
    right = [line for line in lines if line["bbox"][0] > page_width * 0.47]
    for first in left:
        for second in right:
            _, y0, x1, y1 = first["bbox"]
            rx0, ry0, _, ry1 = second["bbox"]
            if rx0 - x1 > page_width * 0.025 and min(y1, ry1) - max(y0, ry0) > 5:
                return True
    return False


def _classify_blocks(
    blocks: list[dict[str, Any]], page_width: float, page_height: float
) -> None:
    sizes = [
        span["size"]
        for block in blocks
        for line in block["lines"]
        for span in line["spans"]
        if span["size"] > 0
    ]
    if not sizes:
        return
    body_size = Counter(round(size, 1) for size in sizes).most_common(1)[0][0]
    max_size = max(sizes, default=body_size)

    for block in blocks:
        block_sizes = [
            span["size"]
            for line in block["lines"]
            for span in line["spans"]
            if span["size"] > 0
        ]
        block_size = max(block_sizes, default=body_size)
        text = block["text"]
        width = block["bbox"][2] - block["bbox"][0]
        center = (block["bbox"][0] + block["bbox"][2]) / 2
        centered = abs(center - page_width / 2) < page_width * 0.08
        bold_ratio = sum(
            len(span["text"])
            for line in block["lines"]
            for span in line["spans"]
            if span["bold"]
        ) / max(len(text), 1)

        kind = "paragraph"
        if block["bbox"][1] > page_height * 0.8 and re.fullmatch(r"\d+", text):
            kind = "footer"
        elif block_size >= max_size * 0.95 and block_size > body_size * 1.1 and centered:
            kind = "title"
        elif centered and block_size > body_size * 1.1 and len(text) < 100:
            kind = "author"
        elif block_size >= body_size * 1.25 and bold_ratio > 0.5:
            kind = "heading"
        elif re.match(
            r"^(Theorem|Lemma|Proposition|Corollary|Definition|Example)"
            r"\s+\d+(?:\.\d+)*[.:]",
            text,
            re.IGNORECASE,
        ):
            kind = "theorem"
        elif re.match(r"^Proof[.:]?\s", text, re.IGNORECASE):
            kind = "proof"
        elif (
            len(block["lines"]) > 1
            and "=" not in block["lines"][0]["text"]
            and any(
                "=" in line["text"] for line in block["lines"][1:]
            )
        ):
            kind = "mixed_math"
        elif centered and len(text) < 160 and "=" in text:
            kind = "display_math"

        block["kind"] = kind
        block["font_size"] = round(block_size, 2)


def extract_pdf_document(data: bytes) -> tuple[dict[str, Any], list[str]]:
    """Extract a simple digital PDF into a JSON-serializable document model."""
    warnings: list[str] = []
    document = fitz.open(stream=data, filetype="pdf")
    try:
        if document.needs_pass:
            raise ValueError("Open the PDF with its password and export an unlocked copy.")
        if document.page_count == 0:
            raise ValueError("PDF contains no pages")

        pages = []
        total_text = 0
        total_images = 0
        complex_layout = False
        has_drawings = False

        for page_number, page in enumerate(document, start=1):
            raw = page.get_text("dict", sort=True, flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
            blocks = []
            for raw_block in raw.get("blocks", []):
                if raw_block.get("type") != 0:
                    continue
                lines = [
                    line
                    for raw_line in raw_block.get("lines", [])
                    if (line := _line_from_raw(raw_line)) is not None
                ]
                text = _clean_text(" ".join(line["text"] for line in lines))
                if not text:
                    continue
                blocks.append(
                    {
                        "text": text,
                        "bbox": [
                            round(float(value), 2)
                            for value in raw_block.get("bbox", ())
                        ],
                        "lines": lines,
                    }
                )

            width = float(page.rect.width)
            height = float(page.rect.height)
            _classify_blocks(blocks, width, height)
            image_count = len(page.get_image_info())
            has_drawings = has_drawings or bool(page.get_drawings())
            total_images += image_count
            total_text += sum(len(block["text"]) for block in blocks if block["kind"] != "footer")
            complex_layout = complex_layout or _looks_like_two_columns(blocks, width)
            pages.append(
                {
                    "number": page_number,
                    "width": round(width, 2),
                    "height": round(height, 2),
                    "image_count": image_count,
                    "blocks": [
                        block for block in blocks if block["kind"] != "footer"
                    ],
                }
            )

        if not total_text:
            warnings.append(
                "No selectable body text was found. For a scan, use the editable source or run OCR and check the text."
            )
        if total_images:
            warnings.append(
                "pdf_extractor: embedded images are not supported by the initial PDF branch"
            )
        if has_drawings:
            warnings.append("The PDF contains vector graphics or drawing commands that text extraction cannot preserve.")
        if complex_layout:
            warnings.append(
                "pdf_extractor: possible multi-column layout detected"
            )

        metadata = {
            key: value
            for key, value in document.metadata.items()
            if value and key in {"title", "author", "subject", "keywords", "creator", "producer"}
        }
        return (
            {
                "format": "pdf",
                "page_count": document.page_count,
                "metadata": metadata,
                "pages": pages,
                "capabilities": {
                    "embedded_text": bool(total_text),
                    "simple_layout": not complex_layout,
                    "has_images": total_images > 0,
                    "has_drawings": has_drawings,
                    "ocr_used": False,
                },
            },
            warnings,
        )
    finally:
        document.close()


def flatten_pdf_text(document_model: dict[str, Any]) -> str:
    """Create readable page-delimited text for diagnostics and review."""
    page_text = []
    for page in document_model.get("pages", []):
        blocks = "\n".join(block["text"] for block in page.get("blocks", []))
        page_text.append(f"--- Page {page['number']} ---\n{blocks}")
    return "\n\n".join(page_text)
