"""Human-in-the-Loop Approval Workflow endpoints with configurable standard/simplified modes."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ApprovalRecord, Document, ProofreadingError, SystemSetting, User
from app.schemas import ApprovalActionRequest
from app.security import get_current_user, log_audit

router = APIRouter(prefix="/api", tags=["Approval Workflow"])


def _get_workflow_mode(db: Session) -> str:
    s = db.query(SystemSetting).filter(SystemSetting.key == "workflow_config").first()
    if s and isinstance(s.value, dict):
        return s.value.get("mode", "standard")
    return "standard"


@router.get("/approvals/queue")
def get_approval_queue(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = (
        db.query(Document)
        .filter(Document.status.in_(["proofreading_completed", "under_review", "changes_requested", "approved", "rejected", "published"]))
        .order_by(Document.updated_at.desc())
        .all()
    )
    items = []
    for d in docs:
        errs = db.query(ProofreadingError).filter(ProofreadingError.document_id == d.id).all()
        items.append({
            "id": d.id,
            "title": d.title,
            "original_filename": d.original_filename,
            "department": d.department,
            "reference_number": d.reference_number,
            "source_language": d.source_language,
            "status": d.status,
            "owner_name": d.owner.full_name if d.owner else "—",
            "total_errors": len(errs),
            "approved_changes": sum(1 for e in errs if e.status in ("accepted", "edited")),
            "rejected_changes": sum(1 for e in errs if e.status == "rejected"),
            "pending_changes": sum(1 for e in errs if e.status == "pending"),
            "updated_at": d.updated_at.isoformat(),
        })
    return {"workflow_mode": _get_workflow_mode(db), "items": items}


@router.get("/documents/{doc_id}/approvals")
def get_document_approvals(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    records = (
        db.query(ApprovalRecord)
        .filter(ApprovalRecord.document_id == doc_id)
        .order_by(ApprovalRecord.created_at.desc())
        .all()
    )
    return {
        "document_id": doc.id,
        "document_title": doc.title,
        "status": doc.status,
        "workflow_mode": _get_workflow_mode(db),
        "history": [
            {
                "id": r.id,
                "action": r.action,
                "from_status": r.from_status,
                "to_status": r.to_status,
                "actor_name": r.actor_name,
                "actor_role": r.actor_role,
                "approved_changes_count": r.approved_changes_count,
                "rejected_changes_count": r.rejected_changes_count,
                "comments": r.comments,
                "created_at": r.created_at.isoformat(),
            }
            for r in records
        ],
    }


@router.post("/documents/{doc_id}/approvals/action")
def perform_approval_action(
    doc_id: int,
    payload: ApprovalActionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    mode = _get_workflow_mode(db)
    role = current_user.role
    action = payload.action
    from_status = doc.status

    # Role-based transition enforcement (AI NEVER auto-approves!)
    if action == "submit":
        if role not in ("editor", "reviewer", "approver", "admin"):
            raise HTTPException(status_code=403, detail="Unauthorized role.")
        to_status = "under_review"
    elif action == "review_approve":
        if role not in ("reviewer", "approver", "admin"):
            raise HTTPException(status_code=403, detail="Only Reviewers, Approvers, or Administrators can endorse reviewed changes.")
        to_status = "under_review" if mode == "standard" else "approved"
    elif action == "return_revision":
        if role not in ("reviewer", "approver", "admin"):
            raise HTTPException(status_code=403, detail="Only Reviewers, Approvers, or Administrators can return documents for revision.")
        to_status = "changes_requested"
    elif action == "final_approve":
        if role not in ("approver", "admin"):
            raise HTTPException(status_code=403, detail="Only Final Approvers or Administrators may grant final document approval.")
        to_status = "approved"
    elif action == "reject":
        if role not in ("reviewer", "approver", "admin"):
            raise HTTPException(status_code=403, detail="Only Reviewers, Approvers, or Administrators may reject a document.")
        to_status = "rejected"
    elif action == "publish":
        if role not in ("approver", "admin"):
            raise HTTPException(status_code=403, detail="Only Final Approvers or Administrators may finalize/publish a document.")
        if doc.status != "approved":
            raise HTTPException(status_code=400, detail="Document must be approved before it can be finalized/published.")
        to_status = "published"
    else:
        raise HTTPException(status_code=400, detail="Invalid approval action.")

    errs = db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).all()
    approved_cnt = sum(1 for e in errs if e.status in ("accepted", "edited"))
    rejected_cnt = sum(1 for e in errs if e.status == "rejected")

    doc.status = to_status
    rec = ApprovalRecord(
        document_id=doc.id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        actor_id=current_user.id,
        actor_name=current_user.full_name,
        actor_role=role,
        approved_changes_count=approved_cnt,
        rejected_changes_count=rejected_cnt,
        comments=(payload.comments or "").strip(),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    log_audit(db, f"approval_{action}", "document", doc.id, user=current_user, details={"from": from_status, "to": to_status, "comments": rec.comments}, request=request)
    return {
        "document_id": doc.id,
        "status": doc.status,
        "record": {
            "id": rec.id,
            "action": rec.action,
            "from_status": rec.from_status,
            "to_status": rec.to_status,
            "actor_name": rec.actor_name,
            "actor_role": rec.actor_role,
            "approved_changes_count": rec.approved_changes_count,
            "rejected_changes_count": rec.rejected_changes_count,
            "comments": rec.comments,
            "created_at": rec.created_at.isoformat(),
        },
    }
