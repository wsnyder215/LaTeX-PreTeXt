"""Extract Office Open XML content in document, shape-tree, and slide order."""

from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.ns import qn
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

MATH = "http://schemas.openxmlformats.org/officeDocument/2006/math"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _package(data: bytes) -> BytesIO:
    if not isinstance(data, bytes):
        raise ValueError("Office documents must be uploaded as binary files.")
    stream = BytesIO(data)
    with ZipFile(stream) as package:
        files = package.infolist()
        if len(files) > 4096 or sum(part.file_size for part in files) > 64 * 1024**2:
            raise ValueError("Office package exceeds 4096 parts or 64 MiB when unpacked. Split the document.")
        if any(part.flag_bits & 1 for part in files):
            raise ValueError("Save an unencrypted copy of this Office document.")
        if len({part.filename for part in files}) != len(files):
            raise ValueError("Office package contains duplicate parts.")
    stream.seek(0)
    return stream


def _tag(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _math(el):
    # Keep the equation tree (e.g. fraction numerator/denominator), not just its glyphs.
    math = deepcopy(el)
    etree.cleanup_namespaces(math)
    return {"kind": "office_math", "xml": etree.tostring(math, encoding="unicode")}


def _desc(el):
    return [node.get("descr") or node.get("title") for node in el.iter()
            if _tag(node) in ("docPr", "cNvPr") and (node.get("descr") or node.get("title"))]


def _word_inline(el, part, warnings, location):
    tag = _tag(el)
    if tag == "oMathPara":
        return [{"kind": "display_math", "equations": [_math(eq) for eq in el.iter(f"{{{MATH}}}oMath")]}]
    if tag == "oMath":
        return [_math(el)]
    if tag == "t":
        return [el.text or ""]
    if tag in ("br", "cr", "tab", "noBreakHyphen", "softHyphen"):
        return [{"br": "\n", "cr": "\n", "tab": "\t", "noBreakHyphen": "‑", "softHyphen": "\u00ad"}[tag]]
    if tag in ("drawing", "object", "pict", "AlternateContent", "sym"):
        warnings.append(f"{location} contains a {tag}. Check the original Word file.")
        return [{"kind": tag, "description": _desc(el)}]
    if tag in ("footnoteReference", "endnoteReference", "bookmarkStart"):
        return [{"kind": tag, "target": el.get(qn("w:name")) or el.get(qn("w:id"))}]
    if tag in ("rPr", "pPr", "del", "moveFrom", "sdtPr"):
        return []
    children = [item for child in el for item in _word_inline(child, part, warnings, location)]
    if tag == "hyperlink":
        rid = el.get(qn("r:id"))
        target = part.rels[rid].target_ref if rid else ""
        anchor = el.get(qn("w:anchor"))
        if anchor:
            target += "#" + anchor
        return [{"kind": "link", "target": target, "content": children}]
    if tag == "r" and children:
        props = el.find(qn("w:rPr"))
        if props is not None:
            styles = {}
            for prop in props:
                name = _tag(prop)
                val = prop.get(qn("w:val"), "true")
                if name in ("b", "i", "u", "vertAlign", "rStyle", "strike") and val not in ("false", "0", "none"):
                    styles[name] = val
            if styles:
                return [{"style": styles, "content": children}]
    return children


def _word_format(properties, block):
    if properties is not None:
        for name in ("outlineLvl", "numId", "ilvl"):
            value = properties.find(".//" + qn("w:" + name))
            if value is not None:
                block.setdefault(name, value.get(qn("w:val")))


def _word_blocks(container, doc, part, warnings, location):
    blocks = []
    for pos, el in enumerate(container, 1):
        tag = _tag(el)
        if tag == "p":
            content = _word_inline(el, part, warnings, f"{location}, block {pos}")
            if not any(not isinstance(item, str) or item.strip() for item in content):
                continue
            block = {"kind": "paragraph", "content": content}
            props = el.find(qn("w:pPr"))
            if props is not None:
                _word_format(props, block)
                style_id = props.find(qn("w:pStyle"))
                if style_id is not None:
                    style = doc.styles.get_by_id(style_id.get(qn("w:val")), WD_STYLE_TYPE.PARAGRAPH)
                    block["style"] = style.name
                    visited = set()
                    while style is not None and style.style_id not in visited:
                        visited.add(style.style_id)
                        _word_format(style.element.find(qn("w:pPr")), block)
                        style = style.base_style
            blocks.append(block)
        elif tag == "tbl":
            table_location = f"{location}, table at block {pos}"
            if any(_tag(child) in ("sdt", "gridBefore", "gridAfter") for child in el.iter()):
                warnings.append(f"{table_location} has wrapped or offset cells. Review its layout.")
            rows = []
            header_rows = []
            for row in el.findall(qn("w:tr")):
                cells = []
                header = row.find(qn("w:trPr") + "/" + qn("w:tblHeader"))
                if header is not None and header.get(qn("w:val")) not in ("0", "false", "off"):
                    header_rows.append(len(rows) + 1)
                for cell in row.findall(qn("w:tc")):
                    cell_location = f"{table_location}, row {len(rows) + 1}, cell {len(cells) + 1}"
                    value = {"blocks": _word_blocks(cell, doc, part, warnings, cell_location)}
                    for name in ("gridSpan", "vMerge"):
                        span = cell.find(qn("w:tcPr") + "/" + qn("w:" + name))
                        if span is not None:
                            value[name] = span.get(qn("w:val"), "continue")
                    cells.append(value)
                rows.append(cells)
            blocks.append({"kind": "table", "rows": rows, "header_rows": header_rows})
        elif tag in ("oMath", "oMathPara"):
            blocks.extend(_word_inline(el, part, warnings, location))
        elif tag in ("sdt", "sdtContent", "ins", "moveTo", "customXml"):
            blocks.extend(_word_blocks(el, doc, part, warnings, location))
        elif tag not in ("", "sectPr", "tcPr", "sdtPr", "bookmarkStart", "bookmarkEnd", "del", "moveFrom"):
            warnings.append(f"{location} contains an unsupported Word element ({tag}).")
    return blocks


def _used_list_ids(blocks):
    for block in blocks:
        if "numId" in block and block["numId"] != "0":
            yield block["numId"]
        for row in block.get("rows", []):
            for cell in row:
                yield from _used_list_ids(cell["blocks"])


def _numbering(root, used_ids):
    abstracts = {el.get(qn("w:abstractNumId")): el for el in root.findall(qn("w:abstractNum"))}
    numbered = {}
    for num in root.findall(qn("w:num")):
        key = num.get(qn("w:numId"))
        if key not in used_ids:
            continue
        abstract = abstracts[num.find(qn("w:abstractNumId")).get(qn("w:val"))]
        levels = {}
        levels_with_overrides = abstract.findall(qn("w:lvl")) + num.findall(qn("w:lvlOverride") + "/" + qn("w:lvl"))
        for level in levels_with_overrides:
            details = {}
            for name in ("numFmt", "lvlText", "start"):
                prop = level.find(qn("w:" + name))
                if prop is not None:
                    details[name] = prop.get(qn("w:val"))
            levels[level.get(qn("w:ilvl"))] = details
        for override in num.findall(qn("w:lvlOverride")):
            start = override.find(qn("w:startOverride"))
            if start is not None:
                levels.setdefault(override.get(qn("w:ilvl")), {})["start"] = start.get(qn("w:val"))
        numbered[key] = levels
    return numbered


def extract_docx(data: bytes) -> tuple[dict, list[str]]:
    doc = Document(_package(data))
    warnings = []
    body = doc.element.body
    model = {"format": "docx", "title": doc.core_properties.title,
             "blocks": _word_blocks(body, doc, doc.part, warnings, "Document body")}
    # Notes are separate package parts; their IDs reference inline note markers.
    for rel in doc.part.rels.values():
        role = rel.reltype.rsplit("/", 1)[-1]
        if role not in ("footnotes", "endnotes", "header", "footer", "comments") or rel.is_external:
            continue
        part = rel.target_part
        root = etree.fromstring(part.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))
        if role in ("footnotes", "endnotes"):
            notes = {}
            for note in root:
                if note.get(qn("w:type"), "normal") == "normal":
                    key = note.get(qn("w:id"))
                    notes[key] = _word_blocks(note, doc, part, warnings, f"{role} {key}")
            model[role] = notes
        elif any(_tag(node) in ("t", "drawing", "pict", "oMath") for node in root.iter()):
            warnings.append(f"The Word file contains {role} content outside the document body. Check it in the original.")
    # Explicit numbering and inherited style numbering may occur in body or notes.
    used_ids = set(_used_list_ids(model["blocks"]))
    for role in ("footnotes", "endnotes"):
        for blocks in model.get(role, {}).values():
            used_ids.update(_used_list_ids(blocks))
    if used_ids:
        model["numbering"] = _numbering(doc.part.numbering_part.element, used_ids)
    if any(_tag(el) in ("ins", "del", "moveFrom", "moveTo") for el in body.iter()):
        warnings.append("The Word file contains tracked edits. Accept or reject them and upload the saved file.")
    if not model["blocks"] and not warnings:
        raise ValueError("The Word document has no body content.")
    return model, list(dict.fromkeys(warnings))


def _slide_paragraphs(frame, part, warnings, location):
    paragraphs = []
    for para in frame.paragraphs:
        block = {"level": para.level, "content": []}
        for el in para._p:
            tag = _tag(el)
            if tag == "pPr":
                for prop in el:
                    if _tag(prop) in ("buAutoNum", "buChar", "buNone"):
                        block["bullet"] = {"kind": _tag(prop), **prop.attrib}
            elif tag == "br":
                block["content"].append("\n")
            elif tag in ("r", "fld"):
                text = "".join(node.text or "" for node in el if _tag(node) == "t")
                props = next((child for child in el if _tag(child) == "rPr"), None)
                style = {}
                if props is not None:
                    style = {key: props.get(key) for key in ("b", "i", "baseline", "u") if props.get(key)}
                    for link in props:
                        if _tag(link) == "hlinkClick" and (rid := link.get(f"{{{REL}}}id")):
                            style["link"] = part.rels[rid].target_ref
                block["content"].append({"text": text, **style} if style else text)
            elif tag != "endParaRPr":
                equations = list(el.iter(f"{{{MATH}}}oMath"))
                if equations:
                    block["content"].extend(_math(eq) for eq in equations)
                else:
                    warnings.append(f"{location} contains unsupported slide text ({tag}).")
        if block["content"]:
            paragraphs.append(block)
    return paragraphs


def _slide_shapes(shapes, part, title_id, warnings, location):
    blocks = []
    for shape in shapes:
        label = f"{location}, {shape.name}"
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            blocks.extend(_slide_shapes(shape.shapes, part, title_id, warnings, label))
        elif shape.has_table:
            rows = []
            for row in shape.table.rows:
                cells = []
                for cell in row.cells:
                    if cell.is_spanned:
                        continue
                    cells.append({"paragraphs": _slide_paragraphs(cell.text_frame, part, warnings, label),
                                  "colspan": cell.span_width, "rowspan": cell.span_height})
                rows.append(cells)
            blocks.append({"kind": "table", "rows": rows, "first_row_style": shape.table.first_row,
                           "first_col_style": shape.table.first_col})
        elif shape.has_text_frame:
            paragraphs = _slide_paragraphs(shape.text_frame, part, warnings, label)
            if paragraphs:
                block = {"kind": "title" if shape.shape_id == title_id else "text",
                         "paragraphs": paragraphs}
                if shape.is_placeholder:
                    block["placeholder"] = shape.placeholder_format.type.name
                blocks.append(block)
            if not shape.is_placeholder and shape.shape_type != MSO_SHAPE_TYPE.TEXT_BOX:
                warnings.append(f"{label} is a drawing. Check its visual meaning and reading order.")
        else:
            kind = shape.shape_type.name.lower() if shape.shape_type is not None else "unrecognized"
            warnings.append(f"{label} contains {kind} content. Check it in the original presentation.")
            blocks.append({"kind": "visual", "name": shape.name, "description": _desc(shape.element)})
    return blocks


def extract_pptx(data: bytes) -> tuple[dict, list[str]]:
    deck = Presentation(_package(data))
    warnings = []
    slides = []
    checked_templates = set()
    for number, slide in enumerate(deck.slides, 1):
        location = f"Slide {number}"
        title = slide.shapes.title
        title_id = title.shape_id if title is not None else None
        blocks = _slide_shapes(slide.shapes, slide.part, title_id, warnings, location)
        entry = {"number": number, "blocks": blocks}
        if slide.element.get("show") in ("0", "false"):
            entry["hidden"] = True
            warnings.append(f"{location} is hidden. Check whether to share it with students.")
        if slide.has_notes_slide:
            notes = slide.notes_slide
            if notes.notes_text_frame is not None:
                entry["speaker_notes"] = _slide_paragraphs(notes.notes_text_frame, notes.part, warnings, location + " notes")
            if any(not shape.is_placeholder for shape in notes.shapes):
                warnings.append(f"{location} has extra shapes on its notes page.")
        for template in (slide.slide_layout, slide.slide_layout.slide_master):
            key = template.part.partname
            if key in checked_templates:
                continue
            checked_templates.add(key)
            if (any(not shape.is_placeholder for shape in template.shapes)
                    or next(template.element.iter("{*}blip"), None) is not None):
                warnings.append(f"{location} uses a layout or master with additional artwork or text ({key}).")
        # Some presentation elements live outside the exposed shape collection.
        for name, label in (("AlternateContent", "alternative Office content"), ("blip", "an image"),
                            ("timing", "animation"), ("cxnSp", "a diagram connector")):
            if next(slide.element.iter("{*}" + name), None) is not None:
                warnings.append(f"{location} contains {label}. Check it in the original presentation.")
                break
        slides.append(entry)
    if not any(s["blocks"] or s.get("speaker_notes") for s in slides) and not warnings:
        raise ValueError("The presentation contains no slide content.")
    return {"format": "pptx", "title": deck.core_properties.title, "slides": slides}, warnings
