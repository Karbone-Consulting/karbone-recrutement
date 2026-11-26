"""Résolution des libellés Karbone → IDs dictionnaire Boond."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from src.config_loader import DATA_DIR

CACHE_PATH = DATA_DIR / "boond-dictionary-cache.json"


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.lower().strip()
    text = re.sub(r"[.\s]+", "", text)
    return text


def _entries(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return [e for e in raw if isinstance(e, dict)]
    return []


class BoondDictionary:
    def __init__(self, setting: dict[str, Any] | None = None) -> None:
        self.setting = setting or {}
        self.warnings: list[str] = []

    @classmethod
    def from_client(cls, client, *, use_cache: bool = True) -> "BoondDictionary":
        setting: dict[str, Any] = {}
        if not getattr(client, "dry_run", False):
            try:
                setting = client.get_dictionary() or {}
                CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
                CACHE_PATH.write_text(
                    json.dumps(setting, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception as exc:
                if use_cache and CACHE_PATH.is_file():
                    setting = json.loads(CACHE_PATH.read_text(encoding="utf-8-sig"))
                    inst = cls(setting)
                    inst.warnings.append(f"dictionary API failed, cache used: {exc}")
                    return inst
                raise
        elif use_cache and CACHE_PATH.is_file():
            setting = json.loads(CACHE_PATH.read_text(encoding="utf-8-sig"))
        return cls(setting)

    def _find_id(self, entries: list[dict], label: str) -> Any | None:
        want = _fold(label)
        if not want:
            return None
        for entry in entries:
            if not entry.get("isEnabled", True):
                continue
            if _fold(str(entry.get("value") or "")) == want:
                return entry.get("id")
        # substring soft match (Non Contacté vs Non contacté already covered by fold)
        for entry in entries:
            if not entry.get("isEnabled", True):
                continue
            val = _fold(str(entry.get("value") or ""))
            if want in val or val in want:
                return entry.get("id")
        return None

    def resolve(self, path: str, label: str) -> Any | None:
        """path ex: 'civility', 'state.candidate', 'typeOf.contract', 'action.candidate'."""
        node: Any = self.setting
        for part in path.split("."):
            if not isinstance(node, dict):
                node = None
                break
            node = node.get(part)
        entries = _entries(node)
        found = self._find_id(entries, label)
        if found is None:
            self.warnings.append(f"libellé introuvable [{path}] = {label!r}")
        return found

    def civility_id(self, label: str) -> int | None:
        raw = self.resolve("civility", label)
        return int(raw) if raw is not None else None

    def candidate_state_id(self, label: str) -> int | None:
        raw = self.resolve("state.candidate", label)
        return int(raw) if raw is not None else None

    def source_id(self, label: str) -> int | None:
        raw = self.resolve("source", label)
        return int(raw) if raw is not None else None

    def contract_id(self, label: str) -> int | None:
        raw = self.resolve("typeOf.contract", label)
        return int(raw) if raw is not None else None

    def experience_id(self, label: str) -> int | None:
        raw = self.resolve("experience", label)
        return int(raw) if raw is not None else None

    def training_id(self, school_label: str) -> str | None:
        raw = self.resolve("training", school_label)
        return str(raw) if raw is not None else None

    def candidate_action_type_id(self, label: str) -> int | None:
        raw = self.resolve("action.candidate", label)
        return int(raw) if raw is not None else None
