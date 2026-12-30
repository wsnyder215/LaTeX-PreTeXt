"""Utilities for cleaning generated PreTeXt XML."""

from __future__ import annotations

import re
from xml.etree import ElementTree


XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
_NCNAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]*$")
_INVALID_NCNAME_CHAR_RE = re.compile(r"[^A-Za-z0-9._-]+")


def is_valid_xml_id(value: str) -> bool:
    """Return whether a generated ID is a conservative XML NCName."""
    return bool(_NCNAME_RE.fullmatch(value))


def normalize_xml_ids(xml_string: str) -> tuple[str, dict[str, str]]:
    """Normalize invalid ``xml:id`` values and their matching references."""
    parser = ElementTree.XMLParser(
        target=ElementTree.TreeBuilder(insert_comments=True, insert_pis=True)
    )
    root = ElementTree.fromstring(xml_string, parser=parser)
    used_ids = {
        value
        for elem in root.iter()
        if (value := elem.get(XML_ID)) and is_valid_xml_id(value)
    }
    replacements: dict[str, str] = {}

    for elem in root.iter():
        value = elem.get(XML_ID)
        if value is None or is_valid_xml_id(value):
            continue

        if value in replacements:
            # Keep ambiguous targets duplicated so validation can request repair.
            elem.set(XML_ID, replacements[value])
            continue

        candidate = _INVALID_NCNAME_CHAR_RE.sub("-", value).strip("-.")
        if not candidate or not re.match(r"^[A-Za-z_]", candidate):
            candidate = f"id-{candidate}" if candidate else "id"

        base = candidate
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base}-{suffix}"
            suffix += 1

        elem.set(XML_ID, candidate)
        used_ids.add(candidate)
        replacements[value] = candidate

    if not replacements:
        return xml_string, {}

    for elem in root.iter():
        for attr in ("ref", "first", "last"):
            reference = elem.get(attr)
            if reference in replacements:
                elem.set(attr, replacements[reference])
            elif reference:
                updated = re.sub(r"[^,\s]+", lambda m: replacements.get(m[0], m[0]), reference)
                elem.set(attr, updated)

    declaration = '<?xml version="1.0" encoding="UTF-8"?>\n'
    return declaration + ElementTree.tostring(root, encoding="unicode") + "\n", replacements
