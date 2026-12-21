"""Document upload, management, extraction, structure preview, and asset serving."""
from __future__ import annotations
import hashlib
import json
import mimetypes
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Document, DocumentAsset, ProofreadingError, User
from app.schemas import DocumentAssetOut, DocumentOut, DocumentUpdate
from app.security import get_current_user, log_audit, resolve_storage_path
from app.services.extractor import extract_document
from app.services.proofreader import run_proofreading
from app.services.versioning import create_version_snapshot

router = APIRouter(prefix="/api/documents", tags=["Documents"])


def serialize_document(doc: Document, db: Session) -> DocumentOut:
    err_total = db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).count()
    err_resolved = (
        db.query(ProofreadingError)
        .filter(ProofreadingError.document_id == doc.id, ProofreadingError.status.in_(["accepted", "edited", "rejected"]))
        .count()
    )
    out = DocumentOut.model_validate(doc)
    out.owner_name = doc.owner.full_name if doc.owner else None
    out.error_count = err_total
    out.resolved_error_count = err_resolved
    return out


def load_structure(doc: Document) -> dict:
    if not doc.extracted_structure_key:
        return {"blocks": [], "tables": [], "headers": [], "footers": [], "hyperlinks": [], "footnotes": [], "assets": []}
    p = resolve_storage_path(doc.extracted_structure_key)
    if not p.exists():
        return {"blocks": [], "tables": [], "headers": [], "footers": [], "hyperlinks": [], "footnotes": [], "assets": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_structure(doc: Document, structure: dict) -> str:
    key = doc.extracted_structure_key or f"extracted/doc{doc.id}_structure.json"
    p = resolve_storage_path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(structure, ensure_ascii=False), encoding="utf-8")
    doc.extracted_structure_key = key
    return key


def _run_extraction_for_doc(doc: Document, db: Session, user: User | None, language_hint: str | None = None) -> dict:
    orig_path = resolve_storage_path(doc.storage_key)
    doc.status = "processing"
    db.commit()

    try:
        struct = extract_document(doc.id, orig_path, doc.file_extension, language_hint)
    except Exception as exc:
        doc.extraction_status = "failed"
        doc.status = "uploaded"
        doc.extraction_notes = [f"Extraction error: {exc}"]
        db.commit()
        raise HTTPException(status_code=500, detail=f"Document extraction failed: {exc}")

    # Clear old assets for re-extraction
    db.query(DocumentAsset).filter(DocumentAsset.document_id == doc.id).delete()
    asset_records = []
    for a in struct.get("assets", []):
        rec = DocumentAsset(
            document_id=doc.id,
            asset_type=a["asset_type"],
            filename=a["filename"],
            storage_key=a["storage_key"],
            mime_type=a["mime_type"],
            page_number=a["page_number"],
            width=a.get("width"),
            height=a.get("height"),
            bbox=a.get("bbox"),
            label=a.get("label"),
        )
        db.add(rec)
        db.flush()
        a["id"] = rec.id
        asset_records.append(rec)

    lang_info = struct.get("language_detection") or {}
    if not language_hint or language_hint == "auto":
        doc.source_language = lang_info.get("primary_language", "en")
    else:
        doc.source_language = language_hint
    doc.detected_languages = lang_info.get("detected_languages", [])
    doc.is_mixed_language = bool(lang_info.get("is_mixed_language"))
    doc.is_scanned = bool(struct.get("is_scanned"))
    doc.page_count = int(struct.get("page_count") or 1)
    doc.extraction_status = struct.get("extraction_status", "completed")
    doc.ocr_status = struct.get("ocr_status", "not_needed")
    doc.ocr_engine = struct.get("ocr_engine")
    doc.extraction_notes = struct.get("notes", [])
    doc.extracted_summary = struct.get("summary", {})
    doc.status = "uploaded"

    save_structure(doc, struct)
    db.commit()
    db.refresh(doc)

    # Save version snapshot for extraction
    create_version_snapshot(
        db=db,
        doc=doc,
        version_type="extracted",
        description=f"Structured extraction completed ({doc.extracted_summary.get('blocks', 0)} text blocks, {doc.extracted_summary.get('tables', 0)} tables, {doc.extracted_summary.get('images', 0)} images).",
        blocks=struct.get("blocks", []),
        user=user,
    )
    return struct


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    reference_number: Optional[str] = Form(default=None),
    department: Optional[str] = Form(default=None),
    document_type: Optional[str] = Form(default="Notification"),
    source_language: Optional[str] = Form(default="auto"),
    auto_extract: bool = Form(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    original_name = Path(file.filename).name
    ext = Path(original_name).suffix.lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed types: {', '.join(settings.ALLOWED_EXTENSIONS)}",
        )

    data = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    sha256 = hashlib.sha256(data).hexdigest()
    safe_key = f"originals/{uuid.uuid4().hex}{ext}"
    dest = resolve_storage_path(safe_key)
    dest.write_bytes(data)

    mime = file.content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream"
    doc = Document(
        title=(title or Path(original_name).stem).strip(),
        original_filename=original_name,
        file_extension=ext,
        mime_type=mime,
        file_size=len(data),
        storage_key=safe_key,
        sha256_hash=sha256,
        reference_number=reference_number.strip() if reference_number else None,
        department=(department or (current_user.department if current_user else "General Administration")).strip(),
        document_type=(document_type or "Notification").strip(),
        source_language=None if source_language == "auto" else source_language,
        owner_id=current_user.id if current_user else None,
        status="uploaded",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # Save v1 original immutable record
    create_version_snapshot(
        db=db,
        doc=doc,
        version_type="original",
        description=f"Original document uploaded ({original_name}, {len(data)} bytes).",
        blocks=[],
        user=current_user,
        file_storage_key=safe_key,
    )

    if auto_extract:
        struct = _run_extraction_for_doc(doc, db, current_user, source_language)
        blocks = struct.get("blocks", [])
        if blocks:
            pf_res = run_proofreading(blocks, source_language=source_language or doc.source_language or "auto", engine_preference="auto")
            for err in pf_res["errors"]:
                db.add(ProofreadingError(
                    document_id=doc.id,
                    block_id=err["block_id"],
                    page_number=err["page_number"],
                    paragraph_index=err["paragraph_index"],
                    start_offset=err["start_offset"],
                    end_offset=err["end_offset"],
                    language=err["language"],
                    category=err["category"],
                    original_text=err["original_text"],
                    suggested_text=err["suggested_text"],
                    context_snippet=err.get("context_snippet"),
                    explanation=err["explanation"],
                    confidence=err.get("confidence"),
                    engine=err["engine"],
                    is_protected_entity=bool(err.get("is_protected_entity")),
                    protected_entity_reason=err.get("protected_entity_reason"),
                    status="pending",
                ))
            from datetime import datetime, timezone
            doc.last_proofread_engine = pf_res["engine"]
            doc.last_proofread_at = datetime.now(timezone.utc)
            doc.proofread_notes = pf_res["notes"]
            doc.status = "proofreading_completed"
            db.commit()
            db.refresh(doc)

    log_audit(db, "upload_document", "document", doc.id, user=current_user, details={"filename": original_name, "size": len(data)}, request=request)
    return serialize_document(doc, db)


@router.get("")
def list_documents(
    search: str = Query(default=""),
    language: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    department: str = Query(default=""),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Document)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(or_(Document.title.ilike(like), Document.original_filename.ilike(like), Document.reference_number.ilike(like), Document.department.ilike(like)))
    if language.strip():
        q = q.filter(Document.source_language == language.strip())
    if status_filter.strip():
        q = q.filter(Document.status == status_filter.strip())
    if department.strip():
        q = q.filter(Document.department.ilike(f"%{department.strip()}%"))
    if date_from:
        q = q.filter(Document.created_at >= date_from)
    if date_to:
        q = q.filter(Document.created_at <= f"{date_to}T23:59:59")

    total = q.count()
    items = q.order_by(Document.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [serialize_document(d, db) for d in items],
    }


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return serialize_document(doc, db)


@router.patch("/{doc_id}", response_model=DocumentOut)
def update_document(
    doc_id: int,
    payload: DocumentUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if payload.title is not None:
        doc.title = payload.title.strip()
    if payload.reference_number is not None:
        doc.reference_number = payload.reference_number.strip() or None
    if payload.department is not None:
        doc.department = payload.department.strip()
    if payload.document_type is not None:
        doc.document_type = payload.document_type.strip()
    if payload.source_language is not None:
        doc.source_language = payload.source_language.strip() or None
    db.commit()
    db.refresh(doc)
    log_audit(db, "update_document", "document", doc.id, user=current_user, request=request)
    return serialize_document(doc, db)


@router.post("/{doc_id}/extract")
def extract_document_endpoint(
    doc_id: int,
    request: Request,
    language_hint: str = Query(default="auto"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    struct = _run_extraction_for_doc(doc, db, current_user, language_hint)
    log_audit(db, "extract_document", "document", doc.id, user=current_user, details={"summary": struct.get("summary")}, request=request)
    return {"document": serialize_document(doc, db), "structure": struct}


@router.get("/{doc_id}/extraction")
def get_extraction(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    struct = load_structure(doc)
    assets = [DocumentAssetOut.model_validate(a) for a in doc.assets]
    return {
        "document": serialize_document(doc, db),
        "structure": struct,
        "assets": assets,
    }


@router.get("/{doc_id}/original")
def download_original(
    doc_id: int,
    inline: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = resolve_storage_path(doc.storage_key)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original file not found in storage.")
    disposition = "inline" if inline else "attachment"
    return FileResponse(
        path=str(path),
        media_type=doc.mime_type,
        filename=doc.original_filename,
        headers={"Content-Disposition": f'{disposition}; filename="{doc.original_filename}"'},
    )


@router.get("/{doc_id}/assets/{asset_id}")
def get_asset_file(doc_id: int, asset_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    asset = db.query(DocumentAsset).filter(DocumentAsset.id == asset_id, DocumentAsset.document_id == doc_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    path = resolve_storage_path(asset.storage_key)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Asset file missing from storage.")
    return FileResponse(path=str(path), media_type=asset.mime_type, filename=asset.filename)


@router.delete("/{doc_id}")
def delete_document(
    doc_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    # Open access mode: allow deleting uploaded documents directly
    if current_user is not None and current_user.role != "admin":
        if doc.owner_id != current_user.id:
            raise HTTPException(status_code=403, detail="Only administrators or the document owner can delete this document.")

    title = doc.title
    # Clean stored files safely
    for key in [doc.storage_key, doc.extracted_structure_key, doc.corrected_storage_key]:
        if key:
            p = resolve_storage_path(key)
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass
    for a in doc.assets:
        p = resolve_storage_path(a.storage_key)
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass
    for v in doc.versions:
        if v.snapshot_key:
            p = resolve_storage_path(v.snapshot_key)
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass

    db.delete(doc)
    db.commit()
    log_audit(db, "delete_document", "document", doc_id, user=current_user, details={"title": title}, request=request)
    return {"message": f"Document '{title}' deleted permanently."}
