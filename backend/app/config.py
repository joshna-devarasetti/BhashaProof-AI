"""Application configuration loaded from environment variables."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "BhashaProof AI"
    APP_ENV: str = "development"
    SECRET_KEY: str = "bhashaproof-dev-secret-change-in-production-9f8e7d6c5b4a"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    ALGORITHM: str = "HS256"

    # Database: PostgreSQL recommended in production; SQLite fallback for local run
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'data' / 'bhashaproof.db').as_posix()}"

    # File storage
    STORAGE_DIR: str = str(BASE_DIR / "storage")
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: list[str] = [
        ".pdf", ".docx", ".doc", ".txt", ".pptx", ".xlsx", ".jpg", ".jpeg", ".png", ".rtf", ".odt"
    ]

    # CORS
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # External AI / Translation / OCR Providers (all optional — configured via .env)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"
    GOOGLE_TRANSLATE_API_KEY: str = ""
    LIBRETRANSLATE_URL: str = ""
    LIBRETRANSLATE_API_KEY: str = ""
    MYMEMORY_EMAIL: str = "bhashaproof.app@example.org"
    LANGUAGETOOL_URL: str = ""
    OCR_SPACE_API_KEY: str = ""
    TESSERACT_CMD: str = ""
    LIBREOFFICE_CMD: str = ""

    # Default initial admin & demo role accounts (override in production)
    SEED_DEFAULT_USERS: bool = True
    ALLOW_SELF_REGISTRATION: bool = True
    EXTERNAL_AI_ENABLED: bool = True  # Admin toggle for government data privacy compliance

    # Retention policy (days, 0 = manual deletion only)
    RETENTION_DAYS: int = 0

    @property
    def storage_path(self) -> Path:
        p = Path(self.STORAGE_DIR)
        for sub in ("originals", "extracted", "assets", "corrected", "translated", "reports", "versions"):
            (p / sub).mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
