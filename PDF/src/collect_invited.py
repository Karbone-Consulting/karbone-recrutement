"""Collecte des CV liés aux invitations visio (manifeste local, pas d'appel Graph)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INVITED_DIR = PROJECT_ROOT / "data" / "reference-cvs" / "interview-invited"
MANIFEST_PATH = PROJECT_ROOT / "data" / "interview-invited-manifest.json"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w\-àâäéèêëïîôùûüç.]+", "_", name, flags=re.IGNORECASE)
    cleaned = re.sub(r"_+", "_", cleaned).strip("._")
    return (cleaned or "cv")[:80]


def load_manifest() -> dict:
    if not MANIFEST_PATH.is_file():
        return {"items": [], "without_pdf": []}
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def save_manifest(data: dict) -> Path:
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return MANIFEST_PATH


def already_collected(manifest: dict, sent_id: str) -> bool:
    return any(item.get("sent_id") == sent_id for item in manifest.get("items") or [])


def record_pdf(
    manifest: dict,
    *,
    sent_id: str,
    subject: str,
    inbound_id: str | None,
    filename: str,
    path: str,
    source_folder: str | None = None,
) -> None:
    item = {
        "sent_id": sent_id,
        "inbound_id": inbound_id,
        "subject": subject,
        "filename": filename,
        "path": path,
    }
    if source_folder:
        item["source_folder"] = source_folder
    manifest.setdefault("items", []).append(item)


def record_without_pdf(manifest: dict, *, sent_id: str, subject: str, reason: str) -> None:
    manifest.setdefault("without_pdf", []).append(
        {"sent_id": sent_id, "subject": subject, "reason": reason}
    )
