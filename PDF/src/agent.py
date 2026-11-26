"""CLI : index du vivier, scoring d'un CV, playbook Outlook."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.indexer import (
    INDEX_PATH,
    REFERENCE_DIR,
    SHARE_PATH,
    anonymize_index,
    build_index,
    load_index,
)
from src.matcher import load_rules, score_candidate
from src.outlook_flow import INBOX_CVS, move_instruction, playbook
from src.pdf_extractor import extract_text
from src.profile import build_profile, normalize
from src.report import REPORT_PATH, write_report
from src.rules import (
    DEFAULT_THRESHOLDS,
    DEFAULT_WEIGHTS,
    RULES_PATH,
    load_raw_rules,
    write_rules,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = PROJECT_ROOT / "data" / "reports"

DECISION_LABELS = {
    "contact": "A contacter",
    "revoir": "A definir",
    "rejeter": "Exclus",
}


def _write_report(result: dict, extra: dict) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    stem = Path(result["profile"]["filename"]).stem
    path = REPORTS_DIR / f"{stem}-{stamp}.md"
    dry = extra.get("dry_run", True)
    lines = [
        f"# {result['profile']['filename']}",
        "",
        f"- **Décision** : {DECISION_LABELS.get(result['decision'], result['decision'])}",
        f"- **Score** : {result['score']}/100",
        f"- **Dry-run** : {'oui' if dry else 'non'}",
        f"- **Pages** : {result['profile'].get('page_count')}",
        f"- **Scanné / peu de texte** : {'oui' if result['profile'].get('scanned') else 'non'}",
        f"- **Années (estimées)** : {result['profile'].get('years') if result['profile'].get('years') is not None else 'n/d'}",
        "",
        "## Motifs",
        "",
    ]
    for reason in result.get("reasons") or []:
        lines.append(f"- {reason}")
    lines += [
        "",
        "## Profil extrait",
        "",
        f"- Compétences : {', '.join(result['profile'].get('skills') or []) or '—'}",
        f"- Écoles : {', '.join(result['profile'].get('schools') or []) or '—'}",
        f"- Intitulés : {', '.join(result['profile'].get('titles') or []) or '—'}",
        f"- Langues : {', '.join(result['profile'].get('languages') or []) or '—'}",
        "",
        "## Détail des scores",
        "",
    ]
    for key, value in (result.get("breakdown") or {}).items():
        lines.append(f"- {key} : {value}")
    if extra.get("subject"):
        lines += ["", f"Objet du mail : {extra['subject']}"]
    if extra.get("message_id"):
        lines += ["", f"ID mail : {extra['message_id']}"]
    if extra.get("move"):
        lines += [
            "",
            "## Instruction de déplacement Outlook",
            "",
            "```json",
            json.dumps(extra["move"], ensure_ascii=False, indent=2),
            "```",
        ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _screen_one(
    pdf: Path,
    *,
    dry_run: bool,
    subject: str,
    message_id: str | None,
    index: dict,
    rules: dict,
) -> dict:
    extracted = extract_text(pdf)
    profile = build_profile(
        filename=extracted["filename"],
        path=extracted["path"],
        text=extracted["text"],
        scanned=extracted["scanned"],
        char_count=extracted["char_count"],
        page_count=extracted["page_count"],
    )
    result = score_candidate(profile, extracted["text"], index, rules, subject=subject)
    extra: dict = {"dry_run": dry_run, "subject": subject, "message_id": message_id}
    if message_id and not dry_run:
        extra["move"] = move_instruction(result["decision"], message_id, rules)
    report = _write_report(result, extra)
    result["report_path"] = str(report)
    result["dry_run"] = dry_run
    return result


def cmd_index(_args: argparse.Namespace) -> int:
    index = build_index()
    pool = index["pool"]
    print(f"Index écrit : {INDEX_PATH}")
    print(f"CV indexés : {pool['count']} (scannés / peu de texte : {pool['scanned_count']})")
    skills = ", ".join(item["name"] for item in (pool.get("skills") or [])[:12]) or "—"
    print(f"Compétences fréquentes : {skills}")
    if pool.get("years_min") is not None:
        print(f"Expérience vivier : {pool['years_min']}–{pool['years_max']} ans")
    print("Règles auto mises à jour (si auto_adjust: true).")
    print(f"Rapport critères : {REPORT_PATH}")
    for err in index.get("errors") or []:
        print(f"Erreur {err['filename']}: {err['error']}", file=sys.stderr)
    return 0


def cmd_report(_args: argparse.Namespace) -> int:
    path = write_report()
    print(f"Rapport : {path}")
    return 0


def cmd_screen(args: argparse.Namespace) -> int:
    pdf = Path(args.pdf)
    index = load_index()
    rules = load_rules()
    result = _screen_one(
        pdf,
        dry_run=not args.apply,
        subject=args.subject or "",
        message_id=args.message_id,
        index=index,
        rules=rules,
    )
    print(f"Décision : {DECISION_LABELS[result['decision']]} ({result['score']}/100)")
    print(f"Rapport : {result['report_path']}")
    if args.apply and args.message_id:
        print("Déplacement Outlook : instruction dans le rapport (MCP, pas Python).")
    elif args.apply:
        print("Mode --apply sans --message-id : pas d'instruction de déplacement.")
    else:
        print("Dry-run : aucun déplacement Outlook.")
    return 0


def cmd_screen_inbox(args: argparse.Namespace) -> int:
    pdfs = sorted(p for p in INBOX_CVS.glob("*.pdf") if p.is_file())
    if not pdfs:
        print(f"Aucun PDF dans {INBOX_CVS}. Téléchargez d'abord les PJ via le MCP.")
        return 1
    index = load_index()
    rules = load_rules()
    print(f"{len(pdfs)} CV à scorer (dry-run={not args.apply})")
    for pdf in pdfs:
        result = _screen_one(
            pdf,
            dry_run=not args.apply,
            subject="",
            message_id=None,
            index=index,
            rules=rules,
        )
        print(
            f"- {pdf.name} → {DECISION_LABELS[result['decision']]} "
            f"({result['score']}/100) [{result['report_path']}]"
        )
    return 0


def cmd_move_plan(args: argparse.Namespace) -> int:
    rules = load_rules()
    payload = move_instruction(args.decision, args.message_id, rules)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_playbook(_args: argparse.Namespace) -> int:
    print(playbook())
    return 0


def _school_counts(index: dict) -> dict:
    counts: dict[str, int] = {}
    for profile in index.get("profiles") or []:
        for school in profile.get("schools") or []:
            counts[school] = counts.get(school, 0) + 1
    return counts


def cmd_learn(args: argparse.Namespace) -> int:
    """Réindexe le vivier, applique ce qui est sûr, propose le reste.

    Compétences et fourchette d'expérience se règlent seules. Les écoles cibles
    pèsent 0.50 dans le score et conditionnent la décision « à contacter » :
    elles sont proposées, jamais appliquées sans validation.
    """
    index = build_index()
    pool = index["pool"]
    raw = load_raw_rules()
    auto = raw.get("auto") or {}
    manual = raw.get("manual") or {}

    print(f"Vivier : {pool['count']} CV "
          f"({index.get('seed_count', 0)} hérités, {index.get('local_count', 0)} locaux)")
    skills = ", ".join(auto.get("frequent_skills") or []) or "—"
    print(f"Compétences fréquentes (appliquées) : {skills}")
    if auto.get("min_years") is not None:
        print(f"Expérience (appliquée) : {auto['min_years']}–{auto['max_years']} ans")

    active = list(manual.get("preferred_schools") or auto.get("preferred_schools") or [])
    active_norm = {normalize(s) for s in active}
    suggested = list(auto.get("preferred_schools_suggested") or [])
    new_schools = [s for s in suggested if normalize(s) not in active_norm]

    if not new_schools:
        print("\nAucune nouvelle école suggérée par le vivier.")
        return 0

    counts = _school_counts(index)
    print(f"\nÉcoles suggérées par le vivier ({len(new_schools)} nouvelle(s)) :")
    for school in new_schools:
        print(f"  + {school:<28} {counts.get(school, 0)} candidat(s) dans le vivier")

    if not args.accept_schools:
        print(
            "\nCes écoles ne sont PAS appliquées : elles élargiraient le critère\n"
            "« prépa + école d'ingénieurs », qui décide des candidats à contacter.\n"
            "Pour les accepter :  python -m src.agent learn --accept-schools\n"
            "Pour choisir vous-même : éditez manual.preferred_schools dans "
            f"{RULES_PATH.name}"
        )
        return 0

    merged = active + new_schools
    raw.setdefault("auto", {})["preferred_schools"] = merged
    write_rules(raw)
    print(f"\n{len(new_schools)} école(s) ajoutée(s) aux écoles cibles ({len(merged)} au total).")
    if manual.get("preferred_schools"):
        print(
            "Attention : manual.preferred_schools est renseigné et prime sur auto.\n"
            f"Ajoutez-les aussi dans manual pour qu'elles comptent, dans {RULES_PATH.name}."
        )
    return 0


def cmd_init_rules(args: argparse.Namespace) -> int:
    """Fusionne un JSON (wizard d'install) dans la section manual du YAML."""
    payload = json.loads(Path(args.from_json).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError("Le JSON doit être un objet { preferred_schools, thresholds, ... }")

    raw = load_raw_rules()
    manual = dict(raw.get("manual") or {})

    def apply_list(key: str) -> None:
        if key not in payload:
            return
        value = payload[key]
        if value is None:
            manual[key] = []
            return
        if not isinstance(value, list):
            raise RuntimeError(f"{key} doit être une liste")
        manual[key] = [str(x).strip() for x in value if str(x).strip()]

    apply_list("preferred_schools")
    apply_list("required_keywords")
    apply_list("excluded_keywords")

    if "thresholds" in payload and payload["thresholds"] is not None:
        thr = payload["thresholds"]
        if not isinstance(thr, dict):
            raise RuntimeError("thresholds doit être un objet")
        current = dict(manual.get("thresholds") or DEFAULT_THRESHOLDS)
        for key in ("reject", "contact"):
            if key in thr and thr[key] is not None:
                current[key] = int(thr[key])
        manual["thresholds"] = current

    if "weights" in payload and payload["weights"] is not None:
        weights = payload["weights"]
        if not isinstance(weights, dict):
            raise RuntimeError("weights doit être un objet")
        current = dict(manual.get("weights") or DEFAULT_WEIGHTS)
        for key in DEFAULT_WEIGHTS:
            if key in weights and weights[key] is not None:
                current[key] = float(weights[key])
        manual["weights"] = current

    for key in ("min_years", "max_years"):
        if key in payload:
            val = payload[key]
            manual[key] = None if val is None or val == "" else int(val)

    if args.accept_suggested_schools:
        suggested = list((raw.get("auto") or {}).get("preferred_schools_suggested") or [])
        existing = list(manual.get("preferred_schools") or [])
        seen = {normalize(s) for s in existing}
        for school in suggested:
            if normalize(school) not in seen:
                existing.append(school)
                seen.add(normalize(school))
        manual["preferred_schools"] = existing

    raw["manual"] = manual
    if "auto_adjust" in payload and payload["auto_adjust"] is not None:
        raw["auto_adjust"] = bool(payload["auto_adjust"])

    path = write_rules(raw)
    out = {
        "ok": True,
        "path": str(path),
        "manual": {
            "preferred_schools": manual.get("preferred_schools") or [],
            "required_keywords": manual.get("required_keywords") or [],
            "excluded_keywords": manual.get("excluded_keywords") or [],
            "thresholds": manual.get("thresholds") or DEFAULT_THRESHOLDS,
            "weights": manual.get("weights") or DEFAULT_WEIGHTS,
            "min_years": manual.get("min_years"),
            "max_years": manual.get("max_years"),
        },
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


def cmd_export_index(args: argparse.Namespace) -> int:
    """Index du vivier partageable : critères conservés, identités retirées."""
    index = load_index()
    shared = anonymize_index(index)
    target = Path(args.output) if args.output else SHARE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(shared, ensure_ascii=False, indent=2), encoding="utf-8")

    pool = shared["pool"]
    print(f"Index anonymisé : {target}")
    print(f"Profils : {len(shared['profiles'])} (noms de fichiers remplacés par cv-001, cv-002…)")
    print(f"Pool : {pool.get('count')} CV, {len(pool.get('skills') or [])} compétences, "
          f"{len(pool.get('schools') or [])} écoles")
    print(
        "\nÀ livrer aux collègues sous le nom data/reference-index.seed.json "
        "(make-share-package.ps1 s'en charge)."
    )
    return 0


def cmd_outlook_config(_args: argparse.Namespace) -> int:
    """Noms de dossiers du YAML, en JSON, pour scripts/setup-folders.mjs."""
    rules = load_rules()
    outlook = rules.get("outlook") or {}
    folders = outlook.get("folders") or {}
    payload = {
        "source_folder": outlook.get("source_folder") or "Recrutement",
        "folders": {
            "contact": folders.get("contact") or "A contacter",
            "revoir": folders.get("revoir") or "A definir",
            "rejeter": folders.get("rejeter") or "Exclus",
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Agent recrutement : index des CV recrutés et tri des candidatures."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_index = sub.add_parser("index", help=f"Indexer les PDF de {REFERENCE_DIR}")
    p_index.set_defaults(func=cmd_index)

    p_report = sub.add_parser("report", help="Rapport des critères du vivier (auto vs manual)")
    p_report.set_defaults(func=cmd_report)

    p_screen = sub.add_parser("screen", help="Scorer un CV PDF")
    p_screen.add_argument("pdf")
    p_screen.add_argument("--subject", default="", help="Objet du mail (règles mots-clés)")
    p_screen.add_argument("--message-id", dest="message_id", default=None)
    p_screen.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Rapport seulement, aucun déplacement (défaut)",
    )
    p_screen.add_argument(
        "--apply",
        action="store_true",
        help="Sortir l'instruction de déplacement Outlook (désactive le dry-run)",
    )
    p_screen.set_defaults(func=cmd_screen)

    p_inbox = sub.add_parser("screen-inbox", help=f"Scorer tous les PDF de {INBOX_CVS}")
    p_inbox.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Rapport seulement (défaut)",
    )
    p_inbox.add_argument("--apply", action="store_true", help="Désactive le dry-run")
    p_inbox.set_defaults(func=cmd_screen_inbox)

    p_move = sub.add_parser("move-plan", help="JSON pour outlook_move_email")
    p_move.add_argument("--decision", required=True, choices=["contact", "revoir", "rejeter"])
    p_move.add_argument("--message-id", dest="message_id", required=True)
    p_move.set_defaults(func=cmd_move_plan)

    p_pb = sub.add_parser("outlook-playbook", help="Afficher le flux MCP Cursor")
    p_pb.set_defaults(func=cmd_playbook)

    p_cfg = sub.add_parser(
        "outlook-config", help="Noms des dossiers Outlook (JSON, pour setup-folders.mjs)"
    )
    p_cfg.set_defaults(func=cmd_outlook_config)

    p_learn = sub.add_parser(
        "learn",
        help="Réindexer le vivier : compétences et expérience appliquées, écoles proposées",
    )
    p_learn.add_argument(
        "--accept-schools",
        dest="accept_schools",
        action="store_true",
        help="Ajouter les écoles suggérées aux écoles cibles",
    )
    p_learn.set_defaults(func=cmd_learn)

    p_init = sub.add_parser(
        "init-rules",
        help="Écrire la section manual du YAML depuis un JSON (wizard d'installation)",
    )
    p_init.add_argument(
        "--from-json",
        dest="from_json",
        required=True,
        help="Fichier JSON : preferred_schools, thresholds, keywords, weights…",
    )
    p_init.add_argument(
        "--accept-suggested-schools",
        dest="accept_suggested_schools",
        action="store_true",
        help="Fusionner auto.preferred_schools_suggested dans manual.preferred_schools",
    )
    p_init.set_defaults(func=cmd_init_rules)

    p_exp = sub.add_parser(
        "export-index", help="Index du vivier anonymisé, à partager avec des collègues"
    )
    p_exp.add_argument("--output", default=None, help=f"Chemin de sortie (défaut : {SHARE_PATH})")
    p_exp.set_defaults(func=cmd_export_index)

    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
