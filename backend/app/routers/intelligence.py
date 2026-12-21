"""Meaning Preservation Checker & Cross-Document Consistency Checker endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ConsistencyReport, Document, MeaningCheck, ProofreadingError, Translation, User
from app.routers.documents import load_structure
from app.schemas import ConsistencyCheckRequest, MeaningCheckRequest
from app.security import get_current_user, log_audit
from app.services.consistency import compare_documents
from app.services.meaning_checker import check_meaning_preservation
from app.services.reconstructor import apply_corrections_to_blocks

router = APIRouter(prefix="/api", tags=["Intelligence"])


@router.post("/documents/{doc_id}/meaning-check")
def run_meaning_check(
    doc_id: int,
    payload: MeaningCheckRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    struct = load_structure(doc)
    orig_blocks = struct.get("blocks", [])
    errs = [
        {"block_id": e.block_id, "start_offset": e.start_offset, "end_offset": e.end_offset,
         "original_text": e.original_text, "suggested_text": e.suggested_text, "final_text": e.final_text, "status": e.status}
        for e in db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).all()
    ]
    corr_blocks, _ = apply_corrections_to_blocks(orig_blocks, errs, struct.get("manual_overrides"))
    corr_map = {b["id"]: b["text"] for b in corr_blocks}

    cross_lingual = False
    pairs = []
    if payload.comparison_mode == "original_vs_corrected":
        for ob in orig_blocks:
            pairs.append({
                "block_id": ob["id"],
                "page_number": ob.get("page_number", 1),
                "original_text": ob.get("text", ""),
                "modified_text": corr_map.get(ob["id"], ob.get("text", "")),
            })
    else:
        tq = db.query(Translation).filter(Translation.document_id == doc.id)
        if payload.target_language:
            tq = tq.filter(Translation.target_language == payload.target_language)
        tr = tq.order_by(Translation.updated_at.desc()).first()
        if not tr:
            raise HTTPException(status_code=404, detail="No translation found for this document. Generate or save a translation first.")
        cross_lingual = True
        tr_map = {s["block_id"]: s.get("translated_text", "") for s in (tr.segments or [])}
        src_blocks = orig_blocks if payload.comparison_mode == "original_vs_translated" else corr_blocks
        for sb in src_blocks:
            pairs.append({
                "block_id": sb["id"],
                "page_number": sb.get("page_number", 1),
                "original_text": sb.get("text", ""),
                "modified_text": tr_map.get(sb["id"], ""),
            })

    res = check_meaning_preservation(pairs, comparison_mode=payload.comparison_mode, cross_lingual=cross_lingual)
    mc = MeaningCheck(
        document_id=doc.id,
        comparison_mode=payload.comparison_mode,
        target_language=payload.target_language,
        engine=res["engine"],
        overall_similarity=res["overall_similarity"],
        risk_level=res["risk_level"],
        findings=res["findings"],
        summary=res["summary"],
        created_by_id=current_user.id,
    )
    db.add(mc)
    db.commit()
    db.refresh(mc)
    log_audit(db, "meaning_check", "document", doc.id, user=current_user, details={"mode": payload.comparison_mode, "risk": res["risk_level"]}, request=request)
    return {
        "id": mc.id,
        "document_id": mc.document_id,
        "comparison_mode": mc.comparison_mode,
        "target_language": mc.target_language,
        "engine": mc.engine,
        "overall_similarity": mc.overall_similarity,
        "risk_level": mc.risk_level,
        "findings": mc.findings,
        "summary": mc.summary,
        "created_at": mc.created_at.isoformat(),
    }


@router.get("/documents/{doc_id}/meaning-checks")
def list_meaning_checks(doc_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(MeaningCheck).filter(MeaningCheck.document_id == doc_id).order_by(MeaningCheck.created_at.desc()).all()
    return {
        "checks": [
            {
                "id": r.id,
                "comparison_mode": r.comparison_mode,
                "target_language": r.target_language,
                "engine": r.engine,
                "overall_similarity": r.overall_similarity,
                "risk_level": r.risk_level,
                "findings": r.findings,
                "summary": r.summary,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/consistency/check")
def run_consistency_check(
    payload: ConsistencyCheckRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    unique_ids = list(dict.fromkeys(payload.document_ids))
    if len(unique_ids) < 2:
        raise HTTPException(status_code=400, detail="Select at least 2 distinct documents to compare.")

    docs_data = []
    for did in unique_ids:
        doc = db.query(Document).filter(Document.id == did).first()
        if not doc:
            raise HTTPException(status_code=404, detail=f"Document #{did} not found.")
        struct = load_structure(doc)
        errs = [
            {"block_id": e.block_id, "start_offset": e.start_offset, "end_offset": e.end_offset,
             "original_text": e.original_text, "suggested_text": e.suggested_text, "final_text": e.final_text, "status": e.status}
            for e in db.query(ProofreadingError).filter(ProofreadingError.document_id == doc.id).all()
        ]
        blocks, _ = apply_corrections_to_blocks(struct.get("blocks", []), errs, struct.get("manual_overrides"))
        docs_data.append({"meta": {"id": doc.id, "title": doc.title}, "blocks": blocks})

    res = compare_documents(docs_data)
    report = ConsistencyReport(
        title=payload.title.strip(),
        document_ids=unique_ids,
        findings=res["findings"],
        summary=res["summary"],
        created_by_id=current_user.id,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    log_audit(db, "consistency_check", "consistency_report", report.id, user=current_user, details={"document_ids": unique_ids}, request=request)
    return {
        "id": report.id,
        "title": report.title,
        "document_ids": report.document_ids,
        "findings": report.findings,
        "summary": report.summary,
        "created_at": report.created_at.isoformat(),
    }


@router.get("/consistency/reports")
def list_consistency_reports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(ConsistencyReport).order_by(ConsistencyReport.created_at.desc()).limit(25).all()
    return {
        "reports": [
            {
                "id": r.id,
                "title": r.title,
                "document_ids": r.document_ids,
                "findings": r.findings,
                "summary": r.summary,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }
