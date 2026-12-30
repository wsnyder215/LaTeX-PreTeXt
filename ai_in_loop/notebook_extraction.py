"""Read saved Jupyter v4 cells and outputs without starting a kernel."""

import json
import re

from markdown_it import MarkdownIt


def _text(value, location: str) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(line, str) for line in value):
        return "".join(value)
    raise ValueError(f"{location} must contain text or a list of text lines.")


def _has_visual(markdown: str) -> bool:
    tokens = MarkdownIt().parse(markdown)
    for token in tokens:
        for item in [token, *(token.children or [])]:
            if item.type == "image":
                return True
            if item.type.startswith("html") and re.search(
                r"<(?:img|svg|canvas|script|iframe|video|audio|object|embed)\b", item.content, re.I
            ):
                return True
    return False


def _output(output, location: str, warnings: list[str]) -> dict:
    if not isinstance(output, dict):
        raise ValueError(f"{location} must be an output object.")
    kind = output.get("output_type")
    if not isinstance(kind, str):
        raise ValueError(f"{location} is missing its output type.")
    if kind == "stream":
        if output.get("name") not in ("stdout", "stderr"):
            raise ValueError(f"{location} has an invalid stream name.")
        return {"kind": kind, "name": output["name"], "text": _text(output["text"], location)}
    if kind == "error":
        if not all(isinstance(output.get(key), str) for key in ("ename", "evalue")):
            raise ValueError(f"Invalid error name or message in {location}.")
        trace = output.get("traceback", [])
        if not isinstance(trace, list) or not all(isinstance(line, str) for line in trace):
            raise ValueError(f"Invalid traceback in {location}.")
        return {"kind": kind, "name": output["ename"], "message": output["evalue"],
                "traceback": re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(trace))}
    if kind not in ("display_data", "execute_result"):
        warnings.append(f"{location} uses an unsupported output type ({kind}).")
        return {"kind": kind}

    bundle = output.get("data")
    if not isinstance(bundle, dict) or not bundle:
        raise ValueError(f"{location} has no MIME data.")
    saved = {"kind": kind}
    if kind == "execute_result":
        saved["execution_count"] = output.get("execution_count")
    supported = ("text/latex", "text/markdown", "text/plain")
    for mime in supported:
        if mime in bundle:
            saved[mime] = _text(bundle[mime], location)
    other = sorted(set(bundle) - set(supported))
    if other:
        warnings.append(f"{location} contains rich output ({', '.join(other)}). Check it in the original notebook.")
    if "text/markdown" in saved and _has_visual(saved["text/markdown"]):
        warnings.append(f"{location} contains a Markdown image or embedded media.")
    return saved


def extract_notebook(data: bytes | str) -> tuple[dict, list[str]]:
    notebook = json.loads(data)
    if not isinstance(notebook, dict) or notebook.get("nbformat") != 4:
        raise ValueError("Open the notebook in Jupyter and save it in notebook format 4.")
    cells = notebook.get("cells")
    if not isinstance(cells, list) or not cells:
        raise ValueError("The notebook must contain a non-empty list of cells.")
    metadata = notebook.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("Notebook metadata must be an object.")
    language = metadata.get("language_info", {}).get("name") or metadata.get("kernelspec", {}).get("language")
    model = {"format": "ipynb", "language": language, "cells": []}
    if metadata.get("title"):
        model["title"] = metadata["title"]
    warnings = []
    has_content = False
    for number, cell in enumerate(cells, 1):
        location = f"Cell {number}"
        if not isinstance(cell, dict):
            raise ValueError(f"{location} must be a cell object.")
        if not isinstance(cell.get("metadata", {}), dict):
            raise ValueError(f"{location} metadata must be an object.")
        kind = cell.get("cell_type")
        if kind not in ("markdown", "code", "raw"):
            raise ValueError(f"{location} has an unknown cell type ({kind}).")
        source = _text(cell.get("source"), location)
        block = {"number": number, "kind": kind, "source": source}
        has_content |= bool(source.strip())
        if cell.get("attachments"):
            warnings.append(f"{location} has attached media. Review it in the original notebook.")
        if kind == "markdown" and _has_visual(source):
            warnings.append(f"{location} references an image or embedded media.")
        if kind == "raw":
            block["format"] = cell.get("metadata", {}).get("format", "text/plain")
            if block["format"] not in ("text/plain", "text/latex"):
                warnings.append(f"{location} contains raw {block['format']} material.")
        if kind == "code":
            block["execution_count"] = cell.get("execution_count")
            outputs = cell.get("outputs")
            if not isinstance(outputs, list):
                raise ValueError(f"{location} must have a list of saved outputs.")
            block["outputs"] = [_output(out, f"{location}, output {n}", warnings)
                                for n, out in enumerate(outputs, 1)]
            has_content |= bool(outputs)
        model["cells"].append(block)
    if not has_content and not warnings:
        raise ValueError("The notebook has no cell content or saved outputs.")
    return model, warnings
