"""Dashboard summary endpoints — computed strictly from real database records."""
from collections import Counter
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.languages import LANGUAGE_MAP
from app.models import AuditLog, Document, ProofreadingError, Translation, User
from app.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/summary")
def get_dashboard_summary(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs_q = db.query(Document)
    docs = docs_q.order_by(Document.updated_at.desc()).all()

    total_docs = len(docs)
    processed_docs = sum(1 for d in docs if d.extraction_status in ("completed", "partial") and d.last_proofread_at is not None)
    awaiting_review = sum(1 for d in docs if d.status in ("under_review", "proofreading_completed", "changes_requested"))
    approved_docs = sum(1 for d in docs if d.status in ("approved", "published"))

    total_errors = db.query(ProofreadingError).count()
    approved_corrections = db.query(ProofreadingError).filter(ProofreadingError.status.in_(["accepted", "edited"])).count()
    total_translations = db.query(Translation).count()

    # Status distribution
    status_counts = Counter(d.status for d in docs)
    # Language distribution
    lang_counts: Counter[str] = Counter()
    for d in docs:
        code = d.source_language or (d.detected_languages[0]["code"] if d.detected_languages else None)
        if code:
            lang_counts[code] += 1

    lang_dist = [
        {"code": code, "name": LANGUAGE_MAP.get(code, {}).get("name", code.upper()), "count": cnt}
        for code, cnt in lang_counts.most_common(10)
    ]

    def serialize_doc(d: Document):
        ec = db.query(ProofreadingError).filter(ProofreadingError.document_id == d.id).count()
        return {
            "id": d.id,
            "title": d.title,
            "original_filename": d.original_filename,
            "file_extension": d.file_extension,
            "department": d.department,
            "source_language": d.source_language,
            "status": d.status,
            "error_count": ec,
            "page_count": d.page_count,
            "updated_at": d.updated_at.isoformat(),
            "created_at": d.created_at.isoformat(),
            "owner_name": d.owner.full_name if d.owner else "—",
        }

    recent_docs = [serialize_doc(d) for d in docs[:8]]
    pending_approvals = [serialize_doc(d) for d in docs if d.status in ("under_review", "changes_requested")][:8]
    recently_processed = [serialize_doc(d) for d in docs if d.last_proofread_at is not None][:6]

    recent_activity_rows = (
        db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(12).all()
    )
    recent_activity = [
        {
            "id": a.id,
            "action": a.action,
            "resource_type": a.resource_type,
            "resource_id": a.resource_id,
            "user_email": a.user_email or "system",
            "user_role": a.user_role or "system",
            "details": a.details or {},
            "created_at": a.created_at.isoformat(),
        }
        for a in recent_activity_rows
    ]

    return {
        "stats": {
            "total_documents": total_docs,
            "documents_processed": processed_docs,
            "awaiting_review": awaiting_review,
            "documents_approved": approved_docs,
            "total_errors_detected": total_errors,
            "total_corrections_approved": approved_corrections,
            "total_translations": total_translations,
        },
        "status_distribution": [{"status": k, "count": v} for k, v in status_counts.most_common()],
        "language_distribution": lang_dist,
        "recent_documents": recent_docs,
        "pending_approvals": pending_approvals,
        "recently_processed": recently_processed,
        "recent_activity": recent_activity,
    }
