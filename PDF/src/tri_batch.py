"""Scorer un lot de candidatures (rapport unique, pas un markdown par CV)."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.indexer import load_index
from src.matcher import load_rules, score_candidate
from src.outlook_flow import INBOX_CVS, load_folder_ids, move_instruction
from src.pdf_extractor import extract_text
from src.profile import build_profile

PROJECT_ROOT = Path(__file__).resolve().parent.parent
JOB_PATH = INBOX_CVS / "tri-2026-job.json"
REPORT_PATH = PROJECT_ROOT / "data" / "reports" / "tri-recrutement-2026.md"
MOVES_PATH = PROJECT_ROOT / "data" / "reports" / "tri-recrutement-2026-moves.json"
DELTA_PATH = PROJECT_ROOT / "data" / "reports" / "tri-recrutement-2026-moves-delta.json"
INCREMENTAL_JOB = INBOX_CVS / "tri-new-job.json"
INCREMENTAL_REPORT = PROJECT_ROOT / "data" / "reports" / "tri-incremental.md"
INCREMENTAL_MOVES = PROJECT_ROOT / "data" / "reports" / "tri-incremental-moves.json"
INCREMENTAL_DELTA = PROJECT_ROOT / "data" / "reports" / "tri-incremental-delta.json"

DECISION_LABELS = {
    "contact": "A contacter",
    "revoir": "A definir",
    "rejeter": "Exclus",
}


def screen_job(
    job_path: Path | None = None,
    *,
    report_path: Path | None = None,
    moves_path: Path | None = None,
    delta_path: Path | None = None,
    title: str = "Tri Recrutement 2026",
) -> dict:
    target = job_path or JOB_PATH
    if not target.is_file():
        raise FileNotFoundError(f"Job introuvable : {target}")
    out_report = report_path or REPORT_PATH
    out_moves = moves_path or MOVES_PATH
    out_delta = delta_path or DELTA_PATH
    job = json.loads(target.read_text(encoding="utf-8"))
    index = load_index()
    rules = load_rules()
    items = job.get("items") or []
    rows: list[dict] = []
    errors: list[dict] = []
    total = len(items)
    for i, item in enumerate(items, start=1):
        pdf = Path(item["path"])
        filename = item.get("filename") or pdf.name
        try:
            extracted = extract_text(pdf)
            profile = build_profile(
                filename=extracted["filename"],
                path=extracted["path"],
                text=extracted["text"],
                scanned=extracted["scanned"],
                char_count=extracted["char_count"],
                page_count=extracted["page_count"],
            )
            result = score_candidate(
                profile,
                extracted["text"],
                index,
                rules,
                subject=item.get("subject") or "",
            )
            move = move_instruction(result["decision"], item["message_id"], rules)
            rows.append(
                {
                    "message_id": item["message_id"],
                    "subject": item.get("subject") or "",
                    "from": item.get("from") or "",
                    "filename": filename,
                    "decision": result["decision"],
                    "label": DECISION_LABELS[result["decision"]],
                    "score": result["score"],
                    "hard_reject": result["hard_reject"],
                    "target_school": result.get("target_school", False),
                    "prepa_path": result.get("prepa_path", False),
                    "schools": (result.get("profile") or {}).get("schools") or [],
                    "reasons": result["reasons"][:4],
                    "destination_folder": move["destination_folder"],
                    "folder_display_name": move["folder_display_name"],
                }
            )
        except Exception as exc:
            errors.append(
                {
                    "message_id": item.get("message_id"),
                    "filename": filename,
                    "error": str(exc),
                }
            )
        if i == 1 or i % 50 == 0 or i == total:
            print(f"Scorés {i}/{total}  (ok={len(rows)}  erreurs={len(errors)})", flush=True)
    previous: dict[str, str] = {}
    if out_moves.is_file():
        try:
            old = json.loads(out_moves.read_text(encoding="utf-8"))
            previous = {
                str(r.get("message_id")): str(r.get("decision"))
                for r in (old.get("rows") or [])
                if r.get("message_id") and r.get("decision")
            }
        except json.JSONDecodeError:
            previous = {}
    counts = Counter(r["decision"] for r in rows)
    target_n = sum(1 for r in rows if r.get("target_school"))
    prepa_n = sum(1 for r in rows if r.get("prepa_path"))
    changed = [r for r in rows if previous.get(r["message_id"]) != r["decision"]]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "listed": job.get("listed"),
        "with_pdf": job.get("with_pdf"),
        "without_pdf_count": job.get("without_pdf_count"),
        "target_school_count": target_n,
        "prepa_path_count": prepa_n,
        "changed_count": len(changed),
        "counts": {
            "contact": counts.get("contact", 0),
            "revoir": counts.get("revoir", 0),
            "rejeter": counts.get("rejeter", 0),
        },
        "rows": rows,
        "errors": errors,
        "folder_ids": load_folder_ids(),
        "title": title,
        "report_path": str(out_report),
        "moves_path": str(out_moves),
    }
    out_moves.parent.mkdir(parents=True, exist_ok=True)
    out_moves.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    out_delta.write_text(
        json.dumps({"rows": changed, "count": len(changed)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    _write_markdown(payload, out_report, out_moves, title)
    return payload


def _write_markdown(payload: dict, report_path: Path, moves_path: Path, title: str) -> Path:
    counts = payload["counts"]
    lines = [
        f"# {title}",
        "",
        f"Généré le {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC.",
        "",
        "## Effectifs",
        "",
        f"- Mails parcourus : {payload.get('listed')}",
        f"- Avec PDF scorés : **{len(payload.get('rows') or [])}**",
        f"- Erreurs d'extraction : {len(payload.get('errors') or [])}",
        f"- Sans PDF (laissés dans Recrutement) : {payload.get('without_pdf_count')}",
        "",
        f"- **A contacter** : {counts.get('contact', 0)} (prépa + école d'ingé, score ≥ 65)",
        f"- **A definir** : {counts.get('revoir', 0)} (40–64, ou école/prépa manquante)",
        f"- **Exclus** : {counts.get('rejeter', 0)} (score < 40, stage hors SFE, alternance)",
        f"- École cible détectée : {payload.get('target_school_count', 0)}",
        f"- Parcours prépa + ingé : {payload.get('prepa_path_count', 0)}",
        "",
        "## Détail",
        "",
        "| Décision | Score | Fichier | Objet |",
        "|---|---:|---|---|",
    ]
    order = {"contact": 0, "revoir": 1, "rejeter": 2}
    rows = sorted(
        payload.get("rows") or [],
        key=lambda r: (order.get(r["decision"], 9), -float(r["score"]), r["filename"]),
    )
    for row in rows:
        subject = (row.get("subject") or "").replace("|", "/").replace("\n", " ")[:80]
        lines.append(
            f"| {row['label']} | {row['score']} | `{row['filename']}` | {subject} |"
        )
    lines += ["", f"Moves JSON : `{moves_path}`", ""]
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def _cli() -> dict:
    parser = argparse.ArgumentParser(description="Scorer un job de candidatures PDF.")
    parser.add_argument("--job", default=None, help="JSON du lot (défaut : tri-2026-job.json)")
    parser.add_argument("--report", default=None, help="Markdown de sortie")
    parser.add_argument("--moves", default=None, help="JSON des déplacements")
    parser.add_argument("--delta", default=None, help="JSON delta (décisions changées)")
    parser.add_argument("--title", default="Tri Recrutement 2026")
    parser.add_argument(
        "--incremental",
        action="store_true",
        help="Lot horaire : tri-new-job.json vers tri-incremental.md (ne touche pas au rapport 2026)",
    )
    args = parser.parse_args()
    if args.incremental:
        return screen_job(
            INCREMENTAL_JOB,
            report_path=INCREMENTAL_REPORT,
            moves_path=INCREMENTAL_MOVES,
            delta_path=INCREMENTAL_DELTA,
            title="Tri incrémental Recrutement",
        )
    return screen_job(
        Path(args.job) if args.job else None,
        report_path=Path(args.report) if args.report else None,
        moves_path=Path(args.moves) if args.moves else None,
        delta_path=Path(args.delta) if args.delta else None,
        title=args.title,
    )


if __name__ == "__main__":
    data = _cli()
    c = data["counts"]
    report = data.get("report_path") or str(REPORT_PATH)
    moves = data.get("moves_path") or str(MOVES_PATH)
    print(f"Rapport : {report}")
    print(f"A contacter={c['contact']}  A definir={c['revoir']}  Exclus={c['rejeter']}")
    print(f"Erreurs : {len(data.get('errors') or [])}")
    print(f"Moves : {moves}")
    print(f"Delta : {data.get('changed_count', 0)}")
