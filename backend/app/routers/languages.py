"""Language registry and engine capability transparency endpoints."""
from fastapi import APIRouter, Query
from app.languages import get_engine_status, get_language_info, list_languages

router = APIRouter(prefix="/api/languages", tags=["Languages"])


@router.get("")
def get_languages(
    search: str = Query(default=""),
    capability: str = Query(default=""),
):
    items = list_languages(search=search, capability=capability)
    return {"total": len(items), "languages": items, "engines": get_engine_status()}


@router.get("/{code}")
def get_language_detail(code: str):
    return get_language_info(code)
