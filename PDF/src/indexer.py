"""Indexation des CV du vivier (recrutés + invitations visio)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.pdf_extractor import extract_text
from src.profile import aggregate_pool, build_profile
from src.report import write_report
from src.rules import compute_auto, load_raw_rules, write_auto_section

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference-cvs"
INDEX_PATH = PROJECT_ROOT / "data" / "reference-index.json"
SEED_PATH = PROJECT_ROOT / "data" / "reference-index.seed.json"
SHARE_PATH = PROJECT_ROOT / "data" / "reference-index.share.json"

# Champs qui portent l'identité du candidat : tout le reste sert au scoring.
IDENTIFYING_FIELDS = ("filename", "path")


def profile_source(pdf: Path, root: Path) -> str:
    try:
        parts = pdf.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return "manual"
    if "interview-invited" in parts:
        return "interview-invited"
    if "vivier" in parts:
        return "vivier"
    return "manual"


def list_reference_pdfs(folder: Path | None = None) -> list[Path]:
    root = folder or REFERENCE_DIR
    return sorted(p for p in root.rglob("*.pdf") if p.is_file())


def build_index(folder: Path | None = None) -> dict:
    root = folder or REFERENCE_DIR
    pdfs = list_reference_pdfs(root)

    # Vivier hérité (index anonymisé reçu avec le projet) : il n'a pas de PDF en
    # local, il doit donc être fusionné et non écrasé par la relecture du disque.
    seed = load_seed_profiles()

    if not pdfs and not seed:
        raise FileNotFoundError(
            f"Aucun PDF dans {root}, et aucun vivier hérité dans {SEED_PATH.name}. "
            "Déposez des CV ou lancez la collecte d'invitations visio."
        )

    profiles: list[dict] = list(seed)
    errors: list[dict] = []
    for pdf in pdfs:
        try:
            extracted = extract_text(pdf)
            profiles.append(
                build_profile(
                    filename=extracted["filename"],
                    path=extracted["path"],
                    text=extracted["text"],
                    scanned=extracted["scanned"],
                    char_count=extracted["char_count"],
                    page_count=extracted["page_count"],
                    source=profile_source(pdf, root),
                )
            )
        except Exception as exc:  # noqa: BLE001 — on continue le lot
            errors.append({"filename": pdf.name, "error": str(exc)})

    if not profiles:
        raise RuntimeError("Aucun CV n'a pu être indexé.")

    index = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_dir": str(root.resolve()),
        "seed_count": len(seed),
        "local_count": len(profiles) - len(seed),
        "profiles": profiles,
        "pool": aggregate_pool(profiles),
        "errors": errors,
    }
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")

    raw = load_raw_rules()
    if raw.get("auto_adjust", True):
        write_auto_section(compute_auto(index["pool"], profiles))
    write_report(index)
    return index


def anonymize_index(index: dict) -> dict:
    """Index dépersonnalisé : le pool est intact, les noms de fichiers partent.

    Le scoring ne lit que `pool` (voir score_candidate), donc un collègue qui
    part de cet index obtient exactement les mêmes décisions, sans jamais
    recevoir le nom d'un candidat.
    """
    profiles = []
    for i, profile in enumerate(index.get("profiles") or [], start=1):
        clean = {k: v for k, v in profile.items() if k not in IDENTIFYING_FIELDS}
        clean["filename"] = f"cv-{i:03d}.pdf"
        clean["path"] = ""
        clean["anonymized"] = True
        profiles.append(clean)
    return {
        "generated_at": index.get("generated_at"),
        "source_dir": "",
        "anonymized": True,
        "profiles": profiles,
        "pool": index.get("pool") or {},
        "errors": [],
    }


def load_seed_profiles(path: Path | None = None) -> list[dict]:
    """Profils du vivier hérité, partagé sans les CV. Liste vide si absent."""
    target = path or SEED_PATH
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    profiles = []
    for profile in data.get("profiles") or []:
        clean = dict(profile)
        clean["source"] = "seed"
        profiles.append(clean)
    return profiles


def load_index(path: Path | None = None) -> dict:
    target = path or INDEX_PATH
    if not target.is_file():
        raise FileNotFoundError(
            f"Index introuvable ({target}). Lancez d'abord : python -m src.agent index"
        )
    return json.loads(target.read_text(encoding="utf-8"))
