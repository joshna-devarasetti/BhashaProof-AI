"""Corrected document reconstruction, preview, download, and independent Errors Report PDF endpoints."""
from __future__ import annotations
import mimetypes
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, DocumentAsset, ProofreadingError, User
from app.routers.documents import load_structure
from app.schemas import ReconstructRequest
from app.security import get_current_user, log_audit, resolve_storage_path
from app.services.reconstructor import apply_corrections_to_blocks, reconstruct_corrected_document
from app.services.report_generator import generate_errors_report_pdf, render_errors_report_html
from app.services.versioning import create_version_snapshot

router = APIRouter(prefix="/api/documents/{doc_id}/outputs", tags=["Outputs & Reports"])


def _get_doc_and_corrected_blocks(doc_id: int, db: Session):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    struct = load_structure(doc)
    errs = db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).order_by(
        ProofreadingError.page_number, ProofreadingError.paragraph_index, ProofreadingError.start_offset
    ).all()
    err_dicts = [
        {
            "id": e.id, "block_id": e.block_id, "page_number": e.page_number,
            "start_offset": e.start_offset, "end_offset": e.end_offset,
            "category": e.category, "original_text": e.original_text,
            "suggested_text": e.suggested_text, "final_text": e.final_text,
            "explanation": e.explanation, "confidence": e.confidence,
            "status": e.status, "is_protected_entity": e.is_protected_entity,
        }
        for e in errs
    ]
    corr_blocks, replacements = apply_corrections_to_blocks(
        struct.get("blocks", []), err_dicts, struct.get("manual_overrides")
    )
    return doc, struct, err_dicts, corr_blocks, replacements


@router.get("/preview")
def get_corrected_preview(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, struct, err_dicts, corr_blocks, replacements = _get_doc_and_corrected_blocks(doc_id, db)
    assets = [
        {"id": a.id, "asset_type": a.asset_type, "filename": a.filename, "page_number": a.page_number, "label": a.label, "width": a.width, "height": a.height}
        for a in db.query(DocumentAsset).filter(DocumentAsset.document_id == doc.id).all()
    ]
    return {
        "document": {
            "id": doc.id, "title": doc.title, "original_filename": doc.original_filename,
            "file_extension": doc.file_extension, "status": doc.status,
            "reference_number": doc.reference_number, "department": doc.department,
            "source_language": doc.source_language, "page_count": doc.page_count,
            "corrected_format": doc.corrected_format,
            "reconstruction_notes": doc.reconstruction_notes or [],
            "has_corrected_file": bool(doc.corrected_storage_key),
        },
        "blocks": corr_blocks,
        "changed_block_ids": list(replacements.keys()),
        "tables": struct.get("tables", []),
        "headers": struct.get("headers", []),
        "footers": struct.get("footers", []),
        "assets": assets,
        "stats": {
            "total_errors": len(err_dicts),
            "accepted": sum(1 for e in err_dicts if e["status"] == "accepted"),
            "edited": sum(1 for e in err_dicts if e["status"] == "edited"),
            "rejected": sum(1 for e in err_dicts if e["status"] == "rejected"),
            "pending": sum(1 for e in err_dicts if e["status"] == "pending"),
            "changed_blocks": len(replacements),
        },
    }


@router.post("/reconstruct")
def reconstruct_document(
    doc_id: int,
    payload: ReconstructRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc, struct, err_dicts, corr_blocks, replacements = _get_doc_and_corrected_blocks(doc_id, db)
    orig_path = resolve_storage_path(doc.storage_key)
    if not orig_path.exists():
        raise HTTPException(status_code=404, detail="Original immutable source file missing.")

    res = reconstruct_corrected_document(
        doc_id=doc.id,
        title=doc.title,
        original_path=orig_path,
        original_ext=doc.file_extension,
        structure=struct,
        corrected_blocks=corr_blocks,
        changed_ids=set(replacements.keys()),
        output_format=payload.output_format,
        language_code=doc.source_language or "en",
    )
    doc.corrected_storage_key = res["storage_key"]
    doc.corrected_format = res["format"]
    doc.reconstruction_notes = res["notes"]
    db.commit()

    create_version_snapshot(
        db=db, doc=doc, version_type="corrected",
        description=f"Reconstructed corrected document ({res['format'].upper()}) with {len(replacements)} updated block(s).",
        blocks=corr_blocks, user=current_user, file_storage_key=res["storage_key"],
    )
    log_audit(db, "reconstruct_document", "document", doc.id, user=current_user, details={"format": res["format"], "changed_blocks": len(replacements)}, request=request)
    return {
        "format": res["format"],
        "filename": res["filename"],
        "notes": res["notes"],
        "changed_blocks": len(replacements),
    }


@router.get("/corrected/download")
def download_corrected_document(
    doc_id: int,
    output_format: str = Query(default="original"),
    request: Request = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Independent Corrected Document download — reconstructs fresh if needed."""
    doc, struct, _, corr_blocks, replacements = _get_doc_and_corrected_blocks(doc_id, db)
    orig_path = resolve_storage_path(doc.storage_key)

    res = reconstruct_corrected_document(
        doc_id=doc.id,
        title=doc.title,
        original_path=orig_path,
        original_ext=doc.file_extension,
        structure=struct,
        corrected_blocks=corr_blocks,
        changed_ids=set(replacements.keys()),
        output_format=output_format,
        language_code=doc.source_language or "en",
    )
    doc.corrected_storage_key = res["storage_key"]
    doc.corrected_format = res["format"]
    doc.reconstruction_notes = res["notes"]
    db.commit()

    out_path = resolve_storage_path(res["storage_key"])
    download_name = f"{doc.title[:50].strip().replace(' ', '_')}_corrected.{res['format']}"
    media = mimetypes.guess_type(download_name)[0] or "application/octet-stream"
    log_audit(db, "download_corrected", "document", doc.id, user=current_user, details={"format": res["format"]}, request=request)
    return FileResponse(path=str(out_path), media_type=media, filename=download_name)


@router.get("/errors-report/preview", response_class=HTMLResponse)
def preview_errors_report(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, _, err_dicts, _, _ = _get_doc_and_corrected_blocks(doc_id, db)
    doc_info = {
        "title": doc.title,
        "original_filename": doc.original_filename,
        "reference_number": doc.reference_number,
        "department": doc.department,
        "detected_languages": doc.detected_languages,
        "source_language": doc.source_language,
        "status": doc.status,
        "last_proofread_engine": doc.last_proofread_engine,
        "page_count": doc.page_count,
    }
    return HTMLResponse(content=render_errors_report_html(doc_info, err_dicts))


@router.get("/errors-report/download")
def download_errors_report_pdf(doc_id: int, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Independent Errors Report (PDF) download."""
    doc, _, err_dicts, _, _ = _get_doc_and_corrected_blocks(doc_id, db)
    doc_info = {
        "title": doc.title,
        "original_filename": doc.original_filename,
        "reference_number": doc.reference_number,
        "department": doc.department,
        "detected_languages": doc.detected_languages,
        "source_language": doc.source_language,
        "status": doc.status,
        "last_proofread_engine": doc.last_proofread_engine,
        "page_count": doc.page_count,
    }
    res = generate_errors_report_pdf(doc.id, doc_info, err_dicts)
    out_path = resolve_storage_path(res["storage_key"])
    download_name = f"{doc.title[:50].strip().replace(' ', '_')}_errors_report.pdf"
    log_audit(db, "download_errors_report", "document", doc.id, user=current_user, request=request)
    return FileResponse(path=str(out_path), media_type="application/pdf", filename=download_name)
