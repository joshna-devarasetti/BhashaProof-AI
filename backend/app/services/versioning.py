"""Immutable Document Version History & Side-by-Side Diff Engine."""
from __future__ import annotations
import difflib
import json
import uuid
from typing import Any
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document, DocumentVersion, User


def create_version_snapshot(
    db: Session,
    doc: Document,
    version_type: str,
    description: str,
    blocks: list[dict[str, Any]],
    user: User | None,
    file_storage_key: str | None = None,
) -> DocumentVersion:
    """Create a new immutable version record with JSON text snapshot."""
    latest = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version_number.desc())
        .first()
    )
    next_num = (latest.version_number + 1) if latest else 1

    snap_name = f"doc{doc.id}_v{next_num}_{uuid.uuid4().hex[:6]}.json"
    snap_key = f"versions/{snap_name}"
    snap_path = settings.storage_path / snap_key
    slim_blocks = [
        {
            "id": b.get("id"),
            "page_number": b.get("page_number", 1),
            "type": b.get("type", "paragraph"),
            "text": b.get("text", ""),
        }
        for b in blocks
    ]
    snap_path.write_text(json.dumps({"blocks": slim_blocks, "title": doc.title}, ensure_ascii=False), encoding="utf-8")

    ver = DocumentVersion(
        document_id=doc.id,
        version_number=next_num,
        version_type=version_type,
        description=description,
        status=doc.status,
        snapshot_key=snap_key,
        file_storage_key=file_storage_key,
        modified_by_id=user.id if user else None,
        modified_by_name=user.full_name if user else "System",
    )
    db.add(ver)
    doc.latest_version_number = next_num
    db.commit()
    db.refresh(ver)
    return ver


def load_version_blocks(ver: DocumentVersion) -> list[dict[str, Any]]:
    if not ver.snapshot_key:
        return []
    p = settings.storage_path / ver.snapshot_key
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get("blocks", [])


def _word_diff_tokens(old: str, new: str) -> list[dict[str, str]]:
    ow = old.split()
    nw = new.split()
    sm = difflib.SequenceMatcher(None, ow, nw)
    tokens: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            tokens.append({"type": "equal", "text": " ".join(ow[i1:i2])})
        elif tag == "delete":
            tokens.append({"type": "deleted", "text": " ".join(ow[i1:i2])})
        elif tag == "insert":
            tokens.append({"type": "added", "text": " ".join(nw[j1:j2])})
        elif tag == "replace":
            tokens.append({"type": "deleted", "text": " ".join(ow[i1:i2])})
            tokens.append({"type": "added", "text": " ".join(nw[j1:j2])})
    return tokens


def compare_versions(ver_a: DocumentVersion, ver_b: DocumentVersion) -> dict[str, Any]:
    """Compare two document versions page by page, highlighting added, deleted, and modified text."""
    ba = load_version_blocks(ver_a)
    bb = load_version_blocks(ver_b)

    map_a = {b["id"]: b for b in ba}
    map_b = {b["id"]: b for b in bb}
    ordered_ids: list[str] = []
    seen = set()
    for b in ba + bb:
        if b["id"] not in seen:
            ordered_ids.append(b["id"])
            seen.add(b["id"])

    pages_diff: dict[int, list[dict[str, Any]]] = {}
    added_count = deleted_count = modified_count = unchanged_count = 0

    for bid in ordered_ids:
        a = map_a.get(bid)
        b = map_b.get(bid)
        page_num = (b or a or {}).get("page_number", 1)
        ta = (a.get("text") if a else "") or ""
        tb = (b.get("text") if b else "") or ""

        if a is None and b is not None:
            status = "added"
            added_count += 1
            tokens = [{"type": "added", "text": tb}]
        elif b is None and a is not None:
            status = "deleted"
            deleted_count += 1
            tokens = [{"type": "deleted", "text": ta}]
        elif ta == tb:
            status = "unchanged"
            unchanged_count += 1
            tokens = [{"type": "equal", "text": ta}]
        else:
            status = "modified"
            modified_count += 1
            tokens = _word_diff_tokens(ta, tb)

        pages_diff.setdefault(page_num, []).append({
            "block_id": bid,
            "page_number": page_num,
            "type": (b or a or {}).get("type", "paragraph"),
            "change_type": status,
            "text_a": ta,
            "text_b": tb,
            "diff_tokens": tokens,
        })

    return {
        "version_a": {"id": ver_a.id, "version_number": ver_a.version_number, "version_type": ver_a.version_type, "created_at": ver_a.created_at.isoformat()},
        "version_b": {"id": ver_b.id, "version_number": ver_b.version_number, "version_type": ver_b.version_type, "created_at": ver_b.created_at.isoformat()},
        "summary": {
            "added": added_count,
            "deleted": deleted_count,
            "modified": modified_count,
            "unchanged": unchanged_count,
        },
        "pages": [
            {"page_number": pnum, "items": pages_diff[pnum]}
            for pnum in sorted(pages_diff.keys())
        ],
    }
