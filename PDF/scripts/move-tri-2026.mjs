/**
 * Déplace les mails Recrutement 2026 scorés vers A contacter / A definir / Exclus.
 * Toujours l'ID de dossier (jamais le nom seul).
 */
import { readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { getOwaToken } from "./lib/owa-auth.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const MOVES_PATH = join(ROOT, "data", "reports", "tri-recrutement-2026-moves.json");
const DELTA_PATH = join(ROOT, "data", "reports", "tri-recrutement-2026-moves-delta.json");
const RESULT_PATH = join(ROOT, "data", "reports", "tri-recrutement-2026-move-result.json");
const CONCURRENCY = 3;

async function moveOne(token, messageId, destinationId) {
  const url = `${OWA}/me/messages/${encodeURIComponent(messageId)}/move`;
  let lastErr = "unknown";
  for (let attempt = 1; attempt <= 4; attempt++) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ DestinationId: destinationId }),
    });
    if (res.ok) {
      await res.arrayBuffer();
      return;
    }
    const text = await res.text();
    lastErr = `HTTP ${res.status}: ${text.slice(0, 180)}`;
    if (/already|same folder|ErrorInvalidRequest/i.test(text)) return;
    if (res.status === 429 || res.status >= 500) {
      await new Promise((r) => setTimeout(r, 400 * attempt * attempt));
      continue;
    }
    throw new Error(lastErr);
  }
  throw new Error(lastErr);
}

async function mapPool(items, limit, fn) {
  const out = [];
  for (let i = 0; i < items.length; i += limit) {
    const chunk = items.slice(i, i + limit);
    out.push(...(await Promise.all(chunk.map(fn))));
  }
  return out;
}

async function main() {
  const token = await getOwaToken();
  if (!token) {
    console.error("Session Outlook absente.");
    process.exit(1);
  }
  let rows = [];
  try {
    const delta = JSON.parse(await readFile(DELTA_PATH, "utf8"));
    if ((delta.rows || []).length) {
      rows = delta.rows;
      console.log(`Delta : ${rows.length} mails à redéplacer`);
    }
  } catch {
    rows = [];
  }
  if (!rows.length) {
    const payload = JSON.parse(await readFile(MOVES_PATH, "utf8"));
    rows = payload.rows || [];
    console.log(`Lot complet : ${rows.length} mails`);
  }
  if (!rows.length) {
    console.log("Rien à déplacer.");
    return;
  }
  const ok = [];
  const failed = [];
  let done = 0;
  await mapPool(rows, CONCURRENCY, async (row) => {
    try {
      await moveOne(token, row.message_id, row.destination_folder);
      ok.push(row.message_id);
    } catch (err) {
      failed.push({
        message_id: row.message_id,
        filename: row.filename,
        decision: row.decision,
        error: String(err.message || err),
      });
    }
    done += 1;
    if (done === 1 || done % 50 === 0 || done === rows.length) {
      process.stdout.write(
        `\rDéplacés ${done}/${rows.length}  ok=${ok.length}  échecs=${failed.length}          `,
      );
    }
  });
  console.log("");
  const result = {
    total: rows.length,
    moved: ok.length,
    failed: failed.length,
    failures: failed,
  };
  await writeFile(RESULT_PATH, JSON.stringify(result, null, 2), "utf8");
  console.log(`OK ${ok.length}  échecs ${failed.length}`);
  console.log(`Résultat : ${RESULT_PATH}`);
  if (failed.length) process.exitCode = 1;
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
