"""Multilingual translation API endpoints — dynamic languages, detection, text & full document translation.

Endpoints:
- GET    /api/translation/languages
- POST   /api/translation/detect
- POST   /api/translation/translate
- POST   /api/translation/document
- POST   /api/translate-text (alias)
- GET    /api/documents/{doc_id}/translations
- POST   /api/documents/{doc_id}/translations
- PATCH  /api/documents/{doc_id}/translations/{translation_id}
- GET    /api/documents/{doc_id}/translations/{translation_id}/download
- DELETE /api/documents/{doc_id}/translations/{translation_id}
"""
from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, ProofreadingError, Translation, User
from app.routers.documents import load_structure
from app.schemas import TranslateRequest, TranslationUpdateRequest
from app.security import get_current_user, log_audit, resolve_storage_path
from app.services.reconstructor import apply_corrections_to_blocks, build_structured_docx, build_structured_pdf
from app.services.translator import (
    TranslationError,
    _lang_direction,
    _lang_font,
    detect_language,
    fetch_supported_languages,
    get_language_name,
    translate_free_text,
    translate_segments,
)

router = APIRouter(prefix="/api", tags=["Translation"])


class DetectRequest(BaseModel):
    text: str | None = None
    document_id: int | None = None


class FreeTextTranslateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=100000)
    source_language: str = "auto"
    target_language: str = Field(..., min_length=2, max_length=20)


class DocumentTranslateBody(BaseModel):
    document_id: int
    source_language: str = "auto"
    target_language: str = Field(..., min_length=2, max_length=20)
    use_corrected: bool = True
    engine_preference: str = "auto"


def _serialize_translation(t: Translation) -> dict:
    return {
        "id": t.id,
        "document_id": t.document_id,
        "source_language": t.source_language,
        "source_language_name": get_language_name(t.source_language),
        "target_language": t.target_language,
        "target_language_name": get_language_name(t.target_language),
        "target_direction": _lang_direction(t.target_language),
        "target_font_family": _lang_font(t.target_language),
        "engine": t.engine,
        "status": t.status,
        "segments": t.segments or [],
        "notes": t.notes or [],
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
    }


def _collect_document_segments(struct: dict, blocks: list[dict]) -> list[dict]:
    """Collect ALL translatable document content: headings, paragraphs, lists, tables, headers, footers, captions."""
    segments: list[dict] = []
    seen_ids: set[str] = set()

    for b in blocks:
        txt = (b.get("text") or "").strip()
        if not txt:
            continue
        bid = b["id"]
        seen_ids.add(bid)
        segments.append({
            "block_id": bid,
            "page_number": b.get("page_number", 1),
            "type": b.get("type", "paragraph"),
            "level": b.get("level"),
            "source_text": txt,
        })

    # Include extracted tables (e.g. from PDFs) that do not have separate table_cell blocks
    for ti, tb in enumerate(struct.get("tables") or []):
        rows = tb.get("rows") or []
        for ri, row in enumerate(rows):
            for ci, cell in enumerate(row):
                cell_txt = str(cell or "").strip()
                if not cell_txt:
                    continue
                docx_id = f"tbl_{ti}_r{ri}_c{ci}"
                pdf_id = f"{tb.get('id', f'table_{ti}')}_r{ri}_c{ci}"
                if docx_id in seen_ids or pdf_id in seen_ids:
                    continue
                seen_ids.add(pdf_id)
                segments.append({
                    "block_id": pdf_id,
                    "page_number": tb.get("page_number", 1),
                    "type": "table_cell",
                    "table_id": tb.get("id", f"table_{ti}"),
                    "table_index": ti,
                    "row": ri,
                    "col": ci,
                    "source_text": cell_txt,
                })
    return segments


def _rebuild_translated_tables_headers_footers(struct: dict, segments: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """Reconstruct translated tables, headers, and footers from translated segments."""
    seg_map = {s["block_id"]: (s.get("translated_text") or s.get("source_text") or "") for s in segments}

    translated_headers = []
    translated_footers = []
    for s in segments:
        t = s.get("type")
        val = (s.get("translated_text") or "").strip()
        if t == "header" and val:
            translated_headers.append(val)
        elif t == "footer" and val:
            translated_footers.append(val)
    if not translated_headers:
        translated_headers = struct.get("headers") or []
    if not translated_footers:
        translated_footers = struct.get("footers") or []

    rebuilt_tables: list[dict] = []
    for ti, tb in enumerate(struct.get("tables") or []):
        orig_rows = tb.get("rows") or []
        new_rows = []
        tb_id = tb.get("id", f"table_{ti}")
        for ri, row in enumerate(orig_rows):
            new_row = []
            for ci, cell in enumerate(row):
                docx_id = f"tbl_{ti}_r{ri}_c{ci}"
                pdf_id = f"{tb_id}_r{ri}_c{ci}"
                if docx_id in seg_map:
                    new_row.append(seg_map[docx_id])
                elif pdf_id in seg_map:
                    new_row.append(seg_map[pdf_id])
                else:
                    new_row.append(cell)
            new_rows.append(new_row)
        rebuilt_tables.append({**tb, "rows": new_rows})

    return rebuilt_tables, translated_headers, translated_footers


def _run_doc_translation(
    doc: Document,
    source_lang: str,
    target_lang: str,
    use_corrected: bool,
    engine_preference: str,
    db: Session,
    request: Request | None,
    current_user: User | None,
) -> Translation:
    struct = load_structure(doc)
    base_blocks = struct.get("blocks", [])
    if not base_blocks and not struct.get("tables"):
        raise HTTPException(
            status_code=400,
            detail="Document has no extracted text content to translate. Upload a document with readable text (or configure OCR for scanned files).",
        )

    if use_corrected:
        errs = [
            {"block_id": e.block_id, "start_offset": e.start_offset, "end_offset": e.end_offset,
             "original_text": e.original_text, "suggested_text": e.suggested_text, "final_text": e.final_text, "status": e.status}
            for e in db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).all()
        ]
        blocks, _ = apply_corrections_to_blocks(base_blocks, errs, struct.get("manual_overrides"))
    else:
        blocks = base_blocks

    source_segments = _collect_document_segments(struct, blocks)
    if not source_segments:
        raise HTTPException(status_code=400, detail="Document contains no translatable text.")

    sl = (source_lang or doc.source_language or "auto").strip()
    try:
        res = translate_segments(source_segments, sl, target_lang, engine_preference)
    except TranslationError as te:
        raise HTTPException(status_code=te.status_code, detail=te.message)

    actual_src = res.get("detected_source_language") or sl
    tr = Translation(
        document_id=doc.id,
        source_language=actual_src if actual_src != "auto" else sl,
        target_language=target_lang,
        engine=res["engine"],
        status=res["status"],
        segments=res["segments"],
        notes=res["notes"],
        created_by_id=current_user.id if current_user else None,
    )
    db.add(tr)
    db.commit()
    db.refresh(tr)

    log_audit(db, "translate_document", "document", doc.id, user=current_user, details={"source": actual_src, "target": target_lang, "engine": res["engine"], "status": res["status"]}, request=request)
    return tr


# ------------------------------------------------------------------
# Dedicated Translation Endpoints
# ------------------------------------------------------------------

@router.get("/translation/languages")
def get_translation_languages(
    search: str = Query(default=""),
    refresh: bool = Query(default=False),
):
    """Dynamically retrieve ALL languages supported by the active translation provider."""
    try:
        return fetch_supported_languages(search=search, force_refresh=refresh)
    except TranslationError as te:
        raise HTTPException(status_code=te.status_code, detail=te.message)


@router.post("/translation/detect")
def detect_translation_language(payload: DetectRequest, db: Session = Depends(get_db)):
    """Automatically detect source language from provided text or uploaded document ID."""
    sample = (payload.text or "").strip()
    if not sample and payload.document_id:
        doc = db.query(Document).filter(Document.id == payload.document_id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        struct = load_structure(doc)
        sample = " ".join((b.get("text") or "") for b in struct.get("blocks", [])[:15]).strip()
    if not sample:
        raise HTTPException(status_code=400, detail="Provide text or a document with extracted text to detect language.")
    try:
        return detect_language(sample)
    except TranslationError as te:
        raise HTTPException(status_code=te.status_code, detail=te.message)


@router.post("/translation/translate")
def translate_text_endpoint(payload: FreeTextTranslateRequest):
    """Translate arbitrary text from any supported source language (or auto-detect) to any target language."""
    try:
        return translate_free_text(payload.text, payload.source_language or "auto", payload.target_language)
    except TranslationError as te:
        raise HTTPException(status_code=te.status_code, detail=te.message)


@router.post("/translation/document")
def translate_document_endpoint(
    payload: DocumentTranslateBody,
    request: Request,
    current_user: User | None = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Translate the complete extracted content of an uploaded document."""
    doc = db.query(Document).filter(Document.id == payload.document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    tr = _run_doc_translation(
        doc, payload.source_language, payload.target_language,
        payload.use_corrected, payload.engine_preference, db, request, current_user,
    )
    return _serialize_translation(tr)


# ------------------------------------------------------------------
# Backward-compatible & Document-scoped Translation Routes
# ------------------------------------------------------------------

@router.post("/translate-text")
def translate_any_text(payload: FreeTextTranslateRequest):
    """Alias for POST /api/translation/translate."""
    try:
        res = translate_free_text(payload.text, payload.source_language or "auto", payload.target_language)
        return {
            **res,
            "detected_source": {"code": res["source_language"], "name": res["source_language_name"]},
        }
    except TranslationError as te:
        raise HTTPException(status_code=te.status_code, detail=te.message)


@router.get("/documents/{doc_id}/translations")
def list_translations(doc_id: int, db: Session = Depends(get_db)):
    items = db.query(Translation).filter(Translation.document_id == doc_id).order_by(Translation.updated_at.desc()).all()
    return {"translations": [_serialize_translation(t) for t in items]}


@router.post("/documents/{doc_id}/translations")
def create_translations(
    doc_id: int,
    payload: TranslateRequest,
    request: Request,
    current_user: User | None = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    created = []
    for target_lang in payload.target_languages:
        tr = _run_doc_translation(
            doc, payload.source_language or "auto", target_lang,
            payload.use_corrected, payload.engine_preference, db, request, current_user,
        )
        created.append(_serialize_translation(tr))
    return {"translations": created}


@router.patch("/documents/{doc_id}/translations/{translation_id}")
def update_translation_segments(
    doc_id: int,
    translation_id: int,
    payload: TranslationUpdateRequest,
    db: Session = Depends(get_db),
):
    tr = db.query(Translation).filter(Translation.id == translation_id, Translation.document_id == doc_id).first()
    if not tr:
        raise HTTPException(status_code=404, detail="Translation not found.")

    updates = {u.block_id: u.translated_text for u in payload.segments}
    tr.segments = [
        {**s, "translated_text": updates[s["block_id"]]} if s["block_id"] in updates else s
        for s in (tr.segments or [])
    ]
    db.commit()
    db.refresh(tr)
    return _serialize_translation(tr)


@router.get("/documents/{doc_id}/translations/{translation_id}/download")
def download_translation(
    doc_id: int,
    translation_id: int,
    fmt: str = Query(default="docx", pattern="^(docx|pdf|txt)$"),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    tr = db.query(Translation).filter(Translation.id == translation_id, Translation.document_id == doc_id).first()
    if not doc or not tr:
        raise HTTPException(status_code=404, detail="Translation not found.")

    struct = load_structure(doc)
    segments = tr.segments or []
    rebuilt_tables, translated_headers, translated_footers = _rebuild_translated_tables_headers_footers(struct, segments)

    blocks = [
        {"id": s["block_id"], "page_number": s.get("page_number", 1), "type": s.get("type", "paragraph"), "level": s.get("level"), "text": s.get("translated_text") or ""}
        for s in segments
    ]
    tgt_name = get_language_name(tr.target_language)
    src_name = get_language_name(tr.source_language)
    safe_title = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in doc.title[:40])
    fname = f"{safe_title}_{tr.target_language}_{uuid.uuid4().hex[:6]}.{fmt}"
    rel_key = f"translated/{fname}"
    out_path = resolve_storage_path(rel_key)

    if fmt == "docx":
        build_structured_docx(
            title=f"{doc.title} ({tgt_name})",
            blocks=blocks,
            tables=rebuilt_tables,
            assets=struct.get("assets"),
            headers=translated_headers,
            footers=translated_footers,
            out_path=out_path,
            include_banner_note=f"Translated from {src_name} to {tgt_name} ({tr.engine}). Verify official entities before issuing.",
        )
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "pdf":
        build_structured_pdf(
            title=f"{doc.title} ({tgt_name})",
            blocks=blocks,
            tables=rebuilt_tables,
            headers=translated_headers,
            footers=translated_footers,
            language_code=tr.target_language,
            out_path=out_path,
            subtitle=f"BhashaProof AI Translation ({src_name} → {tgt_name})",
        )
        media = "application/pdf"
    else:
        lines = []
        if translated_headers:
            lines.append(" | ".join(translated_headers))
            lines.append("-" * 40)
        for b in blocks:
            if b["type"] not in ("header", "footer", "table_cell") and b["text"].strip():
                lines.append(b["text"])
        for tb in rebuilt_tables:
            lines.append("")
            for row in tb.get("rows") or []:
                lines.append(" | ".join(str(c) for c in row))
        if translated_footers:
            lines.append("-" * 40)
            lines.append(" | ".join(translated_footers))
        out_path.write_text("\n\n".join(lines), encoding="utf-8")
        media = "text/plain; charset=utf-8"

    tr.storage_key = rel_key
    db.commit()
    return FileResponse(path=str(out_path), media_type=media, filename=fname)


@router.delete("/documents/{doc_id}/translations/{translation_id}")
def delete_translation(doc_id: int, translation_id: int, db: Session = Depends(get_db)):
    tr = db.query(Translation).filter(Translation.id == translation_id, Translation.document_id == doc_id).first()
    if not tr:
        raise HTTPException(status_code=404, detail="Translation not found.")
    db.delete(tr)
    db.commit()
    return {"message": "Translation removed."}
