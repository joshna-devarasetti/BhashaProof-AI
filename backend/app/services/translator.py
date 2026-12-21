"""Modular real-API multilingual translation service for BhashaProof AI.

Supports dynamic language retrieval, real language detection, chunked long-document
translation, protected official entity preservation, and strict error handling.

Provider selection (first configured wins, or override via TRANSLATION_PROVIDER):
1. Google Cloud Translation API v2/Advanced (GOOGLE_TRANSLATE_API_KEY)
   - Uses /v2/languages for dynamic supported language list
   - Uses /v2/detect for automatic language detection
   - Uses /v2 for real translation
2. Gemini API (GEMINI_API_KEY) — context-aware LLM translation
3. OpenAI-compatible API (OPENAI_API_KEY) — context-aware LLM translation
4. LibreTranslate server (LIBRETRANSLATE_URL) — uses /languages and /translate
5. Google Translate Public Endpoint (translate.googleapis.com POST client=gtx)
   with MyMemory fallback (133 supported languages out of the box, zero API key required)

NEVER returns fabricated/static/mock translations. Raises TranslationError with clear
machine-readable error codes on configuration, validation, quota, rate-limit, timeout,
or network failures.
"""
from __future__ import annotations
import json
import re
import time
from typing import Any
import httpx

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

from app.config import settings
from app.languages import LANGUAGE_MAP
from app.services.language_detect import detect_segment_language

# Protected official entities masked before translation & restored cleanly afterward
_PROTECTED_RE = re.compile(
    r"(https?://\S+|\b[\w\.\-]+@[\w\.\-]+\.\w+\b|\b[A-Z]{2,}(?:/[A-Z0-9\-]+){2,}\b|(?:₹|Rs\.?|INR|USD|\$|EUR|€|£)\s*[\d,]+(?:\.\d+)?|\b\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}\b)"
)

_RTL_CODES = {"ar", "fa", "he", "iw", "ps", "sd", "ug", "ur", "yi", "ks", "ku", "ckb", "dv"}

_FONT_BY_CODE = {
    "as": "'Noto Sans Bengali', 'Nirmala UI', sans-serif",
    "bn": "'Noto Sans Bengali', 'Nirmala UI', sans-serif",
    "mni": "'Noto Sans Bengali', 'Noto Sans Meetei Mayek', sans-serif",
    "mni-Mtei": "'Noto Sans Meetei Mayek', 'Noto Sans Bengali', sans-serif",
    "hi": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "mr": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "ne": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "sa": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "bho": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "mai": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "doi": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "kok": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "gom": "'Noto Sans Devanagari', 'Nirmala UI', sans-serif",
    "te": "'Noto Sans Telugu', 'Nirmala UI', sans-serif",
    "ta": "'Noto Sans Tamil', 'Nirmala UI', sans-serif",
    "kn": "'Noto Sans Kannada', 'Nirmala UI', sans-serif",
    "ml": "'Noto Sans Malayalam', 'Nirmala UI', sans-serif",
    "gu": "'Noto Sans Gujarati', 'Nirmala UI', sans-serif",
    "pa": "'Noto Sans Gurmukhi', 'Nirmala UI', sans-serif",
    "or": "'Noto Sans Oriya', 'Nirmala UI', sans-serif",
    "si": "'Noto Sans Sinhala', sans-serif",
    "th": "'Noto Sans Thai', sans-serif",
    "my": "'Noto Sans Myanmar', sans-serif",
    "ja": "'Noto Sans JP', sans-serif",
    "ko": "'Noto Sans KR', sans-serif",
    "zh": "'Noto Sans SC', sans-serif",
    "zh-CN": "'Noto Sans SC', sans-serif",
    "zh-TW": "'Noto Sans TC', sans-serif",
    "ar": "'Noto Sans Arabic', sans-serif",
    "ur": "'Noto Nastaliq Urdu', 'Noto Sans Arabic', sans-serif",
    "fa": "'Noto Sans Arabic', sans-serif",
    "he": "'Noto Sans Hebrew', sans-serif",
    "iw": "'Noto Sans Hebrew', sans-serif",
}

# Language alias normalization for Google Translate public/cloud compatibility
_CODE_ALIAS_MAP = {
    "zh": "zh-CN",
    "he": "iw",
    "mni": "mni-Mtei",
    "kok": "gom",
    "tl": "tl",
}

# Simple TTL cache for provider language lists (1 hour)
_LANG_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_LANG_CACHE_TTL = 3600.0


class TranslationError(Exception):
    """Structured translation error mapped cleanly to HTTP status codes."""
    def __init__(self, message: str, error_code: str = "translation_error", status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code


def get_active_provider() -> str:
    """Determine the currently active translation provider from backend env config."""
    if settings.GOOGLE_TRANSLATE_API_KEY:
        return "google_cloud"
    if settings.EXTERNAL_AI_ENABLED and settings.GEMINI_API_KEY:
        return "gemini"
    if settings.EXTERNAL_AI_ENABLED and settings.OPENAI_API_KEY:
        return "openai"
    if settings.LIBRETRANSLATE_URL:
        return "libretranslate"
    return "google_free"


def _lang_direction(code: str) -> str:
    base = code.split("-")[0].lower()
    return "rtl" if (code.lower() in _RTL_CODES or base in _RTL_CODES) else "ltr"


def _lang_font(code: str) -> str:
    if code in _FONT_BY_CODE:
        return _FONT_BY_CODE[code]
    base = code.split("-")[0].lower()
    if base in _FONT_BY_CODE:
        return _FONT_BY_CODE[base]
    return "'Noto Sans', 'Inter', Arial, sans-serif"


def _enrich_lang(code: str, name: str) -> dict[str, Any]:
    meta = LANGUAGE_MAP.get(code) or LANGUAGE_MAP.get(code.split("-")[0]) or {}
    return {
        "code": code,
        "name": name,
        "native_name": meta.get("native_name", name),
        "script": meta.get("script", "Standard"),
        "region": meta.get("region", "Global"),
        "direction": meta.get("dir", _lang_direction(code)),
        "font_family": meta.get("font_family", _lang_font(code)),
        "translation": {"status": "available", "engine": get_active_provider(), "notes": "Supported by active translation provider."},
        "proofreading": {"status": "standard" if code == "en" else "partial", "engine": "local_rules", "notes": "Local proofreading checks."},
        "ocr": {"status": "requires_setup", "engine": None, "notes": "Configure OCR engine for scanned docs."},
    }


def fetch_supported_languages(search: str = "", force_refresh: bool = False) -> dict[str, Any]:
    """Dynamically retrieve supported languages from the active translation provider."""
    provider = get_active_provider()
    now = time.time()

    cached = _LANG_CACHE.get(provider)
    if cached and not force_refresh and (now - cached[0]) < _LANG_CACHE_TTL:
        payload = cached[1]
    else:
        languages: list[dict[str, Any]] = []
        provider_label = provider
        fallback_note = None

        if provider == "google_cloud":
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.get(
                        "https://translation.googleapis.com/language/translate/v2/languages",
                        params={"key": settings.GOOGLE_TRANSLATE_API_KEY, "target": "en"},
                    )
                if resp.status_code in (400, 401, 403):
                    raise TranslationError(
                        "Google Cloud Translation API key is invalid or unauthorized. Verify GOOGLE_TRANSLATE_API_KEY in backend/.env.",
                        error_code="invalid_api_key",
                        status_code=401,
                    )
                resp.raise_for_status()
                raw_langs = resp.json().get("data", {}).get("languages", [])
                languages = [_enrich_lang(l["language"], l.get("name") or l["language"]) for l in raw_langs]
                provider_label = "Google Cloud Translation API"
            except TranslationError:
                raise
            except Exception as exc:
                fallback_note = f"Failed to fetch Google Cloud language list ({exc}); using cached catalog."
                languages = _load_google_public_languages()

        elif provider == "libretranslate":
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.get(f"{settings.LIBRETRANSLATE_URL.rstrip('/')}/languages")
                    resp.raise_for_status()
                    raw_langs = resp.json()
                languages = [_enrich_lang(l["code"], l.get("name") or l["code"]) for l in raw_langs]
                provider_label = "LibreTranslate"
            except Exception as exc:
                raise TranslationError(
                    f"Could not connect to LibreTranslate server at {settings.LIBRETRANSLATE_URL}: {exc}",
                    error_code="provider_unreachable",
                    status_code=503,
                )

        elif provider in ("gemini", "openai"):
            # LLM providers support the full 133-language catalog
            languages = _load_google_public_languages()
            provider_label = "Gemini API" if provider == "gemini" else "OpenAI-Compatible API"

        else:
            languages = _load_google_public_languages()
            provider_label = "Google Translate (Free Gateway)"

        languages.sort(key=lambda x: x["name"].lower())
        payload = {
            "provider": provider,
            "provider_label": provider_label,
            "total": len(languages),
            "languages": languages,
            "note": fallback_note,
            "api_key_configured": provider != "google_free",
        }
        _LANG_CACHE[provider] = (now, payload)

    items = payload["languages"]
    q = search.strip().lower()
    if q:
        items = [
            l for l in items
            if q in f"{l['code']} {l['name']} {l['native_name']} {l['script']} {l['region']}".lower()
        ]
    return {
        "provider": payload["provider"],
        "provider_label": payload["provider_label"],
        "api_key_configured": payload["api_key_configured"],
        "total": len(items),
        "all_count": payload["total"],
        "note": payload["note"],
        "languages": items,
    }


def _load_google_public_languages() -> list[dict[str, Any]]:
    """Load the full 133-language supported catalog from deep_translator's GoogleTranslator dict."""
    try:
        from deep_translator import GoogleTranslator
        raw_map = GoogleTranslator().get_supported_languages(as_dict=True)
        out = []
        seen = set()
        for name, code in raw_map.items():
            if code in seen:
                continue
            seen.add(code)
            display_name = name.title()
            display_name = display_name.replace("(Simplified)", "(Simplified)").replace("(Traditional)", "(Traditional)")
            out.append(_enrich_lang(code, display_name))
        return out
    except Exception:
        # Emergency minimal fallback only if deep_translator import fails
        return [_enrich_lang(code, meta["name"]) for code, meta in LANGUAGE_MAP.items()]


def get_language_name(code: str) -> str:
    if not code or code == "auto":
        return "Auto-Detected"
    if code in LANGUAGE_MAP:
        return LANGUAGE_MAP[code]["name"]
    try:
        info = fetch_supported_languages()
        for l in info["languages"]:
            if l["code"].lower() == code.lower():
                return l["name"]
    except Exception:
        pass
    return code.upper()


def _normalize_code(code: str, provider: str) -> str:
    if not code or code == "auto":
        return "auto"
    c = code.strip()
    if provider in ("google_free", "google_cloud"):
        return _CODE_ALIAS_MAP.get(c, c)
    if provider == "libretranslate":
        return c.split("-")[0].lower()
    return c


def _validate_language_code(code: str, role: str) -> None:
    if role == "source" and (not code or code == "auto"):
        return
    if not code or len(code.strip()) < 2:
        raise TranslationError(f"Missing or invalid {role} language code.", error_code=f"invalid_{role}_language", status_code=400)
    try:
        supported = fetch_supported_languages()
        valid_codes = {l["code"].lower() for l in supported["languages"]}
        # Also allow aliases like zh -> zh-CN, he -> iw
        alias_target = _CODE_ALIAS_MAP.get(code, code).lower()
        if code.lower() not in valid_codes and alias_target not in valid_codes:
            raise TranslationError(
                f"Unsupported {role} language code '{code}' for provider '{supported['provider_label']}'. "
                "Please select a language from the dropdown.",
                error_code=f"unsupported_{role}_language",
                status_code=400,
            )
    except TranslationError:
        raise
    except Exception:
        pass


def _mask_entities(text: str) -> tuple[str, list[tuple[str, str]]]:
    placeholders: list[tuple[str, str]] = []
    def repl(m: re.Match[str]) -> str:
        token = f"BPENT{len(placeholders)}X"
        placeholders.append((token, m.group(0)))
        return f" {token} "
    return _PROTECTED_RE.sub(repl, text), placeholders


def _unmask_entities(text: str, placeholders: list[tuple[str, str]]) -> str:
    out = text
    for token, original in placeholders:
        out = re.sub(rf"\b{re.escape(token)}\b", lambda _m, val=original: f" {val} ", out, flags=re.I)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:!?।])", r"\1", out)
    return out.strip()


def _chunk_text(text: str, max_chars: int = 2400) -> list[str]:
    """Split long text cleanly along paragraph or sentence boundaries while preserving order."""
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_chars:
        split_at = remaining.rfind("\n\n", 0, max_chars)
        if split_at == -1:
            split_at = remaining.rfind("\n", 0, max_chars)
        if split_at == -1:
            split_at = remaining.rfind(". ", 0, max_chars)
        if split_at == -1:
            split_at = remaining.rfind("। ", 0, max_chars)
        if split_at == -1:
            split_at = remaining.rfind(" ", 0, max_chars)
        if split_at <= 0:
            split_at = max_chars
        chunks.append(remaining[:split_at + 1])
        remaining = remaining[split_at + 1:]
    if remaining:
        chunks.append(remaining)
    return chunks


def _handle_http_error(exc: httpx.HTTPStatusError, provider_name: str) -> TranslationError:
    code = exc.response.status_code
    body = ""
    try:
        body = exc.response.text[:300]
    except Exception:
        pass
    if code == 429:
        return TranslationError(
            f"{provider_name} rate limit or quota exceeded (HTTP 429). Please wait a moment and retry.",
            error_code="rate_limit",
            status_code=429,
        )
    if code in (401, 403):
        return TranslationError(
            f"{provider_name} rejected the request (HTTP {code}): check your API key, billing, or quota in backend/.env.",
            error_code="invalid_api_key_or_quota",
            status_code=code,
        )
    if code == 400:
        return TranslationError(
            f"{provider_name} rejected the request (HTTP 400): unsupported language or malformed text. {body}",
            error_code="bad_request",
            status_code=400,
        )
    return TranslationError(
        f"{provider_name} error (HTTP {code}): {body or 'Unexpected upstream response.'}",
        error_code="provider_error",
        status_code=502,
    )


def _translate_single_gtx(client: httpx.Client, text: str, source_lang: str, target_lang: str) -> tuple[str, str]:
    """Translate via Google Translate POST client=gtx endpoint (supports 133 languages, no API key)."""
    if not text.strip():
        return "", source_lang
    masked, entities = _mask_entities(text)
    sl = _normalize_code(source_lang, "google_free")
    tl = _normalize_code(target_lang, "google_free")
    chunks = _chunk_text(masked, max_chars=2400)

    parts: list[str] = []
    detected = sl
    for ch in chunks:
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                resp = client.post(
                    "https://translate.googleapis.com/translate_a/single",
                    params={"client": "gtx", "sl": sl, "tl": tl, "dt": "t"},
                    data={"q": ch},
                )
                if resp.status_code == 429 and attempt == 0:
                    time.sleep(0.8)
                    continue
                resp.raise_for_status()
                data = resp.json()
                part = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])
                if len(data) > 2 and isinstance(data[2], str) and data[2]:
                    detected = data[2]
                parts.append(part)
                last_exc = None
                break
            except httpx.HTTPStatusError as exc:
                raise _handle_http_error(exc, "Google Translate")
            except Exception as exc:
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.4)
        if last_exc is not None:
            raise last_exc

    joined = "".join(parts)
    return _unmask_entities(joined, entities), detected


def _translate_single_mymemory(client: httpx.Client, text: str, source_lang: str, target_lang: str) -> tuple[str, str]:
    if not text.strip():
        return "", source_lang
    masked, entities = _mask_entities(text)
    sl = source_lang
    if not sl or sl == "auto":
        local_det = detect_segment_language(text)
        sl = local_det["code"] or "en"
    tl = target_lang
    if sl.lower() == tl.lower():
        return text, sl
    chunks = _chunk_text(masked, max_chars=450)
    parts: list[str] = []
    for ch in chunks:
        params: dict[str, str] = {"q": ch, "langpair": f"{sl}|{tl}"}
        if settings.MYMEMORY_EMAIL:
            params["de"] = settings.MYMEMORY_EMAIL
        resp = client.get("https://api.mymemory.translated.net/get", params=params)
        if resp.status_code == 429:
            raise TranslationError(
                "Free translation daily limit reached (HTTP 429). Configure GOOGLE_TRANSLATE_API_KEY or GEMINI_API_KEY in backend/.env for higher limits.",
                "rate_limit",
                429,
            )
        resp.raise_for_status()
        data = resp.json()
        if data.get("responseStatus") not in (200, "200", None):
            detail = data.get("responseDetails") or "Unsupported language pair or quota limit."
            raise TranslationError(f"MyMemory error: {detail}", "provider_error", 502)
        tr = (data.get("responseData") or {}).get("translatedText", "")
        if not tr or "MYMEMORY WARNING:" in tr.upper():
            raise TranslationError(
                "Free MyMemory daily quota exhausted. Configure GOOGLE_TRANSLATE_API_KEY or GEMINI_API_KEY in backend/.env.",
                "rate_limit",
                429,
            )
        parts.append(tr)
    return _unmask_entities(" ".join(parts), entities), sl


def detect_language(text: str) -> dict[str, Any]:
    """Detect language of text using active provider (+ script analyzer fallback)."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise TranslationError("Cannot detect language of empty text.", error_code="empty_text", status_code=400)

    provider = get_active_provider()
    sample = cleaned[:1000]

    # 1. Google Cloud Translation API v2 detect
    if provider == "google_cloud":
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    "https://translation.googleapis.com/language/translate/v2/detect",
                    params={"key": settings.GOOGLE_TRANSLATE_API_KEY},
                    json={"q": sample},
                )
                resp.raise_for_status()
                det = resp.json()["data"]["detections"][0][0]
                code = det["language"]
                return {
                    "code": code,
                    "name": get_language_name(code),
                    "confidence": round(float(det.get("confidence", 0.9)), 2),
                    "provider": "google_cloud",
                }
        except httpx.HTTPStatusError as exc:
            raise _handle_http_error(exc, "Google Cloud Translation")
        except Exception:
            pass

    # 2. Google Translate public auto-detect (works for all 133 languages!)
    if provider == "google_free":
        try:
            with httpx.Client(timeout=12.0, follow_redirects=True) as client:
                resp = client.post(
                    "https://translate.googleapis.com/translate_a/single",
                    params={"client": "gtx", "sl": "auto", "tl": "en", "dt": "t"},
                    data={"q": sample[:500]},
                )
                resp.raise_for_status()
                data = resp.json()
                code = data[2] if len(data) > 2 and isinstance(data[2], str) else None
                if code:
                    return {
                        "code": code,
                        "name": get_language_name(code),
                        "confidence": 0.92,
                        "provider": "google_free",
                    }
        except Exception:
            pass

    # 3. Local script-aware fallback (handles Assamese/Bengali/Hindi/Telugu/etc. offline)
    local = detect_segment_language(sample)
    return {
        "code": local["code"],
        "name": local["name"],
        "confidence": local.get("confidence", 0.75),
        "provider": "local_script_detector",
        "is_mixed": local.get("is_mixed_segment", False),
    }


def _parse_json_translations(raw: str) -> list[dict[str, str]]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S).strip()
    data = json.loads(cleaned)
    if isinstance(data, dict) and "segments" in data:
        return data["segments"]
    if isinstance(data, list):
        return data
    return []


def _translate_google_cloud(segments: list[dict[str, Any]], source_lang: str, target_lang: str) -> tuple[list[dict[str, Any]], str]:
    url = "https://translation.googleapis.com/language/translate/v2"
    tl = _normalize_code(target_lang, "google_cloud")
    sl = _normalize_code(source_lang, "google_cloud")
    out: list[dict[str, Any]] = []
    detected = sl

    # Batch up to 50 segments per request respecting v2 size limits
    batch_size = 50
    with httpx.Client(timeout=45.0) as client:
        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            masked_items = [_mask_entities(s["source_text"]) for s in batch]
            body: dict[str, Any] = {
                "q": [m[0] for m in masked_items],
                "target": tl,
                "format": "text",
            }
            if sl and sl != "auto":
                body["source"] = sl
            try:
                resp = client.post(url, params={"key": settings.GOOGLE_TRANSLATE_API_KEY}, json=body)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise _handle_http_error(exc, "Google Cloud Translation")
            except httpx.TimeoutException:
                raise TranslationError("Google Cloud Translation timed out. Try again.", "timeout", 504)
            except httpx.RequestError as exc:
                raise TranslationError(f"Network error contacting Google Cloud Translation: {exc}", "network_error", 503)

            tr_rows = resp.json().get("data", {}).get("translations", [])
            for idx, seg in enumerate(batch):
                row = tr_rows[idx] if idx < len(tr_rows) else {}
                raw_tr = row.get("translatedText", "")
                if row.get("detectedSourceLanguage"):
                    detected = row["detectedSourceLanguage"]
                out.append({**seg, "translated_text": _unmask_entities(raw_tr, masked_items[idx][1])})
    return out, detected


def _translate_gemini(segments: list[dict[str, Any]], source_lang: str, target_lang: str) -> tuple[list[dict[str, Any]], str]:
    src_name = "Auto-detected language" if source_lang == "auto" else get_language_name(source_lang)
    tgt_name = get_language_name(target_lang)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
    out: list[dict[str, Any]] = []
    batch_size = 30
    with httpx.Client(timeout=90.0) as client:
        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            items = [{"block_id": s["block_id"], "text": s["source_text"]} for s in batch]
            prompt = (
                f"Translate the following official document segments from {src_name} into formal, accurate {tgt_name} ({target_lang}).\n"
                "Preserve ALL dates, numbers, financial amounts, official reference numbers, names, addresses, URLs, and emails accurately.\n"
                "Return STRICT JSON: {\"segments\": [{\"block_id\": str, \"translated_text\": str}]}.\n"
                f"Input:\n{json.dumps(items, ensure_ascii=False)}"
            )
            try:
                resp = client.post(
                    url,
                    params={"key": settings.GEMINI_API_KEY},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                    },
                )
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise _handle_http_error(exc, "Gemini API")
            except httpx.TimeoutException:
                raise TranslationError("Gemini API request timed out.", "timeout", 504)
            raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            parsed = {p["block_id"]: p["translated_text"] for p in _parse_json_translations(raw)}
            for s in batch:
                out.append({**s, "translated_text": parsed.get(s["block_id"], "")})
    return out, source_lang


def _translate_openai(segments: list[dict[str, Any]], source_lang: str, target_lang: str) -> tuple[list[dict[str, Any]], str]:
    src_name = "auto-detected" if source_lang == "auto" else get_language_name(source_lang)
    tgt_name = get_language_name(target_lang)
    url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
    out: list[dict[str, Any]] = []
    batch_size = 30
    with httpx.Client(timeout=90.0) as client:
        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            items = [{"block_id": s["block_id"], "text": s["source_text"]} for s in batch]
            try:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                    json={
                        "model": settings.OPENAI_MODEL,
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    f"Translate official text from {src_name} to formal {tgt_name}. "
                                    "Preserve dates, numbers, amounts, names, addresses, and references verbatim. "
                                    "Return JSON: {\"segments\": [{\"block_id\": str, \"translated_text\": str}]}."
                                ),
                            },
                            {"role": "user", "content": json.dumps(items, ensure_ascii=False)},
                        ],
                    },
                )
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise _handle_http_error(exc, "OpenAI API")
            except httpx.TimeoutException:
                raise TranslationError("OpenAI API request timed out.", "timeout", 504)
            raw = resp.json()["choices"][0]["message"]["content"]
            parsed = {p["block_id"]: p["translated_text"] for p in _parse_json_translations(raw)}
            for s in batch:
                out.append({**s, "translated_text": parsed.get(s["block_id"], "")})
    return out, source_lang


def _translate_libre(segments: list[dict[str, Any]], source_lang: str, target_lang: str) -> tuple[list[dict[str, Any]], str]:
    url = f"{settings.LIBRETRANSLATE_URL.rstrip('/')}/translate"
    out = []
    with httpx.Client(timeout=45.0) as client:
        for s in segments:
            masked, entities = _mask_entities(s["source_text"])
            payload: dict[str, Any] = {
                "q": masked,
                "source": _normalize_code(source_lang, "libretranslate"),
                "target": _normalize_code(target_lang, "libretranslate"),
                "format": "text",
            }
            if settings.LIBRETRANSLATE_API_KEY:
                payload["api_key"] = settings.LIBRETRANSLATE_API_KEY
            try:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise _handle_http_error(exc, "LibreTranslate")
            except httpx.RequestError as exc:
                raise TranslationError(f"Could not reach LibreTranslate server: {exc}", "network_error", 503)
            out.append({**s, "translated_text": _unmask_entities(resp.json().get("translatedText", ""), entities)})
    return out, source_lang


def _translate_free_gateway(segments: list[dict[str, Any]], source_lang: str, target_lang: str) -> tuple[list[dict[str, Any]], str, str, int]:
    """Translate segments using Google Translate POST client=gtx with fast failover to MyMemory (with contact email)."""
    out: list[dict[str, Any]] = []
    used_engine = "google_free"
    detected = source_lang
    failed_count = 0
    gtx_rate_limited = False

    with httpx.Client(timeout=25.0, follow_redirects=True) as client:
        # Try batching short segments into a single GTX call first (dramatically reduces request count!)
        sep = "\n[[[BPSEG]]]\n"
        if len(segments) > 1:
            joined_chunks: list[list[dict[str, Any]]] = []
            cur: list[dict[str, Any]] = []
            cur_len = 0
            for s in segments:
                txt = (s.get("source_text") or "").strip()
                if cur and cur_len + len(txt) + len(sep) > 1800:
                    joined_chunks.append(cur)
                    cur = [s]
                    cur_len = len(txt)
                else:
                    cur.append(s)
                    cur_len += len(txt) + len(sep)
            if cur:
                joined_chunks.append(cur)

            batch_ok = True
            batched_out: list[dict[str, Any]] = []
            for group in joined_chunks:
                if gtx_rate_limited:
                    batch_ok = False
                    break
                try:
                    joined = sep.join(s.get("source_text") or "" for s in group)
                    tr_joined, seg_det = _translate_single_gtx(client, joined, source_lang, target_lang)
                    if detected == "auto" and seg_det and seg_det != "auto":
                        detected = seg_det
                    # Split back tolerant of whitespace added around delimiter
                    split_parts = re.split(r"\s*\[\[\[BPSEG\]\]\]\s*", tr_joined)
                    if len(split_parts) != len(group):
                        batch_ok = False
                        break
                    for s, pt in zip(group, split_parts):
                        batched_out.append({**s, "translated_text": pt.strip()})
                except TranslationError as te:
                    if te.error_code == "rate_limit":
                        gtx_rate_limited = True
                    batch_ok = False
                    break
                except Exception:
                    batch_ok = False
                    break

            if batch_ok and len(batched_out) == len(segments):
                return batched_out, "google_free", detected, 0

        # Per-segment execution with fast failover off GTX if rate-limited
        for s in segments:
            src_txt = s.get("source_text") or ""
            if not src_txt.strip():
                out.append({**s, "translated_text": ""})
                continue

            if not gtx_rate_limited:
                try:
                    tr_txt, seg_det = _translate_single_gtx(client, src_txt, source_lang, target_lang)
                    if detected == "auto" and seg_det and seg_det != "auto":
                        detected = seg_det
                    out.append({**s, "translated_text": tr_txt})
                    continue
                except TranslationError as te:
                    if te.error_code in ("bad_request", "invalid_api_key"):
                        raise
                    if te.error_code == "rate_limit":
                        gtx_rate_limited = True
                except httpx.RequestError as exc:
                    raise TranslationError(
                        f"Internet connection failed while contacting translation service: {exc}",
                        error_code="network_error",
                        status_code=503,
                    )
                except Exception:
                    pass

            # Fallback to MyMemory (with contact email for 10x free daily quota)
            try:
                used_engine = "mymemory"
                tr_txt, mm_det = _translate_single_mymemory(client, src_txt, source_lang, target_lang)
                if detected == "auto" and mm_det and mm_det != "auto":
                    detected = mm_det
                out.append({**s, "translated_text": tr_txt})
            except TranslationError as mme:
                failed_count += 1
                out.append({**s, "translated_text": "", "error": mme.message})
            except httpx.TimeoutException:
                failed_count += 1
                out.append({**s, "translated_text": "", "error": "Request timed out."})
            except httpx.RequestError as exc:
                raise TranslationError(
                    f"Internet connection failed while contacting translation service: {exc}",
                    error_code="network_error",
                    status_code=503,
                )
            except Exception as exc:
                failed_count += 1
                out.append({**s, "translated_text": "", "error": str(exc)})

    return out, used_engine, detected, failed_count


def translate_segments(
    segments: list[dict[str, Any]],
    source_lang: str,
    target_lang: str,
    engine_preference: str = "auto",
) -> dict[str, Any]:
    """Translate document segments from ANY source language to ANY target language.

    Validates language codes, rejects empty content, chunks long text, tracks partial
    failures honestly, and never returns fake/static translations.
    """
    non_empty = [s for s in segments if (s.get("source_text") or "").strip()]
    if not non_empty:
        raise TranslationError("Document or text is empty — nothing to translate.", error_code="empty_content", status_code=400)

    sl = (source_lang or "auto").strip()
    tl = (target_lang or "").strip()

    if engine_preference == "manual":
        return {
            "status": "manual",
            "engine": "manual",
            "detected_source_language": sl,
            "segments": [{**s, "translated_text": ""} for s in non_empty],
            "failed_count": 0,
            "notes": ["Manual translation workspace created."],
        }

    _validate_language_code(sl, "source")
    _validate_language_code(tl, "target")

    active = get_active_provider() if engine_preference == "auto" else engine_preference
    # Check explicit requested provider configuration
    if engine_preference == "google_cloud" and not settings.GOOGLE_TRANSLATE_API_KEY:
        raise TranslationError("GOOGLE_TRANSLATE_API_KEY is not configured in backend/.env.", "missing_api_key", 400)
    if engine_preference == "gemini" and not (settings.EXTERNAL_AI_ENABLED and settings.GEMINI_API_KEY):
        raise TranslationError("GEMINI_API_KEY is not configured (or EXTERNAL_AI_ENABLED=false).", "missing_api_key", 400)
    if engine_preference == "openai" and not (settings.EXTERNAL_AI_ENABLED and settings.OPENAI_API_KEY):
        raise TranslationError("OPENAI_API_KEY is not configured (or EXTERNAL_AI_ENABLED=false).", "missing_api_key", 400)
    if engine_preference == "libretranslate" and not settings.LIBRETRANSLATE_URL:
        raise TranslationError("LIBRETRANSLATE_URL is not configured in backend/.env.", "missing_api_key", 400)

    failed_count = 0
    detected = sl
    used = active

    if active == "google_cloud":
        res, detected = _translate_google_cloud(non_empty, sl, tl)
    elif active == "gemini":
        res, detected = _translate_gemini(non_empty, sl, tl)
    elif active == "openai":
        res, detected = _translate_openai(non_empty, sl, tl)
    elif active == "libretranslate":
        res, detected = _translate_libre(non_empty, sl, tl)
    else:
        res, used, detected, failed_count = _translate_free_gateway(non_empty, sl, tl)

    if failed_count == len(non_empty):
        raise TranslationError(
            "All segments failed to translate. Verify internet connection or rate limits and retry.",
            error_code="translation_failed",
            status_code=502,
        )

    tgt_name = get_language_name(tl)
    det_name = get_language_name(detected) if detected and detected != "auto" else "Auto-Detected"
    status = "partial" if failed_count > 0 else "completed"
    notes = [
        f"Translated {len(non_empty) - failed_count}/{len(non_empty)} segment(s) from {det_name} to {tgt_name} using {used}."
    ]
    if failed_count > 0:
        notes.append(f"{failed_count} segment(s) could not be translated. Click 'Translate Again' or edit them manually.")

    return {
        "status": status,
        "engine": used,
        "detected_source_language": detected,
        "detected_source_name": det_name,
        "segments": res,
        "failed_count": failed_count,
        "notes": notes,
    }


def translate_free_text(text: str, source_lang: str, target_lang: str) -> dict[str, Any]:
    """Translate arbitrary typed/pasted text from any language to any preferred language."""
    if not (text or "").strip():
        raise TranslationError("Please enter text to translate.", error_code="empty_content", status_code=400)
    res = translate_segments(
        [{"block_id": "t0", "page_number": 1, "type": "paragraph", "source_text": text}],
        source_lang=source_lang or "auto",
        target_lang=target_lang,
        engine_preference="auto",
    )
    translated_text = res["segments"][0]["translated_text"] if res["segments"] else ""
    return {
        "status": res["status"],
        "engine": res["engine"],
        "source_language": res["detected_source_language"],
        "source_language_name": res["detected_source_name"],
        "target_language": target_lang,
        "target_language_name": get_language_name(target_lang),
        "translated_text": translated_text,
        "target_direction": _lang_direction(target_lang),
        "target_font_family": _lang_font(target_lang),
        "notes": res["notes"],
    }
