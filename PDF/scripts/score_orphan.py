from pathlib import Path
import json
from src.tri_batch import screen_job, MOVES_PATH, DELTA_PATH, REPORT_PATH

ORPHAN_JOB = Path("data/inbox-cvs/tri-2026-orphan-job.json")
ORPHAN_MOVES = Path("data/reports/tri-2026-orphan-moves.json")

data = screen_job(ORPHAN_JOB)
ORPHAN_MOVES.write_text(MOVES_PATH.read_text(encoding="utf-8"), encoding="utf-8")
print(data["counts"], "rows", len(data["rows"]))
print("copied to", ORPHAN_MOVES)
