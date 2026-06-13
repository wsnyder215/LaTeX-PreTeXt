"""Render a generated PreTeXt XML file through the local PreTeXt CLI."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree


REPO_ROOT = Path(__file__).resolve().parents[1]
RENDER_DIR = REPO_ROOT / "render"
PREVIEW_FILE = RENDER_DIR / "preview.ptx"
PRETEXT = REPO_ROOT / ".venv" / "bin" / "pretext"


def build_preview(source: Path) -> None:
    xml = source.read_text(encoding="utf-8")
    root = ElementTree.fromstring(xml)
    root_name = root.tag.rsplit("}", 1)[-1]

    if root_name == "pretext":
        preview = xml
    elif root_name in {"article", "book", "letter", "memo", "slideshow"}:
        declaration_end = xml.find("?>")
        body = xml[declaration_end + 2 :] if declaration_end >= 0 else xml
        preview = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<pretext xml:lang="en-US">\n'
            f"{body.strip()}\n"
            "</pretext>\n"
        )
    else:
        raise ValueError(
            f"Cannot render <{root_name}> as a complete PreTeXt document."
        )

    PREVIEW_FILE.write_text(preview, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render generated PreTeXt XML as HTML or PDF."
    )
    parser.add_argument("source", type=Path, help="Generated PreTeXt XML file")
    parser.add_argument(
        "--format",
        choices=("html", "pdf"),
        default="html",
        help="Output format (default: html)",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Clean the target output directory before building",
    )
    args = parser.parse_args()

    source = args.source.resolve()
    if not source.is_file():
        parser.error(f"file not found: {args.source}")
    if not PRETEXT.is_file():
        parser.error("PreTeXt is not installed in .venv")

    try:
        build_preview(source)
    except (OSError, ElementTree.ParseError, ValueError) as exc:
        print(f"Unable to prepare {source}: {exc}", file=sys.stderr)
        return 1

    target = "web" if args.format == "html" else "print"
    command = [str(PRETEXT), "build", target]
    if args.clean:
        command.append("--clean")

    result = subprocess.run(command, cwd=RENDER_DIR, check=False)
    if result.returncode == 0:
        output = RENDER_DIR / "build" / args.format
        print(f"Rendered {source} to {output}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
