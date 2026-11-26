"""
Exporte en Word les candidats Boond en provenance Cooptation
créés depuis une date donnée, avec synthèse du CR d'entretien s'il existe.

  .venv\\Scripts\\python.exe scripts\\export-cooptation-docx.py
  .venv\\Scripts\\python.exe scripts\\export-cooptation-docx.py --since 2026-01-01 --out Desktop
"""

from __future__ import annotations

import argparse
import html as html_lib
import re
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from src.boond_client import BoondClient

COOPTATION_SOURCE_ID = 1
# Entretiens candidats (hors simple mail de cooptation)
INTERVIEW_TYPE_IDS = {7, 12, 13, 40, 45}  # tel, 1er, informel, 2e, 3e
INTERVIEW_TYPE_ORDER = {7: 1, 12: 2, 13: 1, 40: 3, 45: 4}

SECTION_PATTERNS = [
    ("Communication / Savoir-être", re.compile(r"Communication\s*/\s*Savoir[- –]?être", re.I)),
    ("Parcours", re.compile(r"\bParcours\b", re.I)),
    ("Motivation", re.compile(r"(Ce que le candidat recherche|Motivation)", re.I)),
    ("Compétences", re.compile(r"Compétences(?:\s+utiles(?:\s+au\s+poste)?)?", re.I)),
    ("État de recherche", re.compile(r"(État\s+de\s+la\s+recherche|Disponibilité|etat[_\s-]?recherche)", re.I)),
    ("Conclusion", re.compile(r"\bConclusion\b", re.I)),
]

# Extrait « avec Lilas », « (Stéphane + Bethsabée) »
_RE_PARENS = re.compile(
    r"\(((?:[A-ZÀ-Ÿ][\wÀ-ÿ'’\-]+(?:\s+[A-ZÀ-Ÿ][\wÀ-ÿ'’\-]+)?)"
    r"(?:\s*(?:\+|et|&|,|/)\s*[A-ZÀ-Ÿ][\wÀ-ÿ'’\-]+(?:\s+[A-ZÀ-Ÿ][\wÀ-ÿ'’\-]+)?)*)\)"
)
_RE_AVEC = re.compile(
    r"(?i)\bavec\s+([A-ZÀ-Ÿ][\wÀ-ÿ'’\-]+(?:\s+[A-ZÀ-Ÿ][\wÀ-ÿ'’\-]+)?)"
    r"(?=\s*(?:suivi|puis|et\s+d'|et\s+d’|[.:,;)\]]|$))"
)
_SKIP_NAME_TOKENS = {
    "teams",
    "excel",
    "test",
    "cabinet",
    "suivi",
    "visio",
    "paris",
    "mail",
    "kooptation",
    "cooptation",
    "au",
    "cabin",
}


def _html_to_text(raw: str) -> str:
    text = str(raw or "")
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p\s*>", "\n", text)
    text = re.sub(r"(?i)</div\s*>", "\n", text)
    text = re.sub(r"(?i)</li\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%d",
    ):
        try:
            # Boond uses +0200 without colon
            fixed = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", raw)
            return datetime.strptime(fixed if "T" in raw else raw, fmt if "T" in raw else "%Y-%m-%d")
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", raw))
    except ValueError:
        return None


def _fmt_date(value: str | None) -> str:
    dt = _parse_dt(value)
    if not dt:
        return value or "—"
    return dt.strftime("%d/%m/%Y")


def _load_labels() -> tuple[dict[int, str], dict[int, str]]:
    cache = ROOT / "data" / "boond-dictionary-cache.json"
    sources: dict[int, str] = {}
    states: dict[int, str] = {}
    if not cache.is_file():
        return sources, states
    import json

    raw = json.loads(cache.read_text(encoding="utf-8"))
    for entry in raw.get("source") or []:
        if isinstance(entry, dict) and entry.get("id") is not None:
            sources[int(entry["id"])] = str(entry.get("value") or "")
    state_block = raw.get("state") or {}
    cand_states = state_block.get("candidate") if isinstance(state_block, dict) else None
    for entry in cand_states or []:
        if isinstance(entry, dict) and entry.get("id") is not None:
            states[int(entry["id"])] = str(entry.get("value") or "")
    return sources, states


def _action_type_labels() -> dict[int, str]:
    import json

    cache = ROOT / "data" / "boond-dictionary-cache.json"
    out: dict[int, str] = {}
    if not cache.is_file():
        return out
    raw = json.loads(cache.read_text(encoding="utf-8"))
    for entry in (raw.get("action") or {}).get("candidate") or []:
        if isinstance(entry, dict) and entry.get("id") is not None:
            out[int(entry["id"])] = str(entry.get("value") or "")
    return out


def list_cooptation_candidates(client: BoondClient, since: str, until: str) -> list[dict]:
    page = 1
    all_rows: list[dict] = []
    while True:
        body = client.list_candidates(
            sources=[COOPTATION_SOURCE_ID],
            period="created",
            start_date=since,
            end_date=until,
            max_results=500,
            page=page,
        )
        data = body.get("data") or []
        if isinstance(data, dict):
            data = [data]
        if not data:
            break
        for item in data:
            attrs = item.get("attributes") or {}
            src = attrs.get("source") or {}
            if int(src.get("typeOf") or -1) != COOPTATION_SOURCE_ID:
                continue
            all_rows.append(item)
        totals = ((body.get("meta") or {}).get("totals") or {}).get("rows")
        if totals is not None and len(all_rows) >= int(totals):
            break
        if len(data) < 500:
            break
        page += 1
        if page > 100:
            break
    all_rows.sort(key=lambda it: str((it.get("attributes") or {}).get("creationDate") or ""))
    return all_rows


def list_interview_actions(actions: list[dict]) -> list[dict]:
    """Tous les entretiens, du plus ancien au plus récent."""
    typed: list[dict] = []
    for item in actions:
        attrs = item.get("attributes") or {}
        try:
            tid = int(attrs.get("typeOf"))
        except (TypeError, ValueError):
            continue
        if tid in INTERVIEW_TYPE_IDS:
            typed.append(item)

    def sort_key(it: dict) -> tuple:
        attrs = it.get("attributes") or {}
        return (
            str(attrs.get("startDate") or attrs.get("creationDate") or ""),
            INTERVIEW_TYPE_ORDER.get(int(attrs.get("typeOf") or 0), 99),
        )

    return sorted(typed, key=sort_key)


def extract_cr_sections(plain: str) -> dict[str, str]:
    if not plain:
        return {}
    hits: list[tuple[int, str]] = []
    for label, pattern in SECTION_PATTERNS:
        m = pattern.search(plain)
        if m:
            hits.append((m.start(), label))
    if not hits:
        return {}
    hits.sort(key=lambda x: x[0])
    sections: dict[str, str] = {}
    for i, (start, label) in enumerate(hits):
        m = next(p.search(plain, start) for lab, p in SECTION_PATTERNS if lab == label)
        body_start = m.end()
        body_end = hits[i + 1][0] if i + 1 < len(hits) else len(plain)
        body = plain[body_start:body_end].strip(" \n:.-–—")
        body = re.sub(r"\n{2,}", "\n", body).strip()
        if body:
            sections[label] = body
    return sections


def synthesize_cr(html_text: str) -> tuple[bool, str]:
    plain = _html_to_text(html_text)
    if not plain or len(plain) < 40:
        return False, ""
    # Mail de cooptation seul : pas un CR d'entretien
    head = plain[:80].lower()
    if head.startswith("mail de kooptation") or head.startswith("mail de cooptation"):
        return False, ""
    sections = extract_cr_sections(plain)
    if sections:
        parts: list[str] = []
        for label in (
            "Communication / Savoir-être",
            "Parcours",
            "Motivation",
            "Compétences",
            "État de recherche",
            "Conclusion",
        ):
            body = sections.get(label)
            if not body:
                continue
            lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
            snippet = " · ".join(lines[:3])
            if len(snippet) > 320:
                snippet = snippet[:317].rstrip() + "…"
            if label == "Conclusion" and re.fullmatch(r"(?i)non renseigné|n/?a|—|-|\s*", snippet):
                continue
            parts.append(f"{label} : {snippet}")
        if parts:
            return True, "\n".join(parts)
    compact = re.sub(r"\s+", " ", plain).strip()
    if len(compact) > 500:
        compact = compact[:497].rstrip() + "…"
    return True, compact


def _split_people_chunk(chunk: str) -> list[str]:
    # Ne pas splitter sur « et » dans un prénom (ex. Bethsabée).
    parts = re.split(r"\s*(?:\+|&|,|/|\bet\b)\s*", chunk, flags=re.I)
    out: list[str] = []
    for p in parts:
        name = re.sub(r"\s+", " ", p).strip(" .:;,-–—")
        if not name or len(name) < 2:
            continue
        tokens = name.split()
        if any(t.lower() in _SKIP_NAME_TOKENS for t in tokens):
            continue
        if len(tokens) > 3:
            continue
        out.append(name)
    return out


def extract_interviewers_from_text(plain: str) -> list[str]:
    found: list[str] = []
    for m in _RE_PARENS.finditer(plain[:400]):
        found.extend(_split_people_chunk(m.group(1)))
    for m in _RE_AVEC.finditer(plain[:400]):
        found.extend(_split_people_chunk(m.group(1)))
    # dédup en préservant l'ordre
    seen: set[str] = set()
    ordered: list[str] = []
    for name in found:
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(name)
    return ordered


def people_from_action_payload(full: dict) -> list[str]:
    """Ressources liées (mainManager / createdBy) via included."""
    data = full.get("data") if isinstance(full.get("data"), dict) else {}
    rel = data.get("relationships") or {}
    included = full.get("included") or []
    by_id: dict[str, str] = {}
    for inc in included:
        if not isinstance(inc, dict) or inc.get("type") != "resource":
            continue
        attrs = inc.get("attributes") or {}
        name = f"{(attrs.get('firstName') or '').strip()} {(attrs.get('lastName') or '').strip()}".strip()
        if name:
            by_id[str(inc.get("id"))] = name
    names: list[str] = []
    # Responsable de l'action (= souvent l'interviewer) ; createdBy est trop bruité.
    node = (rel.get("mainManager") or {}).get("data")
    if isinstance(node, dict) and node.get("id") is not None:
        nm = by_id.get(str(node["id"]))
        if nm:
            names.append(nm)
    guests = (data.get("attributes") or {}).get("guests") or []
    if isinstance(guests, list):
        for g in guests:
            if isinstance(g, str) and g.strip():
                names.append(g.strip())
            elif isinstance(g, dict):
                nm = f"{(g.get('firstName') or '').strip()} {(g.get('lastName') or '').strip()}".strip()
                if nm:
                    names.append(nm)
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        k = n.casefold()
        if k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


def load_full_action(client: BoondClient, action: dict) -> dict:
    aid = str(action.get("id"))
    try:
        return client.get_action(aid)
    except Exception:
        return {"data": action}


def collect_interview_crs(
    client: BoondClient,
    actions: list[dict],
    action_labels: dict[int, str],
) -> tuple[list[dict], list[str]]:
    """
    Retourne (entretiens_avec_cr, tous_interviewers).
    Chaque entretien: {date, type_label, interviewers, summary}
    """
    interviews = list_interview_actions(actions)
    results: list[dict] = []
    all_people: list[str] = []
    seen_people: set[str] = set()

    for action in interviews:
        full = load_full_action(client, action)
        data = full.get("data") if isinstance(full.get("data"), dict) else action
        attrs = data.get("attributes") or {}
        text = attrs.get("text") or ""
        if not text:
            # fallback list payload
            text = (action.get("attributes") or {}).get("text") or ""
        has_cr, summary = synthesize_cr(text)
        if not has_cr:
            continue

        try:
            tid = int(attrs.get("typeOf") or (action.get("attributes") or {}).get("typeOf"))
        except (TypeError, ValueError):
            tid = 0
        type_label = action_labels.get(tid, f"type {tid}")
        plain = _html_to_text(text)
        text_people = extract_interviewers_from_text(plain)
        api_people = people_from_action_payload(full)
        # Texte d'abord, puis compléter avec le responsable Boond si besoin
        people = list(text_people)
        for p in api_people:
            if p.casefold() not in {x.casefold() for x in people}:
                people.append(p)
        local: list[str] = []
        local_seen: set[str] = set()
        for p in people:
            k = p.casefold()
            if k in local_seen:
                continue
            local_seen.add(k)
            local.append(p)
            if k not in seen_people:
                seen_people.add(k)
                all_people.append(p)

        results.append(
            {
                "date": _fmt_date(attrs.get("startDate") or attrs.get("creationDate")),
                "type_label": type_label,
                "interviewers": local,
                "summary": summary,
                "plain": plain,
            }
        )

    return results, all_people


_POS_PATTERNS = [
    r"\bGO\b(?!\s*NO)",
    r"\bOUI\b",
    r"à\s+poursuivre",
    r"à\s+conserver",
    r"bon\s+profil",
    r"très\s+(?:bon|agréable|motivé|dynamique|intéressant)",
    r"bon\s+relationnel",
    r"correspond\s+(?:à\s+)?l['’]?adn",
    r"les\s*\+",
    r"points?\s+forts?",
    r"recommand",
    r"validé",
    r"retenu",
    r"convaincu",
    r"impressionné",
]
_NEG_PATTERNS = [
    r"\bNO\s*-?\s*GO\b",
    r"\bNOGO\b",
    r"\bNON\b",
    r"pas\s+retenu",
    r"refus",
    r"écart",
    r"manque\s+de",
    r"trop\s+junior",
    r"pas\s+motivé",
    r"motivation\s+faible",
    r"les\s*-",
    r"points?\s+faibles?",
    r"réserves?",
    r"inquiét",
    r"décevant",
    r"ne\s+correspond\s+pas",
    r"ne\s+(?:fit|fait)\s+pas\s+(?:à\s+)?l['’]?adn",
    r"pas\s+(?:à\s+)?l['’]?adn",
    r"hors\s+(?:adn|cible)",
    r"pas\s+très\s+convaincant",
    r"candidat\s+moyen",
    r"stop",
]

_RE_PLUS_BLOCK = re.compile(
    r"(?is)(?:les\s*\+|points?\s+forts?|atouts?)\s*[:\-–—]?\s*(.+?)(?=\n\s*(?:les\s*-|points?\s+faibles?|réserves?|conclusion)\b|$)"
)
_RE_MINUS_BLOCK = re.compile(
    r"(?is)(?:les\s*-|points?\s+faibles?|réserves?|points?\s+d['’]attention)\s*[:\-–—]?\s*(.+?)(?=\n\s*(?:les\s*\+|points?\s+forts?|conclusion)\b|$)"
)
_RE_BULLET_SPLIT = re.compile(r"(?:\n+|\u2022|(?<!\w)·(?!\w))")


def _join_soft_linebreaks(text: str) -> str:
    """Recolle les retours ligne qui coupent une phrase en deux."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    out = lines[0]
    for ln in lines[1:]:
        if re.search(r"[.!?…:]$", out) or re.match(r"^(?:[-–—•·]|\d+[.)])\s*", ln):
            out = out + "\n" + ln
        else:
            out = out + " " + ln
    return out


def _sentences(text: str, limit: int = 2) -> list[str]:
    """Découpe en phrases complètes (sans tronquer au milieu d'un mot)."""
    raw = re.sub(r"\s+", " ", _join_soft_linebreaks(text or "").strip())
    if not raw:
        return []
    parts = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", raw)
    out: list[str] = []
    for part in parts:
        clipped = _clip_arg(part.strip())
        if clipped:
            out.append(clipped)
        if len(out) >= limit:
            break
    return out


def _clip_arg(text: str, max_len: int = 280) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip(" \n:.-–—•·"))
    t = re.sub(r"^(?:les\s*[+\-]|points?\s+(?:forts?|faibles?)|conclusion)\s*[:\-–—]?\s*", "", t, flags=re.I)
    if not t or re.fullmatch(r"(?i)non renseigné|n/?a|—|-|\.{1,3}", t):
        return ""
    # Bribes trop faibles (tenue, pure méta GO/NO GO)
    low = t.casefold()
    if re.search(r"(?i)\b(?:tenue|chemise|cravate|costume|costumle)\b", low):
        cleaned = re.sub(
            r"(?i)\b(?:en\s+)?(?:tenue|chemise|cravate|costume|costumle)\b(?:\s*ok)?[,:\s]*",
            "",
            t,
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" :,-–—")
        if len(cleaned) < 12:
            return ""
        t = cleaned
        low = t.casefold()
    if re.fullmatch(r"(?i)\s*(?:go|no\s*-?\s*go|nogo|oui|non|total)(?:\s*/\s*(?:go|no\s*-?\s*go|nogo))?\s*", low):
        return ""
    if len(t) < 12:
        return ""
    # Ne jamais couper au milieu d'une phrase : on s'arrête au dernier point dans la limite
    if len(t) > max_len:
        window = t[:max_len]
        m = re.search(r"^(.*[.!?…])\s*", window)
        if m and len(m.group(1)) >= 40:
            return m.group(1).rstrip()
        # Trop long sans ponctuation : garder la phrase entière plutôt que « … »
        return t
    return t


def _split_arg_chunks(block: str) -> list[str]:
    out: list[str] = []
    # D'abord essayer des puces / lignes, sinon des phrases
    bits = [b for b in _RE_BULLET_SPLIT.split(block or "") if b and b.strip()]
    if len(bits) <= 1:
        return _sentences(block or "", limit=3)
    for part in bits:
        # Une « puce » peut contenir plusieurs phrases
        out.extend(_sentences(part, limit=2) or ([_clip_arg(part)] if _clip_arg(part) else []))
    return [x for x in out if x]


def _dedupe_args(items: list[str], limit: int = 3) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = re.sub(r"[^a-z0-9àâäéèêëïîôùûüç]+", "", item.casefold())[:48]
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= limit:
            break
    return out


def _collect_go_nogo_args(crs: list[dict]) -> tuple[list[str], list[str], list[str]]:
    """Retourne (arguments +, arguments −, conclusions brutes)."""
    plus: list[str] = []
    minus: list[str] = []
    conclusions: list[str] = []

    for cr in crs:
        plain = str(cr.get("plain") or "")
        summary = str(cr.get("summary") or "")
        sections = extract_cr_sections(plain)

        concl = sections.get("Conclusion") or ""
        if concl:
            # Séparer d'éventuels GO/NO GO de la prose utile
            prose = re.sub(r"(?i)\b(?:go\s*/\s*no\s*-?\s*go|no\s*-?\s*go|nogo|\bgo\b)\b", " ", concl)
            chunks = _split_arg_chunks(prose)[:2]
            if chunks:
                conclusions.extend(chunks)
            else:
                one = _clip_arg(prose)
                if one:
                    conclusions.append(one)

        for label in ("Motivation", "Compétences", "Communication / Savoir-être", "Parcours"):
            body = sections.get(label) or ""
            if not body:
                continue
            for chunk in _split_arg_chunks(body)[:1]:
                low = chunk.casefold()
                tagged = chunk if ":" in chunk[:24] else f"{label.split('/')[0].strip()} : {chunk}"
                if any(re.search(p, low, re.I) for p in _NEG_PATTERNS):
                    minus.append(tagged)
                else:
                    plus.append(tagged)

        for src in (plain, summary):
            m_plus = _RE_PLUS_BLOCK.search(src)
            if m_plus:
                plus.extend(_split_arg_chunks(m_plus.group(1))[:3])
            m_minus = _RE_MINUS_BLOCK.search(src)
            if m_minus:
                minus.extend(_split_arg_chunks(m_minus.group(1))[:3])

        for m in re.finditer(
            r"(?i)((?:très\s+)?(?:bon|agréable|motivé|dynamique|intéressant|solide|convaincant)[^.!\n]{8,160}[.!]?)",
            plain,
        ):
            plus.append(_clip_arg(m.group(1)))
        for m in re.finditer(
            r"(?i)((?:manque\s+de|trop\s+junior|pas\s+assez|réserve|inquiét|décevant|ne\s+correspond\s+pas|pas\s+très\s+convaincant|candidat\s+moyen|ne\s+(?:fit|fait)\s+pas|pas\s+(?:à\s+)?l['’]?adn|problémat\w*|niveau\s+de\s+français)[^.!\n]{0,160}[.!]?)",
            plain,
        ):
            minus.append(_clip_arg(m.group(1)))

    return _dedupe_args(plus, 6), _dedupe_args(minus, 6), _dedupe_args([c for c in conclusions if c], 4)


def _arg_polarity(text: str) -> str:
    """'neg' | 'pos' | 'neutral' pour orienter les arguments selon le verdict."""
    low = (text or "").casefold()
    if not low:
        return "neutral"
    neg_hit = any(re.search(p, low, re.I) for p in _NEG_PATTERNS)
    pos_hit = any(re.search(p, low, re.I) for p in _POS_PATTERNS)
    # « mais / cependant / toutefois » → la suite l’emporte souvent en réserve
    if re.search(r"(?i)\b(?:mais|cependant|toutefois|en revanche|sauf que)\b", low):
        after = re.split(r"(?i)\b(?:mais|cependant|toutefois|en revanche|sauf que)\b", low, maxsplit=1)
        if len(after) > 1 and any(re.search(p, after[1], re.I) for p in _NEG_PATTERNS):
            return "neg"
        if len(after) > 1:
            return "neg"  # réserve après un mais → côté NO GO
    if neg_hit and not pos_hit:
        return "neg"
    if pos_hit and not neg_hit:
        return "pos"
    if neg_hit and pos_hit:
        return "neg" if low.find("pas") >= 0 or "manque" in low or "réserve" in low else "neutral"
    return "neutral"


def _nogo_only_args(minus: list[str], conclusions: list[str]) -> list[str]:
    """Uniquement des arguments qui soutiennent un NO GO."""
    out: list[str] = []
    for item in minus:
        if item:
            out.append(item)
    for item in conclusions:
        pol = _arg_polarity(item)
        if pol == "pos":
            continue
        # Garder la phrase entière (y compris le « mais … »)
        if pol == "neutral" and not re.search(
            r"(?i)moyen|mitigé|réserve|problémat|faible|manque|pas\s|ne\s+|inquiét|décevant|adn|junior|technique",
            item,
        ):
            continue
        out.append(item)
    return _dedupe_args(out, 3)


def _go_only_args(plus: list[str], conclusions: list[str]) -> list[str]:
    """Uniquement des arguments qui soutiennent un GO."""
    out: list[str] = []
    for item in plus:
        if item and _arg_polarity(item) != "neg":
            out.append(item)
    for item in conclusions:
        if _arg_polarity(item) == "neg":
            continue
        out.append(item)
    return _dedupe_args(out, 3)


def _format_conclusion(verdict: str, args: list[str], fallback: str) -> str:
    cleaned = _dedupe_args([a for a in args if a], 3)
    if cleaned:
        return f"{verdict} — " + " ; ".join(cleaned) + "."
    return f"{verdict} — {fallback}"


def _has_explicit_nogo(text: str) -> bool:
    return bool(re.search(r"(?i)\bNO\s*-?\s*GO\b|\bNOGO\b|(?:avis|conclusion)\s*:\s*no\b", text))


def _has_explicit_go(text: str) -> bool:
    # Évite de matcher le « GO » de « GO / NO GO »
    if re.search(r"(?i)\bGO\s*/\s*NO", text):
        stripped = re.sub(r"(?i)\bGO\s*/\s*NO\s*-?\s*GO\b", " ", text)
        return bool(re.search(r"(?i)(?:^|[^\w])GO(?:[^\w]|$)|avis\s*:\s*go|conclusion\s*:\s*go", stripped))
    return bool(re.search(r"(?i)(?:^|[^\w])GO(?!\s*/?\s*NO)(?:[^\w]|$)|avis\s*:\s*go|conclusion\s*:\s*go", text))


def infer_go_nogo(crs: list[dict]) -> str:
    """Conclusion GO / NO GO avec 2–3 arguments issus des CR."""
    if not crs:
        return "À trancher — aucun compte-rendu d'entretien exploitable."

    plus, minus, conclusions = _collect_go_nogo_args(crs)
    blobs = [str(cr.get("plain") or "") + "\n" + str(cr.get("summary") or "") for cr in crs]
    text = "\n".join(blobs + conclusions)
    low = text.casefold()

    explicit_go = _has_explicit_go(text)
    explicit_nogo = _has_explicit_nogo(text)
    ambiguous_go_nogo = bool(re.search(r"(?i)\bGO\s*/\s*NO", text)) and not (
        explicit_go ^ explicit_nogo
    )

    pos = sum(1 for p in _POS_PATTERNS if re.search(p, low, re.I)) + len(plus)
    neg = sum(1 for p in _NEG_PATTERNS if re.search(p, low, re.I)) + len(minus)

    last = (crs[-1].get("plain") or crs[-1].get("summary") or "").casefold()
    last_pos = sum(1 for p in _POS_PATTERNS if re.search(p, last, re.I))
    last_neg = sum(1 for p in _NEG_PATTERNS if re.search(p, last, re.I))
    n_crs = len(crs)

    if explicit_nogo and not explicit_go:
        return _format_conclusion(
            "NO GO",
            _nogo_only_args(minus, conclusions),
            "avis explicite défavorable dans les comptes-rendus.",
        )
    if explicit_go and not explicit_nogo:
        return _format_conclusion(
            "GO",
            _go_only_args(plus, conclusions),
            "avis explicite favorable dans les comptes-rendus.",
        )
    if ambiguous_go_nogo or (explicit_go and explicit_nogo):
        mixed = (plus[:1] + minus[:1] + conclusions[:1]) or conclusions or plus[:2] or minus[:2]
        return _format_conclusion("À trancher", mixed, "avis GO/NO GO non tranché dans les comptes-rendus.")

    if neg >= pos + 2 or (last_neg > last_pos and neg >= 2):
        return _format_conclusion(
            "NO GO",
            _nogo_only_args(minus, conclusions),
            "réserves récurrentes dans les retours d'entretien.",
        )
    if pos >= neg + 2 or (last_pos > last_neg and pos >= 2):
        args = _go_only_args(plus, conclusions)
        if len(args) < 2 and n_crs >= 2:
            args = _dedupe_args(args + ["retours favorables sur plusieurs entretiens"], 3)
        return _format_conclusion(
            "GO",
            args,
            "premier retour d'entretien clairement positif."
            if n_crs < 2
            else "retours favorables confirmés sur plusieurs entretiens.",
        )
    if pos == 0 and neg == 0:
        args = conclusions[:2] or plus[:1] or []
        return _format_conclusion(
            "À trancher",
            args,
            "commentaires descriptifs, sans avis GO/NO GO clair.",
        )
    mixed = (plus[:1] + minus[:1] + conclusions[:1]) or plus[:2] or minus[:2]
    return _format_conclusion("À trancher", mixed, "retours mitigés entre les entretiens.")


def build_docx(rows: list[dict], out_path: Path, since: str, until: str) -> None:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    title = doc.add_heading("Candidats issus de cooptation", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT

    intro = doc.add_paragraph()
    intro.add_run(
        f"Période de création des fiches : du {since} au {until} (inclus).\n"
        f"Provenance Boond : Cooptation.\n"
        f"Export généré le {datetime.now().strftime('%d/%m/%Y à %H:%M')}.\n"
        f"Nombre de candidats : {len(rows)}.\n"
        f"Les synthèses agrègent tous les comptes-rendus d'entretien disponibles "
        f"(1er, 2e, 3e, téléphonique…)."
    )

    if not rows:
        doc.add_paragraph("Aucun candidat trouvé pour ces critères.")
    else:
        for idx, row in enumerate(rows, start=1):
            doc.add_heading(f"{idx}. {row['name']}", level=1)
            meta = doc.add_paragraph()
            meta.add_run("Id Boond : ").bold = True
            meta.add_run(f"{row['id']}\n")
            meta.add_run("Titre : ").bold = True
            meta.add_run(f"{row['title'] or '—'}\n")
            meta.add_run("État : ").bold = True
            meta.add_run(f"{row['state'] or '—'}\n")
            meta.add_run("Création fiche : ").bold = True
            meta.add_run(f"{row['created']}\n")
            meta.add_run("Email : ").bold = True
            meta.add_run(f"{row['email'] or '—'}\n")
            meta.add_run("Téléphone : ").bold = True
            meta.add_run(f"{row['phone'] or '—'}\n")
            meta.add_run("Cooptant / détail : ").bold = True
            meta.add_run(f"{row['source_detail'] or '—'}\n")
            meta.add_run("Vu en entretien par : ").bold = True
            meta.add_run(f"{row['interviewers'] or '—'}\n")
            meta.add_run("Entretiens avec CR : ").bold = True
            meta.add_run(f"{row['interview_dates'] or '—'}\n")
            meta.add_run("Avis GO/NO GO : ").bold = True
            meta.add_run(f"{row.get('go_nogo') or '—'}\n")

            doc.add_paragraph().add_run("Synthèse des comptes-rendus :").bold = True
            crs = row.get("crs") or []
            if not crs:
                doc.add_paragraph("Pas de compte-rendu")
            else:
                for cr in crs:
                    head = f"{cr['date']} — {cr['type_label']}"
                    if cr.get("interviewers"):
                        head += f" (avec {', '.join(cr['interviewers'])})"
                    p = doc.add_paragraph()
                    p.add_run(head).bold = True
                    for line in str(cr["summary"]).splitlines():
                        doc.add_paragraph(line, style="List Bullet")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export Word candidats Cooptation")
    parser.add_argument("--since", default="2026-01-01", help="Date de début (YYYY-MM-DD)")
    parser.add_argument(
        "--until",
        default=date.today().isoformat(),
        help="Date de fin (YYYY-MM-DD), défaut = aujourd'hui",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Chemin fichier .docx (défaut : Bureau)",
    )
    args = parser.parse_args(argv)

    desktop = Path.home() / "Desktop"
    out_path = Path(args.out) if args.out else desktop / "Candidats_Cooptation_depuis_2026-01-01.docx"
    if out_path.is_dir():
        out_path = out_path / "Candidats_Cooptation_depuis_2026-01-01.docx"

    _source_labels, state_labels = _load_labels()
    action_labels = _action_type_labels()
    client = BoondClient()

    print(f"Recherche Cooptation {args.since} → {args.until}…")
    candidates = list_cooptation_candidates(client, args.since, args.until)
    print(f"{len(candidates)} candidat(s) trouvé(s).")

    rows: list[dict] = []
    for item in candidates:
        cid = str(item.get("id"))
        attrs = item.get("attributes") or {}
        src = attrs.get("source") or {}
        state_id = attrs.get("state")
        try:
            state_label = state_labels.get(int(state_id), str(state_id) if state_id is not None else "")
        except (TypeError, ValueError):
            state_label = str(state_id or "")

        print(f"  · #{cid} {attrs.get('firstName')} {attrs.get('lastName')}…", flush=True)
        actions = client.list_candidate_actions(cid)
        crs, people = collect_interview_crs(client, actions, action_labels)
        interview_dates = ", ".join(f"{c['date']} ({c['type_label']})" for c in crs) if crs else "—"
        go_nogo = infer_go_nogo(crs)

        rows.append(
            {
                "id": cid,
                "name": f"{(attrs.get('firstName') or '').strip()} {(attrs.get('lastName') or '').strip()}".strip()
                or f"Candidat #{cid}",
                "title": attrs.get("title") or "",
                "email": attrs.get("email1") or "",
                "phone": attrs.get("phone1") or "",
                "state": state_label,
                "created": _fmt_date(attrs.get("creationDate")),
                "source_detail": (src.get("detail") or "").strip(),
                "interviewers": ", ".join(people) if people else "",
                "interview_dates": interview_dates,
                "crs": crs,
                "go_nogo": go_nogo,
            }
        )

    try:
        build_docx(rows, out_path, args.since, args.until)
    except PermissionError:
        written = False
        for n in range(2, 10):
            alt = out_path.with_name(f"{out_path.stem}_v{n}{out_path.suffix}")
            try:
                build_docx(rows, alt, args.since, args.until)
                out_path = alt
                print(f"(fichier original verrouillé, écriture sur {alt.name})")
                written = True
                break
            except PermissionError:
                continue
        if not written:
            raise
    print(f"Word écrit : {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
