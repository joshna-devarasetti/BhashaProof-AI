# BhashaProof AI

**Accurate Documents. Every Language. Every Time.**

A clean, streamlined, open-access multilingual proofreading and translation web application built with **React + TypeScript + Tailwind CSS**, **FastAPI**, **PyMuPDF**, **python-docx**, **OpenPyXL**, and **python-pptx**.

No sign-in is required — open the app and immediately upload, review, translate, and download.

## The 5 Features

1. **Upload Document** (`/`) — Drag-and-drop or browse PDF (digital & scanned), DOCX, DOC, TXT, PPTX, XLSX, JPG, PNG, RTF, ODT. Automatically extracts structure (tables, images, logos, signatures, stamps, headers, footers), detects language(s), and runs proofreading right away.
2. **Error Review** (`/review`) — Interactive color-coded error editor (Red: spelling, Orange: grammar, Yellow: punctuation/caps, Blue: usage/repetition/script) with Accept, Reject, Manual Edit, Bulk Accept, Undo/Redo, Search, and Re-Run Proofreading.
3. **Translation** (`/translation`) — Translate **any language into any preferred language** (66+ searchable languages including Assamese, Hindi, Bengali, English, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Punjabi, Odia, Urdu, Arabic, French, German, Spanish, Chinese, Japanese, etc.):
   - **Quick Text Translator** (instant live translation with auto-detect, swap & copy)
   - **Uploaded Document Translator** (side-by-side editable view + DOCX / PDF / TXT download)
   - Automatically protects dates, financial amounts, reference codes, URLs, and emails during translation.
4. **Corrected Document Download** (`/corrected`) — Preview the reconstructed corrected document (preserving images, logos, stamps, signatures, tables, headers, footers), edit manually if needed, choose Original / DOCX / PDF / TXT, and click **Download Corrected Document**.
5. **Errors Report Download** (`/report`) — Preview the independent detailed proofreading report and click **Download Errors Report (PDF)**.

## Run Commands

**Backend (`http://127.0.0.1:8008`):**
```powershell
backend\.venv\Scripts\uvicorn.exe app.main:app --reload --app-dir backend --host 127.0.0.1 --port 8008
```

**Frontend (`http://127.0.0.1:5174`):**
```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5174
```

Optional API keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_TRANSLATE_API_KEY`, `LIBRETRANSLATE_URL`, `TESSERACT_CMD`) can be added in `backend/.env` for LLM refinement or local OCR. Live translation works out of the box without any API keys using the built-in free multilingual gateway (`google_free` with `mymemory` fallback).
