"""Immutable Document Version History, Comparison, and Non-Destructive Restore endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, DocumentVersion, User
from app.routers.documents import load_structure, save_structure
from app.schemas import RestoreVersionRequest
from app.security import get_current_user, log_audit, require_roles
from app.services.versioning import compare_versions, create_version_snapshot, load_version_blocks

router = APIRouter(prefix="/api/documents/{doc_id}/versions", tags=["Version History"])


@router.get("")
def list_versions(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    versions = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc_id)
        .order_by(DocumentVersion.version_number.desc())
        .all()
    )
    return {
        "document_id": doc.id,
        "document_title": doc.title,
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "version_type": v.version_type,
                "description": v.description,
                "status": v.status,
                "modified_by_name": v.modified_by_name,
                "has_file": bool(v.file_storage_key),
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ],
    }


@router.get("/compare")
def compare_doc_versions(
    doc_id: int,
    ver_a: int = Query(...),
    ver_b: int = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    a = db.query(DocumentVersion).filter(DocumentVersion.id == ver_a, DocumentVersion.document_id == doc_id).first()
    b = db.query(DocumentVersion).filter(DocumentVersion.id == ver_b, DocumentVersion.document_id == doc_id).first()
    if not a or not b:
        raise HTTPException(status_code=404, detail="One or both versions not found.")
    return compare_versions(a, b)


@router.post("/{version_id}/restore")
def restore_version(
    doc_id: int,
    version_id: int,
    payload: RestoreVersionRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin", "editor", "approver")),
    db: Session = Depends(get_db),
):
    """Restoring an earlier version creates a NEW version — never deletes history."""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    ver = db.query(DocumentVersion).filter(DocumentVersion.id == version_id, DocumentVersion.document_id == doc_id).first()
    if not doc or not ver:
        raise HTTPException(status_code=404, detail="Document or version not found.")

    restored_blocks = load_version_blocks(ver)
    struct = load_structure(doc)
    if restored_blocks:
        overrides = {b["id"]: b["text"] for b in restored_blocks if b.get("id")}
        struct["manual_overrides"] = overrides
        save_structure(doc, struct)
        db.commit()

    new_ver = create_version_snapshot(
        db=db,
        doc=doc,
        version_type="restored",
        description=f"Restored content from v{ver.version_number} ({ver.version_type}). {payload.reason or ''}".strip(),
        blocks=restored_blocks or struct.get("blocks", []),
        user=current_user,
    )
    log_audit(db, "restore_version", "document", doc.id, user=current_user, details={"restored_from": ver.version_number, "new_version": new_ver.version_number}, request=request)
    return {
        "message": f"Restored v{ver.version_number} as new version v{new_ver.version_number}. Previous history preserved.",
        "new_version_number": new_ver.version_number,
        "new_version_id": new_ver.id,
    }
