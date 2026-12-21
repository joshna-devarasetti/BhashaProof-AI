"""Administration endpoints: user/role management, workflow configuration, engine status, audit logs."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.languages import get_engine_status
from app.models import AuditLog, SystemSetting, User
from app.schemas import UserCreateAdmin, UserOut, UserUpdateAdmin, WorkflowConfigUpdate
from app.security import get_current_user, hash_password, log_audit, require_roles

router = APIRouter(prefix="/api/admin", tags=["Administration"])


@router.get("/engines")
def engine_status(current_user: User = Depends(get_current_user)):
    s = get_engine_status()
    s["max_upload_size_mb"] = settings.MAX_UPLOAD_SIZE_MB
    s["allowed_extensions"] = settings.ALLOWED_EXTENSIONS
    return s


@router.get("/workflow-config")
def get_workflow_config(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.query(SystemSetting).filter(SystemSetting.key == "workflow_config").first()
    if s and isinstance(s.value, dict):
        return s.value
    return {"mode": "standard", "external_ai_enabled": settings.EXTERNAL_AI_ENABLED, "allow_editor_self_publish": False}


@router.put("/workflow-config")
def update_workflow_config(
    payload: WorkflowConfigUpdate,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    val = {
        "mode": payload.mode,
        "external_ai_enabled": settings.EXTERNAL_AI_ENABLED if payload.external_ai_enabled is None else payload.external_ai_enabled,
        "allow_editor_self_publish": bool(payload.allow_editor_self_publish),
    }
    if payload.external_ai_enabled is not None:
        settings.EXTERNAL_AI_ENABLED = payload.external_ai_enabled

    s = db.query(SystemSetting).filter(SystemSetting.key == "workflow_config").first()
    if s:
        s.value = val
        s.updated_by_id = current_user.id
    else:
        db.add(SystemSetting(key="workflow_config", value=val, updated_by_id=current_user.id))
    db.commit()
    log_audit(db, "update_workflow_config", "system_setting", "workflow_config", user=current_user, details=val, request=request)
    return val


@router.get("/users")
def list_users(current_user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.created_at.desc()).all()
    return {"users": [UserOut.model_validate(u) for u in users]}


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreateAdmin,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email already registered.")
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        department=payload.department.strip(),
        designation=payload.designation.strip(),
        role=payload.role,
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(db, "create_user", "user", user.id, user=current_user, details={"email": email, "role": payload.role}, request=request)
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdateAdmin,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.department is not None:
        user.department = payload.department.strip()
    if payload.designation is not None:
        user.designation = payload.designation.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    db.commit()
    db.refresh(user)
    log_audit(db, "update_user", "user", user.id, user=current_user, details={"role": user.role, "is_active": user.is_active}, request=request)
    return UserOut.model_validate(user)


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=250),
    current_user: User = Depends(require_roles("admin", "approver")),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return {
        "logs": [
            {
                "id": l.id,
                "user_email": l.user_email,
                "user_role": l.user_role,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "details": l.details,
                "ip_address": l.ip_address,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ]
    }
