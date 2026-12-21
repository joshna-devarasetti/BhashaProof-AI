"""Security helpers: safe storage path resolution, audit logging, and optional auth helper.

Note: Sign-in has been removed per deployment requirement so users can directly
upload, review, translate, and download documents without authentication.
"""
from __future__ import annotations
from pathlib import Path
from typing import Optional
import bcrypt
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from app.config import settings
from app.models import AuditLog, User

ROLES = ("admin", "editor", "reviewer", "approver")


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user_id: int, role: str, expires_delta: Optional[timedelta] = None) -> str:
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = {"sub": str(user_id), "role": role, "exp": expire, "iat": datetime.now(timezone.utc)}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_current_user() -> Optional[User]:
    """Open access mode: returns None without requiring login."""
    return None


def require_roles(*_allowed_roles: str):
    def dependency() -> Optional[User]:
        return None
    return dependency


def resolve_storage_path(relative_key: str) -> Path:
    """Safely resolve a storage key preventing directory traversal."""
    base = settings.storage_path.resolve()
    target = (base / relative_key).resolve()
    if not str(target).startswith(str(base)):
        raise HTTPException(status_code=400, detail="Invalid storage path.")
    return target


def log_audit(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: Optional[str | int] = None,
    user: Optional[User] = None,
    details: Optional[dict] = None,
    request: Optional[Request] = None,
) -> None:
    ip = None
    if request and request.client:
        ip = request.client.host
    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else "guest",
        user_role=user.role if user else "public",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=details or {},
        ip_address=ip,
    )
    db.add(entry)
    db.commit()
