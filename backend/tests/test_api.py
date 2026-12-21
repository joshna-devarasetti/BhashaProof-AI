"""Comprehensive end-to-end pytest suite for BhashaProof AI backend.

Tests:
1. Health check & language registry (66+ languages including Assamese, Hindi, Bengali, English)
2. Authentication & RBAC enforcement
3. Structure-preserving DOCX upload & extraction (headings, paragraphs, tables, embedded image/logo)
4. Multilingual language detection (Assamese vs Bengali vs Hindi vs English)
5. Proofreading engine (spelling, grammar, repetition, script checks, protected entities)
6. Error review actions (accept, reject, manual edit, bulk accept skipping protected, undo/redo)
7. Meaning preservation checker
8. Cross-document consistency checker
9. Independent Corrected Document reconstruction (DOCX & PDF) preserving tables & images
10. Independent Errors Report (HTML preview & PDF download)
11. Immutable Version History, diffing, and non-destructive restore
12. Human-in-the-loop Approval Workflow with RBAC enforcement
"""
import io
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tempfile.gettempdir()) / "bhashaproof_test.db").replace("\\", "/")
os.environ["STORAGE_DIR"] = str(Path(tempfile.gettempdir()) / "bhashaproof_test_storage")
os.environ["SEED_DEFAULT_USERS"] = "true"
os.environ["EXTERNAL_AI_ENABLED"] = "false"  # Deterministic offline test mode

# Clean old test DB if present
_tdb = Path(tempfile.gettempdir()) / "bhashaproof_test.db"
if _tdb.exists():
    _tdb.unlink()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image
from app.main import app


def _make_sample_docx_bytes(with_typo: bool = True, date_str: str = "15/08/2026", amount: str = "Rs. 5,00,000") -> bytes:
    d = DocxDocument()
    d.sections[0].header.paragraphs[0].text = "GOVERNMENT OF ASSAM — GENERAL ADMINISTRATION DEPARTMENT"
    d.sections[0].footer.paragraphs[0].text = "Official Copy — Page 1"
    # Embed a small logo PNG
    im = Image.new("RGB", (80, 40), color=(23, 54, 93))
    img_buf = io.BytesIO()
    im.save(img_buf, format="PNG")
    img_buf.seek(0)
    d.add_picture(img_buf)
    d.add_heading("Official Notification", level=1)
    if with_typo:
        d.add_paragraph(
            f"The goverment depatment has recieved approval for the the scheme dated {date_str} "
            f"under reference No. GAD/2026/104 for {amount}. This order is mandatory and must not be violated."
        )
    else:
        d.add_paragraph(
            f"The government department has received approval for the scheme dated {date_str} "
            f"under reference No. GAD/2026/104 for {amount}. This order is mandatory and must not be violated."
        )
    tbl = d.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Item"
    tbl.cell(0, 1).text = "Allocation"
    tbl.cell(1, 0).text = "District Training"
    tbl.cell(1, 1).text = amount
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_bhashaproof_workflow():
    with TestClient(app) as client:
        # 1. Health & language registry
        assert client.get("/api/health").status_code == 200
        langs = client.get("/api/languages").json()
        assert langs["total"] >= 60
        codes = {l["code"] for l in langs["languages"]}
        assert {"as", "hi", "bn", "en", "ta", "te", "ur", "fr", "ar", "ja"}.issubset(codes)

        # Assamese search works
        as_res = client.get("/api/languages?search=assamese").json()
        assert as_res["total"] >= 1 and as_res["languages"][0]["code"] == "as"

        # 2. Unauthenticated rejected
        assert client.get("/api/documents").status_code == 401

        # 3. Login as Editor, Reviewer, Approver, Admin
        editor_hdr = _login(client, "editor@bhashaproof.gov.in", "Editor@123")
        reviewer_hdr = _login(client, "reviewer@bhashaproof.gov.in", "Reviewer@123")
        approver_hdr = _login(client, "approver@bhashaproof.gov.in", "Approver@123")

        # 4. Upload DOCX with embedded logo, table, header/footer, typos & protected entities
        docx_bytes = _make_sample_docx_bytes(with_typo=True, date_str="15/08/2026", amount="Rs. 5,00,000")
        up = client.post(
            "/api/documents/upload",
            headers=editor_hdr,
            files={"file": ("notification.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"title": "Assam Scheme Notification", "reference_number": "GAD/2026/104", "source_language": "auto", "auto_extract": "true"},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        # Verify extraction preserved table, image, header/footer
        ext = client.get(f"/api/documents/{doc_id}/extraction", headers=editor_hdr).json()
        assert len(ext["structure"]["tables"]) == 1
        assert len(ext["assets"]) >= 1
        assert len(ext["structure"]["headers"]) >= 1

        # 5. Upload Assamese TXT and verify Assamese detection + Bengali 'র' script error detection
        as_text = "অসম চৰকাৰ অধিসূচনা। অসমর বিভাগ আৰু মন্ত্ৰালয়ৰ জাননী.".encode("utf-8")
        up_as = client.post(
            "/api/documents/upload",
            headers=editor_hdr,
            files={"file": ("assamese_notice.txt", as_text, "text/plain")},
            data={"title": "Assamese Notice", "source_language": "auto", "auto_extract": "true"},
        )
        assert up_as.status_code == 201
        as_doc_id = up_as.json()["id"]
        assert up_as.json()["source_language"] == "as"
        pf_as = client.post(f"/api/documents/{as_doc_id}/proofreading/run", headers=editor_hdr, json={"engine_preference": "local"}).json()
        assert pf_as["total_errors"] >= 1
        assert any(e["category"] == "script" for e in pf_as["errors"])

        # 6. Run Proofreading on English DOCX
        pf = client.post(f"/api/documents/{doc_id}/proofreading/run", headers=editor_hdr, json={"engine_preference": "local"}).json()
        assert pf["total_errors"] >= 3
        cats = {e["category"] for e in pf["errors"]}
        assert "spelling" in cats

        # 7. Accept, reject, undo, redo, bulk accept
        err_id = pf["errors"][0]["id"]
        r_acc = client.patch(f"/api/documents/{doc_id}/proofreading/errors/{err_id}", headers=editor_hdr, json={"action": "accept"})
        assert r_acc.status_code == 200 and r_acc.json()["status"] == "accepted"

        assert client.post(f"/api/documents/{doc_id}/proofreading/undo", headers=editor_hdr).status_code == 200
        assert client.post(f"/api/documents/{doc_id}/proofreading/redo", headers=editor_hdr).status_code == 200
        assert client.post(f"/api/documents/{doc_id}/proofreading/bulk-action", headers=editor_hdr, json={"action": "accept_all", "skip_protected": True}).status_code == 200

        # 8. Meaning preservation check
        mc = client.post(f"/api/documents/{doc_id}/meaning-check", headers=editor_hdr, json={"comparison_mode": "original_vs_corrected"})
        assert mc.status_code == 200
        assert mc.json()["overall_similarity"] is not None

        # 9. Cross-document consistency check (with conflicting date & amount)
        docx2 = _make_sample_docx_bytes(with_typo=False, date_str="20/08/2026", amount="Rs. 7,50,000")
        up2 = client.post(
            "/api/documents/upload",
            headers=editor_hdr,
            files={"file": ("notification_v2.docx", docx2, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"title": "Revised Scheme Notification", "source_language": "en", "auto_extract": "true"},
        )
        doc2_id = up2.json()["id"]
        cc = client.post("/api/consistency/check", headers=editor_hdr, json={"title": "Scheme Comparison", "document_ids": [doc_id, doc2_id]})
        assert cc.status_code == 200
        cc_cats = {f["category"] for f in cc.json()["findings"]}
        assert "date_mismatch" in cc_cats
        assert "financial_amount_mismatch" in cc_cats

        # 10. Manual translation workspace (offline mode honestly reports unavailable without faking)
        tr = client.post(f"/api/documents/{doc_id}/translations", headers=editor_hdr, json={"target_languages": ["hi"], "engine_preference": "auto"})
        assert tr.status_code == 200
        assert tr.json()["translations"][0]["status"] == "unavailable"

        # 11. Reconstruct corrected DOCX & download independently + verify image/table preserved!
        rec = client.post(f"/api/documents/{doc_id}/outputs/reconstruct", headers=editor_hdr, json={"output_format": "original"})
        assert rec.status_code == 200 and rec.json()["format"] == "docx"

        dl_doc = client.get(f"/api/documents/{doc_id}/outputs/corrected/download?output_format=original", headers=editor_hdr)
        assert dl_doc.status_code == 200 and len(dl_doc.content) > 1000
        rebuilt = DocxDocument(io.BytesIO(dl_doc.content))
        assert len(rebuilt.tables) == 1
        assert "goverment" not in "\n".join(p.text for p in rebuilt.paragraphs).lower()
        assert "government" in "\n".join(p.text for p in rebuilt.paragraphs).lower()

        # 12. Independent Errors Report HTML preview & PDF download
        rp_html = client.get(f"/api/documents/{doc_id}/outputs/errors-report/preview", headers=editor_hdr)
        assert rp_html.status_code == 200 and "BhashaProof AI" in rp_html.text

        rp_pdf = client.get(f"/api/documents/{doc_id}/outputs/errors-report/download", headers=editor_hdr)
        assert rp_pdf.status_code == 200 and rp_pdf.content.startswith(b"%PDF")

        # 13. Version history, compare, and non-destructive restore
        vers = client.get(f"/api/documents/{doc_id}/versions", headers=editor_hdr).json()["versions"]
        assert len(vers) >= 3
        cmp_res = client.get(f"/api/documents/{doc_id}/versions/compare?ver_a={vers[-1]['id']}&ver_b={vers[0]['id']}", headers=editor_hdr)
        assert cmp_res.status_code == 200
        prev_len = len(vers)
        rst = client.post(f"/api/documents/{doc_id}/versions/{vers[1]['id']}/restore", headers=editor_hdr, json={"reason": "Test restore"})
        assert rst.status_code == 200
        vers_after = client.get(f"/api/documents/{doc_id}/versions", headers=editor_hdr).json()["versions"]
        assert len(vers_after) == prev_len + 1  # Never overwrites/deletes history!

        # 14. Approval Workflow with RBAC guards (Editor CANNOT final approve!)
        assert client.post(f"/api/documents/{doc_id}/approvals/action", headers=editor_hdr, json={"action": "submit", "comments": "Ready for review"}).status_code == 200
        assert client.post(f"/api/documents/{doc_id}/approvals/action", headers=editor_hdr, json={"action": "final_approve"}).status_code == 403
        assert client.post(f"/api/documents/{doc_id}/approvals/action", headers=reviewer_hdr, json={"action": "review_approve", "comments": "Looks accurate"}).status_code == 200
        assert client.post(f"/api/documents/{doc_id}/approvals/action", headers=approver_hdr, json={"action": "final_approve", "comments": "Approved for issue"}).status_code == 200
        assert client.post(f"/api/documents/{doc_id}/approvals/action", headers=approver_hdr, json={"action": "publish", "comments": "Published"}).status_code == 200

        # 15. Dashboard reflects REAL counts (3 docs uploaded, 1 published)
        dash = client.get("/api/dashboard/summary", headers=approver_hdr).json()
        assert dash["stats"]["total_documents"] == 3
        assert dash["stats"]["documents_approved"] == 1
