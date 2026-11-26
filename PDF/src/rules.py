"""Fusion des règles auto (vivier) et manual (overrides utilisateur)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.profile import normalize

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = PROJECT_ROOT / "config" / "recruitment-rules.yaml"

DEFAULT_WEIGHTS = {"skills": 0.20, "schools": 0.50, "experience": 0.10, "titles": 0.20}
DEFAULT_THRESHOLDS = {"reject": 40, "contact": 65}

# Compétences trop génériques : ne pas les promouvoir en "fréquentes".
GENERIC_SKILLS = {"API", "Git", "Excel", "Agile", "Scrum", "Jira", "Kanban"}
GENERIC_SCHOOLS = {"Universite", "Université", "Mines-", "Cnam"}


def load_raw_rules(path: Path | None = None) -> dict:
    target = path or RULES_PATH
    with target.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def effective_rules(raw: dict | None = None) -> dict:
    """Règles utilisées au scoring : manual prime si la clé n'est pas null."""
    data = raw if raw is not None else load_raw_rules()
    if "manual" not in data and "auto" not in data:
        return data

    manual = data.get("manual") or {}
    auto = data.get("auto") or {}

    def pick(key, default=None):
        if key in manual and manual[key] is not None:
            return manual[key]
        if key in auto and auto[key] is not None:
            return auto[key]
        return default

    intern_cfg = manual.get("intern") or data.get("intern") or {}

    return {
        "auto_adjust": bool(data.get("auto_adjust", True)),
        "required_keywords": list(manual.get("required_keywords") or []),
        "excluded_keywords": list(manual.get("excluded_keywords") or []),
        "preferred_schools": list(pick("preferred_schools") or []),
        "min_years": pick("min_years"),
        "max_years": pick("max_years"),
        "weights": dict(pick("weights") or DEFAULT_WEIGHTS),
        "thresholds": dict(pick("thresholds") or DEFAULT_THRESHOLDS),
        "frequent_skills": list(auto.get("frequent_skills") or []),
        "intern": intern_cfg,
        "karbone_hints": list(data.get("karbone_hints") or manual.get("karbone_hints") or []),
        "candidature_hints": list(data.get("candidature_hints") or []),
        "outlook": data.get("outlook") or {},
        "_auto": auto,
        "_manual": manual,
    }


def compute_auto(pool: dict, profiles: list[dict]) -> dict:
    count = max(int(pool.get("count") or len(profiles) or 0), 1)
    years_min = pool.get("years_min")
    years_max = pool.get("years_max")
    if years_min is not None:
        years_min = max(0, int(years_min) - 1)
    if years_max is not None:
        years_max = int(years_max) + 1

    schools: list[str] = []
    seen_schools: set[str] = set()
    generic_norm = {normalize(g) for g in GENERIC_SCHOOLS}
    for item in pool.get("schools") or []:
        name = item["name"] if isinstance(item, dict) else str(item)
        key = normalize(name)
        if not name or key in seen_schools or key in generic_norm or name in GENERIC_SCHOOLS:
            continue
        seen_schools.add(key)
        schools.append(name)

    min_skill_count = 1 if count < 5 else max(2, round(count * 0.4))
    frequent: list[str] = []
    for item in pool.get("skills") or []:
        name = item["name"] if isinstance(item, dict) else str(item)
        n = int(item.get("count", 0)) if isinstance(item, dict) else 0
        if name in GENERIC_SKILLS:
            continue
        if n >= min_skill_count:
            frequent.append(name)
        if len(frequent) >= 15:
            break

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cv_count": pool.get("count", len(profiles)),
        # Les écoles ne sont que suggérées : appliquées d'office, quelques
        # réponses à des profils hors cible suffisent à diluer le critère
        # « prépa + école d'ingénieurs », qui pèse 0.50 dans le score.
        "preferred_schools_suggested": schools[:20],
        "min_years": years_min,
        "max_years": years_max,
        "frequent_skills": frequent,
    }


RULES_HEADER = (
    "# Règles de tri — section `manual` : ajustements humains (jamais écrasés).\n"
    "# Section `auto` : régénérée à chaque `python -m src.agent learn` si auto_adjust: true.\n"
    "# Une clé manual non nulle prime sur auto. required/excluded = manual uniquement.\n"
    "# `auto.preferred_schools_suggested` n'est jamais appliqué : il faut le valider\n"
    "# avec `learn --accept-schools`, ou recopier les écoles voulues dans `manual`.\n\n"
)


def write_rules(data: dict, path: Path | None = None) -> Path:
    """Écrit le YAML avec son en-tête explicatif, pour ne pas le perdre en route."""
    target = path or RULES_PATH
    dumped = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    target.write_text(RULES_HEADER + dumped, encoding="utf-8")
    return target


def write_auto_section(auto: dict, path: Path | None = None) -> Path:
    """Remplace uniquement la clé auto. Le reste du dict (manual) est conservé."""
    target = path or RULES_PATH
    data = load_raw_rules(target)
    if data.get("auto_adjust") is False:
        return target
    # Les écoles déjà validées à la main (learn --accept-schools) survivent à
    # une réindexation : seule la liste des suggestions est régénérée.
    accepted = (data.get("auto") or {}).get("preferred_schools")
    auto = dict(auto)
    if accepted:
        auto["preferred_schools"] = accepted
    data["auto"] = auto
    return write_rules(data, target)
