"""Modular OCR adapter supporting Tesseract, Gemini Vision, and OCR.space API.

Transparently reports when no OCR engine is installed/configured — never fabricates OCR text.
"""
from __future__ import annotations
import base64
import io
import shutil
from pathlib import Path
from typing import Any
import httpx
from PIL import Image
from app.config import settings
from app.languages import LANGUAGE_MAP


def get_tesseract_path() -> str | None:
    if settings.TESSERACT_CMD and Path(settings.TESSERACT_CMD).exists():
        return settings.TESSERACT_CMD
    return shutil.which("tesseract")


def _tesseract_lang_arg(hint_lang: str | None) -> str:
    if hint_lang and hint_lang in LANGUAGE_MAP and LANGUAGE_MAP[hint_lang].get("tess"):
        code = LANGUAGE_MAP[hint_lang]["tess"]
        return f"{code}+eng" if code != "eng" else "eng"
    return "eng"


def ocr_image_bytes(
    image_bytes: bytes,
    mime_type: str = "image/png",
    language_hint: str | None = None,
) -> dict[str, Any]:
    """Run OCR on image bytes using the best available configured engine."""
    # 1. Local Tesseract OCR (privacy-first, no external API calls)
    tess_bin = get_tesseract_path()
    if tess_bin:
        try:
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = tess_bin
            img = Image.open(io.BytesIO(image_bytes))
            lang_arg = _tesseract_lang_arg(language_hint)
            try:
                text = pytesseract.image_to_string(img, lang=lang_arg)
            except Exception:
                # Fallback to eng if specific traineddata isn't installed
                text = pytesseract.image_to_string(img, lang="eng")
                lang_arg = "eng"
            return {
                "status": "completed",
                "engine": f"tesseract ({lang_arg})",
                "text": text.strip(),
                "note": None,
            }
        except Exception as exc:
            return {
                "status": "failed",
                "engine": "tesseract",
                "text": "",
                "note": f"Tesseract OCR failed: {exc}",
            }

    # 2. Gemini Vision OCR (if external AI enabled & API key configured)
    if settings.EXTERNAL_AI_ENABLED and settings.GEMINI_API_KEY:
        try:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            prompt = (
                "Perform exact OCR transcription on this official document image. "
                "Preserve original language, script, line breaks, headings, tables (pipe-separated), "
                "numbers, dates, names, and official reference codes. Do not translate or summarize. "
                "Return only the transcribed text."
            )
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": mime_type, "data": b64}},
                        ]
                    }
                ],
                "generationConfig": {"temperature": 0.0},
            }
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(url, params={"key": settings.GEMINI_API_KEY}, json=payload)
                resp.raise_for_status()
                data = resp.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            return {
                "status": "completed",
                "engine": f"gemini_vision ({settings.GEMINI_MODEL})",
                "text": text.strip(),
                "note": None,
            }
        except Exception as exc:
            return {
                "status": "failed",
                "engine": "gemini_vision",
                "text": "",
                "note": f"Gemini Vision OCR error: {exc}",
            }

    # 3. OCR.space API (if configured)
    if settings.OCR_SPACE_API_KEY:
        try:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            with httpx.Client(timeout=40.0) as client:
                resp = client.post(
                    "https://api.ocr.space/parse/image",
                    headers={"apikey": settings.OCR_SPACE_API_KEY},
                    data={
                        "base64Image": f"data:{mime_type};base64,{b64}",
                        "OCREngine": "2",
                        "scale": "true",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            parsed = "\n".join(r.get("ParsedText", "") for r in data.get("ParsedResults", []))
            return {
                "status": "completed",
                "engine": "ocr_space",
                "text": parsed.strip(),
                "note": None,
            }
        except Exception as exc:
            return {
                "status": "failed",
                "engine": "ocr_space",
                "text": "",
                "note": f"OCR.space error: {exc}",
            }

    return {
        "status": "unavailable",
        "engine": None,
        "text": "",
        "note": (
            "No OCR engine is currently installed or configured. To extract text from scanned PDFs and images, "
            "install Tesseract OCR (with multilingual traineddata packs such as eng, hin, ben, asm) and add it to PATH "
            "or set TESSERACT_CMD, OR configure GEMINI_API_KEY / OCR_SPACE_API_KEY in backend/.env."
        ),
    }
