"""SQLAlchemy ORM models for BhashaProof AI.

Compatible with both PostgreSQL and SQLite. Large binary files are stored in
secure filesystem storage and referenced by relative storage keys.
"""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    department = Column(String(255), default="General Administration", nullable=False)
    designation = Column(String(255), default="Officer", nullable=False)
    role = Column(String(50), default="editor", nullable=False)  # admin, editor, reviewer, approver
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    documents = relationship("Document", back_populates="owner", foreign_keys="Document.owner_id")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String(100), primary_key=True)
    value = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(500), nullable=False)
    original_filename = Column(String(500), nullable=False)
    file_extension = Column(String(20), nullable=False)
    mime_type = Column(String(200), nullable=False)
    file_size = Column(Integer, nullable=False)
    storage_key = Column(String(500), nullable=False)  # Immutable original file path relative to STORAGE_DIR
    sha256_hash = Column(String(64), nullable=False)

    reference_number = Column(String(200), nullable=True)
    department = Column(String(255), default="General Administration", nullable=False)
    document_type = Column(String(100), default="Notification", nullable=False)

    source_language = Column(String(20), nullable=True)  # Manual override or auto-detected primary
    detected_languages = Column(JSON, default=list, nullable=False)  # List of {code, name, share, script}
    is_mixed_language = Column(Boolean, default=False, nullable=False)
    is_scanned = Column(Boolean, default=False, nullable=False)
    page_count = Column(Integer, default=1, nullable=False)

    status = Column(String(50), default="uploaded", index=True, nullable=False)
    # uploaded | processing | proofreading_completed | under_review | changes_requested | approved | rejected | published

    extraction_status = Column(String(50), default="pending", nullable=False)  # pending | completed | partial | failed
    ocr_status = Column(String(50), default="not_needed", nullable=False)  # not_needed | completed | unavailable | failed
    ocr_engine = Column(String(100), nullable=True)
    extraction_notes = Column(JSON, default=list, nullable=False)
    extracted_structure_key = Column(String(500), nullable=True)  # JSON file path in storage/extracted/
    extracted_summary = Column(JSON, default=dict, nullable=False)

    last_proofread_engine = Column(String(100), nullable=True)
    last_proofread_at = Column(DateTime(timezone=True), nullable=True)
    proofread_notes = Column(JSON, default=list, nullable=False)

    corrected_storage_key = Column(String(500), nullable=True)
    corrected_format = Column(String(20), nullable=True)
    reconstruction_notes = Column(JSON, default=list, nullable=False)
    latest_version_number = Column(Integer, default=1, nullable=False)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner = relationship("User", back_populates="documents", foreign_keys=[owner_id])
    assets = relationship("DocumentAsset", back_populates="document", cascade="all, delete-orphan")
    errors = relationship("ProofreadingError", back_populates="document", cascade="all, delete-orphan")
    translations = relationship("Translation", back_populates="document", cascade="all, delete-orphan")
    versions = relationship("DocumentVersion", back_populates="document", cascade="all, delete-orphan")
    approvals = relationship("ApprovalRecord", back_populates="document", cascade="all, delete-orphan")
    meaning_checks = relationship("MeaningCheck", back_populates="document", cascade="all, delete-orphan")


class DocumentAsset(Base):
    __tablename__ = "document_assets"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    asset_type = Column(String(50), nullable=False)  # image | logo | signature | stamp | header_image
    filename = Column(String(300), nullable=False)
    storage_key = Column(String(500), nullable=False)
    mime_type = Column(String(100), nullable=False)
    page_number = Column(Integer, default=1, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    bbox = Column(JSON, nullable=True)
    label = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    document = relationship("Document", back_populates="assets")


class ProofreadingError(Base):
    __tablename__ = "proofreading_errors"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    block_id = Column(String(100), nullable=False)  # Matches structured document block ID
    page_number = Column(Integer, default=1, nullable=False)
    paragraph_index = Column(Integer, default=0, nullable=False)
    start_offset = Column(Integer, default=0, nullable=False)
    end_offset = Column(Integer, default=0, nullable=False)

    language = Column(String(20), default="en", nullable=False)
    category = Column(String(50), nullable=False)  # spelling | grammar | punctuation | usage | repetition | capitalization | sentence | script
    original_text = Column(Text, nullable=False)
    suggested_text = Column(Text, nullable=False)
    final_text = Column(Text, nullable=True)
    context_snippet = Column(Text, nullable=True)
    explanation = Column(Text, nullable=False)
    confidence = Column(Float, nullable=True)
    engine = Column(String(100), default="local_rules", nullable=False)

    is_protected_entity = Column(Boolean, default=False, nullable=False)
    protected_entity_reason = Column(String(255), nullable=True)

    status = Column(String(30), default="pending", index=True, nullable=False)  # pending | accepted | rejected | edited
    reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    document = relationship("Document", back_populates="errors")
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])


class CorrectionAction(Base):
    """Undo/redo action stack per document for interactive review."""
    __tablename__ = "correction_actions"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action_type = Column(String(50), nullable=False)  # accept | reject | edit | bulk_accept | manual_block_edit
    changes = Column(JSON, nullable=False)  # List of {error_id, prev_status, prev_final, new_status, new_final}
    undone = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Translation(Base):
    __tablename__ = "translations"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    source_language = Column(String(20), nullable=False)
    target_language = Column(String(20), nullable=False)
    engine = Column(String(100), nullable=False)
    status = Column(String(40), default="completed", nullable=False)  # completed | manual | partial | failed
    segments = Column(JSON, default=list, nullable=False)  # [{block_id, page_number, type, source_text, translated_text}]
    notes = Column(JSON, default=list, nullable=False)
    storage_key = Column(String(500), nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    document = relationship("Document", back_populates="translations")
    created_by = relationship("User", foreign_keys=[created_by_id])


class MeaningCheck(Base):
    __tablename__ = "meaning_checks"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    comparison_mode = Column(String(50), nullable=False)  # original_vs_corrected | original_vs_translated | corrected_vs_translated
    target_language = Column(String(20), nullable=True)
    engine = Column(String(100), nullable=False)
    overall_similarity = Column(Float, nullable=True)
    risk_level = Column(String(30), default="low", nullable=False)  # low | medium | high | critical
    findings = Column(JSON, default=list, nullable=False)
    summary = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    document = relationship("Document", back_populates="meaning_checks")


class ConsistencyReport(Base):
    __tablename__ = "consistency_reports"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(300), nullable=False)
    document_ids = Column(JSON, nullable=False)
    findings = Column(JSON, default=list, nullable=False)
    summary = Column(JSON, default=dict, nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class DocumentVersion(Base):
    __tablename__ = "document_versions"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    version_number = Column(Integer, nullable=False)
    version_type = Column(String(50), nullable=False)  # original | extracted | proofread | corrected | translated | restored | manual_edit
    description = Column(String(500), nullable=False)
    status = Column(String(50), nullable=False)
    snapshot_key = Column(String(500), nullable=True)  # JSON snapshot of block texts & metadata
    file_storage_key = Column(String(500), nullable=True)  # Physical file reference if applicable
    modified_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    modified_by_name = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    document = relationship("Document", back_populates="versions")


class ApprovalRecord(Base):
    __tablename__ = "approval_records"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    action = Column(String(50), nullable=False)  # submit | review_approve | return_revision | final_approve | reject | publish
    from_status = Column(String(50), nullable=False)
    to_status = Column(String(50), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name = Column(String(255), nullable=False)
    actor_role = Column(String(50), nullable=False)
    approved_changes_count = Column(Integer, default=0, nullable=False)
    rejected_changes_count = Column(Integer, default=0, nullable=False)
    comments = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    document = relationship("Document", back_populates="approvals")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_email = Column(String(255), nullable=True)
    user_role = Column(String(50), nullable=True)
    action = Column(String(100), nullable=False)
    resource_type = Column(String(50), nullable=False)
    resource_id = Column(String(100), nullable=True)
    details = Column(JSON, default=dict, nullable=False)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
