"""Format-preserving Document Reconstruction Engine.

Rebuilds corrected documents directly from the ORIGINAL immutable uploaded file:
- DOCX: targeted paragraph, run, table-cell, header, and footer replacement preserving
  ALL images, logos, stamps, signatures, tables, borders, fonts, and layout.
- PPTX: targeted shape & table-cell replacement preserving slides, masters, and images.
- XLSX: targeted cell text replacement preserving sheets, formulas, styles, and images.
- PDF: redaction + re-insertion on the original PDF pages preserving images, stamps,
  signatures, logos, and page geometry (plus optional structured DOCX export).
- TXT: UTF-8 reconstruction preserving paragraph and line structure.
- Scanned PDF / Images: generates structured DOCX/PDF pairing preserved original image(s)
  with approved corrected transcript, honestly noting reconstruction limits.

Also exports Translated Documents to structured DOCX and PDF with script-appropriate fonts.
"""
from __future__ import annotations
import html
import io
import uuid
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import openpyxl
from docx import Document as DocxDocument
from docx.shared import Inches, Pt, RGBColor
from pptx import Presentation

from app.config import settings
from app.languages import LANGUAGE_MAP


def apply_corrections_to_blocks(
    blocks: list[dict[str, Any]],
    approved_errors: list[dict[str, Any]],
    manual_overrides: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Compute corrected text per block applying ONLY accepted/edited errors and manual edits."""
    errs_by_block: dict[str, list[dict[str, Any]]] = {}
    for err in approved_errors:
        if err.get("status") in ("accepted", "edited"):
            errs_by_block.setdefault(err["block_id"], []).append(err)

    corrected_blocks = []
    replacements_by_block: dict[str, str] = {}
    manual_overrides = manual_overrides or {}

    for b in blocks:
        bid = b["id"]
        orig_text = b.get("text") or ""
        new_text = orig_text

        if bid in manual_overrides:
            new_text = manual_overrides[bid]
        elif bid in errs_by_block:
            # Apply right-to-left by offset so indices don't shift
            sorted_errs = sorted(
                errs_by_block[bid],
                key=lambda e: (e.get("start_offset", 0), e.get("end_offset", 0)),
                reverse=True,
            )
            for e in sorted_errs:
                repl = e.get("final_text") if e.get("final_text") is not None else e.get("suggested_text", "")
                s, en = e.get("start_offset", 0), e.get("end_offset", 0)
                orig_sub = e.get("original_text", "")
                if 0 <= s <= en <= len(new_text) and new_text[s:en] == orig_sub:
                    new_text = new_text[:s] + repl + new_text[en:]
                elif orig_sub and orig_sub in new_text:
                    new_text = new_text.replace(orig_sub, repl, 1)

        nb = {**b, "original_text": orig_text, "text": new_text}
        if new_text != orig_text:
            replacements_by_block[bid] = new_text
        corrected_blocks.append(nb)

    return corrected_blocks, replacements_by_block


def _has_drawing(run) -> bool:
    return bool(
        run._r.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing")
        or run._r.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pict")
    )


def _replace_paragraph_preserving_style(paragraph, new_text: str) -> None:
    """Replace paragraph text while preserving the primary run's font formatting and inline images."""
    runs = list(paragraph.runs)
    if not runs:
        paragraph.text = new_text
        return
    # Preserve first non-empty text run's formatting (never overwrite image-only runs)
    first_run = next((r for r in runs if r.text and not _has_drawing(r)), next((r for r in runs if not _has_drawing(r)), None))
    if first_run is None:
        paragraph.add_run(new_text)
        return
    first_run.text = new_text
    for r in runs:
        if r._r is not first_run._r and not _has_drawing(r):
            r.text = ""


def _reconstruct_docx(
    original_path: Path,
    corrected_blocks: list[dict[str, Any]],
    changed_ids: set[str],
    out_path: Path,
) -> list[str]:
    doc = DocxDocument(str(original_path))
    notes = ["Reconstructed directly from original DOCX preserving images, logos, stamps, signatures, tables, headers, footers, and styles."]
    applied = 0

    for b in corrected_blocks:
        if b["id"] not in changed_ids:
            continue
        loc = b.get("source_loc") or {}
        kind = loc.get("kind")
        new_text = b["text"]

        if kind == "docx_paragraph":
            idx = loc.get("paragraph_index")
            if idx is not None and 0 <= idx < len(doc.paragraphs):
                _replace_paragraph_preserving_style(doc.paragraphs[idx], new_text)
                applied += 1
        elif kind == "docx_table_cell":
            ti, ri, ci = loc.get("table_index"), loc.get("row"), loc.get("col")
            if ti is not None and ti < len(doc.tables):
                tbl = doc.tables[ti]
                if ri < len(tbl.rows) and ci < len(tbl.rows[ri].cells):
                    cell = tbl.rows[ri].cells[ci]
                    if cell.paragraphs:
                        _replace_paragraph_preserving_style(cell.paragraphs[0], new_text)
                        for p in cell.paragraphs[1:]:
                            p.text = ""
                    else:
                        cell.text = new_text
                    applied += 1
        elif b.get("type") == "header":
            for sec in doc.sections:
                if sec.header.paragraphs:
                    _replace_paragraph_preserving_style(sec.header.paragraphs[0], new_text)
            applied += 1
        elif b.get("type") == "footer":
            for sec in doc.sections:
                if sec.footer.paragraphs:
                    _replace_paragraph_preserving_style(sec.footer.paragraphs[0], new_text)
            applied += 1

    doc.save(str(out_path))
    notes.append(f"Applied {applied} approved block update(s) directly inside original DOCX XML.")
    return notes


def _reconstruct_pptx(
    original_path: Path,
    corrected_blocks: list[dict[str, Any]],
    changed_ids: set[str],
    out_path: Path,
) -> list[str]:
    prs = Presentation(str(original_path))
    applied = 0
    for b in corrected_blocks:
        if b["id"] not in changed_ids:
            continue
        loc = b.get("source_loc") or {}
        kind = loc.get("kind")
        si = loc.get("slide_index")
        if si is None or si >= len(prs.slides):
            continue
        slide = prs.slides[si]
        if kind == "pptx_shape":
            sh_i = loc.get("shape_index")
            if sh_i is not None and sh_i < len(slide.shapes) and slide.shapes[sh_i].has_text_frame:
                tf = slide.shapes[sh_i].text_frame
                if tf.paragraphs and tf.paragraphs[0].runs:
                    p0_runs = list(tf.paragraphs[0].runs)
                    p0_runs[0].text = b["text"]
                    for r in p0_runs[1:]:
                        r.text = ""
                    for p in tf.paragraphs[1:]:
                        p.text = ""
                else:
                    tf.text = b["text"]
                applied += 1
        elif kind == "pptx_table_cell":
            sh_i, ri, ci = loc.get("shape_index"), loc.get("row"), loc.get("col")
            if sh_i < len(slide.shapes) and slide.shapes[sh_i].has_table:
                cell = slide.shapes[sh_i].table.cell(ri, ci)
                cell.text = b["text"]
                applied += 1
        elif kind == "pptx_notes" and slide.has_notes_slide:
            slide.notes_slide.notes_text_frame.text = b["text"]
            applied += 1

    prs.save(str(out_path))
    return [f"Reconstructed directly from original PPTX preserving slide masters, graphics, and layouts ({applied} updated text region(s))."]


def _reconstruct_xlsx(
    original_path: Path,
    corrected_blocks: list[dict[str, Any]],
    changed_ids: set[str],
    out_path: Path,
) -> list[str]:
    wb = openpyxl.load_workbook(str(original_path))
    applied = 0
    for b in corrected_blocks:
        if b["id"] not in changed_ids:
            continue
        loc = b.get("source_loc") or {}
        if loc.get("kind") == "xlsx_cell":
            sname = loc.get("sheet_name")
            coord = loc.get("cell")
            if sname in wb.sheetnames and coord:
                cell = wb[sname][coord]
                # Never overwrite Excel formulas
                if not (isinstance(cell.value, str) and cell.value.startswith("=")):
                    cell.value = b["text"]
                    applied += 1
    wb.save(str(out_path))
    return [f"Reconstructed directly from original XLSX preserving formulas, formatting, sheets, and images ({applied} cell(s) updated)."]


def _reconstruct_pdf_inplace(
    original_path: Path,
    corrected_blocks: list[dict[str, Any]],
    changed_ids: set[str],
    out_path: Path,
) -> list[str]:
    """Redact only changed text blocks on original PDF and re-insert corrected text,
    preserving all original images, logos, signatures, stamps, and vector graphics.
    """
    pdf = fitz.open(str(original_path))
    notes = ["Reconstructed directly over original PDF pages preserving images, logos, stamps, signatures, and vector elements."]
    applied = 0
    indic_warning = False

    for b in corrected_blocks:
        if b["id"] not in changed_ids:
            continue
        loc = b.get("source_loc") or {}
        if loc.get("kind") != "pdf_block":
            continue
        pnum = loc.get("page_number", 1) - 1
        bbox = loc.get("bbox")
        if not bbox or pnum < 0 or pnum >= len(pdf):
            continue
        page = pdf[pnum]
        rect = fitz.Rect(bbox)
        # Slightly pad rect cleanly
        rect = fitz.Rect(max(0, rect.x0 - 1), max(0, rect.y0 - 1), min(page.rect.width, rect.x1 + 2), min(page.rect.height, rect.y1 + 2))
        fmt = b.get("formatting") or {}
        fsize = float(fmt.get("font_size") or 10.5)
        new_text = b["text"]

        if any(ord(ch) > 0x07FF for ch in new_text):
            indic_warning = True

        # Redact only text (images=0 keeps underlying images/stamps untouched!)
        page.add_redact_annot(rect, fill=(1, 1, 1))
        page.apply_redactions(images=0)

        # Insert corrected text using auto-sizing font fit
        rc = page.insert_textbox(
            rect,
            new_text,
            fontsize=fsize,
            fontname="helv",
            color=(0.1, 0.1, 0.12),
            align=fitz.TEXT_ALIGN_LEFT,
        )
        if rc < 0:
            # Retry slightly smaller font to avoid clipping
            page.insert_textbox(rect, new_text, fontsize=max(7.0, fsize * 0.85), fontname="helv", color=(0.1, 0.1, 0.12))
        applied += 1

    pdf.save(str(out_path), garbage=3, deflate=True)
    pdf.close()
    notes.append(f"Applied {applied} targeted text replacement(s) inside original PDF.")
    if indic_warning:
        notes.append(
            "Complex Indic/non-Latin scripts detected in PDF text replacement: if any glyph rendering appears incomplete in PDF, "
            "use the DOCX export option for full Unicode complex-script shaping."
        )
    return notes


def build_structured_docx(
    title: str,
    blocks: list[dict[str, Any]],
    tables: list[dict[str, Any]] | None = None,
    assets: list[dict[str, Any]] | None = None,
    headers: list[str] | None = None,
    footers: list[str] | None = None,
    out_path: Path | None = None,
    include_banner_note: str | None = None,
) -> Path:
    """Create a clean structured DOCX (used for translated docs, scanned PDFs/images, or PDF->DOCX export)."""
    doc = DocxDocument()
    sec = doc.sections[0]
    if headers:
        sec.header.paragraphs[0].text = headers[0]
    if footers:
        sec.footer.paragraphs[0].text = footers[0]

    # Set readable default font
    normal = doc.styles["Normal"]
    normal.font.name = "Nirmala UI"
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor(0x25, 0x2B, 0x33)

    if include_banner_note:
        p = doc.add_paragraph()
        r = p.add_run(include_banner_note)
        r.italic = True
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x66, 0x70, 0x85)

    # Embed preserved images from assets (e.g., logo at top, scanned pages)
    embedded_top = False
    for a in (assets or []):
        if a.get("asset_type") in ("logo", "scanned_page"):
            ap = settings.storage_path / a["storage_key"]
            if ap.exists():
                try:
                    w = Inches(1.4) if a.get("asset_type") == "logo" else Inches(5.8)
                    doc.add_picture(str(ap), width=w)
                    embedded_top = True
                except Exception:
                    pass

    if not blocks:
        doc.add_heading(title, level=1)
        doc.add_paragraph("(No editable text extracted. Original asset preserved above.)")
    else:
        has_h1 = any(b.get("type") == "heading" for b in blocks[:2])
        if not has_h1 and not embedded_top:
            doc.add_heading(title, level=1)
        for b in blocks:
            btype = b.get("type", "paragraph")
            if btype in ("header", "footer", "table_cell"):
                continue
            txt = b.get("text") or ""
            if not txt.strip():
                continue
            if btype == "heading":
                lvl = min(3, max(1, int(b.get("level") or 2)))
                doc.add_heading(txt, level=lvl)
            elif btype == "list_item":
                doc.add_paragraph(txt, style="List Bullet")
            elif btype == "footnote":
                p = doc.add_paragraph()
                r = p.add_run(txt)
                r.font.size = Pt(9)
                r.font.color.rgb = RGBColor(0x55, 0x5E, 0x6D)
            else:
                doc.add_paragraph(txt)

    # Include extracted tables preserving structure
    for tb in (tables or []):
        rows = tb.get("rows") or []
        if not rows:
            continue
        ncol = max(len(r) for r in rows)
        if ncol == 0:
            continue
        wt = doc.add_table(rows=len(rows), cols=ncol)
        wt.style = "Table Grid"
        for ri, row in enumerate(rows):
            for ci in range(ncol):
                val = row[ci] if ci < len(row) else ""
                wt.rows[ri].cells[ci].text = str(val)
        doc.add_paragraph()

    # Remaining images (signatures, stamps, photos)
    for a in (assets or []):
        if a.get("asset_type") not in ("logo", "scanned_page"):
            ap = settings.storage_path / a["storage_key"]
            if ap.exists():
                try:
                    p = doc.add_paragraph()
                    p.add_run(f"[{a.get('label') or a.get('asset_type')}]").italic = True
                    doc.add_picture(str(ap), width=Inches(2.5))
                except Exception:
                    pass

    assert out_path is not None
    doc.save(str(out_path))
    return out_path


def build_structured_pdf(
    title: str,
    blocks: list[dict[str, Any]],
    tables: list[dict[str, Any]] | None = None,
    language_code: str = "en",
    out_path: Path | None = None,
    subtitle: str = "",
    headers: list[str] | None = None,
    footers: list[str] | None = None,
) -> Path:
    """Generate a clean Unicode-capable PDF using PyMuPDF Story (HarfBuzz shaping for Indic scripts)."""
    lang_meta = LANGUAGE_MAP.get(language_code, {})
    direction = lang_meta.get("direction", "ltr")

    parts = []
    if headers:
        parts.append(f"<p class='sub'>{html.escape(' | '.join(headers))}</p>")
    parts.append(f"<h1>{html.escape(title)}</h1>")
    if subtitle:
        parts.append(f"<p class='sub'>{html.escape(subtitle)}</p>")

    for b in blocks:
        btype = b.get("type", "paragraph")
        if btype in ("header", "footer", "table_cell"):
            continue
        txt = (b.get("text") or "").strip()
        if not txt:
            continue
        esc = html.escape(txt).replace("\n", "<br/>")
        if btype == "heading":
            lvl = min(3, max(1, int(b.get("level") or 2)))
            parts.append(f"<h{lvl}>{esc}</h{lvl}>")
        elif btype == "list_item":
            parts.append(f"<p class='li'>• {esc}</p>")
        elif btype == "footnote":
            parts.append(f"<p class='fn'>{esc}</p>")
        else:
            parts.append(f"<p>{esc}</p>")

    for tb in (tables or []):
        rows = tb.get("rows") or []
        if not rows:
            continue
        thtml = ["<table>"]
        for ri, row in enumerate(rows):
            tag = "th" if ri == 0 else "td"
            cells = "".join(f"<{tag}>{html.escape(str(c))}</{tag}>" for c in row)
            thtml.append(f"<tr>{cells}</tr>")
        thtml.append("</table>")
        parts.append("".join(thtml))

    if footers:
        parts.append(f"<p class='fn' style='border-top:0.5pt solid #E1E5EA;padding-top:4pt;margin-top:12pt;'>{html.escape(' | '.join(footers))}</p>")

    full_html = f"""
    <html dir="{direction}">
    <head>
      <meta charset="utf-8"/>
      <style>
        body {{ font-family: sans-serif; color: #252B33; font-size: 10.5pt; line-height: 1.5; }}
        h1 {{ color: #17365D; font-size: 17pt; margin-bottom: 6pt; border-bottom: 1px solid #E1E5EA; padding-bottom: 4pt; }}
        h2 {{ color: #17365D; font-size: 13pt; margin-top: 12pt; margin-bottom: 4pt; }}
        h3 {{ color: #315B85; font-size: 11.5pt; margin-top: 10pt; margin-bottom: 3pt; }}
        p {{ margin: 5pt 0; }}
        .sub {{ color: #667085; font-size: 9pt; margin-bottom: 10pt; }}
        .li {{ margin-left: 14pt; }}
        .fn {{ color: #667085; font-size: 8.5pt; }}
        table {{ border-collapse: collapse; width: 100%; margin: 10pt 0; font-size: 9pt; }}
        th {{ background-color: #17365D; color: #FFFFFF; padding: 5pt; border: 0.5pt solid #CBD2D9; text-align: left; }}
        td {{ padding: 4pt 5pt; border: 0.5pt solid #E1E5EA; vertical-align: top; }}
      </style>
    </head>
    <body>{"".join(parts)}</body>
    </html>
    """

    assert out_path is not None
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (44, 48, -44, -48)
    story = fitz.Story(html=full_html)
    writer = fitz.DocumentWriter(str(out_path))
    more = 1
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    return out_path


def reconstruct_corrected_document(
    doc_id: int,
    title: str,
    original_path: Path,
    original_ext: str,
    structure: dict[str, Any],
    corrected_blocks: list[dict[str, Any]],
    changed_ids: set[str],
    output_format: str | None = None,
    language_code: str = "en",
) -> dict[str, Any]:
    """Reconstruct corrected document from original file without mutating the original."""
    ext = original_ext.lower()
    is_scanned = bool(structure.get("is_scanned"))
    target_fmt = (output_format or "original").lower()

    if target_fmt == "original":
        if ext in (".docx", ".pptx", ".xlsx", ".txt"):
            out_ext = ext.lstrip(".")
        elif ext == ".pdf" and not is_scanned:
            out_ext = "pdf"
        else:
            out_ext = "docx"
    else:
        out_ext = target_fmt.lstrip(".")

    fname = f"doc{doc_id}_corrected_{uuid.uuid4().hex[:8]}.{out_ext}"
    rel_key = f"corrected/{fname}"
    out_path = settings.storage_path / rel_key

    notes: list[str] = []
    if out_ext == "docx" and ext == ".docx":
        notes = _reconstruct_docx(original_path, corrected_blocks, changed_ids, out_path)
    elif out_ext == "pptx" and ext == ".pptx":
        notes = _reconstruct_pptx(original_path, corrected_blocks, changed_ids, out_path)
    elif out_ext == "xlsx" and ext == ".xlsx":
        notes = _reconstruct_xlsx(original_path, corrected_blocks, changed_ids, out_path)
    elif out_ext == "pdf" and ext == ".pdf" and not is_scanned:
        notes = _reconstruct_pdf_inplace(original_path, corrected_blocks, changed_ids, out_path)
    elif out_ext == "txt":
        content = "\n\n".join(
            (b.get("text") or "") for b in corrected_blocks if b.get("type") not in ("header", "footer")
        )
        out_path.write_text(content, encoding="utf-8")
        notes = ["Reconstructed corrected plain-text document in UTF-8 encoding."]
    elif out_ext == "docx":
        banner = (
            "Reconstructed from scanned/image source document. Original images/scans are preserved below alongside approved corrected text."
            if is_scanned
            else "Structured DOCX reconstruction generated from extracted document content, tables, and preserved assets."
        )
        build_structured_docx(
            title=title,
            blocks=corrected_blocks,
            tables=structure.get("tables"),
            assets=structure.get("assets"),
            headers=structure.get("headers"),
            footers=structure.get("footers"),
            out_path=out_path,
            include_banner_note=banner,
        )
        notes = [banner]
    else:
        build_structured_pdf(
            title=title,
            blocks=corrected_blocks,
            tables=structure.get("tables"),
            language_code=language_code,
            out_path=out_path,
            subtitle="BhashaProof AI — Corrected Document",
        )
        notes = ["Generated structured PDF with approved corrections. Complex original layouts from scanned sources may differ slightly."]

    return {
        "storage_key": rel_key,
        "format": out_ext,
        "filename": fname,
        "notes": notes,
    }
