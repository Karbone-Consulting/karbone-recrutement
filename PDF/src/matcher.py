"""Score d'une candidature : similarité au vivier + règles YAML."""

from __future__ import annotations

from pathlib import Path

from src.profile import POST_PREPA_SCHOOLS, implied_prepa, normalize
from src.rules import RULES_PATH, effective_rules, load_raw_rules

DECISION_CONTACT = "contact"
DECISION_REVOIR = "revoir"
DECISION_REJETER = "rejeter"


def load_rules(path: Path | None = None) -> dict:
    raw = load_raw_rules(path or RULES_PATH)
    return effective_rules(raw)


def _names(items: list) -> set[str]:
    names: set[str] = set()
    for item in items or []:
        if isinstance(item, dict):
            names.add(str(item.get("name", "")).strip())
        elif item:
            names.add(str(item).strip())
    return {n for n in names if n}


def _contains_keyword(haystack_norm: str, keyword: str) -> bool:
    return normalize(keyword) in haystack_norm


DEFAULT_SFE_HINTS = (
    "sfe",
    "stage de fin d etude",
    "stage de fin d etudes",
    "fin d etudes",
    "fin d etude",
)

DEFAULT_INTERN_EXCLUDE = (
    "recherche stage",
    "recherche un stage",
    "recherche d un stage",
    "recherche de stage",
    "disponible pour un stage",
    "souhaite un stage",
    "candidature pour un stage",
    "stage uniquement",
    "recherche alternance",
    "recherche d une alternance",
    "recherche une alternance",
    "contrat d alternance",
    "en alternance",
    "contrat d apprentissage",
)


def _intern_hard_rules(subject: str, blob: str, rules: dict) -> list[str]:
    """SFE = pas de rejet dur. Stage / alternance hors SFE = exclus."""
    intern = rules.get("intern") or {}
    sfe_hints = [normalize(h) for h in (intern.get("sfe_hints") or DEFAULT_SFE_HINTS) if h]
    exclude = [normalize(h) for h in (intern.get("exclude_unless_sfe") or DEFAULT_INTERN_EXCLUDE) if h]
    if any(hint and hint in blob for hint in sfe_hints):
        return []
    hits: list[str] = []
    for phrase in exclude:
        if phrase and phrase in blob:
            hits.append(phrase)
    if "stage" in normalize(subject) and not any(hint in blob for hint in sfe_hints):
        hits.append("stage (objet du mail, hors SFE)")
    if hits:
        return [
            "Stage / alternance hors fin d’études : " + ", ".join(dict.fromkeys(hits))
        ]
    return []


def _hard_rules(profile: dict, text: str, subject: str, rules: dict) -> list[str]:
    reasons: list[str] = []
    blob = normalize(f"{subject}\n{text}")
    for keyword in rules.get("excluded_keywords") or []:
        if keyword and _contains_keyword(blob, str(keyword)):
            reasons.append(f"Mot-clé exclu trouvé : « {keyword} »")
    reasons.extend(_intern_hard_rules(subject, blob, rules))
    required = [k for k in (rules.get("required_keywords") or []) if k]
    missing = [k for k in required if not _contains_keyword(blob, str(k))]
    if missing:
        reasons.append("Mots-clés obligatoires manquants : " + ", ".join(missing))

    years = profile.get("years")
    min_years = rules.get("min_years")
    max_years = rules.get("max_years")
    if years is not None:
        if min_years is not None and years < int(min_years):
            reasons.append(f"Expérience trop faible ({years} ans < {min_years})")
        if max_years is not None and years > int(max_years):
            reasons.append(f"Expérience trop élevée ({years} ans > {max_years})")
    return reasons


def _skill_score(profile: dict, pool: dict, rules: dict) -> tuple[float, str]:
    pool_skills = _names(pool.get("skills"))
    frequent = set(rules.get("frequent_skills") or [])
    candidate = set(profile.get("skills") or [])
    if not pool_skills:
        return 50.0, "Vivier sans compétences indexées — score neutre"
    if not candidate:
        return 0.0, "Aucune compétence reconnue dans le CV"
    overlap = sorted(candidate & pool_skills)
    recall = len(overlap) / max(len(candidate), 1)
    coverage = len(overlap) / max(min(len(pool_skills), 15), 1)
    score = 100.0 * (0.7 * recall + 0.3 * min(coverage, 1.0))
    freq_hit = sorted(candidate & frequent)
    if frequent:
        score = min(100.0, score + 10.0 * len(freq_hit) / max(len(frequent), 1))
    if overlap:
        preview = ", ".join(overlap[:8])
        extra = f" (+{len(overlap) - 8})" if len(overlap) > 8 else ""
        reason = f"{len(overlap)} compétence(s) en commun avec le vivier ({preview}{extra})"
    else:
        reason = "Aucune compétence en commun avec le vivier"
    if freq_hit:
        reason += f" ; compétences fréquentes auto : {', '.join(freq_hit[:6])}"
    return round(score, 1), reason


DEFAULT_KARBO_HINTS = (
    "amoa",
    "moa",
    "chef de projet",
    "systeme d information",
    "systemes d information",
    "si banque",
    "banque",
    "assurance",
    "industrie",
)


def _norm_set(names) -> set[str]:
    return {normalize(str(n)) for n in (names or []) if n}


def has_target_school(profile: dict, rules: dict) -> bool:
    preferred = _norm_set(rules.get("preferred_schools") or [])
    if not preferred:
        return False
    return bool(_norm_set(profile.get("schools") or []) & preferred)


def has_prepa_ing_path(profile: dict) -> bool:
    """Prépa + école d'ingé : détectée sur le CV, ou implicite (grande école post-CPGE)."""
    if profile.get("prepa") or profile.get("prepa_implied"):
        return True
    return implied_prepa(profile.get("schools") or [])


def _school_score(profile: dict, pool: dict, rules: dict) -> tuple[float, str, bool, bool]:
    candidate = list(profile.get("schools") or [])
    preferred = _norm_set(rules.get("preferred_schools") or [])
    in_pref = bool(_norm_set(candidate) & preferred)
    prepa_path = has_prepa_ing_path(profile)
    prepa_txt = bool(profile.get("prepa"))
    if in_pref and prepa_path:
        names = ", ".join(s for s in candidate if normalize(s) in preferred)
        reason = f"Prépa + école cible : {names or ', '.join(candidate)}"
        if prepa_txt:
            reason += " (prépa mentionnée)"
        elif profile.get("prepa_implied") or implied_prepa(candidate):
            reason += " (prépa implicite, grande école post-CPGE)"
        return 100.0, reason, True, True
    if in_pref:
        names = ", ".join(s for s in candidate if normalize(s) in preferred)
        return (
            55.0,
            f"École cible sans prépa : {names} — plafond A definir",
            True,
            False,
        )
    if candidate:
        return 30.0, "École hors liste cible : " + ", ".join(candidate), False, False
    return 20.0, "Aucune école cible détectée", False, False


def _experience_score(profile: dict, pool: dict) -> tuple[float, str]:
    years = profile.get("years")
    if years is None:
        return 45.0, "Années d'expérience non détectées"
    lo = pool.get("years_min")
    hi = pool.get("years_max")
    if lo is None or hi is None:
        return 55.0, f"Expérience estimée : {years} ans (vivier sans fourchette)"
    if lo <= years <= hi:
        return 100.0, f"Expérience {years} ans dans la fourchette du vivier ({lo}–{hi})"
    dist = lo - years if years < lo else years - hi
    score = max(0.0, 100.0 - 15.0 * dist)
    side = "en dessous" if years < lo else "au-dessus"
    return round(score, 1), f"Expérience {years} ans {side} du vivier ({lo}–{hi})"


def _title_score(profile: dict, pool: dict, blob: str, rules: dict) -> tuple[float, str]:
    pool_titles = _names(pool.get("titles"))
    candidate = set(profile.get("titles") or [])
    if not pool_titles:
        base, reason = 50.0, "Vivier sans intitulés indexés"
    elif not candidate:
        base, reason = 20.0, "Aucun intitulé de poste reconnu"
    else:
        overlap = sorted(candidate & pool_titles)
        if overlap:
            base, reason = 90.0, "Intitulés proches du vivier : " + ", ".join(overlap)
        else:
            base, reason = 30.0, "Intitulés différents du vivier"

    hints = [normalize(h) for h in (rules.get("karbone_hints") or DEFAULT_KARBO_HINTS) if h]
    hits = [h for h in hints if h and h in blob]
    if hits:
        bonus = min(20.0, 6.0 * len(hits))
        base = min(100.0, base + bonus)
        preview = ", ".join(list(dict.fromkeys(hits))[:5])
        reason += f" ; bonus Karbone (AMOA/SI/Banque) : {preview}"
    return round(base, 1), reason


def _decision(
    score: float,
    hard_rejects: list[str],
    rules: dict,
    target_school: bool,
    prepa_path: bool,
) -> str:
    if hard_rejects:
        return DECISION_REJETER
    thresholds = rules.get("thresholds") or {}
    reject_at = float(thresholds.get("reject", 40))
    contact_at = float(thresholds.get("contact", 65))
    if score >= contact_at:
        if not target_school or not prepa_path:
            return DECISION_REVOIR
        return DECISION_CONTACT
    if score < reject_at:
        return DECISION_REJETER
    return DECISION_REVOIR


def score_candidate(
    profile: dict,
    text: str,
    index: dict,
    rules: dict,
    subject: str = "",
) -> dict:
    pool = index.get("pool") or {}
    hard = _hard_rules(profile, text, subject, rules)
    weights = rules.get("weights") or {}
    w_skills = float(weights.get("skills", 0.20))
    w_schools = float(weights.get("schools", 0.50))
    w_exp = float(weights.get("experience", 0.10))
    w_titles = float(weights.get("titles", 0.20))
    total_w = w_skills + w_schools + w_exp + w_titles or 1.0

    s_skills, r_skills = _skill_score(profile, pool, rules)
    s_schools, r_schools, target_school, prepa_path = _school_score(profile, pool, rules)
    s_exp, r_exp = _experience_score(profile, pool)
    blob = normalize(text)
    s_titles, r_titles = _title_score(profile, pool, blob, rules)

    combined = (
        s_skills * w_skills
        + s_schools * w_schools
        + s_exp * w_exp
        + s_titles * w_titles
    ) / total_w
    score = round(combined, 1)
    decision = _decision(score, hard, rules, target_school, prepa_path)

    reasons = [r_schools, r_titles, r_skills, r_exp]
    if not target_school and not hard:
        reasons.insert(
            0,
            "Parcours académique hors écoles cibles : plafond A definir",
        )
    elif target_school and not prepa_path and not hard:
        reasons.insert(
            0,
            "École cible sans prépa (hors parcours grande école post-CPGE) : plafond A definir",
        )
    if profile.get("scanned"):
        reasons.append("PDF peu textuel (scanné ?) : extraction limitée, pas d'OCR en v1")
    if hard:
        reasons = hard + reasons

    return {
        "decision": decision,
        "score": 0.0 if hard else score,
        "hard_reject": bool(hard),
        "target_school": target_school,
        "prepa_path": prepa_path,
        "reasons": reasons,
        "breakdown": {
            "skills": s_skills,
            "schools": s_schools,
            "experience": s_exp,
            "titles": s_titles,
        },
        "profile": profile,
    }
