"""BhashaProof AI — Streamlined FastAPI Entrypoint (No Sign-In Required).

Core 5 features:
1. Upload Document (with automatic structure extraction & language detection)
2. Error Review (interactive proofreading & correction editor)
3. Translation (any language to any preferred language — document or text)
4. Corrected Document Download (format-preserving reconstruction)
5. Errors Report Download (PDF report & preview)
"""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, engine
from app.routers import documents, languages, outputs, proofreading, translation


FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.storage_path
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="BhashaProof AI API",
    description="Multilingual Government Document Proofreading, Translation & Report System",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(languages.router)
app.include_router(documents.router)
app.include_router(proofreading.router)
app.include_router(translation.router)
app.include_router(outputs.router)


@app.get("/api/health", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "tagline": "Accurate Documents. Every Language. Every Time.",
        "mode": "open_access",
        "database": "postgresql" if settings.DATABASE_URL.startswith("postgres") else "sqlite",
    }


if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    _dist_root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        if full_path:
            candidate = (_dist_root / full_path).resolve()
            try:
                candidate.relative_to(_dist_root)
            except ValueError:
                raise HTTPException(status_code=404, detail="Not found")
            if candidate.is_file():
                return FileResponse(str(candidate))
        index_file = _dist_root / "index.html"
        if index_file.is_file():
            return FileResponse(str(index_file))
        raise HTTPException(status_code=404, detail="Frontend build not found")
