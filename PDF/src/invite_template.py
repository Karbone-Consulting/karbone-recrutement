"""Détection du mail d'invitation visio Karbone (prénom et créneaux variables)."""

from __future__ import annotations

from src.profile import normalize

INVITE_PHRASES: tuple[str, ...] = (
    "interet que vous portez a notre cabinet",
    "premier entretien en visio",
    "karbone et nos missions",
)

AVAILABILITY_PHRASES: tuple[str, ...] = (
    "seriez vous disponible",
    "seriez-vous disponible",
)

_QUOTE_MARKERS = (
    "divRplyFwdMsg",
    "From:",
    "De :",
    "De:",
    "-----Original",
    "<hr",
    "________________________________",
)


def own_message_text(body: str) -> str:
    """Texte rédigé par l'expéditeur, sans l'historique cité."""
    cut = len(body)
    for marker in _QUOTE_MARKERS:
        idx = body.find(marker)
        if 0 < idx < cut:
            cut = idx
    return body[:cut]


def is_interview_invite(body: str, subject: str = "") -> bool:
    blob = normalize(f"{subject}\n{own_message_text(body)}")
    if not blob.strip():
        return False
    if not all(phrase in blob for phrase in INVITE_PHRASES):
        return False
    return any(phrase in blob for phrase in AVAILABILITY_PHRASES)


def normalize_candidature_subject(subject: str) -> str:
    text = subject or ""
    text = re_sub_prefixes(text)
    return " ".join(text.split()).strip()


def candidate_name_from_subject(subject: str) -> str | None:
    """Nom après « Candidature Karbone - … », ou None si l'objet n'est pas ce canevas."""
    import re

    text = normalize_candidature_subject(subject)
    match = re.match(
        r"^candidature\s+karbone\s*[-–—]\s*(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    name = match.group(1).strip(" -–—")
    if not name or len(name) < 3:
        return None
    if "nouvelle candidature" in name.lower():
        return None
    return name


def re_sub_prefixes(subject: str) -> str:
    import re

    text = subject.strip()
    changed = True
    while changed:
        changed = False
        stripped = re.sub(r"\[externe\]\s*", "", text, flags=re.IGNORECASE)
        stripped = re.sub(
            r"^(?:re|tr|fw|fwd)\s*:\s*",
            "",
            stripped,
            flags=re.IGNORECASE,
        ).strip()
        if stripped != text:
            changed = True
            text = stripped
    return text
