import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
payload = json.loads((root / "data/reports/tri-recrutement-2026-moves.json").read_text(encoding="utf-8"))
out = root / "data/reports/move-batches"
out.mkdir(parents=True, exist_ok=True)

by: dict[str, dict] = {}
for row in payload["rows"]:
    decision = row["decision"]
    bucket = by.setdefault(
        decision,
        {
            "folder": row["destination_folder"],
            "name": row["folder_display_name"],
            "ids": [],
        },
    )
    bucket["ids"].append(row["message_id"])

manifest = []
for decision, info in by.items():
    ids = info["ids"]
    n = 0
    for i in range(0, len(ids), 200):
        n += 1
        chunk = ids[i : i + 200]
        fname = f"{decision}-{n:02d}.json"
        (out / fname).write_text(
            json.dumps(
                {
                    "decision": decision,
                    "destination_folder": info["folder"],
                    "folder_display_name": info["name"],
                    "ids": chunk,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        manifest.append(
            {
                "file": fname,
                "decision": decision,
                "folder": info["name"],
                "count": len(chunk),
            }
        )
        print(f"{fname}  {info['name']}  {len(chunk)}")

(out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print("total batches", len(manifest), "total ids", sum(m["count"] for m in manifest))
