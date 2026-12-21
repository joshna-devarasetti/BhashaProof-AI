"""Meaning Preservation Checker.

Compares Original vs Corrected (and Original/Corrected vs Translated) content to catch:
- Changed numbers, percentages, financial amounts, dates, reference codes
- Negation reversals (not, never, no, नहीं, না, নহয়, etc.)
- Obligation/modal shifts (shall/must/mandatory vs may/optional)
- Missing or added substantive information
- Sentence intent / lexical divergence
- Optional LLM semantic verification for cross-lingual comparisons when configured
"""
from __future__ import annotations
import difflib
import json
import math
import re
from collections import Counter
from typing import Any
import httpx
from app.config import settings

_DATE_RE = re.compile(r"\b(?:\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}|\d{4}[/\-\.]\d{1,2}[/\-\.]\d{1,2}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4})\b", re.I)
_AMOUNT_RE = re.compile(r"(?:₹|Rs\.?|INR|USD|\$|EUR|€|£)\s*[\d,]+(?:\.\d+)?(?:\s*(?:lakh|lakhs|crore|crores|thousand|million|billion))?", re.I)
_REF_RE = re.compile(r"\b[A-Z]{2,}(?:/[A-Z0-9\-]+){2,}\b")
_NUM_RE = re.compile(r"(?<![A-Za-z/])\d+(?:,\d+)*(?:\.\d+)?%?(?![A-Za-z/])")
_NEGATION_WORDS = {"not", "no", "never", "neither", "nor", "without", "prohibited", "forbidden", "banned", "deny", "denied", "reject", "rejected", "नहीं", "ना", "নহয়", "নহব", "না", "নয়", "নেই"}
_MANDATORY_MODALS = {"shall", "must", "mandatory", "required", "compulsory", "bound", "obligated", "अनिवार्य", "বাধ্যতামূলক"}
_OPTIONAL_MODALS = {"may", "might", "optional", "recommended", "can", "could", "permitted", "ऐच्छिक"}


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[\w\u0900-\u0DFF]+", (text or "").lower())


def _cosine_similarity(a: str, b: str) -> float:
    ta, tb = Counter(_tokenize(a)), Counter(_tokenize(b))
    if not ta or not tb:
        return 0.0 if (ta or tb) else 1.0
    common = set(ta) & set(tb)
    dot = sum(ta[k] * tb[k] for k in common)
    na = math.sqrt(sum(v * v for v in ta.values()))
    nb = math.sqrt(sum(v * v for v in tb.values()))
    if na == 0 or nb == 0:
        return 0.0
    return round(dot / (na * nb), 3)


def _normalize_num(val: str) -> str:
    return val.replace(",", "").strip().lower()


def _extract_entities(text: str) -> dict[str, list[str]]:
    return {
        "dates": sorted(set(m.group(0) for m in _DATE_RE.finditer(text))),
        "amounts": sorted(set(_normalize_num(m.group(0)) for m in _AMOUNT_RE.finditer(text))),
        "references": sorted(set(m.group(0) for m in _REF_RE.finditer(text))),
        "numbers": sorted(set(_normalize_num(m.group(0)) for m in _NUM_RE.finditer(text))),
    }


def _check_pair_llm(pairs: list[dict[str, str]], mode: str) -> list[dict[str, Any]] | None:
    if not (settings.EXTERNAL_AI_ENABLED and (settings.GEMINI_API_KEY or settings.OPENAI_API_KEY)):
        return None
    sample = pairs[:40]
    prompt = (
        f"Compare original and modified government document segments ({mode}) for MEANING PRESERVATION. "
        "Identify any meaning change, missing info, added info, changed date/number/name/amount, "
        "changed condition/instruction, or intent shift. Return STRICT JSON: "
        "{\"findings\": [{\"block_id\": str, \"category\": str, \"severity\": \"critical|high|medium|low\", "
        "\"original_sentence\": str, \"modified_sentence\": str, \"difference\": str, "
        "\"explanation\": str, \"recommendation\": str}]}. Return empty findings array if meaning is fully preserved.\n"
        f"Segments:\n{json.dumps(sample, ensure_ascii=False)}"
    )
    try:
        if settings.GEMINI_API_KEY:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
            with httpx.Client(timeout=60.0) as client:
                r = client.post(url, params={"key": settings.GEMINI_API_KEY}, json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                })
                r.raise_for_status()
                raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        else:
            url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
            with httpx.Client(timeout=60.0) as client:
                r = client.post(url, headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"}, json={
                    "model": settings.OPENAI_MODEL, "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": prompt}],
                })
                r.raise_for_status()
                raw = r.json()["choices"][0]["message"]["content"]
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.S).strip()
        data = json.loads(cleaned)
        return data.get("findings", []) if isinstance(data, dict) else []
    except Exception:
        return None


def check_meaning_preservation(
    pairs: list[dict[str, Any]],
    comparison_mode: str = "original_vs_corrected",
    cross_lingual: bool = False,
) -> dict[str, Any]:
    """Run deterministic entity/negation/modal/similarity checks (+ optional LLM check)."""
    findings: list[dict[str, Any]] = []
    similarities: list[float] = []
    changed_pairs = []

    for p in pairs:
        bid = p["block_id"]
        orig = (p.get("original_text") or "").strip()
        mod = (p.get("modified_text") or "").strip()
        page_num = p.get("page_number", 1)

        if not orig and not mod:
            continue

        if orig == mod:
            similarities.append(1.0)
            continue

        changed_pairs.append({"block_id": bid, "page_number": page_num, "original_text": orig, "modified_text": mod})

        # Missing / added content checks
        if orig and not mod:
            findings.append({
                "block_id": bid, "page_number": page_num,
                "category": "missing_information", "severity": "critical",
                "original_sentence": orig[:300], "modified_sentence": "(Empty / Removed)",
                "difference": "Entire segment removed",
                "explanation": "Content present in the original document is completely missing in the modified version.",
                "recommendation": "Restore missing content or confirm intentional deletion with the approving authority.",
            })
            similarities.append(0.0)
            continue
        if mod and not orig:
            findings.append({
                "block_id": bid, "page_number": page_num,
                "category": "added_information", "severity": "high",
                "original_sentence": "(None)", "modified_sentence": mod[:300],
                "difference": "New segment added",
                "explanation": "Additional content appears that was not present in the original document.",
                "recommendation": "Verify that the added clause is authorized before approval.",
            })
            similarities.append(0.0)
            continue

        # Explicit entity comparisons (works across languages too!)
        e_orig = _extract_entities(orig)
        e_mod = _extract_entities(mod)

        if e_orig["dates"] != e_mod["dates"]:
            findings.append({
                "block_id": bid, "page_number": page_num,
                "category": "changed_date", "severity": "critical",
                "original_sentence": orig[:260], "modified_sentence": mod[:260],
                "difference": f"Original dates: {e_orig['dates'] or ['none']} → Modified dates: {e_mod['dates'] or ['none']}",
                "explanation": "One or more date values changed or were omitted.",
                "recommendation": "Confirm the exact official date against the original signed record.",
            })

        if e_orig["amounts"] != e_mod["amounts"]:
            findings.append({
                "block_id": bid, "page_number": page_num,
                "category": "changed_amount", "severity": "critical",
                "original_sentence": orig[:260], "modified_sentence": mod[:260],
                "difference": f"Original amounts: {e_orig['amounts'] or ['none']} → Modified amounts: {e_mod['amounts'] or ['none']}",
                "explanation": "A financial figure or currency amount differs between versions.",
                "recommendation": "Do not approve until financial figures are verified verbatim.",
            })

        if e_orig["references"] != e_mod["references"]:
            findings.append({
                "block_id": bid, "page_number": page_num,
                "category": "changed_reference", "severity": "high",
                "original_sentence": orig[:260], "modified_sentence": mod[:260],
                "difference": f"Original refs: {e_orig['references'] or ['none']} → Modified refs: {e_mod['references'] or ['none']}",
                "explanation": "Official memo/notification/reference code was altered.",
                "recommendation": "Keep official reference numbers exact and unchanged.",
            })

        if e_orig["numbers"] != e_mod["numbers"] and e_orig["dates"] == e_mod["dates"] and e_orig["amounts"] == e_mod["amounts"]:
            # Avoid duplicate alerts if only date/amount changed
            missing_n = set(e_orig["numbers"]) - set(e_mod["numbers"])
            added_n = set(e_mod["numbers"]) - set(e_orig["numbers"])
            if missing_n or added_n:
                findings.append({
                    "block_id": bid, "page_number": page_num,
                    "category": "changed_number", "severity": "high",
                    "original_sentence": orig[:260], "modified_sentence": mod[:260],
                    "difference": f"Removed: {sorted(missing_n) or ['none']} | Added: {sorted(added_n) or ['none']}",
                    "explanation": "Numerical values (counts, percentages, clauses, or codes) changed.",
                    "recommendation": "Verify numeric accuracy manually (note script digit conversions if cross-lingual).",
                })

        # Same-language negation, modal, and lexical similarity checks
        if not cross_lingual:
            t_orig = set(_tokenize(orig))
            t_mod = set(_tokenize(mod))
            neg_o = t_orig & _NEGATION_WORDS
            neg_m = t_mod & _NEGATION_WORDS
            if bool(neg_o) != bool(neg_m):
                findings.append({
                    "block_id": bid, "page_number": page_num,
                    "category": "intent_negation_change", "severity": "critical",
                    "original_sentence": orig[:260], "modified_sentence": mod[:260],
                    "difference": f"Negation terms: {sorted(neg_o) or ['none']} → {sorted(neg_m) or ['none']}",
                    "explanation": "Negation polarity appears to have reversed or disappeared, which can invert official instructions.",
                    "recommendation": "Immediate human review required.",
                })

            mand_o = t_orig & _MANDATORY_MODALS
            opt_m = t_mod & _OPTIONAL_MODALS
            if mand_o and opt_m and not (t_mod & _MANDATORY_MODALS):
                findings.append({
                    "block_id": bid, "page_number": page_num,
                    "category": "condition_shift", "severity": "high",
                    "original_sentence": orig[:260], "modified_sentence": mod[:260],
                    "difference": f"Mandatory ({sorted(mand_o)}) changed toward optional ({sorted(opt_m)})",
                    "explanation": "Legal obligation strength appears weakened from mandatory to permissive.",
                    "recommendation": "Verify with legal/issuing authority before approval.",
                })

            sim = _cosine_similarity(orig, mod)
            seq_sim = difflib.SequenceMatcher(None, orig, mod).ratio()
            combined = round((sim + seq_sim) / 2, 3)
            similarities.append(combined)

            if combined < 0.72 and len(orig.split()) >= 4:
                findings.append({
                    "block_id": bid, "page_number": page_num,
                    "category": "meaning_change", "severity": "high" if combined < 0.5 else "medium",
                    "original_sentence": orig[:260], "modified_sentence": mod[:260],
                    "difference": f"Lexical similarity dropped to {round(combined * 100)}%",
                    "explanation": "Substantial wording change detected beyond typical spelling or punctuation corrections.",
                    "recommendation": "Review side-by-side to ensure the original official meaning is preserved.",
                })
        else:
            # Cross-lingual length ratio sanity check
            ratio = len(mod) / max(1, len(orig))
            if ratio < 0.35 or ratio > 2.8:
                findings.append({
                    "block_id": bid, "page_number": page_num,
                    "category": "possible_omission_or_addition", "severity": "medium",
                    "original_sentence": orig[:260], "modified_sentence": mod[:260],
                    "difference": f"Length ratio: {round(ratio, 2)}×",
                    "explanation": "Translated text length differs unusually from source text; information may be missing or expanded.",
                    "recommendation": "Perform bilingual review of this segment.",
                })

    engine = "entity_and_semantic_rules"
    llm_findings = _check_pair_llm(changed_pairs, comparison_mode) if changed_pairs else []
    if llm_findings is not None:
        engine = "entity_rules + llm_semantic"
        existing_sigs = {(f["block_id"], f["category"]) for f in findings}
        for lf in llm_findings:
            sig = (lf.get("block_id"), lf.get("category"))
            if sig not in existing_sigs:
                findings.append({
                    "block_id": lf.get("block_id", ""),
                    "page_number": 1,
                    "category": lf.get("category", "meaning_change"),
                    "severity": lf.get("severity", "medium"),
                    "original_sentence": lf.get("original_sentence", ""),
                    "modified_sentence": lf.get("modified_sentence", ""),
                    "difference": lf.get("difference", ""),
                    "explanation": lf.get("explanation", ""),
                    "recommendation": lf.get("recommendation", "Review carefully."),
                })

    overall_sim = round(sum(similarities) / len(similarities), 3) if similarities else None
    severities = [f["severity"] for f in findings]
    if "critical" in severities:
        risk = "critical"
    elif "high" in severities:
        risk = "high"
    elif "medium" in severities:
        risk = "medium"
    else:
        risk = "low"

    if not findings:
        summary = (
            "No automated entity, negation, or meaning-shift discrepancies were detected. "
            "Human verification is still recommended before official publication."
            if not cross_lingual
            else "All checked dates, amounts, references, and lengths matched across source and translation. "
            "Configure GEMINI_API_KEY/OPENAI_API_KEY for deep cross-lingual semantic verification."
        )
    else:
        summary = (
            f"Detected {len(findings)} potential meaning/fidelity issue(s) "
            f"(Risk level: {risk.upper()}). Review flagged items before approving."
        )

    return {
        "engine": engine,
        "overall_similarity": overall_sim,
        "risk_level": risk,
        "findings": findings,
        "summary": summary,
    }
