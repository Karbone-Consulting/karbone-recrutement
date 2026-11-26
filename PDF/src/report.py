"""Rapport des critères du vivier (auto vs overrides manuels)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.profile import implied_prepa
from src.rules import effective_rules, load_raw_rules

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = PROJECT_ROOT / "data" / "reports" / "vivier-criteres.md"
INDEX_PATH = PROJECT_ROOT / "data" / "reference-index.json"


def _load_index() -> dict:
    import json

    if not INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"Index introuvable ({INDEX_PATH}). Lancez : python -m src.agent index"
        )
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))


def _pct(n: int, total: int) -> str:
    if total <= 0:
        return "0%"
    return f"{round(100.0 * n / total)}%"


def _rows(items: list, total: int, limit: int = 15) -> list[str]:
    lines: list[str] = []
    for item in (items or [])[:limit]:
        name = item["name"] if isinstance(item, dict) else str(item)
        n = int(item.get("count", 0)) if isinstance(item, dict) else 0
        lines.append(f"| {name} | {n} | {_pct(n, total)} |")
    return lines or ["| — | 0 | 0% |"]


def _prepa_lines(profiles: list[dict], total: int) -> list[str]:
    n_txt = sum(1 for p in profiles if p.get("prepa"))
    n_implied = sum(
        1
        for p in profiles
        if not p.get("prepa") and (p.get("prepa_implied") or implied_prepa(p.get("schools")))
    )
    n_path = sum(
        1
        for p in profiles
        if p.get("prepa") or p.get("prepa_implied") or implied_prepa(p.get("schools"))
    )
    hors = [
        p.get("filename")
        for p in profiles
        if not (p.get("prepa") or p.get("prepa_implied") or implied_prepa(p.get("schools")))
    ]
    lines = [
        f"- Prépa mentionnée sur le CV : **{n_txt}/{total}** ({_pct(n_txt, total)})",
        f"- Prépa implicite seulement (grande école post-CPGE, non écrite) : {n_implied}/{total} ({_pct(n_implied, total)})",
        f"- Parcours prépa + école d'ingé : **{n_path}/{total}** ({_pct(n_path, total)})",
    ]
    if hors:
        preview = ", ".join(f"`{name}`" for name in hors[:8] if name)
        extra = f" (+{len(hors) - 8})" if len(hors) > 8 else ""
        lines.append(f"- Hors ce parcours (exceptions visio / commerce / école non détectée) : {preview}{extra}")
    return lines


def _source_counts(profiles: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {"manual": 0, "interview-invited": 0, "other": 0}
    for profile in profiles:
        src = profile.get("source") or "manual"
        if src not in counts:
            src = "other"
        counts[src] += 1
    return counts


def _names(items: list) -> set[str]:
    out: set[str] = set()
    for item in items or []:
        if isinstance(item, dict) and item.get("name"):
            out.add(str(item["name"]))
        elif item:
            out.add(str(item))
    return out


def _split_pools(profiles: list[dict]) -> tuple[list[dict], list[dict]]:
    hired = [p for p in profiles if p.get("source") != "interview-invited"]
    invited = [p for p in profiles if p.get("source") == "interview-invited"]
    return hired, invited


def _skill_set(profiles: list[dict]) -> set[str]:
    names: set[str] = set()
    for profile in profiles:
        names.update(profile.get("skills") or [])
    return names


def _school_set(profiles: list[dict]) -> set[str]:
    names: set[str] = set()
    for profile in profiles:
        names.update(profile.get("schools") or [])
    return names


def build_report(index: dict | None = None, raw_rules: dict | None = None) -> str:
    data = index if index is not None else _load_index()
    raw = raw_rules if raw_rules is not None else load_raw_rules()
    effective = effective_rules(raw)
    pool = data.get("pool") or {}
    profiles = data.get("profiles") or []
    total = int(pool.get("count") or len(profiles) or 0)
    sources = _source_counts(profiles)
    hired, invited = _split_pools(profiles)
    auto = raw.get("auto") or {}
    manual = raw.get("manual") or {}

    overrides: list[str] = []
    for key in ("preferred_schools", "min_years", "max_years", "weights", "thresholds"):
        if key in manual and manual[key] is not None:
            overrides.append(key)
    if manual.get("required_keywords"):
        overrides.append("required_keywords")
    if manual.get("excluded_keywords"):
        overrides.append("excluded_keywords")

    lines = [
        "# Critères du vivier",
        "",
        f"Généré le {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC.",
        "",
        "## Effectifs",
        "",
        f"- CV indexés : **{total}**",
        f"- Dépôt manuel (recrutés) : {sources['manual']}",
        f"- Invitation visio : {sources['interview-invited']}",
        f"- PDF scannés / peu de texte : {pool.get('scanned_count', 0)}",
        "",
        "## Prépa + école d'ingénieurs",
        "",
        *_prepa_lines(profiles, total),
        "",
        "## Expérience",
        "",
        f"- Min : {pool.get('years_min') if pool.get('years_min') is not None else 'n/d'}",
        f"- Médiane : {pool.get('years_median') if pool.get('years_median') is not None else 'n/d'}",
        f"- Max : {pool.get('years_max') if pool.get('years_max') is not None else 'n/d'}",
        f"- Auto min/max (avec marge) : {auto.get('min_years')}–{auto.get('max_years')}",
        f"- Effectif (après fusion) : {effective.get('min_years')}–{effective.get('max_years')}",
        "",
        "## Compétences",
        "",
        "| Compétence | CV | Part |",
        "|---|---:|---:|",
        *_rows(pool.get("skills") or [], total),
        "",
        f"Compétences fréquentes (auto, bonus score) : {', '.join(auto.get('frequent_skills') or []) or '—'}",
        "",
        "## Écoles",
        "",
        "| École | CV | Part |",
        "|---|---:|---:|",
        *_rows(pool.get("schools") or [], total),
        "",
        f"preferred_schools auto : {', '.join(auto.get('preferred_schools') or []) or '—'}",
        "",
        "## Intitulés",
        "",
        "| Intitulé | CV | Part |",
        "|---|---:|---:|",
        *_rows(pool.get("titles") or [], total),
        "",
        "## Langues",
        "",
        "| Langue | CV | Part |",
        "|---|---:|---:|",
        *_rows(pool.get("languages") or [], total),
        "",
    ]

    if hired and invited:
        only_hired = sorted(_skill_set(hired) - _skill_set(invited))
        only_invited = sorted(_skill_set(invited) - _skill_set(hired))
        schools_h = _school_set(hired)
        schools_i = _school_set(invited)
        lines += [
            "## Écarts recrutés vs invitations visio",
            "",
            f"- Compétences seulement côté recrutés : {', '.join(only_hired[:20]) or '—'}",
            f"- Compétences seulement côté invitations : {', '.join(only_invited[:20]) or '—'}",
            f"- Écoles seulement recrutés : {', '.join(sorted(schools_h - schools_i)[:15]) or '—'}",
            f"- Écoles seulement invitations : {', '.join(sorted(schools_i - schools_h)[:15]) or '—'}",
            "",
        ]

    lines += [
        "## Auto vs manuel",
        "",
        f"- `auto_adjust` : {raw.get('auto_adjust', True)}",
        f"- Overrides manuels actifs : {', '.join(overrides) or 'aucun (tout suit l’auto sauf required/excluded)'}",
        f"- required_keywords (manual) : {', '.join(manual.get('required_keywords') or []) or '—'}",
        f"- excluded_keywords (manual) : {', '.join(manual.get('excluded_keywords') or []) or '—'}",
        "",
        f"Index : `{INDEX_PATH}`",
        "",
    ]
    return "\n".join(lines)


def write_report(index: dict | None = None) -> Path:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(build_report(index), encoding="utf-8")
    return REPORT_PATH
