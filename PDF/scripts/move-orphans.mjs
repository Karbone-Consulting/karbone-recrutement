import { readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { getOwaToken } from "./lib/owa-auth.mjs";
import { readFolderIds } from "./lib/folders.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const OWA = "https://outlook.office.com/api/v2.0";
const FOLDERS = await readFolderIds();
const payload = JSON.parse(await readFile(join(ROOT, "data/reports/tri-2026-orphan-moves.json"), "utf8"));
const rows = (payload.rows || []).filter((r) => r.decision !== "contact");
console.log("Orphelins à sortir de A contacter :", rows.length);

const token = await getOwaToken();
const ok = [];
const failed = [];
async function moveOne(id, dest) {
  const url = `${OWA}/me/messages/${encodeURIComponent(id)}/move`;
  for (let attempt = 1; attempt <= 4; attempt++) {
    const res = await fetch(url, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ DestinationId: dest }),
    });
    if (res.ok) { await res.arrayBuffer(); return; }
    const text = await res.text();
    if (res.status === 429 || res.status >= 500) {
      await new Promise((r) => setTimeout(r, 400 * attempt * attempt));
      continue;
    }
    throw new Error(`HTTP ${res.status}: ${text.slice(0, 160)}`);
  }
}

for (let i = 0; i < rows.length; i += 3) {
  const chunk = rows.slice(i, i + 3);
  await Promise.all(chunk.map(async (row) => {
    try {
      await moveOne(row.message_id, FOLDERS[row.decision]);
      ok.push(row.filename);
    } catch (err) {
      failed.push({ filename: row.filename, error: String(err.message || err) });
    }
  }));
  const done = Math.min(i + 3, rows.length);
  if (done % 50 < 3 || done === rows.length) {
    process.stdout.write(`\rDéplacés ${done}/${rows.length}  ok=${ok.length}  échecs=${failed.length}          `);
  }
}
console.log("");
await writeFile(join(ROOT, "data/reports/tri-2026-orphan-move-result.json"), JSON.stringify({ moved: ok.length, failed: failed.length, failures: failed }, null, 2), "utf8");
console.log(`OK ${ok.length}  échecs ${failed.length}`);
if (failed.length) process.exitCode = 1;
