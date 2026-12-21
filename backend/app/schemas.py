"""Pydantic v2 request and response schemas."""
from __future__ import annotations
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# Auth & Users
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=4, max_length=128)


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    department: str = Field(default="General Administration", max_length=255)
    designation: str = Field(default="Document Officer", max_length=255)
    password: str = Field(min_length=6, max_length=128)


class UserCreateAdmin(RegisterRequest):
    role: str = Field(default="editor", pattern="^(admin|editor|reviewer|approver)$")


class UserUpdateAdmin(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    department: Optional[str] = Field(default=None, max_length=255)
    designation: Optional[str] = Field(default=None, max_length=255)
    role: Optional[str] = Field(default=None, pattern="^(admin|editor|reviewer|approver)$")
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    department: Optional[str] = Field(default=None, max_length=255)
    designation: Optional[str] = Field(default=None, max_length=255)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str
    department: str
    designation: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# Documents
class DocumentUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=500)
    reference_number: Optional[str] = None
    department: Optional[str] = None
    document_type: Optional[str] = None
    source_language: Optional[str] = None


class DocumentAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    asset_type: str
    filename: str
    mime_type: str
    page_number: int
    width: Optional[int] = None
    height: Optional[int] = None
    bbox: Optional[Any] = None
    label: Optional[str] = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    original_filename: str
    file_extension: str
    mime_type: str
    file_size: int
    sha256_hash: str
    reference_number: Optional[str] = None
    department: str
    document_type: str
    source_language: Optional[str] = None
    detected_languages: list[dict[str, Any]] = []
    is_mixed_language: bool
    is_scanned: bool
    page_count: int
    status: str
    extraction_status: str
    ocr_status: str
    ocr_engine: Optional[str] = None
    extraction_notes: list[str] = []
    extracted_summary: dict[str, Any] = {}
    last_proofread_engine: Optional[str] = None
    last_proofread_at: Optional[datetime] = None
    proofread_notes: list[str] = []
    corrected_format: Optional[str] = None
    reconstruction_notes: list[str] = []
    latest_version_number: int
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    error_count: int = 0
    resolved_error_count: int = 0
    created_at: datetime
    updated_at: datetime


# Proofreading Errors
class ProofreadingErrorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    document_id: int
    block_id: str
    page_number: int
    paragraph_index: int
    start_offset: int
    end_offset: int
    language: str
    category: str
    original_text: str
    suggested_text: str
    final_text: Optional[str] = None
    context_snippet: Optional[str] = None
    explanation: str
    confidence: Optional[float] = None
    engine: str
    is_protected_entity: bool
    protected_entity_reason: Optional[str] = None
    status: str
    reviewed_at: Optional[datetime] = None


class ProofreadRunRequest(BaseModel):
    source_language: Optional[str] = None
    engine_preference: str = Field(default="auto", pattern="^(auto|local|gemini|openai|languagetool)$")
    rerun: bool = False


class ErrorActionRequest(BaseModel):
    action: str = Field(pattern="^(accept|reject|edit|reset)$")
    manual_text: Optional[str] = None


class BulkErrorActionRequest(BaseModel):
    error_ids: list[int] = []
    action: str = Field(pattern="^(accept|reject|accept_all|reject_all)$")
    skip_protected: bool = True


class ManualBlockEditRequest(BaseModel):
    block_id: str
    new_text: str
    note: Optional[str] = "Manual content adjustment"


# Translation
class TranslateRequest(BaseModel):
    source_language: Optional[str] = None
    target_languages: list[str] = Field(min_length=1)
    engine_preference: str = Field(default="auto", pattern="^(auto|gemini|openai|google_translate|libretranslate|manual)$")
    use_corrected: bool = True


class TranslationSegmentUpdate(BaseModel):
    block_id: str
    translated_text: str


class TranslationUpdateRequest(BaseModel):
    segments: list[TranslationSegmentUpdate]


# Meaning Check
class MeaningCheckRequest(BaseModel):
    comparison_mode: str = Field(
        default="original_vs_corrected",
        pattern="^(original_vs_corrected|original_vs_translated|corrected_vs_translated)$",
    )
    target_language: Optional[str] = None


# Consistency Check
class ConsistencyCheckRequest(BaseModel):
    title: str = Field(default="Cross-Document Consistency Verification", max_length=300)
    document_ids: list[int] = Field(min_length=2)


# Reconstruction
class ReconstructRequest(BaseModel):
    output_format: Optional[str] = None  # original | docx | pdf | txt


# Versions
class RestoreVersionRequest(BaseModel):
    reason: Optional[str] = "Restored from previous version"


# Approvals
class ApprovalActionRequest(BaseModel):
    action: str = Field(pattern="^(submit|review_approve|return_revision|final_approve|reject|publish)$")
    comments: Optional[str] = ""


# Workflow Config
class WorkflowConfigUpdate(BaseModel):
    mode: str = Field(pattern="^(standard|simplified)$")
    external_ai_enabled: Optional[bool] = None
    allow_editor_self_publish: Optional[bool] = False
