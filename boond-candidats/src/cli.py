"""CLI Boond candidats."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

from src.action_thread import (
    action_text_from_response,
    build_action_text_from_messages,
    extract_existing_messages,
    messages_content_hash,
    prepare_merged_messages,
)
from src.boond_client import BoondClient
from src.boond_mapper import build_mapped_payloads, find_duplicate_id
from src.config_loader import load_boond_config
from src.dictionary import BoondDictionary
from src.pdf_extractor import extract_text


def _extra_text_html(text: str) -> str:
    """Convertit un complément plaintext (lien Teams) en HTML, sans remplacer le modèle."""
    raw = (text or "").strip()
    if not raw:
        return ""
    parts: list[str] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        esc = html.escape(line)
        esc = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', esc)
        parts.append(esc)
    if not parts:
        return ""
    return "<p>" + "<br/>".join(parts) + "</p>"


def _compose_template_text(template_content: str, extra_text: str | None) -> str:
    body = (template_content or "").strip()
    extra = _extra_text_html(extra_text or "")
    if body and extra:
        body = f"{body}\n{extra}"
    else:
        body = body or extra
    styled, _ = _style_section_headings(body)
    return styled


def cmd_test_connection(_: argparse.Namespace) -> int:
    client = BoondClient()
    user = client.get_current_user()
    data = user.get("data") or {}
    attrs = data.get("attributes") if isinstance(data, dict) else {}
    name = ""
    if isinstance(attrs, dict):
        name = f"{attrs.get('firstName', '')} {attrs.get('lastName', '')}".strip()
    print(json.dumps({"ok": True, "user": name or data}, ensure_ascii=False, indent=2))
    return 0


def _apply_tabs(client: BoondClient, boond_id: str, mapped: dict) -> dict:
    results: dict = {}
    if mapped.get("information"):
        try:
            client.update_candidate_information(boond_id, mapped["information"])
            results["information"] = "ok"
        except Exception as exc:
            results["information"] = f"error: {exc}"
    if mapped.get("administrative"):
        try:
            client.update_candidate_administrative(boond_id, mapped["administrative"])
            results["administrative"] = "ok"
        except Exception as exc:
            results["administrative"] = f"error: {exc}"
    if mapped.get("technical"):
        try:
            client.update_candidate_technical_data(boond_id, mapped["technical"])
            results["technical"] = "ok"
        except Exception as exc:
            results["technical"] = f"error: {exc}"
    return results


def _create_mail_action(client: BoondClient, boond_id: str, mapped: dict, cfg: dict) -> dict:
    # Désactivé par défaut : le fil mail est géré par sync-action (1er retour candidat).
    if not cfg.get("create_mail_action", False):
        return {"skipped": True, "reason": "create_mail_action disabled (sync-action)"}
    action = mapped.get("action") or {}
    type_of = action.get("typeOf")
    if type_of is None:
        return {"skipped": True, "reason": "action type Note introuvable"}
    try:
        resp = client.create_action(
            candidate_id=boond_id,
            type_of=int(type_of),
            text=str(action.get("text") or ""),
            title=action.get("title"),
        )
        return {"ok": True, "action_id": client.entity_id(resp)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def cmd_push(args: argparse.Namespace) -> int:
    cfg = load_boond_config()
    if not cfg.get("enabled", True):
        print(json.dumps({"skipped": True, "reason": "boond disabled in config"}, ensure_ascii=False))
        return 0

    if args.candidate_json:
        candidate = json.loads(args.candidate_json)
    elif args.candidate_file:
        candidate = json.loads(Path(args.candidate_file).read_text(encoding="utf-8-sig"))
    else:
        print("Erreur : --candidate-json ou --candidate-file requis", file=sys.stderr)
        return 1

    client = BoondClient(dry_run=args.dry_run)
    dictionary = BoondDictionary.from_client(client, use_cache=True)
    mapped = build_mapped_payloads(candidate, dictionary=dictionary)

    if args.dry_run:
        out = {
            "dry_run": True,
            "labels": mapped["labels"],
            "resolved": mapped["resolved"],
            "warnings": mapped["warnings"],
            "create": mapped["create"],
            "information": mapped["information"],
            "administrative": mapped["administrative"],
            "technical": mapped["technical"],
            "action": {"skipped": True, "reason": "fil mail via sync-action"},
            "firstName": mapped.get("firstName"),
            "lastName": mapped.get("lastName"),
            "name_source": mapped.get("name_source"),
            "name_confidence": mapped.get("name_confidence"),
            "candidate": {
                "filename": candidate.get("filename"),
                "from": candidate.get("from"),
                "subject": (candidate.get("subject") or "")[:120],
            },
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    update_id = args.update_id
    created = False
    boond_id = None

    if update_id:
        boond_id = str(update_id)
    else:
        dup = find_duplicate_id(client, mapped["lastName"], mapped.get("firstName"))
        if dup and not args.force_update:
            print(
                json.dumps(
                    {
                        "created": False,
                        "duplicate_of": dup,
                        "boond_id": dup,
                        "reason": "existing candidate",
                        "hint": "utiliser --update-id ou --force-update pour appliquer les champs",
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if dup and args.force_update:
            boond_id = dup
        else:
            response = client.create_candidate(mapped["create"])
            boond_id = client.entity_id(response)
            created = True
            if not boond_id:
                print(json.dumps({"error": "no id in response", "response": response}, ensure_ascii=False))
                return 1

    tabs = _apply_tabs(client, boond_id, mapped)
    action_result = _create_mail_action(client, boond_id, mapped, cfg)

    document_uploaded = False
    upload_error = None
    if cfg.get("upload_cv", True) and candidate.get("cv_path") and created:
        try:
            client.upload_candidate_resume(boond_id, candidate["cv_path"])
            document_uploaded = True
        except Exception as exc:
            upload_error = str(exc)
    elif args.reupload_cv and candidate.get("cv_path"):
        try:
            client.upload_candidate_resume(boond_id, candidate["cv_path"])
            document_uploaded = True
        except Exception as exc:
            upload_error = str(exc)

    out = {
        "created": created,
        "boond_id": boond_id,
        "labels": mapped["labels"],
        "resolved": mapped["resolved"],
        "warnings": mapped["warnings"],
        "tabs": tabs,
        "action": action_result,
        "document_uploaded": document_uploaded,
        "upload_error": upload_error,
        "firstName": mapped.get("firstName"),
        "lastName": mapped.get("lastName"),
        "name_source": mapped.get("name_source"),
        "name_confidence": mapped.get("name_confidence"),
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


def cmd_create_interview_action(args: argparse.Namespace) -> int:
    """Crée une action Boond « 1er entretien » à partir du modèle d'action homonyme."""
    cfg = load_boond_config()
    labels = cfg.get("labels") or {}
    interview_label = labels.get("action_interview") or "1er entretien"
    template_label = labels.get("action_interview_template") or interview_label

    client = BoondClient(dry_run=args.dry_run)
    lookup = BoondClient() if args.dry_run else client
    dictionary = BoondDictionary.from_client(lookup, use_cache=True)
    type_of = dictionary.candidate_action_type_id(interview_label)

    template = lookup.find_action_template_by_title(template_label)
    if not template:
        available = [t.get("title") for t in lookup.list_action_templates()]
        print(
            json.dumps(
                {
                    "error": f"modèle d'action « {template_label} » introuvable",
                    "available_templates": available,
                },
                ensure_ascii=False,
            )
        )
        return 1

    if template.get("typeOf") is not None:
        type_of = int(template["typeOf"])
    if type_of is None and not args.dry_run:
        print(
            json.dumps(
                {"error": f"type action « {interview_label} » introuvable"},
                ensure_ascii=False,
            )
        )
        return 1

    # Titre : --title, sinon défaut Boond (nom candidat via /actions/default).
    title = args.title
    text = _compose_template_text(str(template.get("content") or ""), args.text)
    start_date = args.start_date

    payload = {
        "candidate_id": args.candidate_id,
        "typeOf": type_of,
        "label": interview_label,
        "template_id": template.get("id"),
        "template_title": template.get("title"),
        "title": title,
        "startDate": start_date,
        "text_preview": text[:500],
    }

    if args.dry_run:
        print(json.dumps({"dry_run": True, **payload}, ensure_ascii=False, indent=2))
        return 0

    # Réutiliser un 1er entretien déjà présent sur la fiche (anti-doublon)
    existing = client.find_candidate_action(str(args.candidate_id), type_of=int(type_of))
    if existing and existing.get("id"):
        action_id = str(existing["id"])
        print(
            json.dumps(
                {
                    "ok": True,
                    "created": False,
                    "reused": True,
                    "boond_action_id": action_id,
                    "boond_interview_action_id": action_id,
                    "typeOf": type_of,
                    "label": interview_label,
                    "template_id": template.get("id"),
                    "template_title": template.get("title"),
                    "startDate": start_date,
                    "reason": "existing interview action on candidate",
                },
                ensure_ascii=False,
            )
        )
        return 0

    resp = client.create_action(
        candidate_id=str(args.candidate_id),
        type_of=int(type_of),
        text=text,
        title=title,
        start_date=start_date,
    )
    action_id = client.entity_id(resp)
    if not action_id:
        print(json.dumps({"error": "no action id", "response": resp}, ensure_ascii=False))
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "created": True,
                "boond_action_id": action_id,
                "boond_interview_action_id": action_id,
                "typeOf": type_of,
                "label": interview_label,
                "template_id": template.get("id"),
                "template_title": template.get("title"),
                "startDate": start_date,
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_sync_action(args: argparse.Namespace) -> int:
    """Crée ou enrichit la Note fil mail à partir d'un JSON de messages Outlook."""
    messages = json.loads(Path(args.messages_file).read_text(encoding="utf-8-sig"))
    if isinstance(messages, dict):
        messages = messages.get("messages") or []
    if not isinstance(messages, list):
        print(json.dumps({"error": "messages-file must be a list or {messages: []}"}, ensure_ascii=False))
        return 1

    client = BoondClient(dry_run=args.dry_run)
    dictionary = BoondDictionary.from_client(client, use_cache=True)
    note_type = dictionary.candidate_action_type_id("Note")
    if note_type is None and not args.dry_run:
        print(json.dumps({"error": "type action Note introuvable"}, ensure_ascii=False))
        return 1

    title = args.title or f"Échanges mail — {args.candidate_id}"
    action_id = args.action_id
    created = False
    reused = False
    existing_html = ""

    if not args.dry_run:
        if not action_id:
            existing = client.find_candidate_action(
                str(args.candidate_id),
                type_of=int(note_type),
                title_contains="Échanges mail",
            )
            if existing and existing.get("id"):
                action_id = str(existing["id"])
                reused = True
        if action_id:
            try:
                existing_html = action_text_from_response(client.get_action(str(action_id)))
            except Exception:
                existing_html = ""

    relevant = prepare_merged_messages(messages, existing_html)
    if not relevant:
        print(
            json.dumps(
                {
                    "skipped": True,
                    "reason": "pas encore de retour candidat (échange mail hors JobTeaser / notif agenda)",
                    "boond_action_id": args.action_id or action_id,
                    "added_msg_ids": [],
                },
                ensure_ascii=False,
            )
        )
        return 0

    existing_ids = {
        str(m.get("id") or m.get("message_id") or m.get("internetMessageId") or "")
        for m in extract_existing_messages(existing_html)
        if m.get("id") or m.get("message_id") or m.get("internetMessageId")
    }
    new_text, all_ids = build_action_text_from_messages(messages, existing_html)
    added_ids = [i for i in all_ids if i and i not in existing_ids]
    content_hash = messages_content_hash(relevant)
    existing_hash = messages_content_hash(extract_existing_messages(existing_html)) if existing_html else ""
    hash_unchanged = bool(existing_hash and existing_hash == content_hash)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "would_create": not bool(action_id),
                    "action_id": action_id,
                    "added_msg_ids": added_ids,
                    "blocks_from_first_inbound": len(relevant),
                    "content_hash": content_hash,
                    "hash_unchanged": hash_unchanged,
                    "text_preview": new_text[:800],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if hash_unchanged and action_id:
        print(
            json.dumps(
                {
                    "ok": True,
                    "created": False,
                    "boond_action_id": action_id,
                    "added_msg_ids": [],
                    "action_synced_msg_ids": all_ids,
                    "content_hash": content_hash,
                    "reason": "nothing new",
                },
                ensure_ascii=False,
            )
        )
        return 0

    if not action_id:
        resp = client.create_action(
            candidate_id=str(args.candidate_id),
            type_of=int(note_type),
            text=new_text,
            title=title,
        )
        action_id = client.entity_id(resp)
        created = True
        if not action_id:
            print(json.dumps({"error": "no action id", "response": resp}, ensure_ascii=False))
            return 1
    else:
        client.update_action(action_id, {"text": new_text})
        if reused:
            created = False

    print(
        json.dumps(
            {
                "ok": True,
                "created": created,
                "reused": reused,
                "boond_action_id": action_id,
                "added_msg_ids": added_ids,
                "action_synced_msg_ids": all_ids,
                "content_hash": content_hash,
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_extract_cv_text(args: argparse.Namespace) -> int:
    data = extract_text(args.cv_path)
    text = str(data.get("text") or "")
    max_chars = max(200, int(args.max_chars or 12000))
    data["text"] = text[:max_chars]
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


SECTION_MAP = {
    "communication": r"Communication\s*/\s*Savoir[- –]être",
    "parcours": r"Parcours",
    "motivation": r"Motivation",
    "competences": r"Comp[ée]tences",
    "etat_recherche": r"[EÉ]tat\s+de\s+la\s+recherche",
    "conclusion": r"Conclusion",
}


SECTION_TITLE_STYLE = "font-size: 16pt;"
_HEADING_RE_CACHE: dict[str, re.Pattern[str]] = {}
_BLOCK_HEADER_RE = re.compile(r"^(.{2,80}?)\s+[—–−]\s+(.+)$")
_TITLE_COLON_RE = re.compile(r"^([^:]{2,80}):\s+(.+)$")
_FACT_SPLIT_RE = re.compile(r"\s*;\s*")
_CONTEXT_SPLIT_RE = re.compile(r"(?<=\))\.\s+|\.\s+(?=[A-ZÀ-Ý])")


def _heading_re(pattern: str) -> re.Pattern[str]:
    compiled = _HEADING_RE_CACHE.get(pattern)
    if compiled is None:
        compiled = re.compile(
            r"<li>\s*"
            r"(?:<span\b[^>]*>\s*)?"
            r"<strong(?:\s[^>]*)?>\s*"
            r"(?:<span\b[^>]*>\s*)?"
            r"(?:" + pattern + r")"
            r"\s*:?\s*"
            r"(?:</span>\s*)?"
            r"</strong>\s*"
            r"(?:</span>\s*)?"
            r"</li>\s*"
            r"(?:</ul>\s*)?",
            re.IGNORECASE,
        )
        _HEADING_RE_CACHE[pattern] = compiled
    return compiled


def _style_one_section_heading(original: str, pattern: str) -> str:
    matched = re.search(
        r"(<li>\s*)(?:<span\b[^>]*>\s*)?<strong(?:\s[^>]*)?>\s*"
        r"(?:<span\b[^>]*>\s*)?(" + pattern + r"\s*:?)\s*"
        r"(?:</span>\s*)?</strong>(?:\s*</span>)?"
        r"(\s*</li>\s*(?:</ul>\s*)?)",
        original,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not matched:
        return original
    label = re.sub(r"\s+", " ", matched.group(2)).strip()
    return (
        f'{matched.group(1)}<strong><span style="{SECTION_TITLE_STYLE}">'
        f"{label}</span></strong>{matched.group(3)}"
    )


def _style_section_headings(text: str) -> tuple[str, bool]:
    """Agrandit les titres de section du template CR (Communication, Parcours, …)."""
    changed = False
    for pattern in SECTION_MAP.values():
        heading = _heading_re(pattern).search(text)
        if not heading:
            continue
        styled = _style_one_section_heading(heading.group(0), pattern)
        if styled == heading.group(0):
            continue
        text = text[: heading.start()] + styled + text[heading.end() :]
        changed = True
    return text, changed


def _find_div_span(text: str, pos: int) -> tuple[int, int] | None:
    """Localise un <div>…</div> après pos, en respectant l'imbrication."""
    ws = re.match(r"\s*", text[pos:])
    start = pos + (ws.end() if ws else 0)
    open_m = re.match(r"<div\b[^>]*>", text[start:], re.IGNORECASE)
    if not open_m:
        return None
    i = start + open_m.end()
    depth = 1
    while i < len(text) and depth:
        nxt = re.search(r"</?div\b[^>]*>", text[i:], re.IGNORECASE)
        if not nxt:
            return None
        token = nxt.group(0)
        i += nxt.end()
        if token.lower().startswith("</"):
            depth -= 1
        else:
            depth += 1
    return start, i


def _sibling_div_spans(text: str, pos: int) -> list[tuple[int, int]]:
    """Divs consécutifs après un titre de section (notes Gemini + notes manuelles)."""
    spans: list[tuple[int, int]] = []
    cursor = pos
    while True:
        found = _find_div_span(text, cursor)
        if not found:
            break
        gap = text[cursor : found[0]]
        if gap.strip():
            break
        open_m = re.match(r"<div\b[^>]*>", text[found[0] :], re.IGNORECASE)
        inner_start = found[0] + (open_m.end() if open_m else 0)
        inner = text[inner_start : found[1] - len("</div>")]
        if re.search(r'class="gemini-cr-meta"', inner, re.IGNORECASE):
            break
        spans.append(found)
        cursor = found[1]
    return spans


def _looks_like_block_header(line: str) -> bool:
    return bool(_BLOCK_HEADER_RE.match(line.strip()))


def _split_section_blocks(text: str) -> list[str]:
    raw = text.replace("\r\n", "\n").strip()
    if not raw:
        return []
    coarse = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()] or [raw]
    blocks: list[str] = []
    for part in coarse:
        current: list[str] = []
        for line in (ln.strip() for ln in part.split("\n") if ln.strip()):
            if current and _looks_like_block_header(line):
                blocks.append("\n".join(current))
                current = [line]
            else:
                current.append(line)
        if current:
            blocks.append("\n".join(current))
    return blocks


def _split_facts(value: str) -> list[str]:
    cleaned = re.sub(r"^[\s•*\-–—]+", "", value or "").strip()
    if not cleaned:
        return []
    return [p.strip(" .;") for p in _FACT_SPLIT_RE.split(cleaned) if p.strip(" .;")]


def _parse_section_block(block: str) -> tuple[str, str, list[str]]:
    """Retourne (titre, contexte, faits)."""
    lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
    if not lines:
        return "", "", []
    header, extra_lines = lines[0], lines[1:]
    matched = _BLOCK_HEADER_RE.match(header) or _TITLE_COLON_RE.match(header)
    if matched:
        title, remainder = matched.group(1).strip(), matched.group(2).strip()
    else:
        title, remainder = "", header

    context = remainder
    facts: list[str] = []
    split = _CONTEXT_SPLIT_RE.split(remainder, maxsplit=1)
    if len(split) == 2:
        context, tail = split[0].strip(), split[1].strip()
        facts.extend(_split_facts(tail))
    for line in extra_lines:
        facts.extend(_split_facts(line))
    if not facts and " ; " in remainder and len(split) == 1:
        facts.extend(_split_facts(remainder))
        if facts:
            context = ""
    return title, context, facts


def _section_text_to_html(value: str) -> str:
    """Transforme le texte Gemini (blocs) en HTML lisible dans Boond : titre gras + puces."""
    raw = (value or "").strip()
    if not raw or raw == "Non renseigné":
        return f"<div>{html.escape(raw)}</div>"

    chunks: list[str] = []
    for block in _split_section_blocks(raw):
        title, context, facts = _parse_section_block(block)
        if title and context:
            heading = f"<strong>{html.escape(title)}</strong> — {html.escape(context)}"
        elif title:
            heading = f"<strong>{html.escape(title)}</strong>"
        elif context:
            heading = html.escape(context)
        else:
            heading = ""
        piece = f"<p>{heading}</p>" if heading else ""
        if facts:
            items = "".join(f"<li>{html.escape(fact)}</li>" for fact in facts)
            piece += f"<ul>{items}</ul>"
        if piece:
            chunks.append(piece)
    if not chunks:
        return f"<div>{html.escape(raw)}</div>"
    return "<div>" + "".join(chunks) + "</div>"


def _fill_template_sections(
    existing_html: str,
    sections: dict[str, str],
    source_hash: str | None = None,
    *,
    force: bool = False,
) -> tuple[str, bool]:
    """Remplit les sections du template HTML avec le contenu Gemini.

    La section Conclusion (GO/NO GO) n'est jamais écrite : remplissage manuel.
    """
    text = str(existing_html or "")
    if not sections or all(not v or v == "Non renseigné" for v in sections.values()):
        return text, False
    if not force and source_hash and f'data-cr-hash="{source_hash}"' in text:
        return text, False

    if force:
        text = re.sub(
            r'\s*<div class="gemini-cr-meta"[^>]*>.*?</div>',
            "",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )

    changed = False
    for key, pattern in SECTION_MAP.items():
        heading = _heading_re(pattern).search(text)
        if not heading:
            continue
        spans = _sibling_div_spans(text, heading.end())
        body_start = spans[0][0] if spans else heading.end()
        body_end = spans[-1][1] if spans else heading.end()
        if key == "conclusion":
            if force:
                text = text[:body_start] + "<div></div>" + text[body_end:]
                changed = True
            continue
        value = str(sections.get(key) or "").strip()
        if not value:
            continue
        text = text[:body_start] + _section_text_to_html(value) + text[body_end:]
        changed = True

    text, headings_changed = _style_section_headings(text)
    changed = changed or headings_changed

    if source_hash and changed:
        hash_tag = (
            f'<div class="gemini-cr-meta" data-cr-hash="'
            f'{html.escape(source_hash, quote=True)}" style="display:none"></div>'
        )
        text = text.rstrip() + "\n" + hash_tag

    return text, changed


def cmd_sync_interview_cr(args: argparse.Namespace) -> int:
    sections = json.loads(args.cr_sections)
    if not isinstance(sections, dict):
        print(json.dumps({"error": "cr-sections must be a JSON object"}, ensure_ascii=False))
        return 1

    client = BoondClient(dry_run=args.dry_run)
    current = client.get_action(str(args.action_id))
    data = current.get("data") if isinstance(current.get("data"), dict) else {}
    attrs = data.get("attributes") or {}
    existing_text = str(attrs.get("text") or "")

    final_text, changed = _fill_template_sections(
        existing_text, sections, args.source_hash, force=args.force
    )
    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "action_id": str(args.action_id),
                    "changed": changed,
                    "text_preview": final_text[:1200],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if not changed:
        print(json.dumps({"ok": True, "action_id": str(args.action_id), "updated": False}, ensure_ascii=False))
        return 0

    client.update_action(str(args.action_id), {"text": final_text})
    print(
        json.dumps(
            {
                "ok": True,
                "action_id": str(args.action_id),
                "updated": True,
            },
            ensure_ascii=False,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Boond candidats — push manuel")
    sub = parser.add_subparsers(dest="command", required=True)

    p_test = sub.add_parser("test-connection", help="Vérifier JWT et accès API")
    p_test.set_defaults(func=cmd_test_connection)

    p_push = sub.add_parser("push", help="Créer une fiche candidat Boond")
    p_push.add_argument("--candidate-json", help="JSON candidat (tracking + cv_path)")
    p_push.add_argument("--candidate-file", help="Fichier JSON candidat")
    p_push.add_argument("--dry-run", action="store_true")
    p_push.add_argument("--update-id", help="Mettre à jour une fiche existante (ex. 865)")
    p_push.add_argument(
        "--force-update",
        action="store_true",
        help="Si doublon détecté, mettre à jour la fiche au lieu de s'arrêter",
    )
    p_push.add_argument("--reupload-cv", action="store_true", help="Ré-uploader le CV même en update")
    p_push.set_defaults(func=cmd_push)

    p_interview = sub.add_parser(
        "create-interview-action",
        help="Créer une action « 1er entretien » datée (réunion Teams)",
    )
    p_interview.add_argument("--candidate-id", required=True, help="ID candidat Boond")
    p_interview.add_argument(
        "--start-date",
        required=True,
        help="Date/heure début ISO Boond (ex. 2026-09-01T13:00:00+0200)",
    )
    p_interview.add_argument(
        "--title",
        help="Titre de l'action (défaut : titre du modèle « 1er entretien »)",
    )
    p_interview.add_argument(
        "--text",
        help="Complément HTML/texte ajouté sous le modèle (lien Teams, etc.)",
    )
    p_interview.add_argument("--dry-run", action="store_true")
    p_interview.set_defaults(func=cmd_create_interview_action)

    p_sync = sub.add_parser("sync-action", help="Créer/enrichir la Note fil mail (blocs datés)")
    p_sync.add_argument("--candidate-id", required=True, help="ID candidat Boond")
    p_sync.add_argument("--messages-file", required=True, help="JSON liste de messages normalisés")
    p_sync.add_argument("--action-id", help="ID action existante (sinon création)")
    p_sync.add_argument("--title", help="Titre de la Note")
    p_sync.add_argument(
        "--previous-hash",
        help="Hash du dernier contenu poussé (évite un rewrite horaire identique)",
    )
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--synced-id", dest="synced_ids", action="append", default=[])
    p_sync.set_defaults(func=cmd_sync_action)

    p_cv = sub.add_parser("extract-cv-text", help="Extraire le texte brut du CV PDF")
    p_cv.add_argument("--cv-path", required=True, help="Chemin local du CV PDF")
    p_cv.add_argument("--max-chars", type=int, default=12000, help="Longueur max du texte retourné")
    p_cv.set_defaults(func=cmd_extract_cv_text)

    p_cr = sub.add_parser(
        "sync-interview-cr",
        help="Ajouter le CR Gemini dans l'action Boond de 1er entretien",
    )
    p_cr.add_argument("--action-id", required=True, help="ID action Boond 1er entretien")
    p_cr.add_argument("--cr-sections", required=True, help="JSON des sections du CR (clés: communication, parcours, etc.)")
    p_cr.add_argument("--source-hash", help="Hash de source pour idempotence")
    p_cr.add_argument("--force", action="store_true", help="Écraser un CR déjà injecté (hors Conclusion)")
    p_cr.add_argument("--dry-run", action="store_true")
    p_cr.set_defaults(func=cmd_sync_interview_cr)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
