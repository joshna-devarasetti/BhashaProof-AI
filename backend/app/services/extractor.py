"""Structure-preserving multilingual document extractor.

Preserves headings, subheadings, paragraphs, tables, lists/bullets, headers, footers,
page numbers, hyperlinks, footnotes, images, logos, signatures, stamps, and formatting
metadata. Never modifies the original uploaded file.
"""
from __future__ import annotations
import io
import mimetypes
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import chardet
import fitz  # PyMuPDF
import openpyxl
from docx import Document as DocxDocument
from docx.oxml.ns import qn
from PIL import Image
from pptx import Presentation

from app.config import settings
from app.services.language_detect import detect_document_languages
from app.services.ocr import ocr_image_bytes


def _classify_asset_label(width: int | None, height: int | None, page_num: int, y_ratio: float | None = None, idx: int = 1) -> tuple[str, str]:
    """Heuristically classify extracted image parts as logo, stamp, signature, or image."""
    if width and height:
        ratio = width / max(1, height)
        area = width * height
        if page_num == 1 and (y_ratio is None or y_ratio < 0.22) and area < 180000:
            return "logo", f"Header / Official Logo ({width}×{height})"
        if y_ratio is not None and y_ratio > 0.68 and ratio > 1.8 and height < 220:
            return "signature", f"Possible Signature ({width}×{height})"
        if y_ratio is not None and y_ratio > 0.55 and 0.7 <= ratio <= 1.35 and area < 200000:
            return "stamp", f"Possible Official Stamp / Seal ({width}×{height})"
    return "image", f"Embedded Image {idx}" + (f" ({width}×{height})" if width and height else "")


def _save_asset(doc_id: int, data: bytes, ext: str, page_number: int, asset_type: str, label: str, bbox: list[float] | None = None) -> dict[str, Any]:
    ext = ext.lstrip(".").lower() or "png"
    if ext == "jpeg":
        ext = "jpg"
    fname = f"doc{doc_id}_p{page_number}_{uuid.uuid4().hex[:8]}.{ext}"
    rel_key = f"assets/{fname}"
    out_path = settings.storage_path / rel_key
    out_path.write_bytes(data)

    width = height = None
    try:
        with Image.open(io.BytesIO(data)) as im:
            width, height = im.size
    except Exception:
        pass

    mime = mimetypes.guess_type(fname)[0] or f"image/{ext}"
    return {
        "asset_type": asset_type,
        "filename": fname,
        "storage_key": rel_key,
        "mime_type": mime,
        "page_number": page_number,
        "width": width,
        "height": height,
        "bbox": bbox,
        "label": label,
    }


def _extract_docx_hyperlinks(paragraph) -> list[dict[str, str]]:
    links = []
    part = paragraph.part
    for hl in paragraph._p.findall(qn("w:hyperlink")):
        r_id = hl.get(qn("r:id"))
        text = "".join(t.text or "" for t in hl.findall(".//" + qn("w:t")))
        url = ""
        if r_id and r_id in part.rels:
            url = str(part.rels[r_id].target_ref)
        if text or url:
            links.append({"text": text, "url": url})
    return links


def _extract_docx_footnotes(file_path: Path) -> list[dict[str, Any]]:
    notes = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            for member in ("word/footnotes.xml", "word/endnotes.xml"):
                if member in zf.namelist():
                    root = ET.fromstring(zf.read(member))
                    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                    for fn in root.findall("w:footnote", ns) + root.findall("w:endnote", ns):
                        fid = fn.attrib.get(f"{{{ns['w']}}}id", "")
                        if fid in ("-1", "0"):
                            continue
                        txt = "".join(t.text or "" for t in fn.findall(".//w:t", ns)).strip()
                        if txt:
                            notes.append({"id": fid, "type": "footnote" if "footnote" in member else "endnote", "text": txt})
    except Exception:
        pass
    return notes


def _extract_docx(doc_id: int, file_path: Path) -> dict[str, Any]:
    doc = DocxDocument(str(file_path))
    blocks: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    headers: list[str] = []
    footers: list[str] = []
    hyperlinks: list[dict[str, str]] = []
    assets: list[dict[str, Any]] = []
    notes: list[str] = []

    # Headers & footers
    for si, section in enumerate(doc.sections):
        h_text = "\n".join(p.text.strip() for p in section.header.paragraphs if p.text.strip())
        f_text = "\n".join(p.text.strip() for p in section.footer.paragraphs if p.text.strip())
        if h_text and h_text not in headers:
            headers.append(h_text)
            blocks.append({
                "id": f"hdr_{si}", "type": "header", "page_number": 1, "index": len(blocks),
                "text": h_text, "style": "Header", "formatting": {"alignment": "center"},
            })
        if f_text and f_text not in footers:
            footers.append(f_text)
            blocks.append({
                "id": f"ftr_{si}", "type": "footer", "page_number": 1, "index": len(blocks),
                "text": f_text, "style": "Footer", "formatting": {"alignment": "center"},
            })

    # Body elements in exact document order
    body_idx = 0
    page_est = 1
    para_counter = 0
    table_counter = 0
    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            para = doc.paragraphs[para_counter]
            para_counter += 1
            text = para.text or ""
            # Check explicit page breaks
            if "w:br" in child.xml and 'w:type="page"' in child.xml:
                page_est += 1
            links = _extract_docx_hyperlinks(para)
            if links:
                hyperlinks.extend(links)

            if not text.strip():
                continue

            style_name = para.style.name if para.style else "Normal"
            block_type = "paragraph"
            level = None
            sl = style_name.lower()
            if "title" in sl:
                block_type = "heading"
                level = 1
            elif "heading" in sl:
                block_type = "heading"
                m = re.search(r"(\d+)", sl)
                level = int(m.group(1)) if m else 2
            elif "list" in sl or child.find(".//" + qn("w:numPr")) is not None:
                block_type = "list_item"
            elif re.match(r"^(\d+[\.\)]\s+|[•\-\*]\s+)", text.strip()):
                block_type = "list_item"

            # Formatting summary from first non-empty run
            first_run = next((r for r in para.runs if r.text.strip()), None)
            align = str(para.alignment).split(".")[-1].lower() if para.alignment else "left"
            fmt = {
                "font_name": first_run.font.name if first_run and first_run.font.name else None,
                "font_size": round(first_run.font.size.pt, 1) if first_run and first_run.font.size else None,
                "bold": bool(first_run.bold) if first_run else False,
                "italic": bool(first_run.italic) if first_run else False,
                "underline": bool(first_run.underline) if first_run else False,
                "alignment": align,
            }
            blocks.append({
                "id": f"p_{para_counter - 1}",
                "type": block_type,
                "level": level,
                "page_number": page_est,
                "index": body_idx,
                "text": text,
                "style": style_name,
                "formatting": fmt,
                "hyperlinks": links,
                "source_loc": {"kind": "docx_paragraph", "paragraph_index": para_counter - 1},
            })
            body_idx += 1

        elif tag == "tbl":
            tbl = doc.tables[table_counter]
            t_idx = table_counter
            table_counter += 1
            rows_data: list[list[str]] = []
            for ri, row in enumerate(tbl.rows):
                cells_data: list[str] = []
                for ci, cell in enumerate(row.cells):
                    c_text = cell.text.strip()
                    cells_data.append(c_text)
                    if c_text:
                        blocks.append({
                            "id": f"tbl_{t_idx}_r{ri}_c{ci}",
                            "type": "table_cell",
                            "page_number": page_est,
                            "index": body_idx,
                            "text": c_text,
                            "style": "TableCell",
                            "formatting": {"table_index": t_idx, "row": ri, "col": ci},
                            "source_loc": {"kind": "docx_table_cell", "table_index": t_idx, "row": ri, "col": ci},
                        })
                        body_idx += 1
                rows_data.append(cells_data)
            tables.append({
                "id": f"table_{t_idx}",
                "page_number": page_est,
                "row_count": len(rows_data),
                "col_count": max((len(r) for r in rows_data), default=0),
                "rows": rows_data,
            })

    # Extract embedded images/logos/stamps/signatures from zip archive
    img_idx = 0
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            for member in zf.namelist():
                if member.startswith("word/media/") and not member.endswith("/"):
                    img_idx += 1
                    data = zf.read(member)
                    ext = Path(member).suffix.lstrip(".")
                    w = h = None
                    try:
                        with Image.open(io.BytesIO(data)) as im:
                            w, h = im.size
                    except Exception:
                        continue
                    atype, label = _classify_asset_label(w, h, 1 if img_idx == 1 else page_est, None, img_idx)
                    assets.append(_save_asset(doc_id, data, ext, 1, atype, label))
    except Exception as exc:
        notes.append(f"Some embedded media could not be inspected: {exc}")

    footnotes = _extract_docx_footnotes(file_path)
    for fn in footnotes:
        blocks.append({
            "id": f"fn_{fn['id']}",
            "type": "footnote",
            "page_number": page_est,
            "index": body_idx,
            "text": fn["text"],
            "style": fn["type"].title(),
            "formatting": {},
            "source_loc": {"kind": "docx_footnote", "footnote_id": fn["id"]},
        })
        body_idx += 1

    # Section column info
    columns_count = 1
    try:
        sect_pr = doc.sections[0]._sectPr
        cols = sect_pr.find(qn("w:cols"))
        if cols is not None and cols.get(qn("w:num")):
            columns_count = int(cols.get(qn("w:num")))
    except Exception:
        pass

    return {
        "format": "docx",
        "page_count": page_est,
        "columns": columns_count,
        "blocks": blocks,
        "tables": tables,
        "headers": headers,
        "footers": footers,
        "hyperlinks": hyperlinks,
        "footnotes": footnotes,
        "assets": assets,
        "is_scanned": False,
        "ocr_status": "not_needed",
        "ocr_engine": None,
        "notes": notes,
    }


def _extract_pdf(doc_id: int, file_path: Path, language_hint: str | None = None) -> dict[str, Any]:
    pdf = fitz.open(str(file_path))
    blocks: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    headers: list[str] = []
    footers: list[str] = []
    hyperlinks: list[dict[str, str]] = []
    assets: list[dict[str, Any]] = []
    notes: list[str] = []

    total_text_chars = 0
    total_pages = len(pdf)
    all_font_sizes: list[float] = []

    # First pass: collect font sizes to detect headings
    page_dicts = []
    for pno in range(total_pages):
        page = pdf[pno]
        pd = page.get_text("dict")
        page_dicts.append(pd)
        for b in pd.get("blocks", []):
            if b.get("type") == 0:
                for line in b.get("lines", []):
                    for span in line.get("spans", []):
                        txt = span.get("text", "").strip()
                        if txt:
                            total_text_chars += len(txt)
                            all_font_sizes.append(round(span.get("size", 11.0), 1))

    body_font = 11.0
    if all_font_sizes:
        from collections import Counter
        body_font = Counter(all_font_sizes).most_common(1)[0][0]

    is_scanned = total_text_chars < max(25, total_pages * 15)
    ocr_status = "not_needed"
    ocr_engine = None
    img_counter = 0

    for pno in range(total_pages):
        page = pdf[pno]
        page_num = pno + 1
        ph = page.rect.height or 842.0
        pw = page.rect.width or 595.0

        # Hyperlinks
        for lk in page.get_links():
            if lk.get("uri"):
                hyperlinks.append({"page": page_num, "url": lk["uri"], "text": lk["uri"]})

        # Embedded images (logos, stamps, signatures, photos)
        seen_xrefs = set()
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            try:
                extracted_img = pdf.extract_image(xref)
                img_bytes = extracted_img["image"]
                ext = extracted_img.get("ext", "png")
                w = extracted_img.get("width")
                h = extracted_img.get("height")
                rects = page.get_image_rects(xref)
                bbox = None
                y_ratio = None
                if rects:
                    r = rects[0]
                    bbox = [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]
                    y_ratio = r.y0 / ph
                img_counter += 1
                atype, label = _classify_asset_label(w, h, page_num, y_ratio, img_counter)
                assets.append(_save_asset(doc_id, img_bytes, ext, page_num, atype, label, bbox))
            except Exception:
                continue

        # Tables via PyMuPDF native table finder
        try:
            tf = page.find_tables()
            for ti, tb in enumerate(tf.tables):
                tdata = [[(c or "").strip() for c in row] for row in tb.extract()]
                if any(any(cell for cell in row) for row in tdata):
                    tables.append({
                        "id": f"p{page_num}_tbl_{ti}",
                        "page_number": page_num,
                        "row_count": len(tdata),
                        "col_count": max((len(r) for r in tdata), default=0),
                        "rows": tdata,
                    })
        except Exception:
            pass

        # Text blocks (with formatting + bbox for reconstruction)
        if not is_scanned:
            pd = page_dicts[pno]
            for bi, b in enumerate(pd.get("blocks", [])):
                if b.get("type") != 0:
                    continue
                lines_text = []
                max_size = 0.0
                primary_font = None
                is_bold = False
                is_italic = False
                color_int = 0
                for line in b.get("lines", []):
                    lt = "".join(s.get("text", "") for s in line.get("spans", []))
                    if lt.strip():
                        lines_text.append(lt)
                    for s in line.get("spans", []):
                        sz = s.get("size", 11.0)
                        if sz > max_size:
                            max_size = sz
                            primary_font = s.get("font")
                            color_int = s.get("color", 0)
                        flags = s.get("flags", 0)
                        if flags & 16:
                            is_bold = True
                        if flags & 2:
                            is_italic = True
                full_text = "\n".join(lines_text).strip()
                if not full_text:
                    continue
                bbox = [round(v, 1) for v in b.get("bbox", [0, 0, 0, 0])]
                y_ratio = bbox[1] / ph
                if y_ratio < 0.08 and len(full_text) < 120:
                    btype = "header"
                    if full_text not in headers:
                        headers.append(full_text)
                elif y_ratio > 0.92 and len(full_text) < 120:
                    btype = "footer"
                    if full_text not in footers:
                        footers.append(full_text)
                elif max_size >= body_font + 2.5 or (is_bold and len(full_text) < 100 and "\n" not in full_text):
                    btype = "heading"
                elif re.match(r"^(\d+[\.\)]\s+|[•\-\*]\s+)", full_text):
                    btype = "list_item"
                else:
                    btype = "paragraph"

                blocks.append({
                    "id": f"pdf_p{page_num}_b{bi}",
                    "type": btype,
                    "level": 1 if max_size >= body_font + 5 else (2 if btype == "heading" else None),
                    "page_number": page_num,
                    "index": len(blocks),
                    "text": full_text,
                    "style": f"Font {round(max_size, 1)}pt" + (" Bold" if is_bold else ""),
                    "formatting": {
                        "font_name": primary_font,
                        "font_size": round(max_size, 1),
                        "bold": is_bold,
                        "italic": is_italic,
                        "color": f"#{color_int:06x}",
                        "bbox": bbox,
                        "page_width": round(pw, 1),
                        "page_height": round(ph, 1),
                    },
                    "source_loc": {"kind": "pdf_block", "page_number": page_num, "bbox": bbox},
                })
        else:
            # Scanned page — render and run OCR
            pix = page.get_pixmap(dpi=200)
            img_bytes = pix.tobytes("png")
            # Save rendered page preview image if no extracted image
            if not seen_xrefs:
                img_counter += 1
                assets.append(_save_asset(doc_id, img_bytes, "png", page_num, "scanned_page", f"Scanned Page {page_num}"))
            ocr_res = ocr_image_bytes(img_bytes, "image/png", language_hint)
            ocr_status = ocr_res["status"]
            if ocr_res["engine"]:
                ocr_engine = ocr_res["engine"]
            if ocr_res["note"] and ocr_res["note"] not in notes:
                notes.append(ocr_res["note"])
            if ocr_res["text"]:
                for pi, para in enumerate(re.split(r"\n{2,}", ocr_res["text"])):
                    p_txt = para.strip()
                    if not p_txt:
                        continue
                    blocks.append({
                        "id": f"ocr_p{page_num}_b{pi}",
                        "type": "heading" if pi == 0 and len(p_txt) < 100 else "paragraph",
                        "page_number": page_num,
                        "index": len(blocks),
                        "text": p_txt,
                        "style": "OCR Extracted",
                        "formatting": {"ocr": True},
                        "source_loc": {"kind": "ocr_page", "page_number": page_num},
                    })

    if is_scanned and ocr_status != "completed":
        notes.append("This PDF appears to be scanned/image-based with minimal embedded text.")

    pdf.close()
    return {
        "format": "pdf",
        "page_count": max(1, total_pages),
        "columns": 1,
        "blocks": blocks,
        "tables": tables,
        "headers": headers,
        "footers": footers,
        "hyperlinks": hyperlinks,
        "footnotes": [],
        "assets": assets,
        "is_scanned": is_scanned,
        "ocr_status": ocr_status,
        "ocr_engine": ocr_engine,
        "notes": notes,
    }


def _extract_pptx(doc_id: int, file_path: Path) -> dict[str, Any]:
    prs = Presentation(str(file_path))
    blocks: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    assets: list[dict[str, Any]] = []
    notes: list[str] = []
    img_idx = 0

    for si, slide in enumerate(prs.slides):
        slide_num = si + 1
        for sh_i, shape in enumerate(slide.shapes):
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    is_title = shape == slide.shapes.title
                    blocks.append({
                        "id": f"s{slide_num}_sh{sh_i}",
                        "type": "heading" if is_title else "paragraph",
                        "level": 1 if is_title else None,
                        "page_number": slide_num,
                        "index": len(blocks),
                        "text": txt,
                        "style": "Slide Title" if is_title else "Slide Text",
                        "formatting": {},
                        "source_loc": {"kind": "pptx_shape", "slide_index": si, "shape_index": sh_i},
                    })
            if shape.has_table:
                tbl = shape.table
                rows_data = []
                for ri, row in enumerate(tbl.rows):
                    rd = []
                    for ci, cell in enumerate(row.cells):
                        ct = cell.text.strip()
                        rd.append(ct)
                        if ct:
                            blocks.append({
                                "id": f"s{slide_num}_sh{sh_i}_r{ri}_c{ci}",
                                "type": "table_cell",
                                "page_number": slide_num,
                                "index": len(blocks),
                                "text": ct,
                                "style": "Slide Table Cell",
                                "formatting": {},
                                "source_loc": {"kind": "pptx_table_cell", "slide_index": si, "shape_index": sh_i, "row": ri, "col": ci},
                            })
                    rows_data.append(rd)
                tables.append({
                    "id": f"slide{slide_num}_tbl{sh_i}",
                    "page_number": slide_num,
                    "row_count": len(rows_data),
                    "col_count": max((len(r) for r in rows_data), default=0),
                    "rows": rows_data,
                })
            if shape.shape_type == 13:  # PICTURE
                try:
                    img_idx += 1
                    img = shape.image
                    assets.append(_save_asset(doc_id, img.blob, img.ext, slide_num, "image", f"Slide {slide_num} Image {img_idx}"))
                except Exception:
                    pass
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            blocks.append({
                "id": f"s{slide_num}_notes",
                "type": "footnote",
                "page_number": slide_num,
                "index": len(blocks),
                "text": slide.notes_slide.notes_text_frame.text.strip(),
                "style": "Speaker Notes",
                "formatting": {},
                "source_loc": {"kind": "pptx_notes", "slide_index": si},
            })

    return {
        "format": "pptx",
        "page_count": max(1, len(prs.slides)),
        "columns": 1,
        "blocks": blocks,
        "tables": tables,
        "headers": [],
        "footers": [],
        "hyperlinks": [],
        "footnotes": [],
        "assets": assets,
        "is_scanned": False,
        "ocr_status": "not_needed",
        "ocr_engine": None,
        "notes": notes,
    }


def _extract_xlsx(doc_id: int, file_path: Path) -> dict[str, Any]:
    wb = openpyxl.load_workbook(str(file_path), data_only=False)
    blocks: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    assets: list[dict[str, Any]] = []
    notes: list[str] = ["Formulas (values starting with '=') are preserved and excluded from text proofreading."]

    for si, sheet_name in enumerate(wb.sheetnames):
        ws = wb[sheet_name]
        page_num = si + 1
        blocks.append({
            "id": f"sheet_{si}_title",
            "type": "heading",
            "level": 1,
            "page_number": page_num,
            "index": len(blocks),
            "text": f"Sheet: {sheet_name}",
            "style": "Worksheet Heading",
            "formatting": {"sheet": sheet_name},
            "source_loc": {"kind": "xlsx_sheet_title", "sheet_name": sheet_name},
        })
        rows_data: list[list[str]] = []
        for ri, row in enumerate(ws.iter_rows(values_only=False), start=1):
            vals = []
            has_any = False
            for ci, cell in enumerate(row, start=1):
                v = cell.value
                if v is None:
                    vals.append("")
                else:
                    s = str(v)
                    vals.append(s)
                    has_any = True
                    if isinstance(v, str) and not v.startswith("=") and len(v.strip()) > 0:
                        blocks.append({
                            "id": f"xl_{si}_{cell.coordinate}",
                            "type": "table_cell",
                            "page_number": page_num,
                            "index": len(blocks),
                            "text": v,
                            "style": f"Cell {cell.coordinate}",
                            "formatting": {"sheet": sheet_name, "cell": cell.coordinate},
                            "source_loc": {"kind": "xlsx_cell", "sheet_name": sheet_name, "cell": cell.coordinate},
                        })
            if has_any:
                rows_data.append(vals)
        tables.append({
            "id": f"sheet_{si}",
            "page_number": page_num,
            "sheet_name": sheet_name,
            "row_count": len(rows_data),
            "col_count": max((len(r) for r in rows_data), default=0),
            "rows": rows_data[:200],
        })

        for img_i, img in enumerate(getattr(ws, "_images", [])):
            try:
                data = img._data()
                assets.append(_save_asset(doc_id, data, "png", page_num, "image", f"{sheet_name} Image {img_i + 1}"))
            except Exception:
                pass

    return {
        "format": "xlsx",
        "page_count": max(1, len(wb.sheetnames)),
        "columns": 1,
        "blocks": blocks,
        "tables": tables,
        "headers": [],
        "footers": [],
        "hyperlinks": [],
        "footnotes": [],
        "assets": assets,
        "is_scanned": False,
        "ocr_status": "not_needed",
        "ocr_engine": None,
        "notes": notes,
    }


def _extract_txt(file_path: Path) -> dict[str, Any]:
    raw = file_path.read_bytes()
    try:
        content = raw.decode("utf-8-sig")
        enc = "utf-8"
    except UnicodeDecodeError:
        enc = chardet.detect(raw).get("encoding") or "utf-8"
        try:
            content = raw.decode(enc)
        except Exception:
            content = raw.decode("utf-8", errors="replace")

    blocks: list[dict[str, Any]] = []
    parts = re.split(r"\r?\n\s*\r?\n", content)
    for idx, part in enumerate(parts):
        t = part.strip()
        if not t:
            continue
        btype = "paragraph"
        level = None
        if idx == 0 and len(t) < 120 and "\n" not in t:
            btype = "heading"
            level = 1
        elif t.startswith("#"):
            btype = "heading"
            level = min(3, len(t) - len(t.lstrip("#")))
            t = t.lstrip("#").strip()
        elif re.match(r"^(\d+[\.\)]\s+|[•\-\*]\s+)", t):
            btype = "list_item"
        blocks.append({
            "id": f"txt_{idx}",
            "type": btype,
            "level": level,
            "page_number": 1 + (idx // 18),
            "index": idx,
            "text": t,
            "style": "Heading" if btype == "heading" else "Plain Text",
            "formatting": {"encoding": enc},
            "source_loc": {"kind": "txt_paragraph", "paragraph_index": idx},
        })

    return {
        "format": "txt",
        "page_count": max(1, (len(blocks) + 17) // 18),
        "columns": 1,
        "blocks": blocks,
        "tables": [],
        "headers": [],
        "footers": [],
        "hyperlinks": [],
        "footnotes": [],
        "assets": [],
        "is_scanned": False,
        "ocr_status": "not_needed",
        "ocr_engine": None,
        "notes": [f"Decoded using {enc} encoding."],
    }


def _extract_image(doc_id: int, file_path: Path, ext: str, language_hint: str | None = None) -> dict[str, Any]:
    data = file_path.read_bytes()
    mime = mimetypes.guess_type(str(file_path))[0] or f"image/{ext.lstrip('.')}"
    assets = [_save_asset(doc_id, data, ext.lstrip("."), 1, "scanned_page", f"Original Document Image ({file_path.name})")]
    ocr_res = ocr_image_bytes(data, mime, language_hint)
    blocks: list[dict[str, Any]] = []
    notes = []
    if ocr_res["note"]:
        notes.append(ocr_res["note"])
    if ocr_res["text"]:
        for i, para in enumerate(re.split(r"\n{2,}", ocr_res["text"])):
            pt = para.strip()
            if pt:
                blocks.append({
                    "id": f"img_ocr_{i}",
                    "type": "heading" if i == 0 and len(pt) < 100 else "paragraph",
                    "page_number": 1,
                    "index": i,
                    "text": pt,
                    "style": "OCR Extracted",
                    "formatting": {"ocr": True},
                    "source_loc": {"kind": "image_ocr", "index": i},
                })
    return {
        "format": ext.lstrip("."),
        "page_count": 1,
        "columns": 1,
        "blocks": blocks,
        "tables": [],
        "headers": [],
        "footers": [],
        "hyperlinks": [],
        "footnotes": [],
        "assets": assets,
        "is_scanned": True,
        "ocr_status": ocr_res["status"],
        "ocr_engine": ocr_res["engine"],
        "notes": notes,
    }


def _convert_via_libreoffice(file_path: Path, target_ext: str = "docx") -> Path | None:
    soffice = settings.LIBREOFFICE_CMD or shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    tmp_dir = Path(tempfile.mkdtemp(prefix="bhashaproof_conv_"))
    try:
        subprocess.run(
            [soffice, "--headless", "--convert-to", target_ext, "--outdir", str(tmp_dir), str(file_path)],
            check=True,
            timeout=60,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        out = tmp_dir / f"{file_path.stem}.{target_ext}"
        return out if out.exists() else None
    except Exception:
        return None


def extract_document(doc_id: int, file_path: Path, extension: str, language_hint: str | None = None) -> dict[str, Any]:
    """Dispatch extraction by file extension and attach language detection metadata."""
    ext = extension.lower()
    if ext == ".docx":
        struct = _extract_docx(doc_id, file_path)
    elif ext in (".doc", ".rtf", ".odt"):
        converted = _convert_via_libreoffice(file_path, "docx")
        if converted:
            struct = _extract_docx(doc_id, converted)
            struct["notes"].append(f"Converted legacy {ext.upper()} to DOCX using LibreOffice for structured extraction.")
        else:
            # Best-effort fallback for RTF plain text; clear message for DOC/ODT
            if ext == ".rtf":
                raw = file_path.read_text(encoding="utf-8", errors="replace")
                clean = re.sub(r"\\[a-z]+\d*\s?|[{}]", "", raw).strip()
                struct = {
                    "format": "rtf", "page_count": 1, "columns": 1,
                    "blocks": [{"id": "rtf_0", "type": "paragraph", "page_number": 1, "index": 0, "text": clean, "style": "RTF Text", "formatting": {}, "source_loc": {"kind": "txt_paragraph", "paragraph_index": 0}}] if clean else [],
                    "tables": [], "headers": [], "footers": [], "hyperlinks": [], "footnotes": [], "assets": [],
                    "is_scanned": False, "ocr_status": "not_needed", "ocr_engine": None,
                    "notes": ["LibreOffice not installed; used basic RTF text extraction. Install LibreOffice for full formatting preservation."],
                }
            else:
                return {
                    "format": ext.lstrip("."), "page_count": 1, "columns": 1,
                    "blocks": [], "tables": [], "headers": [], "footers": [], "hyperlinks": [], "footnotes": [], "assets": [],
                    "is_scanned": False, "ocr_status": "not_needed", "ocr_engine": None,
                    "extraction_status": "failed",
                    "notes": [f"Processing {ext.upper()} files requires LibreOffice installed on the server (soffice). Please install LibreOffice or upload a DOCX/PDF copy."],
                    "language_detection": {"primary_language": language_hint or "en", "detected_languages": [], "is_mixed_language": False, "mixed_block_count": 0},
                    "summary": {"blocks": 0, "headings": 0, "paragraphs": 0, "tables": 0, "images": 0, "headers": 0, "footers": 0, "hyperlinks": 0, "footnotes": 0, "word_count": 0},
                }
    elif ext == ".pdf":
        struct = _extract_pdf(doc_id, file_path, language_hint)
    elif ext == ".pptx":
        struct = _extract_pptx(doc_id, file_path)
    elif ext == ".xlsx":
        struct = _extract_xlsx(doc_id, file_path)
    elif ext == ".txt":
        struct = _extract_txt(file_path)
    elif ext in (".jpg", ".jpeg", ".png"):
        struct = _extract_image(doc_id, file_path, ext, language_hint)
    else:
        raise ValueError(f"Unsupported format: {ext}")

    # Language detection across all extracted blocks
    lang_info = detect_document_languages(struct["blocks"])
    if language_hint and language_hint != "auto":
        lang_info["manual_override"] = language_hint
    struct["language_detection"] = lang_info

    # Summary stats
    blocks = struct["blocks"]
    word_count = sum(len((b.get("text") or "").split()) for b in blocks if b.get("type") not in ("header", "footer"))
    struct["summary"] = {
        "blocks": len(blocks),
        "headings": sum(1 for b in blocks if b.get("type") == "heading"),
        "paragraphs": sum(1 for b in blocks if b.get("type") == "paragraph"),
        "list_items": sum(1 for b in blocks if b.get("type") == "list_item"),
        "tables": len(struct["tables"]),
        "images": len(struct["assets"]),
        "headers": len(struct["headers"]),
        "footers": len(struct["footers"]),
        "hyperlinks": len(struct["hyperlinks"]),
        "footnotes": len(struct["footnotes"]),
        "word_count": word_count,
        "columns": struct.get("columns", 1),
    }
    struct["extraction_status"] = "completed" if blocks or struct["assets"] else "partial"
    return struct
