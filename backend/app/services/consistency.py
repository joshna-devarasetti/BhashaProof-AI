"""Cross-Document Consistency Checker.

Compares 2 or more related government documents (e.g., original notification,
translated version, updated circular, department report) to detect:
- Conflicting dates
- Different financial amounts
- Inconsistent reference/memo numbers
- Inconsistent department/authority names
- Missing key sections/headings
- Terminology inconsistencies
Explicitly notes that differences between versions may reflect intentional updates.
"""
from __future__ import annotations
import re
from typing import Any

_DATE_RE = re.compile(r"\b(?:\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}|\d{4}[/\-\.]\d{1,2}[/\-\.]\d{1,2})\b")
_AMOUNT_RE = re.compile(r"(?:₹|Rs\.?|INR|USD|\$|EUR|€|£)\s*[\d,]+(?:\.\d+)?(?:\s*(?:lakh|lakhs|crore|crores|thousand|million|billion))?", re.I)
_REF_RE = re.compile(r"\b[A-Z]{2,}(?:/[A-Z0-9\-]+){2,}\b")
_DEPT_RE = re.compile(r"\b(?:Department|Ministry|Directorate|Commission|Board|Authority)\s+of\s+[A-Z][A-Za-z&\s]{2,40}", re.I)
_PERSON_RE = re.compile(r"\b(?:Shri|Smt\.?|Dr\.?|Mr\.?|Mrs\.?|Ms\.?|Prof\.?)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}")


def _collect_doc_facts(doc_meta: dict[str, Any], blocks: list[dict[str, Any]]) -> dict[str, Any]:
    dates: dict[str, int] = {}
    amounts: dict[str, int] = {}
    refs: dict[str, int] = {}
    depts: dict[str, int] = {}
    persons: dict[str, int] = {}
    headings: list[tuple[str, int]] = []

    for b in blocks:
        txt = b.get("text") or ""
        p = b.get("page_number", 1)
        if b.get("type") == "heading" and txt.strip():
            headings.append((txt.strip(), p))
        for m in _DATE_RE.finditer(txt):
            dates.setdefault(m.group(0), p)
        for m in _AMOUNT_RE.finditer(txt):
            norm = re.sub(r"\s+", " ", m.group(0).strip())
            amounts.setdefault(norm, p)
        for m in _REF_RE.finditer(txt):
            refs.setdefault(m.group(0), p)
        for m in _DEPT_RE.finditer(txt):
            norm = re.sub(r"\s+", " ", m.group(0).strip().rstrip(".,;:"))
            depts.setdefault(norm, p)
        for m in _PERSON_RE.finditer(txt):
            norm = re.sub(r"\s+", " ", m.group(0).strip().rstrip(".,;:"))
            persons.setdefault(norm, p)

    return {
        "id": doc_meta["id"],
        "title": doc_meta["title"],
        "dates": dates,
        "amounts": amounts,
        "refs": refs,
        "depts": depts,
        "persons": persons,
        "headings": headings,
    }


def compare_documents(docs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare pairwise extracted facts across multiple documents."""
    facts = [_collect_doc_facts(d["meta"], d["blocks"]) for d in docs]
    findings: list[dict[str, Any]] = []

    def add_finding(doc_a, doc_b, category, content_a, content_b, location, explanation, severity):
        findings.append({
            "doc_a_id": doc_a["id"],
            "doc_a_title": doc_a["title"],
            "doc_b_id": doc_b["id"],
            "doc_b_title": doc_b["title"],
            "category": category,
            "content_a": content_a,
            "content_b": content_b,
            "location": location,
            "explanation": explanation,
            "severity": severity,
            "note": "Verify whether this difference is an intentional revision/update or an unintended inconsistency.",
        })

    for i in range(len(facts)):
        for j in range(i + 1, len(facts)):
            a, b = facts[i], facts[j]

            # Dates
            a_dates, b_dates = set(a["dates"]), set(b["dates"])
            if a_dates and b_dates and a_dates != b_dates:
                only_a = sorted(a_dates - b_dates)
                only_b = sorted(b_dates - a_dates)
                if only_a or only_b:
                    add_finding(
                        a, b, "date_mismatch",
                        ", ".join(only_a) or "None unique",
                        ", ".join(only_b) or "None unique",
                        f"Page {a['dates'].get(only_a[0], 1) if only_a else 1} / Page {b['dates'].get(only_b[0], 1) if only_b else 1}",
                        "Different date values appear across the two documents. Confirm effective/issuance dates.",
                        "high",
                    )

            # Financial amounts
            a_amt, b_amt = set(a["amounts"]), set(b["amounts"])
            if a_amt and b_amt and a_amt != b_amt:
                only_a = sorted(a_amt - b_amt)
                only_b = sorted(b_amt - a_amt)
                if only_a or only_b:
                    add_finding(
                        a, b, "financial_amount_mismatch",
                        ", ".join(only_a) or "None unique",
                        ", ".join(only_b) or "None unique",
                        f"Page {a['amounts'].get(only_a[0], 1) if only_a else 1} / Page {b['amounts'].get(only_b[0], 1) if only_b else 1}",
                        "Conflicting or revised financial amounts detected between documents.",
                        "critical",
                    )
            elif bool(a_amt) != bool(b_amt):
                add_finding(
                    a, b, "missing_financial_amount",
                    ", ".join(sorted(a_amt)) or "(No amounts found)",
                    ", ".join(sorted(b_amt)) or "(No amounts found)",
                    "Document body",
                    "Financial figures appear in one document but are absent in the compared document.",
                    "medium",
                )

            # Reference numbers
            a_ref, b_ref = set(a["refs"]), set(b["refs"])
            if a_ref and b_ref and a_ref != b_ref:
                only_a = sorted(a_ref - b_ref)
                only_b = sorted(b_ref - a_ref)
                add_finding(
                    a, b, "reference_number_mismatch",
                    ", ".join(only_a) or "None unique",
                    ", ".join(only_b) or "None unique",
                    "Header / Reference lines",
                    "Different official memo or notification reference numbers appear across documents.",
                    "high",
                )

            # Department names
            a_dept, b_dept = set(a["depts"]), set(b["depts"])
            if a_dept and b_dept and a_dept != b_dept:
                only_a = sorted(a_dept - b_dept)
                only_b = sorted(b_dept - a_dept)
                if only_a or only_b:
                    add_finding(
                        a, b, "department_reference_difference",
                        ", ".join(only_a[:4]) or "None unique",
                        ", ".join(only_b[:4]) or "None unique",
                        "Document body / Header",
                        "Department or authority naming differs between documents; check for standardized nomenclature.",
                        "medium",
                    )

            # Personal names / signatories
            a_per, b_per = set(a["persons"]), set(b["persons"])
            if a_per and b_per and a_per != b_per:
                only_a = sorted(a_per - b_per)
                only_b = sorted(b_per - a_per)
                if only_a or only_b:
                    add_finding(
                        a, b, "name_inconsistency",
                        ", ".join(only_a[:4]) or "None unique",
                        ", ".join(only_b[:4]) or "None unique",
                        "Signatory / Body",
                        "Named individuals or signatories differ across documents.",
                        "medium",
                    )

            # Structural heading coverage
            a_h = {h[0].lower() for h in a["headings"]}
            b_h = {h[0].lower() for h in b["headings"]}
            if a_h and b_h:
                miss_in_b = sorted(a_h - b_h)[:5]
                if len(miss_in_b) > 0 and len(a_h & b_h) > 0:
                    add_finding(
                        a, b, "missing_section",
                        "; ".join(miss_in_b),
                        "Not present with matching heading",
                        "Section headings",
                        "Headings found in Document A do not match headings in Document B (may indicate translation or restructuring).",
                        "low",
                    )

    summary = {
        "documents_compared": len(facts),
        "total_differences": len(findings),
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "high": sum(1 for f in findings if f["severity"] == "high"),
        "medium": sum(1 for f in findings if f["severity"] == "medium"),
        "low": sum(1 for f in findings if f["severity"] == "low"),
    }
    return {"findings": findings, "summary": summary}
