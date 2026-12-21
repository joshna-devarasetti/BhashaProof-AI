"""Multilingual script-aware language detection with Assamese/Bengali disambiguation
and paragraph-level mixed-language analysis.
"""
from __future__ import annotations
import re
from collections import Counter
from typing import Any
from langdetect import detect_langs, DetectorFactory
from app.languages import LANGUAGE_MAP

DetectorFactory.seed = 42

# Unicode script block definitions
_SCRIPT_RANGES: list[tuple[str, int, int]] = [
    ("Devanagari", 0x0900, 0x097F),
    ("Bengali-Assamese", 0x0980, 0x09FF),
    ("Gurmukhi", 0x0A00, 0x0A7F),
    ("Gujarati", 0x0A80, 0x0AFF),
    ("Odia", 0x0B00, 0x0B7F),
    ("Tamil", 0x0B80, 0x0BFF),
    ("Telugu", 0x0C00, 0x0C7F),
    ("Kannada", 0x0C80, 0x0CFF),
    ("Malayalam", 0x0D00, 0x0D7F),
    ("Sinhala", 0x0D80, 0x0DFF),
    ("Thai", 0x0E00, 0x0E7F),
    ("Tibetan", 0x0F00, 0x0FFF),
    ("Myanmar", 0x1000, 0x109F),
    ("Ethiopic", 0x1200, 0x137F),
    ("Ol Chiki", 0x1C50, 0x1C7F),
    ("Arabic", 0x0600, 0x06FF),
    ("Hebrew", 0x0590, 0x05FF),
    ("Cyrillic", 0x0400, 0x04FF),
    ("Greek", 0x0370, 0x03FF),
    ("Hangul", 0xAC00, 0xD7AF),
    ("Japanese", 0x3040, 0x30FF),
    ("Han", 0x4E00, 0x9FFF),
    ("Latin", 0x0041, 0x024F),
]

# High-confidence lexical cues for Assamese vs Bengali disambiguation
_ASSAMESE_MARKERS = {
    "অসম", "চৰকাৰ", "চৰকাৰী", "আৰু", "কৰি", "হয়", "নহয়", "কৰা", "হৈছে", "কৰিছে",
    "বিভাগ", "অধিসূচনা", "মন্ত্ৰালয়", "কৰ্মচাৰী", "প্ৰতিবেদন", "জাননী", "তাৰিখ", "নিৰ্দেশ",
    "আয়ুক্ত", "সচিব", "উপাযুক্ত", "জিলা", "ৰাজ্য", "আয়োগ", "পৰীক্ষা", "নিযুক্তি",
}
_BENGALI_MARKERS = {
    "সরকার", "সরকারি", "এবং", "করে", "হয়", "নয়", "করা", "হয়েছে", "করেছে",
    "বিভাগ", "বিজ্ঞপ্তি", "মন্ত্রণালয়", "কর্মচারী", "প্রতিবেদন", "তারিখ", "নির্দেশ",
    "কমিশনার", "সচিব", "জেলা", "রাজ্য", "বাংলাদেশ", "পশ্চিমবঙ্গ", "আবেদন",
}

# Hindi vs Marathi cues (both Devanagari)
_MARATHI_MARKERS = {"आणि", "आहे", "नाही", "करण्यात", "शासन", "विभाग", "महाराष्ट्र", "निर्णय", "अधिसूचना"}
_HINDI_MARKERS = {"और", "है", "नहीं", "किया", "गया", "भारत", "विभाग", "अधिसूचना", "मंत्रालय", "सरकार", "कार्यालय", "दिनांक"}
_NEPALI_MARKERS = {"छ", "छैन", "गर्नुहोस्", "नेपाल", "मन्त्रालय", "सूचना", "र"}


def _char_script(ch: str) -> str | None:
    cp = ord(ch)
    for name, start, end in _SCRIPT_RANGES:
        if start <= cp <= end:
            return name
    return None


def analyze_scripts(text: str) -> dict[str, float]:
    counts: Counter[str] = Counter()
    for ch in text:
        s = _char_script(ch)
        if s:
            counts[s] += 1
    total = sum(counts.values())
    if total == 0:
        return {}
    return {k: round(v / total, 4) for k, v in counts.most_common()}


def _disambiguate_bengali_assamese(text: str) -> tuple[str, float]:
    has_as_ra = "ৰ" in text  # U+09F0 Assamese Ra
    has_as_wa = "ৱ" in text  # U+09F1 Assamese Wa
    has_bn_ra = "র" in text  # U+09B0 Bengali Ra
    tokens = set(re.findall(r"[\u0980-\u09FF]+", text))

    as_score = (3.0 if has_as_ra else 0.0) + (3.0 if has_as_wa else 0.0)
    as_score += len(tokens & _ASSAMESE_MARKERS) * 1.5
    bn_score = (3.0 if has_bn_ra else 0.0)
    bn_score += len(tokens & _BENGALI_MARKERS) * 1.5

    if as_score > bn_score:
        conf = min(0.99, 0.6 + (as_score - bn_score) / max(1.0, as_score + bn_score) * 0.39)
        return "as", round(conf, 2)
    elif bn_score > as_score:
        conf = min(0.99, 0.6 + (bn_score - as_score) / max(1.0, as_score + bn_score) * 0.39)
        return "bn", round(conf, 2)
    # Fallback to langdetect if available
    try:
        preds = detect_langs(text)
        for p in preds:
            if p.lang in ("bn", "as"):
                return p.lang, round(float(p.prob), 2)
    except Exception:
        pass
    return "bn", 0.55


def _disambiguate_devanagari(text: str) -> tuple[str, float]:
    if "ळ" in text:
        return "mr", 0.85
    tokens = set(re.findall(r"[\u0900-\u097F]+", text))
    hi_s = len(tokens & _HINDI_MARKERS)
    mr_s = len(tokens & _MARATHI_MARKERS)
    ne_s = len(tokens & _NEPALI_MARKERS)
    best_code, best_score = max([("hi", hi_s), ("mr", mr_s), ("ne", ne_s)], key=lambda x: x[1])
    if best_score > 0:
        return best_code, min(0.95, 0.65 + best_score * 0.08)
    try:
        preds = detect_langs(text)
        for p in preds:
            if p.lang in ("hi", "mr", "ne"):
                return p.lang, round(float(p.prob), 2)
    except Exception:
        pass
    return "hi", 0.70


def detect_segment_language(text: str) -> dict[str, Any]:
    """Detect primary language and script profile for a single paragraph/segment."""
    cleaned = (text or "").strip()
    if len(cleaned) < 2:
        return {"code": "en", "name": "English", "script": "Latin", "confidence": 0.0, "scripts": {}, "is_mixed_segment": False}

    scripts = analyze_scripts(cleaned)
    if not scripts:
        return {"code": "en", "name": "English", "script": "Unknown", "confidence": 0.0, "scripts": {}, "is_mixed_segment": False}

    primary_script, primary_share = next(iter(scripts.items()))

    if primary_script == "Bengali-Assamese":
        code, conf = _disambiguate_bengali_assamese(cleaned)
    elif primary_script == "Devanagari":
        code, conf = _disambiguate_devanagari(cleaned)
    elif primary_script == "Tamil":
        code, conf = "ta", 0.96
    elif primary_script == "Telugu":
        code, conf = "te", 0.96
    elif primary_script == "Kannada":
        code, conf = "kn", 0.96
    elif primary_script == "Malayalam":
        code, conf = "ml", 0.96
    elif primary_script == "Gujarati":
        code, conf = "gu", 0.96
    elif primary_script == "Gurmukhi":
        code, conf = "pa", 0.96
    elif primary_script == "Odia":
        code, conf = "or", 0.96
    elif primary_script == "Sinhala":
        code, conf = "si", 0.95
    elif primary_script == "Thai":
        code, conf = "th", 0.95
    elif primary_script == "Myanmar":
        code, conf = "my", 0.95
    elif primary_script == "Tibetan":
        code, conf = "dz", 0.90
    elif primary_script == "Ol Chiki":
        code, conf = "sat", 0.95
    elif primary_script == "Ethiopic":
        code, conf = "am", 0.92
    elif primary_script == "Hangul":
        code, conf = "ko", 0.96
    elif primary_script == "Japanese":
        code, conf = "ja", 0.95
    elif primary_script == "Han":
        code, conf = "zh", 0.90
    elif primary_script == "Hebrew":
        code, conf = "he", 0.95
    elif primary_script == "Greek":
        code, conf = "el", 0.95
    elif primary_script == "Arabic":
        if any(ch in cleaned for ch in ("ٹ", "ڈ", "ڑ", "ں", "ے", "ھ", "ہ")):
            code, conf = "ur", 0.90
        elif any(ch in cleaned for ch in ("پ", "چ", "ژ", "گ")):
            code, conf = "fa", 0.80
        else:
            code, conf = "ar", 0.85
    elif primary_script == "Cyrillic":
        try:
            preds = detect_langs(cleaned)
            code = preds[0].lang if preds and preds[0].lang in ("ru", "uk", "bg", "sr") else "ru"
            conf = round(float(preds[0].prob), 2) if preds else 0.75
        except Exception:
            code, conf = "ru", 0.75
    else:
        # Latin script — use langdetect
        code, conf = "en", 0.75
        if len(cleaned) >= 12:
            try:
                preds = detect_langs(cleaned)
                if preds:
                    top = preds[0]
                    cand = top.lang
                    if cand == "zh-cn":
                        cand = "zh"
                    elif cand == "zh-tw":
                        cand = "zh-TW"
                    if cand in LANGUAGE_MAP:
                        code = cand
                        conf = round(float(top.prob), 2)
            except Exception:
                pass

    meta = LANGUAGE_MAP.get(code, {"name": code.upper(), "script": primary_script})
    return {
        "code": code,
        "name": meta["name"],
        "script": meta["script"],
        "confidence": conf,
        "scripts": scripts,
        "is_mixed_segment": len([v for v in scripts.values() if v >= 0.12]) > 1,
    }


def detect_document_languages(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate language detection across document blocks, tracking intra-paragraph switches."""
    lang_chars: Counter[str] = Counter()
    lang_meta: dict[str, dict[str, Any]] = {}
    mixed_blocks = 0

    for block in blocks:
        text = (block.get("text") or "").strip()
        if len(text) < 2:
            continue
        info = detect_segment_language(text)
        code = info["code"]
        weight = max(1, len(re.findall(r"\S+", text)))
        lang_chars[code] += weight
        lang_meta[code] = info
        block["detected_language"] = code
        block["detected_script"] = info["script"]
        block["is_mixed_language"] = info["is_mixed_segment"]
        if info["is_mixed_segment"]:
            mixed_blocks += 1

    total = sum(lang_chars.values())
    if total == 0:
        return {
            "primary_language": "en",
            "detected_languages": [{"code": "en", "name": "English", "script": "Latin", "share": 1.0}],
            "is_mixed_language": False,
            "mixed_block_count": 0,
        }

    detected = []
    for code, count in lang_chars.most_common():
        meta = LANGUAGE_MAP.get(code, {"name": code.upper(), "script": lang_meta.get(code, {}).get("script", "Unknown")})
        detected.append({
            "code": code,
            "name": meta["name"],
            "script": meta["script"],
            "share": round(count / total, 4),
        })

    is_mixed = len([d for d in detected if d["share"] >= 0.08]) > 1 or mixed_blocks > 0
    return {
        "primary_language": detected[0]["code"],
        "detected_languages": detected,
        "is_mixed_language": is_mixed,
        "mixed_block_count": mixed_blocks,
    }
