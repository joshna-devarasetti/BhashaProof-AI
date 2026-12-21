"""AI Proofreading, Error Highlighting, Interactive Correction, and Undo/Redo endpoints."""
from __future__ import annotations
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CorrectionAction, Document, ProofreadingError, User
from app.routers.documents import load_structure, save_structure
from app.schemas import (
    BulkErrorActionRequest,
    ErrorActionRequest,
    ManualBlockEditRequest,
    ProofreadingErrorOut,
    ProofreadRunRequest,
)
from app.security import get_current_user, log_audit
from app.services.proofreader import run_proofreading
from app.services.reconstructor import apply_corrections_to_blocks
from app.services.versioning import create_version_snapshot

router = APIRouter(prefix="/api/documents/{doc_id}/proofreading", tags=["Proofreading"])


@router.post("/run")
def run_document_proofreading(
    doc_id: int,
    payload: ProofreadRunRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    struct = load_structure(doc)
    blocks = struct.get("blocks", [])
    if not blocks:
        raise HTTPException(
            status_code=400,
            detail="No text content was extracted from this document. Run extraction (or configure OCR for scanned files) first.",
        )

    lang = payload.source_language or doc.source_language or "auto"
    if payload.source_language and payload.source_language != "auto":
        doc.source_language = payload.source_language

    result = run_proofreading(blocks, source_language=lang, engine_preference=payload.engine_preference)

    # Clear prior pending/all errors on rerun
    db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).delete()
    db.query(CorrectionAction).filter(CorrectionAction.document_id == doc.id).delete()

    created: list[ProofreadingError] = []
    for err in result["errors"]:
        rec = ProofreadingError(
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
        )
        db.add(rec)
        created.append(rec)

    doc.last_proofread_engine = result["engine"]
    doc.last_proofread_at = datetime.now(timezone.utc)
    doc.proofread_notes = result["notes"]
    if doc.status in ("uploaded", "processing", "changes_requested"):
        doc.status = "proofreading_completed"
    db.commit()

    # Record version snapshot (AI suggestions stay unapproved — human-in-the-loop!)
    create_version_snapshot(
        db=db,
        doc=doc,
        version_type="proofread",
        description=f"Proofreading completed via {result['engine']}: {len(created)} suggestion(s) flagged for human review.",
        blocks=blocks,
        user=current_user,
    )

    log_audit(db, "run_proofreading", "document", doc.id, user=current_user, details={"engine": result["engine"], "errors_found": len(created)}, request=request)
    return {
        "engine": result["engine"],
        "notes": result["notes"],
        "total_errors": len(created),
        "errors": [ProofreadingErrorOut.model_validate(e) for e in created],
    }


@router.get("/errors")
def list_errors(
    doc_id: int,
    category: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    search: str = Query(default=""),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    q = db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id)
    if category:
        q = q.filter(ProofreadingError.category == category)
    if status_filter:
        q = q.filter(ProofreadingError.status == status_filter)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            (ProofreadingError.original_text.ilike(like))
            | (ProofreadingError.suggested_text.ilike(like))
            | (ProofreadingError.explanation.ilike(like))
        )
    errs = q.order_by(ProofreadingError.page_number, ProofreadingError.paragraph_index, ProofreadingError.start_offset).all()
    all_errs = db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).all()

    struct = load_structure(doc)
    undo_avail = db.query(CorrectionAction).filter(CorrectionAction.document_id == doc.id, CorrectionAction.undone == False).count() > 0
    redo_avail = db.query(CorrectionAction).filter(CorrectionAction.document_id == doc.id, CorrectionAction.undone == True).count() > 0

    return {
        "engine": doc.last_proofread_engine,
        "source_language": doc.source_language,
        "detected_languages": doc.detected_languages or [],
        "notes": doc.proofread_notes or [],
        "last_proofread_at": doc.last_proofread_at.isoformat() if doc.last_proofread_at else None,
        "counts": {
            "total": len(all_errs),
            "pending": sum(1 for e in all_errs if e.status == "pending"),
            "accepted": sum(1 for e in all_errs if e.status == "accepted"),
            "edited": sum(1 for e in all_errs if e.status == "edited"),
            "rejected": sum(1 for e in all_errs if e.status == "rejected"),
            "protected": sum(1 for e in all_errs if e.is_protected_entity),
        },
        "can_undo": undo_avail,
        "can_redo": redo_avail,
        "errors": [ProofreadingErrorOut.model_validate(e) for e in errs],
        "blocks": struct.get("blocks", []),
    }


@router.patch("/errors/{error_id}", response_model=ProofreadingErrorOut)
def update_error(
    doc_id: int,
    error_id: int,
    payload: ErrorActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    err = db.query(ProofreadingError).filter(ProofreadingError.id == error_id, ProofreadingError.document_id == doc_id).first()
    if not err:
        raise HTTPException(status_code=404, detail="Error record not found.")

    prev_state = {"error_id": err.id, "prev_status": err.status, "prev_final": err.final_text}

    if payload.action == "accept":
        err.status = "accepted"
        err.final_text = err.suggested_text
    elif payload.action == "reject":
        err.status = "rejected"
        err.final_text = err.original_text
    elif payload.action == "edit":
        if payload.manual_text is None:
            raise HTTPException(status_code=400, detail="manual_text is required for manual edit.")
        err.status = "edited"
        err.final_text = payload.manual_text
    elif payload.action == "reset":
        err.status = "pending"
        err.final_text = None

    err.reviewed_by_id = current_user.id if current_user else None
    err.reviewed_at = datetime.now(timezone.utc)

    # Clear redo branch on new action
    db.query(CorrectionAction).filter(CorrectionAction.document_id == doc_id, CorrectionAction.undone == True).delete()
    db.add(CorrectionAction(
        document_id=doc_id,
        user_id=current_user.id if current_user else None,
        action_type=payload.action,
        changes=[{**prev_state, "new_status": err.status, "new_final": err.final_text}],
        undone=False,
    ))
    db.commit()
    db.refresh(err)
    return ProofreadingErrorOut.model_validate(err)


@router.post("/bulk-action")
def bulk_error_action(
    doc_id: int,
    payload: BulkErrorActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ProofreadingError).filter(ProofreadingError.document_id == doc_id)
    if payload.action in ("accept_all", "reject_all"):
        q = q.filter(ProofreadingError.status == "pending")
    else:
        if not payload.error_ids:
            raise HTTPException(status_code=400, detail="No errors selected.")
        q = q.filter(ProofreadingError.id.in_(payload.error_ids))

    targets = q.all()
    changes = []
    skipped_protected = 0
    now = datetime.now(timezone.utc)

    for err in targets:
        if payload.action in ("accept", "accept_all") and payload.skip_protected and err.is_protected_entity:
            skipped_protected += 1
            continue
        prev = {"error_id": err.id, "prev_status": err.status, "prev_final": err.final_text}
        if payload.action in ("accept", "accept_all"):
            err.status = "accepted"
            err.final_text = err.suggested_text
        else:
            err.status = "rejected"
            err.final_text = err.original_text
        err.reviewed_by_id = current_user.id if current_user else None
        err.reviewed_at = now
        changes.append({**prev, "new_status": err.status, "new_final": err.final_text})

    if changes:
        db.query(CorrectionAction).filter(CorrectionAction.document_id == doc_id, CorrectionAction.undone == True).delete()
        db.add(CorrectionAction(
            document_id=doc_id, user_id=current_user.id if current_user else None,
            action_type=f"bulk_{payload.action}", changes=changes, undone=False,
        ))
    db.commit()
    return {
        "updated": len(changes),
        "skipped_protected": skipped_protected,
    }


@router.post("/undo")
def undo_action(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    last = (
        db.query(CorrectionAction)
        .filter(CorrectionAction.document_id == doc_id, CorrectionAction.undone == False)
        .order_by(CorrectionAction.id.desc())
        .first()
    )
    if not last:
        raise HTTPException(status_code=400, detail="Nothing to undo.")
    for ch in last.changes:
        err = db.query(ProofreadingError).filter(ProofreadingError.id == ch["error_id"]).first()
        if err:
            err.status = ch["prev_status"]
            err.final_text = ch["prev_final"]
    last.undone = True
    db.commit()
    return {"message": f"Undid action '{last.action_type}' ({len(last.changes)} item(s))."}


@router.post("/redo")
def redo_action(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    nxt = (
        db.query(CorrectionAction)
        .filter(CorrectionAction.document_id == doc_id, CorrectionAction.undone == True)
        .order_by(CorrectionAction.id.asc())
        .first()
    )
    if not nxt:
        raise HTTPException(status_code=400, detail="Nothing to redo.")
    for ch in nxt.changes:
        err = db.query(ProofreadingError).filter(ProofreadingError.id == ch["error_id"]).first()
        if err:
            err.status = ch["new_status"]
            err.final_text = ch["new_final"]
    nxt.undone = False
    db.commit()
    return {"message": f"Redid action '{nxt.action_type}' ({len(nxt.changes)} item(s))."}


@router.post("/manual-block-edit")
def manual_block_edit(
    doc_id: int,
    payload: ManualBlockEditRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    struct = load_structure(doc)
    overrides = struct.get("manual_overrides", {})
    overrides[payload.block_id] = payload.new_text
    struct["manual_overrides"] = overrides
    save_structure(doc, struct)
    db.commit()

    # Build corrected blocks snapshot for version history
    errs = [
        {"block_id": e.block_id, "start_offset": e.start_offset, "end_offset": e.end_offset,
         "original_text": e.original_text, "suggested_text": e.suggested_text, "final_text": e.final_text, "status": e.status}
        for e in db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).all()
    ]
    corr_blocks, _ = apply_corrections_to_blocks(struct.get("blocks", []), errs, overrides)
    create_version_snapshot(
        db=db, doc=doc, version_type="manual_edit",
        description=payload.note or f"Manual text edit on block {payload.block_id}",
        blocks=corr_blocks, user=current_user,
    )
    log_audit(db, "manual_block_edit", "document", doc.id, user=current_user, details={"block_id": payload.block_id}, request=request)
    return {"message": "Manual block edit saved.", "block_id": payload.block_id}
