"""Scalable multilingual language registry with transparent capability reporting.

Supports all 22 Scheduled Indian Languages plus major regional and international
languages. Availability for proofreading, OCR, and translation is reported
separately and dynamically based on actually installed/configured engines.
"""
from __future__ import annotations
import shutil
from typing import Any
from app.config import settings


def _has_tesseract() -> bool:
    if settings.TESSERACT_CMD:
        return True
    return shutil.which("tesseract") is not None


def _has_llm() -> bool:
    return bool(settings.EXTERNAL_AI_ENABLED and (settings.GEMINI_API_KEY or settings.OPENAI_API_KEY))


def _has_translation_engine() -> bool:
    return bool(
        (settings.EXTERNAL_AI_ENABLED and (settings.GEMINI_API_KEY or settings.OPENAI_API_KEY))
        or settings.GOOGLE_TRANSLATE_API_KEY
        or settings.LIBRETRANSLATE_URL
    )


def _has_ocr_engine() -> bool:
    return bool(
        _has_tesseract()
        or (settings.EXTERNAL_AI_ENABLED and settings.GEMINI_API_KEY)
        or settings.OCR_SPACE_API_KEY
    )


# Core registry entries: code, name, native_name, script, region, font_family, direction,
# tesseract_code, local_proofread, llm_proofread, local_spell, translation_tier, ocr_tier
_LANGUAGE_SPECS: list[dict[str, Any]] = [
    # Priority Indian languages (All 22 Scheduled Languages)
    {"code": "en", "name": "English", "native_name": "English", "script": "Latin", "region": "International / India", "font_family": "'Inter', 'Noto Sans', Arial, sans-serif", "dir": "ltr", "tess": "eng", "local_proofread": "full_rules", "local_spell": True, "indic": False},
    {"code": "as", "name": "Assamese", "native_name": "অসমীয়া", "script": "Bengali-Assamese", "region": "India (Assam)", "font_family": "'Noto Sans Bengali', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "asm", "local_proofread": "script_rules", "local_spell": False, "indic": True},
    {"code": "hi", "name": "Hindi", "native_name": "हिन्दी", "script": "Devanagari", "region": "India", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "hin", "local_proofread": "script_rules", "local_spell": False, "indic": True},
    {"code": "bn", "name": "Bengali", "native_name": "বাংলা", "script": "Bengali-Assamese", "region": "India / Bangladesh", "font_family": "'Noto Sans Bengali', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "ben", "local_proofread": "script_rules", "local_spell": False, "indic": True},
    {"code": "brx", "name": "Bodo", "native_name": "बर'", "script": "Devanagari", "region": "India (Assam)", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "hin", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "doi", "name": "Dogri", "native_name": "डोगरी", "script": "Devanagari", "region": "India", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "hin", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "gu", "name": "Gujarati", "native_name": "ગુજરાતી", "script": "Gujarati", "region": "India", "font_family": "'Noto Sans Gujarati', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "guj", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "kn", "name": "Kannada", "native_name": "ಕನ್ನಡ", "script": "Kannada", "region": "India", "font_family": "'Noto Sans Kannada', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "kan", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "ks", "name": "Kashmiri", "native_name": "كٲشُر", "script": "Arabic", "region": "India", "font_family": "'Noto Nastaliq Urdu', 'Noto Sans Arabic', sans-serif", "dir": "rtl", "tess": "urd", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "kok", "name": "Konkani", "native_name": "कोंकणी", "script": "Devanagari", "region": "India", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "hin", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "mai", "name": "Maithili", "native_name": "मैथिली", "script": "Devanagari", "region": "India", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "hin", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "ml", "name": "Malayalam", "native_name": "മലയാളം", "script": "Malayalam", "region": "India", "font_family": "'Noto Sans Malayalam', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "mal", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "mni", "name": "Manipuri (Meitei)", "native_name": "মৈতৈলোন্ / ꯃꯩꯇꯩꯂꯣꯟ", "script": "Bengali-Assamese", "region": "India (Manipur)", "font_family": "'Noto Sans Bengali', 'Noto Sans Meetei Mayek', sans-serif", "dir": "ltr", "tess": "ben", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "mr", "name": "Marathi", "native_name": "मराठी", "script": "Devanagari", "region": "India", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "mar", "local_proofread": "script_rules", "local_spell": False, "indic": True},
    {"code": "ne", "name": "Nepali", "native_name": "नेपाली", "script": "Devanagari", "region": "India / Nepal", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "nep", "local_proofread": "script_rules", "local_spell": False, "indic": True},
    {"code": "or", "name": "Odia", "native_name": "ଓଡ଼ିଆ", "script": "Odia", "region": "India", "font_family": "'Noto Sans Oriya', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "ori", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "pa", "name": "Punjabi", "native_name": "ਪੰਜਾਬੀ", "script": "Gurmukhi", "region": "India / Pakistan", "font_family": "'Noto Sans Gurmukhi', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "pan", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "sa", "name": "Sanskrit", "native_name": "संस्कृतम्", "script": "Devanagari", "region": "India", "font_family": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "san", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "sat", "name": "Santali", "native_name": "ᱥᱟᱱᱛᱟᱲᱤ", "script": "Ol Chiki", "region": "India", "font_family": "'Noto Sans Ol Chiki', sans-serif", "dir": "ltr", "tess": None, "local_proofread": "basic_punctuation", "local_spell": False, "indic": True},
    {"code": "sd", "name": "Sindhi", "native_name": "سنڌي / सिन्धी", "script": "Arabic", "region": "India / Pakistan", "font_family": "'Noto Sans Arabic', 'Nirmala UI', sans-serif", "dir": "rtl", "tess": "snd", "local_proofread": "basic_punctuation", "local_spell": False, "indic": True},
    {"code": "ta", "name": "Tamil", "native_name": "தமிழ்", "script": "Tamil", "region": "India / Sri Lanka", "font_family": "'Noto Sans Tamil', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "tam", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "te", "name": "Telugu", "native_name": "తెలుగు", "script": "Telugu", "region": "India", "font_family": "'Noto Sans Telugu', 'Nirmala UI', sans-serif", "dir": "ltr", "tess": "tel", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    {"code": "ur", "name": "Urdu", "native_name": "اردو", "script": "Arabic", "region": "India / Pakistan", "font_family": "'Noto Sans Arabic', 'Noto Nastaliq Urdu', sans-serif", "dir": "rtl", "tess": "urd", "local_proofread": "basic_script", "local_spell": False, "indic": True},
    # Regional Northeast & South Asian languages
    {"code": "kha", "name": "Khasi", "native_name": "Ka Ktien Khasi", "script": "Latin", "region": "India (Meghalaya)", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "eng", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "lus", "name": "Mizo", "native_name": "Mizo ṭawng", "script": "Latin", "region": "India (Mizoram)", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "eng", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "si", "name": "Sinhala", "native_name": "සිංහල", "script": "Sinhala", "region": "Sri Lanka", "font_family": "'Noto Sans Sinhala', sans-serif", "dir": "ltr", "tess": "sin", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "dz", "name": "Dzongkha", "native_name": "རྫོང་ཁ", "script": "Tibetan", "region": "Bhutan", "font_family": "'Noto Sans Tibetan', sans-serif", "dir": "ltr", "tess": "bod", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "my", "name": "Burmese", "native_name": "မြန်မာဘာသာ", "script": "Myanmar", "region": "Myanmar", "font_family": "'Noto Sans Myanmar', sans-serif", "dir": "ltr", "tess": "mya", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    # Major International languages
    {"code": "fr", "name": "French", "native_name": "Français", "script": "Latin", "region": "Europe / International", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "fra", "local_proofread": "basic_rules", "local_spell": True, "indic": False},
    {"code": "de", "name": "German", "native_name": "Deutsch", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "deu", "local_proofread": "basic_rules", "local_spell": True, "indic": False},
    {"code": "es", "name": "Spanish", "native_name": "Español", "script": "Latin", "region": "Europe / Americas", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "spa", "local_proofread": "basic_rules", "local_spell": True, "indic": False},
    {"code": "pt", "name": "Portuguese", "native_name": "Português", "script": "Latin", "region": "Europe / Americas", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "por", "local_proofread": "basic_rules", "local_spell": True, "indic": False},
    {"code": "it", "name": "Italian", "native_name": "Italiano", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "ita", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "nl", "name": "Dutch", "native_name": "Nederlands", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "nld", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "ru", "name": "Russian", "native_name": "Русский", "script": "Cyrillic", "region": "Europe / Asia", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "rus", "local_proofread": "basic_punctuation", "local_spell": True, "indic": False},
    {"code": "uk", "name": "Ukrainian", "native_name": "Українська", "script": "Cyrillic", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "ukr", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "pl", "name": "Polish", "native_name": "Polski", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "pol", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "sv", "name": "Swedish", "native_name": "Svenska", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "swe", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "da", "name": "Danish", "native_name": "Dansk", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "dan", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "no", "name": "Norwegian", "native_name": "Norsk", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "nor", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "fi", "name": "Finnish", "native_name": "Suomi", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "fin", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "el", "name": "Greek", "native_name": "Ελληνικά", "script": "Greek", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "ell", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "tr", "name": "Turkish", "native_name": "Türkçe", "script": "Latin", "region": "Europe / Asia", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "tur", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "cs", "name": "Czech", "native_name": "Čeština", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "ces", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "ro", "name": "Romanian", "native_name": "Română", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "ron", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "hu", "name": "Hungarian", "native_name": "Magyar", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "hun", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "ar", "name": "Arabic", "native_name": "العربية", "script": "Arabic", "region": "Middle East / North Africa", "font_family": "'Noto Sans Arabic', sans-serif", "dir": "rtl", "tess": "ara", "local_proofread": "basic_punctuation", "local_spell": True, "indic": False},
    {"code": "fa", "name": "Persian", "native_name": "فارسی", "script": "Arabic", "region": "Middle East", "font_family": "'Noto Sans Arabic', sans-serif", "dir": "rtl", "tess": "fas", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "he", "name": "Hebrew", "native_name": "עברית", "script": "Hebrew", "region": "Middle East", "font_family": "'Noto Sans Hebrew', sans-serif", "dir": "rtl", "tess": "heb", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "zh", "name": "Chinese (Simplified)", "native_name": "简体中文", "script": "Han", "region": "East Asia", "font_family": "'Noto Sans SC', sans-serif", "dir": "ltr", "tess": "chi_sim", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "zh-TW", "name": "Chinese (Traditional)", "native_name": "繁體中文", "script": "Han", "region": "East Asia", "font_family": "'Noto Sans TC', sans-serif", "dir": "ltr", "tess": "chi_tra", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "ja", "name": "Japanese", "native_name": "日本語", "script": "Japanese", "region": "East Asia", "font_family": "'Noto Sans JP', sans-serif", "dir": "ltr", "tess": "jpn", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "ko", "name": "Korean", "native_name": "한국어", "script": "Hangul", "region": "East Asia", "font_family": "'Noto Sans KR', sans-serif", "dir": "ltr", "tess": "kor", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "th", "name": "Thai", "native_name": "ไทย", "script": "Thai", "region": "Southeast Asia", "font_family": "'Noto Sans Thai', sans-serif", "dir": "ltr", "tess": "tha", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "vi", "name": "Vietnamese", "native_name": "Tiếng Việt", "script": "Latin", "region": "Southeast Asia", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "vie", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "id", "name": "Indonesian", "native_name": "Bahasa Indonesia", "script": "Latin", "region": "Southeast Asia", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "ind", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "ms", "name": "Malay", "native_name": "Bahasa Melayu", "script": "Latin", "region": "Southeast Asia", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "msa", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "tl", "name": "Filipino / Tagalog", "native_name": "Tagalog", "script": "Latin", "region": "Southeast Asia", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "tgl", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "sw", "name": "Swahili", "native_name": "Kiswahili", "script": "Latin", "region": "East Africa", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "swh", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "am", "name": "Amharic", "native_name": "አማርኛ", "script": "Ethiopic", "region": "East Africa", "font_family": "'Noto Sans Ethiopic', sans-serif", "dir": "ltr", "tess": "amh", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "af", "name": "Afrikaans", "native_name": "Afrikaans", "script": "Latin", "region": "Southern Africa", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "afr", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "bg", "name": "Bulgarian", "native_name": "Български", "script": "Cyrillic", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "bul", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "hr", "name": "Croatian", "native_name": "Hrvatski", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "hrv", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "sr", "name": "Serbian", "native_name": "Српски", "script": "Cyrillic", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "srp", "local_proofread": "basic_punctuation", "local_spell": False, "indic": False},
    {"code": "sk", "name": "Slovak", "native_name": "Slovenčina", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "slk", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
    {"code": "sl", "name": "Slovenian", "native_name": "Slovenščina", "script": "Latin", "region": "Europe", "font_family": "'Inter', 'Noto Sans', sans-serif", "dir": "ltr", "tess": "slv", "local_proofread": "basic_rules", "local_spell": False, "indic": False},
]

LANGUAGE_MAP: dict[str, dict[str, Any]] = {item["code"]: item for item in _LANGUAGE_SPECS}


def get_language_info(code: str) -> dict[str, Any]:
    spec = LANGUAGE_MAP.get(code)
    if not spec:
        return {
            "code": code,
            "name": code.upper(),
            "native_name": code,
            "script": "Unknown",
            "region": "Unknown",
            "font_family": "'Inter', 'Noto Sans', sans-serif",
            "direction": "ltr",
            "proofreading": {"status": "limited", "engine": "basic", "notes": "Language not in primary registry; basic checks only."},
            "ocr": {"status": "unavailable", "engine": None, "notes": "No OCR pack configured for this language."},
            "translation": {"status": "configured_only" if _has_translation_engine() else "requires_api_key", "engine": None, "notes": "Requires external translation API key."},
        }

    llm = _has_llm()
    tess = _has_tesseract()
    ocr_api = bool(settings.OCR_SPACE_API_KEY)
    trans = _has_translation_engine()
    lt = bool(settings.LANGUAGETOOL_URL)

    # Proofreading status — honest per-language assessment
    if llm:
        pf_status = "full"
        pf_engine = "gemini" if settings.GEMINI_API_KEY else "openai"
        pf_note = "Context-aware AI proofreading + local linguistic rules."
    elif spec["local_proofread"] == "full_rules":
        pf_status = "standard"
        pf_engine = "local_rules + pyspellchecker" + (" + languagetool" if lt else "")
        pf_note = "Dictionary spell-check, grammar, punctuation & style rules active locally. Configure GEMINI_API_KEY/OPENAI_API_KEY for deep contextual proofreading."
    elif spec["local_proofread"] in ("script_rules", "basic_rules"):
        pf_status = "partial"
        pf_engine = "local_script_rules" + (" + pyspellchecker" if spec["local_spell"] else "")
        pf_note = "Script consistency, punctuation, repetition & common official-term checks active locally. Configure LLM API key for full grammar & semantic proofreading."
    else:
        pf_status = "basic"
        pf_engine = "local_basic_rules"
        pf_note = "Whitespace, punctuation, repetition & formatting checks only. Configure LLM API key for full language proofreading."

    # OCR status
    if tess and spec["tess"]:
        ocr_status = "available"
        ocr_engine = f"tesseract ({spec['tess']})"
        ocr_note = "Local Tesseract OCR binary detected."
    elif settings.EXTERNAL_AI_ENABLED and settings.GEMINI_API_KEY:
        ocr_status = "available_cloud"
        ocr_engine = "gemini_vision"
        ocr_note = "Cloud vision OCR via configured Gemini API."
    elif ocr_api:
        ocr_status = "available_cloud"
        ocr_engine = "ocr_space"
        ocr_note = "Cloud OCR via OCR.space API (limited scripts)."
    else:
        ocr_status = "requires_setup"
        ocr_engine = None
        if spec["tess"]:
            ocr_note = f"Install Tesseract OCR with '{spec['tess']}' traineddata or set GEMINI_API_KEY / OCR_SPACE_API_KEY."
        else:
            ocr_note = "Specialized script; configure GEMINI_API_KEY for vision OCR."

    # Translation status — built-in free gateway works out of the box with zero API keys
    if trans:
        if settings.EXTERNAL_AI_ENABLED and settings.GEMINI_API_KEY:
            tr_engine = "gemini"
        elif settings.EXTERNAL_AI_ENABLED and settings.OPENAI_API_KEY:
            tr_engine = "openai"
        elif settings.GOOGLE_TRANSLATE_API_KEY:
            tr_engine = "google_translate"
        else:
            tr_engine = "libretranslate"
        tr_status = "available"
        tr_note = f"Context-aware translation via {tr_engine}."
    else:
        tr_status = "available"
        tr_engine = "google_free / mymemory"
        tr_note = "Live automatic translation available (any language to any preferred language). Configure GEMINI_API_KEY for formal LLM refinement."

    return {
        "code": spec["code"],
        "name": spec["name"],
        "native_name": spec["native_name"],
        "script": spec["script"],
        "region": spec["region"],
        "font_family": spec["font_family"],
        "direction": spec["dir"],
        "tesseract_code": spec["tess"],
        "proofreading": {"status": pf_status, "engine": pf_engine, "notes": pf_note},
        "ocr": {"status": ocr_status, "engine": ocr_engine, "notes": ocr_note},
        "translation": {"status": tr_status, "engine": tr_engine, "notes": tr_note},
    }


def list_languages(search: str = "", capability: str = "") -> list[dict[str, Any]]:
    q = search.strip().lower()
    results = []
    for spec in _LANGUAGE_SPECS:
        info = get_language_info(spec["code"])
        if q:
            haystack = f"{info['code']} {info['name']} {info['native_name']} {info['script']} {info['region']}".lower()
            if q not in haystack:
                continue
        if capability == "proofreading_full" and info["proofreading"]["status"] not in ("full", "standard"):
            continue
        if capability == "ocr" and info["ocr"]["status"] not in ("available", "available_cloud"):
            continue
        if capability == "translation" and info["translation"]["status"] != "available":
            continue
        results.append(info)
    return results


def get_engine_status() -> dict[str, Any]:
    return {
        "tesseract_available": _has_tesseract(),
        "libreoffice_available": bool(settings.LIBREOFFICE_CMD or shutil.which("soffice") or shutil.which("libreoffice")),
        "gemini_configured": bool(settings.GEMINI_API_KEY),
        "openai_configured": bool(settings.OPENAI_API_KEY),
        "google_translate_configured": bool(settings.GOOGLE_TRANSLATE_API_KEY),
        "libretranslate_configured": bool(settings.LIBRETRANSLATE_URL),
        "languagetool_configured": bool(settings.LANGUAGETOOL_URL),
        "ocr_space_configured": bool(settings.OCR_SPACE_API_KEY),
        "external_ai_enabled": settings.EXTERNAL_AI_ENABLED,
        "local_proofreading_available": True,
        "local_meaning_check_available": True,
        "local_consistency_check_available": True,
        "supported_language_count": len(_LANGUAGE_SPECS),
        "database_dialect": "postgresql" if settings.DATABASE_URL.startswith("postgres") else "sqlite",
    }
