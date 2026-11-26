"""Blocs HTML datés pour l'action Boond = fil mail (hors JobTeaser et notifs agenda)."""

from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
import base64

try:
    from zoneinfo import ZoneInfo

    PARIS: timezone | ZoneInfo = ZoneInfo("Europe/Paris")
except Exception:
    # Windows sans paquet tzdata : UTC+2 approximation (suffisant pour le titre)
    PARIS = timezone(timedelta(hours=2))

# Accepté / Refusé / Tentative / Annulé — y compris espace insécable après le mot.
_CALENDAR_SUBJECT_RE = re.compile(
    r"^\s*(?:accepted|accepté|declined|refus[ée]e?|tentative|tentatif|"
    r"canceled|cancelled|annul[ée]e?|updated|mis à jour)\s*:",
    re.IGNORECASE,
)
_TEAMS_INVITE_RE = re.compile(
    r"microsoft teams meeting|r[ée]union microsoft teams",
    re.IGNORECASE,
)


def is_jobteaser_message(from_addr: str | None = None, subject: str | None = None) -> bool:
    blob = f"{from_addr or ''} {subject or ''}".lower()
    return "jobteaser" in blob


def _plain(value: str | None) -> str:
    return str(value or "").replace("\xa0", " ").replace("\u202f", " ")


def _norm_ws(value: str | None) -> str:
    return re.sub(r"\s+", " ", _plain(value)).strip()


def _subject_core(subject: str | None) -> str:
    text = _norm_ws(subject)
    return re.sub(r"^(?:re|tr|fw|fwd)\s*:\s*", "", text, flags=re.IGNORECASE)


def _is_mostly_teams_invite(body: str) -> bool:
    if not _TEAMS_INVITE_RE.search(body):
        return False
    stripped = _TEAMS_INVITE_RE.sub(" ", body)
    stripped = re.sub(r"https?://\S+", " ", stripped)
    stripped = re.sub(r"_+", " ", stripped)
    stripped = re.sub(r"\d[\d\s]{8,}", " ", stripped)
    stripped = re.sub(
        r"(join\s*:|rejoindre\s*:|meeting id|num[ée]ro de r[ée]union|passcode|"
        r"code secret|besoin d'aide|options de r[ée]union|system reference|"
        r"r[ée]f[ée]rence syst[èe]me|for organizers|pour les organisateurs)",
        " ",
        stripped,
        flags=re.IGNORECASE,
    )
    return len(_norm_ws(stripped)) < 80


def _is_header_only_forward(subject: str, body: str) -> bool:
    if not re.match(r"^(?:tr|fw|fwd)\s*:", _norm_ws(subject), flags=re.IGNORECASE):
        return False
    blob = _norm_ws(body).lower()
    if re.search(r"\b(bonjour|bonsoir|hello|merci|cordialement)\b", blob):
        return False
    return True


def is_meeting_notification(msg: dict[str, Any] | None = None, **kwargs: Any) -> bool:
    """Invitations Teams, transferts d'agenda, Accepté/Refusé — pas un échange mail."""
    data = msg or kwargs
    subject = _plain(data.get("subject"))
    body = _plain(data.get("body") or data.get("body_preview"))
    blob = f"{subject} {body}".lower()

    if _CALENDAR_SUBJECT_RE.match(subject):
        return True
    if "rendez-vous d'origine" in blob or "rendez-vous d’origine" in blob:
        return True
    if "organisateur:" in blob and (
        "oui, je serai présent" in blob or "yes, i will attend" in blob
    ):
        return True
    if _is_mostly_teams_invite(body):
        return True
    if _is_header_only_forward(subject, body):
        return True
    return False


def is_real_mail_exchange(msg: dict[str, Any]) -> bool:
    if is_jobteaser_message(msg.get("from"), msg.get("subject")):
        return False
    if is_meeting_notification(msg):
        return False
    return True


def message_fingerprint(msg: dict[str, Any]) -> tuple[str, str, str, str]:
    when = str(msg.get("datetime") or msg.get("received") or msg.get("sent") or "")[:16]
    return (
        when,
        _norm_ws(msg.get("from")).lower(),
        _subject_core(msg.get("subject")).lower(),
        _norm_ws(msg.get("body") or msg.get("body_preview")).lower()[:180],
    )


def messages_content_hash(messages: list[dict[str, Any]]) -> str:
    lines = ["\t".join(message_fingerprint(m)) for m in messages]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        if text.endswith("Z"):
            return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(PARIS)
        return datetime.fromisoformat(text).astimezone(PARIS)
    except ValueError:
        return None


def format_block_title(direction: str, when: str | None) -> str:
    dt = _parse_dt(when)
    stamp = dt.strftime("%Y-%m-%d %H:%M") if dt else (when or "—")
    label = "Reçu" if direction == "inbound" else "Envoyé"
    return f"{stamp} — {label}"


def format_block(msg: dict[str, Any]) -> str:
    """Un bloc HTML pour un message Outlook normalisé."""
    msg_id = html.escape(str(msg.get("id") or msg.get("message_id") or msg.get("internetMessageId") or ""), quote=True)
    direction = "inbound" if msg.get("direction") == "inbound" else "outbound"
    when = str(msg.get("datetime") or msg.get("received") or msg.get("sent") or "")
    when_attr = html.escape(when, quote=True)
    title = html.escape(format_block_title(direction, when))
    from_addr = html.escape(str(msg.get("from") or "—"))
    subject = html.escape(str(msg.get("subject") or "—"))
    body = str(msg.get("body") or msg.get("body_preview") or "").strip()
    if len(body) > 8000:
        body = body[:8000] + "\n…"
    body_html = html.escape(body).replace("\n", "<br/>") if body else "<em>(pas de contenu texte)</em>"
    return (
        f'<div class="mail-block" data-msg-id="{msg_id}" data-datetime="{when_attr}">\n'
        f"  <h3>{title}</h3>\n"
        f"  <p><strong>De:</strong> {from_addr}<br/>\n"
        f"  <strong>Objet:</strong> {subject}</p>\n"
        f"  <p>{body_html}</p>\n"
        f"</div>"
    )


def stable_message_id(msg: dict[str, Any]) -> str:
    for key in ("internetMessageId", "id", "message_id"):
        val = str(msg.get(key) or "").strip()
        if val:
            return val
    return ""


def compact_message(msg: dict[str, Any]) -> dict[str, Any]:
    body = str(msg.get("body") or msg.get("body_preview") or "").strip()
    if len(body) > 8000:
        body = body[:8000] + "\n…"
    return {
        "id": stable_message_id(msg),
        "internetMessageId": str(msg.get("internetMessageId") or ""),
        "datetime": str(msg.get("datetime") or msg.get("received") or msg.get("sent") or ""),
        "from": str(msg.get("from") or ""),
        "subject": str(msg.get("subject") or ""),
        "direction": "inbound" if msg.get("direction") == "inbound" else "outbound",
        "body": body,
    }


def serialize_mail_payload(messages: list[dict[str, Any]]) -> str:
    raw = json.dumps(
        {"messages": [compact_message(m) for m in messages]},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    b64 = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    return f"<!-- karbone-mail-v1:{b64} -->"


_PAYLOAD_B64_RE = re.compile(r"<!--\s*karbone-mail-v1:([A-Za-z0-9+/=\s]+)\s*-->", re.DOTALL)
_PAYLOAD_JSON_RE = re.compile(r"<!--\s*karbone-mail-v1:(\{.*?\})\s*-->", re.DOTALL)
_BLOCK_RE = re.compile(
    r'<div[^>]*class="[^"]*mail-block[^"]*"[^>]*data-msg-id="([^"]*)"[^>]*(?:data-datetime="([^"]*)")?[^>]*>(.*?)</div>',
    re.DOTALL | re.IGNORECASE,
)


def parse_mail_payload(html_text: str | None) -> list[dict[str, Any]]:
    text = html_text or ""
    m = _PAYLOAD_B64_RE.search(text)
    data: Any = None
    if m:
        try:
            data = json.loads(base64.b64decode(re.sub(r"\s+", "", m.group(1))).decode("utf-8"))
        except Exception:
            data = None
    if data is None:
        m2 = _PAYLOAD_JSON_RE.search(text)
        if m2:
            try:
                data = json.loads(m2.group(1))
            except json.JSONDecodeError:
                data = None
    if isinstance(data, dict):
        msgs = data.get("messages")
    else:
        msgs = data
    if not isinstance(msgs, list):
        return []
    return [item for item in msgs if isinstance(item, dict)]


def parse_mail_blocks(html_text: str | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for match in _BLOCK_RE.finditer(html_text or ""):
        inner = match.group(3)
        from_m = re.search(r"<strong>De:</strong>\s*([^<]+)", inner, re.I)
        subj_m = re.search(r"<strong>Objet:</strong>\s*([^<]+)", inner, re.I)
        h3 = re.search(r"<h3>(.*?)</h3>", inner, re.I | re.S)
        title = html.unescape(re.sub(r"<[^>]+>", "", h3.group(1))) if h3 else ""
        direction = "inbound" if re.search(r"re[cç]u", title, re.I) else "outbound"
        dt = html.unescape(match.group(2) or "")
        if not dt:
            dt_m = re.match(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})", title)
            if dt_m:
                dt = dt_m.group(1).replace(" ", "T") + ":00"
        body_parts = re.findall(r"<p>(.*?)</p>", inner, re.I | re.S)
        body_html = body_parts[-1] if body_parts else ""
        body = html.unescape(re.sub(r"<br\s*/?>", "\n", body_html, flags=re.I))
        body = re.sub(r"<[^>]+>", "", body).strip()
        if body == "(pas de contenu texte)":
            body = ""
        out.append(
            {
                "id": html.unescape(match.group(1) or ""),
                "datetime": dt,
                "from": html.unescape(from_m.group(1).strip()) if from_m else "",
                "subject": html.unescape(subj_m.group(1).strip()) if subj_m else "",
                "direction": direction,
                "body": body,
            }
        )
    return out


def extract_existing_messages(html_text: str | None) -> list[dict[str, Any]]:
    payload = parse_mail_payload(html_text)
    if payload:
        return payload
    return parse_mail_blocks(html_text)


def action_text_from_response(resp: dict[str, Any] | None) -> str:
    if not isinstance(resp, dict):
        return ""
    data = resp.get("data")
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict):
        return ""
    attrs = data.get("attributes") or {}
    return str(attrs.get("text") or "")


def merge_mail_messages(
    existing: list[dict[str, Any]] | None,
    incoming: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Union par id Outlook / internetMessageId, sinon empreinte ; tri chrono."""
    by_id: dict[str, dict[str, Any]] = {}
    extras: list[dict[str, Any]] = []
    fps: set[tuple[str, str, str, str]] = set()

    def _add(msg: dict[str, Any]) -> None:
        packed = compact_message(msg)
        mid = packed["id"]
        fp = message_fingerprint(packed)
        if mid:
            prev = by_id.get(mid)
            if prev is None:
                by_id[mid] = packed
                fps.add(fp)
            elif len(packed.get("body") or "") > len(prev.get("body") or ""):
                by_id[mid] = packed
            return
        if fp in fps:
            return
        fps.add(fp)
        extras.append(packed)

    for src in (existing or [], incoming or []):
        for msg in src:
            if isinstance(msg, dict):
                _add(msg)

    merged = list(by_id.values()) + extras
    merged.sort(key=lambda m: str(m.get("datetime") or ""))
    return _dedupe_messages(merged)


def prepare_merged_messages(
    local_messages: list[dict[str, Any]],
    existing_html: str | None = None,
) -> list[dict[str, Any]]:
    incoming = [m for m in local_messages if is_real_mail_exchange(m)]
    existing = extract_existing_messages(existing_html)
    merged = merge_mail_messages(existing, incoming)
    return messages_from_first_inbound(merged)


def _dedupe_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for msg in messages:
        fp = message_fingerprint(msg)
        if fp in seen:
            continue
        seen.add(fp)
        out.append(msg)
    return out


def messages_from_first_inbound(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Vrais échanges mail à partir du 1er inbound candidat.
    Hors JobTeaser, invitations Teams, transferts d'agenda, Accepté/Refusé.
    """
    cleaned = [m for m in messages if is_real_mail_exchange(m)]
    cleaned.sort(key=lambda m: str(m.get("datetime") or m.get("received") or m.get("sent") or ""))
    cleaned = _dedupe_messages(cleaned)
    start = None
    for i, msg in enumerate(cleaned):
        if msg.get("direction") == "inbound":
            start = i
            break
    if start is None:
        return []
    return cleaned[start:]


def build_action_text_from_messages(
    messages: list[dict[str, Any]],
    existing_html: str | None = None,
) -> tuple[str, list[str]]:
    """
    Reconstruit le texte de la Note : union des messages déjà en Boond
    (payload karbone-mail-v1 ou blocs HTML) et des messages locaux, tri chrono.
    """
    relevant = prepare_merged_messages(messages, existing_html)
    blocks = [format_block(msg) for msg in relevant]
    payload = serialize_mail_payload(relevant)
    html_body = "\n\n".join(blocks)
    text = f"{payload}\n{html_body}" if html_body else payload
    added_ids = [
        str(msg.get("id") or msg.get("message_id") or "")
        for msg in relevant
        if msg.get("id") or msg.get("message_id")
    ]
    return text, added_ids
