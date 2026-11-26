"""Helpers du flux Outlook (sans appel Graph). Le MCP Cursor fait le I/O mail."""

from __future__ import annotations

import json
from pathlib import Path

from src.matcher import DECISION_CONTACT, DECISION_REJETER, DECISION_REVOIR, normalize

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FOLDERS_PATH = PROJECT_ROOT / "data" / "outlook-folders.json"
INBOX_CVS = PROJECT_ROOT / "data" / "inbox-cvs"


def is_candidature(subject: str, body: str, hints: list[str]) -> bool:
    blob = normalize(f"{subject}\n{body}")
    return any(normalize(hint) in blob for hint in (hints or []) if hint)


def destination_folder_name(decision: str, rules: dict) -> str:
    folders = (rules.get("outlook") or {}).get("folders") or {}
    mapping = {
        DECISION_CONTACT: folders.get("contact", "A contacter"),
        DECISION_REJETER: folders.get("rejeter", "Exclus"),
        DECISION_REVOIR: folders.get("revoir", "A definir"),
    }
    return mapping.get(decision, folders.get("revoir", "A definir"))


def load_folder_ids(path: Path | None = None) -> dict:
    """Table clé -> identifiant.

    setup-folders.mjs écrit {"contact": {"id": ..., "path": ...}} ; l'ancien
    format, où la valeur était directement l'identifiant, reste lu tel quel.
    """
    target = path or FOLDERS_PATH
    if not target.is_file():
        return {}
    raw = json.loads(target.read_text(encoding="utf-8"))
    ids: dict[str, str] = {}
    for key, entry in (raw or {}).items():
        if isinstance(entry, dict):
            value = entry.get("id")
        else:
            value = entry
        if value:
            ids[key] = str(value)
    return ids


def load_folder_paths(path: Path | None = None) -> dict:
    """Chemins lisibles des dossiers, pour l'affichage. Vide en ancien format."""
    target = path or FOLDERS_PATH
    if not target.is_file():
        return {}
    raw = json.loads(target.read_text(encoding="utf-8"))
    return {
        key: entry["path"]
        for key, entry in (raw or {}).items()
        if isinstance(entry, dict) and entry.get("path")
    }


def save_folder_ids(mapping: dict, path: Path | None = None) -> Path:
    target = path or FOLDERS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def move_instruction(decision: str, message_id: str, rules: dict, folder_ids: dict | None = None) -> dict:
    """Payload pour outlook_move_email — toujours l'ID de dossier si connu (Phase 1)."""
    name = destination_folder_name(decision, rules)
    ids = folder_ids if folder_ids is not None else load_folder_ids()
    dest = ids.get(decision) or ids.get(name) or name
    return {
        "tool": "outlook_move_email",
        "id": message_id,
        "destination_folder": dest,
        "folder_display_name": name,
        "uses_folder_id": dest != name,
    }


def playbook() -> str:
    source = "Inbox/Recrutement (ID dans data/outlook-folders.json → recrutement)"
    return f"""# Flux MCP Outlook (recrutement)

Dry-run par défaut : rapport seulement, aucun déplacement.

## 1. Dossiers Outlook (une fois)

Créer s'ils n'existent pas (outlook_create_folder), sous Inbox/Recrutement :
- A contacter
- A definir
- Exclus

Enregistrer les IDs dans data/outlook-folders.json (clés contact / revoir / rejeter).
Toujours déplacer avec l'ID de dossier, pas seulement le nom.

SFE (stage de fin d'études) : inclus. Autre stage / alternance : Exclus.

A contacter : prépa + école d'ingénieurs cible. Sans ce duo → max A definir.
Karbone (AMOA / chef de projet SI Banque-Assurance-Industrie) : bonus secondaire, pas un ticket d'entrée.

## 2. Repérer les candidatures

- Dossier source : {source} (surchargeable dans config/recruitment-rules.yaml -> outlook.source_folder)
- outlook_search_emails / outlook_list_emails
- Filtrer : piece jointe PDF + indices candidature (cv, candidature, candidat, ...)
- Helper Python : is_candidature(objet, corps, hints)

## 3. Télécharger le CV

- outlook_list_attachments puis outlook_save_attachment
- Chemin : {INBOX_CVS}\\<fichier>.pdf

## 4. Scorer

```
python -m src.agent screen data/inbox-cvs/<fichier>.pdf --subject "<objet du mail>" --dry-run
```

Le rapport markdown est écrit dans data/reports/.

## 5. Déplacer (seulement si --apply et confirmation)

```
python -m src.agent move-plan --decision contact --message-id "<ID mail>"
```

Puis MCP outlook_move_email avec destination_folder = ID du JSON.
"""
