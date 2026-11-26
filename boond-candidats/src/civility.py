"""Heuristique civilité M. / Mme. à partir du prénom (vide si doute)."""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from src.config_loader import DATA_DIR, PROJECT_ROOT

FIRSTNAMES_PATH = DATA_DIR / "firstnames-fr.json"
# fallback if data/ not yet populated during import from package root
FIRSTNAMES_FALLBACK = PROJECT_ROOT / "data" / "firstnames-fr.json"

_EXPLICIT_MALE = re.compile(
    r"\b(?:monsieur|m\.|mr\.?)\b",
    re.IGNORECASE,
)
_EXPLICIT_FEMALE = re.compile(
    r"\b(?:madame|mademoiselle|mme\.?|mlle\.?|mrs\.?|ms\.?)\b",
    re.IGNORECASE,
)


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text.lower().strip()


@lru_cache(maxsize=1)
def _load_table() -> dict[str, str]:
    path = FIRSTNAMES_PATH if FIRSTNAMES_PATH.is_file() else FIRSTNAMES_FALLBACK
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    out: dict[str, str] = {}
    if isinstance(raw, dict):
        for name, gender in raw.items():
            g = str(gender).upper().strip()
            if g in {"M", "F"}:
                out[_fold(name)] = g
    elif isinstance(raw, list):
        for row in raw:
            if not isinstance(row, dict):
                continue
            name = row.get("name") or row.get("prenom")
            gender = str(row.get("gender") or row.get("sexe") or "").upper().strip()
            if name and gender in {"M", "F"}:
                out[_fold(str(name))] = gender
    return out


def civility_from_text(text: str | None) -> str | None:
    """Priorité texte CV/mail : Monsieur / Madame → M. / Mme."""
    blob = text or ""
    has_f = bool(_EXPLICIT_FEMALE.search(blob))
    has_m = bool(_EXPLICIT_MALE.search(blob))
    if has_f and not has_m:
        return "Mme."
    if has_m and not has_f:
        return "M."
    return None


def civility_from_firstname(firstname: str | None) -> str | None:
    """Heuristique prénom. Ambigu / inconnu → None."""
    key = _fold(firstname or "")
    if not key:
        return None
    # Prénom composé : premier token
    token = re.split(r"[\s\-]+", key)[0]
    table = _load_table()
    gender = table.get(token)
    if gender == "M":
        return "M."
    if gender == "F":
        return "Mme."
    return None


def resolve_civility(*, firstname: str | None, text: str | None = None) -> str | None:
    explicit = civility_from_text(text)
    if explicit:
        return explicit
    return civility_from_firstname(firstname)
