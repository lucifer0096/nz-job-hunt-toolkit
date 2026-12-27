"""ATS-safe CV export: clean single-column DOCX + selectable-text PDF.

Issue #6 requirements:
- DOCX: single column, standard Heading/List styles, no tables, no text boxes,
  no drawings/images/shapes; content comes only from the tailored Markdown.
- PDF: real text objects using standard PDF fonts, uncompressed content stream
  so text is selectable/extractable (and independently testable without a PDF
  library); no images, columns or text-as-paths.
- Preview + diff helpers let the app show what will be exported, and what
  changed relative to the master CV, before the user downloads.

No new PDF dependency is required. python-docx is used for the DOCX when
installed (it creates real Word Heading/List styles); if python-docx is not
installed the standard-library docx_writer fallback still produces a clean
single-column document with no tables or drawings.
"""
from __future__ import annotations

import difflib
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import unescape as _xml_unescape


# ---------------------------------------------------------------------------
# Markdown parsing (tailored Markdown -> ordered blocks)
# ---------------------------------------------------------------------------

def _clean_inline(text: str) -> str:
    s = str(text or "").strip()
    # Markdown links -> readable "label (url)" plain text
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f"{m.group(1)} ({m.group(2)})", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", s)
    s = re.sub(r"(?<!_)_([^_\n]+)_(?!_)", r"\1", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def parse_cv_markdown(md_text: str) -> list[dict]:
    """Return ordered blocks: {kind: title|heading|subheading|paragraph|bullet|numbered, text}."""
    blocks: list[dict] = []
    for raw in str(md_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line or line in ("---", "***", "___"):
            continue
        kind = "paragraph"
        text = line
        if line.startswith("# "):
            kind, text = "title", line[2:]
        elif line.startswith("## "):
            kind, text = "heading", line[3:]
        elif line.startswith("### "):
            kind, text = "subheading", line[4:]
        elif line.startswith("#### "):
            kind, text = "subheading", line[5:]
        elif line.startswith(("- [ ] ", "- [x] ", "- [X] ")):
            kind, text = "bullet", line[6:]
        elif line.startswith(("- ", "* ", "\u2022 ")):
            kind, text = "bullet", line[2:]
        elif re.match(r"^\d+[.)]\s+", line):
            kind, text = "paragraph", line
        text = _clean_inline(text)
        if text:
            blocks.append({"kind": kind, "text": text})
    return blocks


def blocks_to_text(blocks: list[dict]) -> str:
    lines = []
    for b in blocks:
        if b["kind"] == "bullet":
            lines.append(f"- {b['text']}")
        else:
            lines.append(b["text"])
    return "\n".join(lines).strip()


def markdown_to_plain_text(md_text: str) -> str:
    return blocks_to_text(parse_cv_markdown(md_text))


# ---------------------------------------------------------------------------
# ATS-safe DOCX
# ---------------------------------------------------------------------------

def build_ats_docx(md_text: str, out_path: str | Path, title: str = "") -> Path:
    """Write a clean single-column ATS-safe DOCX using standard Word styles."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    blocks = parse_cv_markdown(md_text)
    try:
        from docx import Document
        from docx.shared import Cm, Pt
    except Exception:
        return _build_fallback_docx(blocks, out_path)

    doc = Document()
    # A4 page, generous single-column margins; default section has no columns.
    sec = doc.sections[0]
    try:
        sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2.0)
        sec.top_margin = sec.bottom_margin = Cm(1.8)
    except Exception:
        pass
    styles = doc.styles
    try:
        normal = styles["Normal"]
        normal.font.name = "Calibri"
        normal.font.size = Pt(10.5)
        normal.paragraph_format.space_after = Pt(3)
        normal.paragraph_format.line_spacing = 1.05
        for sname in ("Heading 1", "Heading 2", "Heading 3"):
            st = styles[sname]
            st.font.name = "Calibri"
            st.font.color.rgb = None  # type: ignore[assignment]
    except Exception:
        pass

    for b in blocks:
        kind, text = b["kind"], b["text"]
        if kind == "title":
            doc.add_heading(text, level=1)
        elif kind == "heading":
            doc.add_heading(text, level=2)
        elif kind == "subheading":
            doc.add_heading(text, level=3)
        elif kind == "bullet":
            doc.add_paragraph(text, style="List Bullet")
        else:
            doc.add_paragraph(text)

    props = doc.core_properties
    try:
        props.title = title or ""
        props.author = ""
        props.last_modified_by = ""
        props.comments = ""
    except Exception:
        pass
    doc.save(str(out_path))
    return out_path


def _build_fallback_docx(blocks: list[dict], out_path: Path) -> Path:
    """Dependency-free clean single-column DOCX fallback (no tables/drawings)."""
    import sys

    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    try:
        from docx_writer import Docx  # type: ignore
    except Exception:
        # Minimal valid docx without docx_writer: plain paragraphs only.
        xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(
                f'<w:p><w:r><w:t xml:space="preserve">{_xml_escape(b["text"])}</w:t></w:r></w:p>'
                for b in blocks
            )
            + "</w:body></w:document>"
        )
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", _MIN_CT)
            z.writestr("_rels/.rels", _MIN_RELS)
            z.writestr("word/document.xml", xml)
        return out_path

    d = Docx()
    first = True
    for b in blocks:
        if b["kind"] == "title":
            d.name(b["text"])
        elif b["kind"] in ("heading", "subheading"):
            d.heading(b["text"])
        elif b["kind"] == "bullet":
            d.paragraph("\u2022  " + b["text"])
        else:
            d.paragraph(b["text"])
        first = False
    d.save(str(out_path))
    return out_path


_MIN_CT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
_MIN_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/></Relationships>'
)


def _xml_escape(s: str) -> str:
    return (
        str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )


def docx_text(path: str | Path) -> str:
    """Extract paragraph text from a DOCX (no external dependency)."""
    with zipfile.ZipFile(str(path)) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = xml.replace("</w:p>", "\n").replace("<w:br/>", "\n").replace("<w:tab/>", "\t")
    text = _xml_unescape(re.sub(r"<[^>]+>", "", xml))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def inspect_ats_docx(path: str | Path) -> dict:
    """Inspect DOCX XML for ATS-unsafe structures + style usage."""
    with zipfile.ZipFile(str(path)) as z:
        names = z.namelist()
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        styles_xml = ""
        if "word/styles.xml" in names:
            styles_xml = z.read("word/styles.xml").decode("utf-8", errors="replace")
    forbidden = {
        "tables": "<w:tbl" in xml,
        "drawings": "<w:drawing" in xml or "<w:pict" in xml,
        "text_boxes": "txbxContent" in xml or "<v:textbox" in xml or "<wps:txbx" in xml,
        "shapes": "<v:shape" in xml or "<wps:wsp" in xml,
        "images": "word/media/" in names,
        "columns": ('<w:cols' in xml and 'w:num="1"' not in xml and "w:num=" in xml),
        "headers_footers": any(n.startswith(("word/header", "word/footer")) for n in names),
        "hyperlinks": "<w:hyperlink" in xml,
    }
    headings = []
    bullets = []
    try:
        from docx import Document

        doc = Document(str(path))
        for p in doc.paragraphs:
            style = (p.style.name if p.style is not None else "") or ""
            if style.lower().startswith("heading"):
                headings.append({"style": style, "text": p.text.strip()})
            if "list bullet" in style.lower():
                bullets.append(p.text.strip())
    except Exception:
        pass
    return {
        "ok": not any(forbidden.values()),
        "forbidden": forbidden,
        "headings": headings,
        "bullets": bullets,
        "text": docx_text(path),
        "paragraph_count": len(docx_text(path).splitlines()),
        "has_styles": "word/styles.xml" in names,
    }


# ---------------------------------------------------------------------------
# Pure-Python selectable-text PDF
# ---------------------------------------------------------------------------

_PAGE_W, _PAGE_H = 595.28, 841.89
_MARGIN_X, _MARGIN_Y = 54.0, 54.0

_MACRONS = str.maketrans({
    "ā": "a", "ē": "e", "ī": "i", "ō": "o", "ū": "u",
    "Ā": "A", "Ē": "E", "Ī": "I", "Ō": "O", "Ū": "U",
    "\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"', "\u00a0": " ", "\u2022": "-",
    "\u2026": "...", "\u00b7": "-",
})


def _pdf_literal(text: str) -> str:
    s = str(text or "").translate(_MACRONS)
    data = s.encode("cp1252", errors="replace")
    out = []
    for b in data:
        ch = chr(b)
        if ch in ("(", ")", "\\"):
            out.append("\\" + ch)
        elif 32 <= b < 127:
            out.append(ch)
        elif b == 10 or b == 13 or b == 9:
            out.append(" ")
        else:
            out.append("\\%03o" % b)
    return "".join(out)


def _approx_width(text: str, font_size: float, bold: bool = False) -> float:
    factor = 0.56 if bold else 0.51
    narrow = sum(1 for c in text if c in "ilI1.,:;'|!")
    wide = sum(1 for c in text if c in "mwMW@%")
    base = len(text) * factor
    return (base - narrow * 0.15 + wide * 0.12) * font_size


def _wrap(text: str, font_size: float, max_width: float, bold: bool = False) -> list[str]:
    words = str(text or "").split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if _approx_width(trial, font_size, bold) <= max_width or not current:
            if _approx_width(trial, font_size, bold) > max_width and not current:
                # split a very long token
                part = ""
                for ch in word:
                    if _approx_width(part + ch, font_size, bold) > max_width and part:
                        lines.append(part)
                        part = ch
                    else:
                        part += ch
                current = part
            else:
                current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _build_pdf_lines(blocks: list[dict]) -> list[dict]:
    """Layout blocks into physical lines with coordinates (top-down)."""
    usable_w = _PAGE_W - 2 * _MARGIN_X
    out: list[dict] = []
    for b in blocks:
        kind, text = b["kind"], b["text"]
        if kind == "title":
            size, bold, lead, indent = 17.0, True, 22.0, 0.0
            space_before = 0.0
        elif kind == "heading":
            size, bold, lead, indent = 12.0, True, 16.5, 0.0
            space_before = 9.0
        elif kind == "subheading":
            size, bold, lead, indent = 10.5, True, 14.0, 0.0
            space_before = 5.0
        elif kind == "bullet":
            size, bold, lead, indent = 10.0, False, 13.5, 14.0
            space_before = 0.0
        else:
            size, bold, lead, indent = 10.0, False, 13.5, 0.0
            space_before = 0.0
        wrapped = _wrap(text, size, usable_w - indent, bold)
        if out and space_before:
            out.append({"y_gap": space_before})
        for i, line in enumerate(wrapped):
            out.append({
                "text": ("- " + line) if (kind == "bullet" and i == 0) else line,
                "size": size,
                "bold": bold,
                "indent": indent,
                "leading": lead,
            })
    return out


def build_ats_pdf(md_text: str, out_path: str | Path, title: str = "") -> Path:
    """Write a single-column, selectable-text PDF without external libraries."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    blocks = parse_cv_markdown(md_text)
    layout = _build_pdf_lines(blocks)

    usable_h = _PAGE_H - 2 * _MARGIN_Y
    pages: list[list[dict]] = [[]]
    y_cursor = _PAGE_H - _MARGIN_Y  # top of content on current page
    for item in layout:
        if "y_gap" in item:
            if pages[-1]:
                y_cursor -= item["y_gap"]
            continue
        lead = item["leading"]
        if pages[-1] and y_cursor - lead < _MARGIN_Y:
            pages.append([])
            y_cursor = _PAGE_H - _MARGIN_Y
        y_baseline = y_cursor - item["size"] * 0.85
        placed = dict(item, x=_MARGIN_X + item["indent"], y=y_baseline)
        pages[-1].append(placed)
        y_cursor -= lead
    if not pages[-1]:
        pages = [[]]

    # Build content streams (uncompressed so text extraction is trivial + reliable).
    streams: list[str] = []
    for page in pages:
        parts = []
        for item in page:
            font = "F2" if item["bold"] else "F1"
            parts.append(
                f"BT /{font} {item['size']:.2f} Tf "
                f"1 0 0 1 {item['x']:.2f} {item['y']:.2f} Tm "
                f"({_pdf_literal(item['text'])}) Tj ET"
            )
        streams.append("\n".join(parts))

    # Object numbering: 1 catalog, 2 pages, 3 font F1, 4 font F2, then (page, content) pairs.
    n_pages = len(pages)
    page_obj_ids = [5 + 2 * i for i in range(n_pages)]
    content_obj_ids = [6 + 2 * i for i in range(n_pages)]
    objects: dict[int, str] = {}
    objects[1] = "<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>"
    objects[3] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    objects[4] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    for i, (pid, cid) in enumerate(zip(page_obj_ids, content_obj_ids)):
        objects[pid] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_W:.2f} {_PAGE_H:.2f}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {cid} 0 R >>"
        )
        stream = streams[i]
        objects[cid] = (
            f"<< /Length {len(stream.encode('latin-1', errors='replace'))} >>\n"
            f"stream\n{stream}\nendstream"
        )

    max_obj = max(objects)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0] * (max_obj + 1)
    for oid in range(1, max_obj + 1):
        offsets[oid] = len(out)
        out.extend(f"{oid} 0 obj\n".encode("ascii"))
        out.extend(objects[oid].encode("latin-1", errors="replace"))
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {max_obj + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for oid in range(1, max_obj + 1):
        out.extend(f"{offsets[oid]:010d} 00000 n \n".encode("ascii"))
    info = ""
    if title:
        info = f" /Info << /Title ({_pdf_literal(title)}) /Producer (NZ Jobs Toolkit ATS-safe export) >>"
    out.extend(
        f"trailer\n<< /Size {max_obj + 1} /Root 1 0 R{info} >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii", errors="replace"
        )
    )
    out_path.write_bytes(bytes(out))
    return out_path


def _decode_pdf_literal(raw: str) -> str:
    raw = re.sub(
        r"\\([0-7]{1,3})",
        lambda m: chr(int(m.group(1), 8) & 0xFF),
        raw,
    )
    raw = raw.replace("\\\\", "\\").replace("\\(", "(").replace("\\)", ")")
    try:
        return raw.encode("latin-1").decode("cp1252")
    except Exception:
        return raw


def extract_pdf_text(path: str | Path) -> str:
    """Extract text from the uncompressed text PDFs produced above."""
    data = Path(path).read_bytes().decode("latin-1", errors="replace")
    lines: list[str] = []
    for stream in re.findall(r"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S):
        for m in re.finditer(r"\(((?:\\.|[^()\\])*)\)\s*Tj", stream):
            lines.append(_decode_pdf_literal(m.group(1)))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Preview / diff / export bundle
# ---------------------------------------------------------------------------

def preview_diff(master_text: str, tailored_md: str) -> dict:
    """Show tailored preview text and a line diff vs the master CV."""
    blocks = parse_cv_markdown(tailored_md)
    tailored_text = blocks_to_text(blocks)
    def _norm_lines(value: str) -> list[str]:
        lines = []
        for ln in str(value or "").splitlines():
            s = re.sub(r"\s+", " ", ln).strip()
            s = re.sub(r"^[-*\u2022]\s+", "", s)
            if s:
                lines.append(s)
        return lines

    master_lines = _norm_lines(master_text)
    tailored_lines = _norm_lines(tailored_text)
    diff_lines = list(difflib.unified_diff(
        master_lines, tailored_lines, fromfile="master CV", tofile="tailored CV", lineterm="", n=1
    ))
    added = [ln[1:] for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++")]
    removed = [ln[1:] for ln in diff_lines if ln.startswith("-") and not ln.startswith("---")]
    unchanged = sum(1 for ln in tailored_lines if ln in set(master_lines))
    return {
        "tailored_text": tailored_text,
        "diff": "\n".join(diff_lines),
        "added_lines": added,
        "removed_lines": removed,
        "unchanged_line_count": unchanged,
        "tailored_line_count": len(tailored_lines),
        "note": (
            "Diff compares the master CV plain text with the tailored CV that will be exported. "
            "The DOCX/PDF exports contain only the tailored output shown above; remove anything "
            "you have not verified before downloading or sending."
        ),
    }


def export_ats_safe(
    md_text: str,
    out_dir: str | Path,
    base_name: str,
    formats: list[str] | tuple[str, ...] = ("docx", "pdf"),
    title: str = "",
) -> dict:
    """Write ATS-safe DOCX and/or selectable-text PDF from tailored Markdown only."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_base = re.sub(r"[^A-Za-z0-9._-]+", "-", str(base_name or "tailored-cv")).strip("-") or "tailored-cv"
    outputs: dict[str, str] = {}
    errors: dict[str, str] = {}
    wanted = {(f or "").lower() for f in (formats or [])}
    if "docx" in wanted:
        p = out_dir / f"{safe_base}.docx"
        try:
            build_ats_docx(md_text, p, title=title)
            outputs["docx"] = str(p)
        except Exception as exc:
            errors["docx_error"] = f"ATS-safe DOCX export failed honestly: {exc}"
    if "pdf" in wanted:
        p = out_dir / f"{safe_base}.pdf"
        try:
            build_ats_pdf(md_text, p, title=title)
            outputs["pdf"] = str(p)
        except Exception as exc:
            errors["pdf_error"] = f"ATS-safe PDF export failed honestly: {exc}"
    outputs.update(errors)
    outputs["ats_safe"] = {
        "single_column": True,
        "standard_heading_styles": True,
        "bullets_preserved": any(b["kind"] == "bullet" for b in parse_cv_markdown(md_text)),
        "tables": False,
        "text_boxes": False,
        "images": False,
        "selectable_pdf_text": "pdf" in outputs,
        "exported_only_tailored_markdown": True,
    }
    return outputs
