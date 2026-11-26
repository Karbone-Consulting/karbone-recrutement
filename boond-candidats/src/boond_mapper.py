"""Mapping candidat Outlook/PDF → payloads BoondManager (règles Karbone)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.civility import resolve_civility
from src.config_loader import DATA_DIR, PROJECT_ROOT, load_boond_config
from src.dictionary import BoondDictionary
from src.pdf_extractor import extract_text
from src.profile import build_profile

# Bruit fréquent dans les noms de fichiers CV (écoles, préfixes, villes…).
_NOISE_TOKENS = frozenset(
    {
        "ensam",
        "centrale",
        "nantes",
        "lyon",
        "paris",
        "lille",
        "bordeaux",
        "toulouse",
        "marseille",
        "grenoble",
        "strasbourg",
        "rennes",
        "montpellier",
        "mines",
        "polytechnique",
        "edhec",
        "essec",
        "hec",
        "insa",
        "ensc",
        "edc",
        "supelec",
        "telecom",
        "télécom",
        "ensta",
        "ensae",
        "ensai",
        "ens",
        "epita",
        "epitech",
        "ece",
        "efrei",
        "esiee",
        "estp",
        "entpe",
        "enpc",
        "isae",
        "supaero",
        "saclay",
        "cv",
        "resume",
        "résumé",
        "candidature",
        "karbone",
        "club",
        "entreprises",
        "universite",
        "université",
        "savoie",
        "mont",
        "blanc",
        "arts",
        "metiers",
        "métiers",
        "fr",
        "en",
        "eng",
        "uk",
        "pdf",
        "doc",
        "docx",
        "stage",
        "alternance",
        "sfe",
        "master",
        "bachelor",
        "ingenieur",
        "ingénieur",
        "ets",
        "imt",
        "utc",
        "utbm",
        "utt",
        "supinfo",
        "esilv",
        "esiea",
        "isen",
        "skema",
        "neoma",
        "kedge",
        "audencia",
        "esiee",
        "business",
        "school",
        "schools",
        "university",
        "college",
        "institut",
        "institute",
        "groupe",
        "group",
        "autre",
        "other",
        "msc",
        "mba",
        "consultant",
    }
)

_CV_SKIP_LINE = re.compile(
    r"(?i)^(?:"
    r"curriculum|vitae|cv\b|resume|résumé|"
    r"tel(?:ephone)?|tél|phone|mobile|portable|"
    r"email|e-mail|mail|linkedin|github|portfolio|"
    r"adresse|address|france|paris|lyon|"
    r"profil|profile|objective|objectifs?|"
    r"formations?|experiences?|expériences?|competences?|compétences?|"
    r"langues?|centres?\s+d['’]int[eé]r[eê]ts?|"
    r"https?://|www\.|\+\d|\d{2}[\s./-]\d{2}"
    r")"
)

# Titres / sections fréquemment pris à tort pour un prénom/nom dans l'en-tête CV.
_ROLE_STOPWORDS = frozenset(
    {
        "controleur",
        "contrôleur",
        "controller",
        "gestion",
        "specialisation",
        "spécialisation",
        "charge",
        "chargé",
        "chargee",
        "chargée",
        "mise",
        "production",
        "delivery",
        "senior",
        "junior",
        "product",
        "owner",
        "manager",
        "consultant",
        "ingenieur",
        "ingénieur",
        "engineer",
        "analyst",
        "analyste",
        "developpeur",
        "développeur",
        "developer",
        "stagiaire",
        "intern",
        "etudiant",
        "étudiant",
        "student",
        "master",
        "bachelor",
        "diplome",
        "diplôme",
        "formation",
        "experience",
        "expérience",
        "competences",
        "compétences",
        "resume",
        "résumé",
        "profil",
        "profile",
        "nationalite",
        "nationalité",
        "anglais",
        "francais",
        "français",
        "arabe",
        "permis",
        "sdlc",
        "scrum",
        "agile",
        "saas",
        "kpi",
        "kpis",
        "api",
        "sql",
        "excel",
        "france",
        "paris",
        "sept",
        "aout",
        "août",
        "fev",
        "févr",
        "janv",
        "janvier",
        "fevrier",
        "février",
        "mars",
        "avril",
        "mai",
        "juin",
        "juillet",
        "septembre",
        "octobre",
        "novembre",
        "decembre",
        "décembre",
        "mois",
        "deploiement",
        "déploiement",
        "developpement",
        "développement",
        "produit",
        "traitement",
        "financier",
        "financiere",
        "financière",
        "transformation",
        "digitale",
        "digital",
        "leaflet",
        "packaging",
        "study",
        "projet",
        "project",
        "protocoles",
        "commissions",
        "optimisation",
        "pilotage",
        "refonte",
        "creation",
        "création",
        "resultats",
        "résultats",
        "nationalite",
        "nationalité",
        "professionnelle",
        "professionnelles",
        "professionnels",
        "oreal",
        "oréal",
        "groupe",
        "group",
        "division",
        "stage",
        "etudes",
        "études",
    }
)

_BAD_LAST_NAMES = frozenset(
    {
        "de",
        "du",
        "des",
        "la",
        "le",
        "les",
        "et",
        "en",
        "au",
        "aux",
        "france",
        "paris",
        "sdlc",
        "cv",
        "pdf",
        "candidat",
        "inconnu",
    }
)

_EMAIL_RE = re.compile(
    r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}",
    re.IGNORECASE,
)

_INTERNAL_EMAIL_HINTS = (
    "karbone.eu",
    "jobteaser.com",
    "linkedin.com",
    "exchangelabs",
    "outlook.com",
    "/o=exchangelabs",
)

# Priorité en cas d'égalité de score
_SOURCE_RANK = {"cv": 0, "email": 1, "subject": 2, "filename": 3, "fallback": 4}


@dataclass(frozen=True)
class NameGuess:
    first: str
    last: str
    source: str
    confidence: float


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text.lower().strip()


@lru_cache(maxsize=1)
def _firstname_table() -> dict[str, str]:
    for path in (DATA_DIR / "firstnames-fr.json", PROJECT_ROOT / "data" / "firstnames-fr.json"):
        if path.is_file():
            import json

            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                return {_fold(k): str(v) for k, v in raw.items() if k}
    return {}


def _is_known_firstname(token: str) -> bool:
    base = _fold(token).split("-")[0]
    return base in _firstname_table()


def _is_noise_token(token: str) -> bool:
    return _fold(token) in _NOISE_TOKENS


def _is_namey_token(token: str) -> bool:
    """Token plausible pour un prénom/nom (lettres, tirets, apostrophes)."""
    t = (token or "").strip(" .,'\"")
    if len(t) < 2 or len(t) > 40:
        return False
    if _is_noise_token(t):
        return False
    if re.fullmatch(r"\d+", t):
        return False
    # Autoriser Jean-Marie, O'Connor, Élodie
    if not re.fullmatch(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-]*", t):
        return False
    return True


def _title_first(token: str) -> str:
    parts = re.split(r"([-’'])", token.strip())
    out: list[str] = []
    for p in parts:
        if p in "-’'":
            out.append(p)
        elif p:
            out.append(p[:1].upper() + p[1:].lower())
    return "".join(out) or token.title()


def _upper_last(token: str) -> str:
    return token.strip().upper()


def _format_pair(first: str, last: str) -> tuple[str, str]:
    return _title_first(first), _upper_last(last)


def _tokenize_name_blob(blob: str) -> list[str]:
    raw = re.split(r"[_\s]+", (blob or "").strip())
    # Rejoindre les paires type Jean-Marie déjà intactes ; découper Paris-Saclay via noise filter
    tokens: list[str] = []
    for part in raw:
        part = part.strip(" .-–—")
        if not part:
            continue
        # Découper uniquement si sous-parties sont du bruit (Paris-Saclay)
        if "-" in part:
            subs = [s for s in part.split("-") if s]
            if len(subs) >= 2 and all(_is_noise_token(s) or not _is_namey_token(s) for s in subs):
                tokens.extend(subs)
                continue
            if len(subs) == 2 and (_is_noise_token(subs[0]) or _is_noise_token(subs[1])):
                tokens.extend(subs)
                continue
        tokens.append(part)
    return [t for t in tokens if t]


def _filter_name_tokens(tokens: list[str]) -> list[str]:
    return [t for t in tokens if _is_namey_token(t)]


def _looks_like_role_token(token: str) -> bool:
    return _fold(token) in _ROLE_STOPWORDS


def _is_plausible_person_name(first: str, last: str) -> bool:
    if not first or not last:
        return False
    if _looks_like_role_token(first) or _looks_like_role_token(last):
        return False
    if _fold(last) in _BAD_LAST_NAMES:
        return False
    if _fold(first) in _BAD_LAST_NAMES:
        return False
    # "DE" / initiales / acronymes type SDLC
    if last.isupper() and len(last) <= 4 and not any(ch in last for ch in " -'’"):
        if not _is_known_firstname(first):
            return False
    return True


def _pair_from_tokens(tokens: list[str]) -> tuple[str, str] | None:
    """Déduit (prénom, nom) depuis 2+ tokens déjà filtrés."""
    if len(tokens) < 2:
        return None
    a, b = tokens[0], tokens[1]

    # Tout en majuscules (ex. LAMIS BOU ANTOUN) → convention CV FR : Prénom + reste
    if len(tokens) >= 2 and all(t.isupper() for t in tokens):
        if _is_known_firstname(a) or len(tokens) >= 3:
            return _format_pair(a, " ".join(tokens[1:]))
        return _format_pair(a, b)

    # NOM Prenom (1er tout en majuscules, 2e pas)
    if a.isupper() and not b.isupper() and len(a) >= 2:
        return _format_pair(b, a)
    # Prenom NOM
    if b.isupper() and not a.isupper():
        return _format_pair(a, b)
    # Utiliser la table des prénoms
    if _is_known_firstname(a) and not _is_known_firstname(b):
        return _format_pair(a, b)
    if _is_known_firstname(b) and not _is_known_firstname(a):
        return _format_pair(b, a)
    # 3+ tokens : Prénom + reste en nom (Jean-Marie MICHEL SCHOLLER déjà un token)
    if len(tokens) >= 3:
        if _is_known_firstname(a):
            return _format_pair(a, " ".join(tokens[1:]))
        return _format_pair(a, " ".join(tokens[1:]))
    # Défaut FR courant : Prénom Nom
    return _format_pair(a, b)


def parse_name_from_filename(filename: str) -> tuple[str, str]:
    """Ex. Sarra_OUERZLI_EDHEC.pdf → (Sarra, OUERZLI). Version filtrée."""
    guess = _guess_from_filename(filename)
    if guess:
        return guess.first, guess.last
    return "Candidat", "Inconnu"


def _guess_from_filename(filename: str) -> NameGuess | None:
    stem = Path(filename or "candidat.pdf").stem
    tokens = _filter_name_tokens(_tokenize_name_blob(stem))
    if len(tokens) >= 2:
        # Si 2e et 3e tokens sont des NOM en majuscules séparés → nom composé
        if (
            len(tokens) >= 3
            and tokens[1].isupper()
            and tokens[2].isupper()
            and not tokens[0].isupper()
        ):
            pair = _format_pair(tokens[0], f"{tokens[1]} {tokens[2]}")
        # Prenom DeuxiemePrenom NOM… (Mohamed_Lamine_Diallo_SKEMA…)
        elif (
            len(tokens) >= 3
            and _is_known_firstname(tokens[0])
            and not tokens[1].isupper()
            and not _is_noise_token(tokens[1])
        ):
            # Garder le 1er prénom ; nom = reste non-bruit jusqu'à un token école déjà filtré
            pair = _format_pair(tokens[0], " ".join(tokens[1:]))
        else:
            pair = _pair_from_tokens(tokens)
        if not pair or not _is_plausible_person_name(*pair):
            return None
        conf = 0.55
        if _is_known_firstname(pair[0]):
            conf = 0.78
        raw_parts = [p for p in re.split(r"[_\s\-]+", stem) if p]
        if any(_is_noise_token(p) for p in raw_parts):
            conf = min(0.85, conf + 0.05)
        return NameGuess(pair[0], pair[1], "filename", conf)
    if len(tokens) == 1:
        return NameGuess(_title_first(tokens[0]), "Candidat", "filename", 0.25)
    return None


def parse_name_from_subject(subject: str) -> tuple[str, str] | None:
    guess = _guess_from_subject(subject)
    if guess:
        return guess.first, guess.last
    return None


def _guess_from_subject(subject: str) -> NameGuess | None:
    text = (subject or "").strip()
    if not text:
        return None
    low = text.casefold()
    # JobTeaser / annonces génériques : pas de nom
    if "nouvelle candidature" in low or "jobteaser" in low:
        return None
    if "vous avez une nouvelle" in low:
        return None

    patterns = [
        r"(?i)candidature\s+karbone\s*[-–—]\s*(.+)$",
        r"(?i)^candidature\s*[-–—:]\s*(.+)$",
        r"(?i)^cv\s*[-–—:]?\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-]*(?:\s+[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-]*){1,3})\s*$",
        r"(?i)^cooptation\s*[-–—:]\s*(.+)$",
        r"(?i)^fwd?\s*:\s*(?:cv|candidature)\s*[-–—:]?\s*(.+)$",
    ]
    name = None
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            name = m.group(1).strip(" -–—")
            break
    if not name or len(name) < 3:
        return None
    if "nouvelle candidature" in name.casefold():
        return None

    tokens = _filter_name_tokens(_tokenize_name_blob(name))
    pair = _pair_from_tokens(tokens) if len(tokens) >= 2 else None
    if not pair and len(tokens) == 1:
        return NameGuess(_title_first(tokens[0]), "Candidat", "subject", 0.4)
    if not pair:
        return None
    conf = 0.78 if _is_known_firstname(pair[0]) else 0.7
    return NameGuess(pair[0], pair[1], "subject", conf)


def _is_usable_email(email: str) -> bool:
    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return False
    if e.startswith("/o="):
        return False
    if any(h in e for h in _INTERNAL_EMAIL_HINTS):
        # Autoriser seulement si domaine école / perso hors liste interne stricte
        domain = e.rsplit("@", 1)[-1]
        if domain in ("karbone.eu", "jobteaser.com", "linkedin.com"):
            return False
        if "exchangelabs" in e:
            return False
    return True


def _guess_from_email(email: str) -> NameGuess | None:
    if not _is_usable_email(email):
        return None
    local = email.strip().split("@", 1)[0]
    local = re.sub(r"\d+$", "", local)  # jean.dupont99
    # prenom.nom / prenom_nom / prenom-nom
    parts = [p for p in re.split(r"[._\-]+", local) if p]
    parts = [p for p in parts if len(p) >= 2 and p.isalpha()]
    if len(parts) == 2:
        a, b = parts
        # p.nom → initiale : faible confiance, ignorer si une lettre
        if len(a) == 1 and len(b) >= 2:
            return NameGuess(_title_first(a), _upper_last(b), "email", 0.45)
        if _is_known_firstname(a):
            return NameGuess(*_format_pair(a, b), "email", 0.82)
        if _is_known_firstname(b):
            return NameGuess(*_format_pair(b, a), "email", 0.75)
        return NameGuess(*_format_pair(a, b), "email", 0.65)
    if len(parts) >= 3 and _is_known_firstname(parts[0]):
        return NameGuess(*_format_pair(parts[0], "".join(parts[1:])), "email", 0.7)
    return None


def _guess_from_cv_text(cv_text: str, email_hint: str | None = None) -> NameGuess | None:
    if not (cv_text or "").strip():
        return None
    lines = [ln.strip() for ln in cv_text.splitlines() if ln.strip()]
    # Limiter à l'en-tête
    header = lines[:18]
    email_from_cv = None
    for ln in header:
        m = _EMAIL_RE.search(ln)
        if m:
            email_from_cv = m.group(0)
            break

    email_guess = _guess_from_email(email_hint or "") or _guess_from_email(email_from_cv or "")

    candidates: list[NameGuess] = []
    for line_idx, ln in enumerate(header):
        if _CV_SKIP_LINE.search(ln):
            continue
        if _EMAIL_RE.search(ln) and len(ln.split()) <= 2:
            continue
        # Ligne purement numérique / ponctuation
        if re.fullmatch(r"[\d\s./+\-()]+", ln):
            continue
        tokens = _filter_name_tokens(_tokenize_name_blob(ln.replace(",", " ")))
        if not (2 <= len(tokens) <= 4):
            continue
        # Rejeter titres / rôles / sections
        if any(_looks_like_role_token(t) for t in tokens):
            continue
        joined = " ".join(tokens).casefold()
        if any(
            w in joined
            for w in (
                "ingénieur",
                "engineer",
                "consultant",
                "étudiant",
                "student",
                "master",
                "contrôleur",
                "controleur",
                "spécialisation",
                "specialisation",
            )
        ):
            continue
        pair = _pair_from_tokens(tokens)
        if not pair or not _is_plausible_person_name(*pair):
            continue
        first, last = pair
        # Sans prénom connu : n'accepter que les toutes premières lignes (vrai bandeau identité)
        conf = 0.4
        if line_idx <= 2:
            conf = 0.8
        if _is_known_firstname(first):
            conf = 0.9 if line_idx <= 5 else 0.75
        # Bonus cohérence email
        if email_guess:
            if _fold(first) == _fold(email_guess.first) or _fold(last).replace(" ", "") == _fold(
                email_guess.last
            ).replace(" ", "").replace("-", ""):
                conf = min(0.95, conf + 0.1)
                # Aligner sur l'ordre email si prénom connu côté mail
                if _fold(email_guess.first) == _fold(first) or _fold(email_guess.first) == _fold(last):
                    if _is_known_firstname(email_guess.first):
                        first, last = email_guess.first, email_guess.last
        # Ignorer les faux positifs bas dans l'en-tête sans prénom connu
        if conf < 0.7 and not _is_known_firstname(first):
            continue
        candidates.append(NameGuess(first, last, "cv", conf))
        if conf >= 0.9:
            break

    if not candidates and email_guess and email_guess.confidence >= 0.65:
        # Pas de ligne nom claire, mais email CV utilisable — traité comme signal email ailleurs
        return None
    if not candidates:
        return None
    # À score égal, préférer un nom plus long (évite DE / SDLC)
    candidates.sort(key=lambda g: (-g.confidence, -len(g.last), -len(g.first)))
    return candidates[0]


def resolve_candidate_name(
    *,
    filename: str | None = None,
    subject: str | None = None,
    email: str | None = None,
    cv_text: str | None = None,
) -> NameGuess:
    """Résout prénom/nom via CV, email, objet et filename (meilleur score)."""
    guesses: list[NameGuess] = []
    for g in (
        _guess_from_cv_text(cv_text or "", email),
        _guess_from_email(email or ""),
        _guess_from_subject(subject or ""),
        _guess_from_filename(filename or ""),
    ):
        if not (g and g.first and g.last):
            continue
        # Filtrer surtout les faux positifs CV (titres de poste, sections)
        if g.source == "cv" and not _is_plausible_person_name(g.first, g.last):
            continue
        if g.source == "filename" and not _is_plausible_person_name(g.first, g.last):
            continue
        guesses.append(g)

    if not guesses:
        return NameGuess("Candidat", "Inconnu", "fallback", 0.0)

    # Filename avec prénom connu > CV sans prénom connu (ex. "Contrôleur DE")
    fn = next((g for g in guesses if g.source == "filename" and _is_known_firstname(g.first)), None)
    cv = next((g for g in guesses if g.source == "cv"), None)
    if fn and cv and not _is_known_firstname(cv.first) and cv.confidence <= fn.confidence + 0.15:
        guesses = [g for g in guesses if g.source != "cv"]

    guesses.sort(key=lambda g: (-g.confidence, _SOURCE_RANK.get(g.source, 99), -len(g.last)))
    return guesses[0]


def is_jobteaser(candidate: dict) -> bool:
    from_addr = str(candidate.get("from") or "").lower()
    subject = str(candidate.get("subject") or "").lower()
    return "jobteaser" in from_addr or "jobteaser" in subject


def build_note(candidate: dict, profile: dict | None) -> str:
    cfg = load_boond_config()
    template = cfg.get("note_template") or (
        "Source: {source}\nReçu: {received}\nObjet: {subject}\n"
        "Écoles: {schools}\nCompétences: {skills}"
    )
    skills = ", ".join((profile or {}).get("skills") or []) or "—"
    schools = ", ".join((profile or {}).get("schools") or []) or "—"
    source = candidate.get("from") or "Outlook"
    return template.format(
        source=source,
        received=candidate.get("received") or "—",
        subject=(candidate.get("subject") or "—")[:200],
        schools=schools,
        skills=skills,
    ).strip()


def build_mail_action_text(candidate: dict) -> str:
    lines = [
        "Snapshot candidature (import API)",
        f"De: {candidate.get('from') or '—'}",
        f"Reçu: {candidate.get('received') or '—'}",
        f"Objet: {candidate.get('subject') or '—'}",
    ]
    body = (candidate.get("body") or candidate.get("mail_body") or "").strip()
    if body:
        lines.append("")
        lines.append(body[:4000])
    return "\n".join(lines)


def build_profile_from_cv(cv_path: str | None, *, subject: str = "") -> dict | None:
    if not cv_path:
        return None
    path = Path(cv_path)
    if not path.is_file():
        return None
    try:
        extracted = extract_text(path)
        return build_profile(
            filename=extracted["filename"],
            path=extracted["path"],
            text=extracted["text"],
            scanned=extracted["scanned"],
            char_count=extracted["char_count"],
            page_count=extracted["page_count"],
            source="boond-sync",
            subject=subject,
        )
    except Exception:
        return None


def _load_cv_text(cv_path: str | None) -> str:
    if not cv_path:
        return ""
    path = Path(cv_path)
    if not path.is_file():
        return ""
    try:
        return extract_text(path).get("text") or ""
    except Exception:
        return ""


def build_mapped_payloads(
    candidate: dict,
    profile: dict | None = None,
    dictionary: BoondDictionary | None = None,
) -> dict[str, Any]:
    """Construit les payloads create / information / administrative / technical / action."""
    if profile is None and candidate.get("cv_path"):
        profile = build_profile_from_cv(
            candidate["cv_path"],
            subject=str(candidate.get("subject") or ""),
        )

    cv_text = ""
    if candidate.get("cv_path"):
        cv_text = _load_cv_text(candidate.get("cv_path"))
    elif isinstance(profile, dict) and profile.get("text"):
        cv_text = str(profile.get("text") or "")

    name = resolve_candidate_name(
        filename=str(candidate.get("filename") or ""),
        subject=str(candidate.get("subject") or ""),
        email=str(candidate.get("candidate_email") or candidate.get("email") or ""),
        cv_text=cv_text,
    )
    first, last = name.first, name.last

    civility_label = resolve_civility(
        firstname=first,
        text=f"{candidate.get('subject') or ''}\n{cv_text[:2000]}",
    )

    create: dict[str, Any] = {
        "firstName": first,
        "lastName": last,
        "note": build_note(candidate, profile),
    }
    if profile:
        titles = profile.get("titles") or []
        if titles:
            create["title"] = titles[0]
        skills = profile.get("skills") or []
        if skills:
            create["mainSkills"] = ", ".join(skills[:25])

    information: dict[str, Any] = {
        "firstName": first,
        "lastName": last,
    }
    if create.get("title"):
        information["title"] = create["title"]
    if create.get("mainSkills"):
        information["mainSkills"] = create["mainSkills"]
    information["informationComments"] = create["note"]

    administrative: dict[str, Any] = {}
    technical: dict[str, Any] = {}
    labels: dict[str, Any] = {
        "civility": civility_label,
        "state": "Non contacté",
        "source": "Annonce école" if is_jobteaser(candidate) else None,
        "desired_contract": None,
        "experience": None,
        "training": None,
        "action_type": "Note",
    }
    resolved: dict[str, Any] = {}
    warnings: list[str] = []

    # Contrat souhaité
    contract_key = (profile or {}).get("desired_contract") or "cdi"
    if str(candidate.get("subject") or "").lower().find("sfe") >= 0:
        contract_key = "stage"
    contract_label = "Stage" if contract_key == "stage" else "CDI"
    labels["desired_contract"] = contract_label

    # Expérience : Débutant seulement si pas d'XP CDI
    has_cdi = bool((profile or {}).get("has_cdi_experience"))
    if not has_cdi:
        labels["experience"] = "Débutant"

    # Formation = dernière école
    last_school = (profile or {}).get("last_school")
    if not last_school and profile:
        schools = profile.get("schools") or []
        if len(schools) == 1:
            last_school = schools[0]
    labels["training"] = last_school

    if dictionary is not None:
        if civility_label:
            cid = dictionary.civility_id(civility_label)
            if cid is not None:
                information["civility"] = cid
                create["civility"] = cid
                resolved["civility"] = cid
        state_id = dictionary.candidate_state_id("Non contacté")
        if state_id is not None:
            information["state"] = state_id
            create["state"] = state_id
            resolved["state"] = state_id
        if labels["source"]:
            source_id = dictionary.source_id(labels["source"])
            if source_id is not None:
                information["source"] = {"typeOf": source_id, "detail": ""}
                create["source"] = {"typeOf": source_id, "detail": ""}
                resolved["source"] = source_id
        contract_id = dictionary.contract_id(contract_label)
        if contract_id is not None:
            administrative["desiredContract"] = contract_id
            resolved["desiredContract"] = contract_id
        if labels["experience"]:
            exp_id = dictionary.experience_id(labels["experience"])
            if exp_id is not None:
                technical["experience"] = exp_id
                resolved["experience"] = exp_id
        if last_school:
            train_id = dictionary.training_id(last_school)
            if train_id is not None:
                technical["training"] = train_id
                resolved["training"] = train_id
            else:
                warnings.append(f"école absente du dictionnaire formation: {last_school}")
        action_type_id = dictionary.candidate_action_type_id("Note")
        if action_type_id is not None:
            resolved["action_type"] = action_type_id
        warnings.extend(dictionary.warnings)

    action = {
        "type_label": "Note",
        "typeOf": resolved.get("action_type"),
        "title": f"{first} {last}".strip(),
        "text": build_mail_action_text(candidate),
    }

    return {
        "create": create,
        "information": information,
        "administrative": administrative,
        "technical": technical,
        "action": action,
        "labels": labels,
        "resolved": resolved,
        "warnings": warnings,
        "profile": profile,
        "firstName": first,
        "lastName": last,
        "name_source": name.source,
        "name_confidence": name.confidence,
    }


def _fold_name(value: str | None) -> str:
    """Compare les prénoms sans casse ni accents (Aurelien ≡ Aurélien)."""
    import unicodedata

    raw = str(value or "").strip().lower()
    return "".join(
        ch for ch in unicodedata.normalize("NFD", raw) if unicodedata.category(ch) != "Mn"
    )


def find_duplicate_id(client, last_name: str, first_name: str | None = None) -> str | None:
    try:
        hits = client.search_candidates(keywords=last_name, keywords_type="lastName")
    except Exception:
        return None
    first_fold = _fold_name(first_name)
    for hit in hits:
        attrs = hit.get("attributes") or {}
        fn = _fold_name(attrs.get("firstName"))
        if not first_fold or fn == first_fold:
            return str(hit.get("id"))
    return None
