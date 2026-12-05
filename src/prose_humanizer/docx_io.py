"""Pure-stdlib OOXML (.docx) reader, structural lock digester, and formatting-preserving patcher.

Uses only Python's standard library (`zipfile` + `xml.etree.ElementTree`), requiring zero
third-party `python-docx` dependency while preserving paragraph styles, run formatting,
tables (`<w:tbl>`), and OMML math (`<m:oMath>` / `<m:oMathPara>`) verbatim.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from prose_humanizer.io_utils import atomic_write_bytes, sha256_text

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
W15_NS = "http://schemas.microsoft.com/office/word/2012/wordml"

_NAMESPACES = {
    "w": W_NS,
    "m": M_NS,
    "r": R_NS,
    "wp": WP_NS,
    "a": A_NS,
    "mc": MC_NS,
    "w14": W14_NS,
    "w15": W15_NS,
}
for _prefix, _uri in _NAMESPACES.items():
    ET.register_namespace(_prefix, _uri)


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _m(tag: str) -> str:
    return f"{{{M_NS}}}{tag}"


def _xml(tag: str) -> str:
    return f"{{{XML_NS}}}{tag}"


def _extract_paragraph_text(p_elem: ET.Element) -> tuple[str, bool]:
    """Extract paragraph text and flag whether it contains inline OMML math."""
    parts: list[str] = []
    has_omath = False

    def _walk(node: ET.Element) -> None:
        nonlocal has_omath
        tag = node.tag
        if tag in (_m("oMath"), _m("oMathPara")):
            has_omath = True
            math_texts = [t.text for t in node.iter(_m("t")) if t.text]
            if math_texts:
                parts.append("$" + "".join(math_texts) + "$")
            return
        if tag == _w("t"):
            if node.text:
                parts.append(node.text)
            return
        if tag == _w("tab"):
            parts.append("\t")
            return
        if tag in (_w("br"), _w("cr")):
            parts.append("\n")
            return
        if tag in (_w("del"), _w("instrText")):
            return
        for child in node:
            _walk(child)

    _walk(p_elem)
    return "".join(parts), has_omath


def _paragraph_style(p_elem: ET.Element) -> str:
    ppr = p_elem.find(_w("pPr"))
    if ppr is None:
        return ""
    pstyle = ppr.find(_w("pStyle"))
    if pstyle is None:
        return ""
    return pstyle.attrib.get(_w("val"), "")


def _is_heading_style(style_name: str) -> bool:
    low = style_name.lower()
    return low.startswith("heading") or low in {"title", "subtitle"}


def read_docx_structure(docx_path: str | Path) -> dict[str, Any]:
    """Read body prose paragraphs plus SHA-256 digests of immutable tables and OMML equations."""
    p = Path(docx_path)
    with zipfile.ZipFile(p, "r") as zf:
        doc_xml = zf.read("word/document.xml")

    root = ET.fromstring(doc_xml)
    body = root.find(_w("body"))
    if body is None:
        return {
            "path": str(p),
            "paragraphs": [],
            "table_digests": [],
            "omath_digests": [],
        }

    paragraphs: list[dict[str, Any]] = []
    table_digests: list[dict[str, Any]] = []
    omath_digests: list[dict[str, Any]] = []

    p_idx = 0
    t_idx = 0
    m_idx = 0
    for child in list(body):
        if child.tag == _w("p"):
            text, has_omath = _extract_paragraph_text(child)
            style = _paragraph_style(child)
            is_heading = _is_heading_style(style)
            for om in child.iter(_m("oMath")):
                m_idx += 1
                omath_digests.append({
                    "index": m_idx,
                    "sha256": sha256_text(ET.tostring(om, encoding="unicode")),
                })
            paragraphs.append({
                "para_index": p_idx,
                "style": style,
                "is_heading": is_heading,
                "has_omath": has_omath,
                "text": text,
                "sha256": sha256_text(text),
            })
            p_idx += 1
        elif child.tag == _w("tbl"):
            t_idx += 1
            table_digests.append({
                "index": t_idx,
                "sha256": sha256_text(ET.tostring(child, encoding="unicode")),
            })
        elif child.tag in (_m("oMathPara"), _m("oMath")):
            m_idx += 1
            omath_digests.append({
                "index": m_idx,
                "sha256": sha256_text(ET.tostring(child, encoding="unicode")),
            })

    return {
        "path": str(p),
        "paragraphs": paragraphs,
        "table_digests": table_digests,
        "omath_digests": omath_digests,
    }


def _replace_paragraph_text_preserving_format(p_elem: ET.Element, new_text: str) -> None:
    """Replace plain runs inside `<w:p>` with `new_text` while keeping `<w:pPr>`, primary `<w:rPr>`,
    and any inline `<m:oMath>` or non-text elements intact."""
    # Find all direct `<w:r>` children that contain `<w:t>` (not drawings/fields)
    text_runs: list[ET.Element] = []
    template_rpr: ET.Element | None = None
    for child in list(p_elem):
        if child.tag == _w("r"):
            has_non_text = any(
                sub.tag in (_w("drawing"), _w("object"), _w("pict"), _w("fldChar"), _w("instrText"))
                for sub in child
            )
            if has_non_text:
                continue
            t_nodes = list(child.findall(_w("t")))
            if t_nodes:
                if template_rpr is None:
                    rpr = child.find(_w("rPr"))
                    if rpr is not None:
                        template_rpr = ET.fromstring(ET.tostring(rpr, encoding="utf-8"))
                text_runs.append(child)

    if text_runs:
        first_run = text_runs[0]
        t_nodes = list(first_run.findall(_w("t")))
        # Clear extra text nodes/tabs/breaks inside first run, keep <w:rPr>
        rpr = first_run.find(_w("rPr"))
        for sub in list(first_run):
            if sub is not rpr:
                first_run.remove(sub)
        new_t = ET.SubElement(first_run, _w("t"))
        new_t.set(_xml("space"), "preserve")
        new_t.text = new_text
        # Remove remaining superseded plain-text runs
        for extra_run in text_runs[1:]:
            p_elem.remove(extra_run)
    else:
        run = ET.SubElement(p_elem, _w("r"))
        if template_rpr is not None:
            run.append(template_rpr)
        new_t = ET.SubElement(run, _w("t"))
        new_t.set(_xml("space"), "preserve")
        new_t.text = new_text


def patch_docx_paragraphs(
    source_docx: str | Path,
    out_docx: str | Path,
    replacements_by_para_index: dict[int, str],
) -> dict[str, Any]:
    """Patch selected body `<w:p>` paragraphs in `source_docx` and atomically write `out_docx`.

    All non-document zip entries, untouched `<w:p>` paragraphs, `<w:tbl>` tables, and `<m:oMath>`
    blocks remain byte-identical.
    """
    src = Path(source_docx)
    before = read_docx_structure(src)

    buf = io.BytesIO()
    patched_indices: list[int] = []
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            raw = zin.read(item.filename)
            if item.filename != "word/document.xml":
                zout.writestr(item, raw)
                continue

            root = ET.fromstring(raw)
            body = root.find(_w("body"))
            if body is not None:
                p_idx = 0
                for child in list(body):
                    if child.tag == _w("p"):
                        if p_idx in replacements_by_para_index:
                            _replace_paragraph_text_preserving_format(
                                child, replacements_by_para_index[p_idx]
                            )
                            patched_indices.append(p_idx)
                        p_idx += 1

            xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            zout.writestr(item, xml_bytes)

    atomic_write_bytes(out_docx, buf.getvalue())
    after = read_docx_structure(out_docx)

    tables_preserved = before["table_digests"] == after["table_digests"]
    omath_preserved = before["omath_digests"] == after["omath_digests"]
    return {
        "ok": tables_preserved and omath_preserved,
        "patched_count": len(patched_indices),
        "patched_para_indices": patched_indices,
        "tables_preserved": tables_preserved,
        "omath_preserved": omath_preserved,
        "table_count": len(after["table_digests"]),
        "omath_count": len(after["omath_digests"]),
    }


def create_minimal_docx(
    out_path: str | Path,
    paragraphs: list[str | tuple[str, str]],
    tables: list[list[list[str]]] | None = None,
) -> Path:
    """Create a valid minimal OOXML `.docx` file using pure stdlib (for testing/fixtures).

    Each item in `paragraphs` can be either a plain string or a `(text, style_name)` tuple.
    """
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    root = ET.Element(_w("document"))
    body = ET.SubElement(root, _w("body"))

    for entry in paragraphs:
        if isinstance(entry, tuple):
            txt, style = entry
        else:
            txt, style = entry, ""
        p_el = ET.SubElement(body, _w("p"))
        if style:
            ppr = ET.SubElement(p_el, _w("pPr"))
            ps = ET.SubElement(ppr, _w("pStyle"))
            ps.set(_w("val"), style)
        r_el = ET.SubElement(p_el, _w("r"))
        rpr = ET.SubElement(r_el, _w("rPr"))
        rfonts = ET.SubElement(rpr, _w("rFonts"))
        rfonts.set(_w("ascii"), "Times New Roman")
        sz = ET.SubElement(rpr, _w("sz"))
        sz.set(_w("val"), "22")
        t_el = ET.SubElement(r_el, _w("t"))
        t_el.set(_xml("space"), "preserve")
        t_el.text = txt

    for tbl_rows in tables or []:
        tbl_el = ET.SubElement(body, _w("tbl"))
        for row in tbl_rows:
            tr = ET.SubElement(tbl_el, _w("tr"))
            for cell in row:
                tc = ET.SubElement(tr, _w("tc"))
                p_el = ET.SubElement(tc, _w("p"))
                r_el = ET.SubElement(p_el, _w("r"))
                t_el = ET.SubElement(r_el, _w("t"))
                t_el.text = cell

    doc_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", rels.encode("utf-8"))
        zf.writestr("word/document.xml", doc_bytes)
    return atomic_write_bytes(out_path, buf.getvalue())
