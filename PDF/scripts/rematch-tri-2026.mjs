/**
 * Retrouve les mails 2026 déjà déplacés (IDs OWA changés) et les replace.
 */
import { readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { getOwaToken } from "./lib/owa-auth.mjs";
import { readFolderIds } from "./lib/folders.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const MOVES_PATH = join(ROOT, "data", "reports", "tri-recrutement-2026-moves.json");
const JOB_PATH = join(ROOT, "data", "inbox-cvs", "tri-2026-job.json");
const FAIL_PATH = join(ROOT, "data", "reports", "tri-recrutement-2026-move-result.json");
const RESULT_PATH = join(ROOT, "data", "reports", "tri-recrutement-2026-rematch-result.json");
const FOLDERS = await readFolderIds();
const CONCURRENCY = 3;

function keyOf(received, from, subject) {
  const rec = String(received || "").replace(/\.\d+Z$/, "Z");
  return `${rec}|${String(from || "").toLowerCase()}|${String(subject || "")}`;
}

async function owaGet(token, path, params) {
  let url = `${OWA}/me${path}`;
  if (params) {
    const qs = new URLSearchParams(params).toString();
    url += (url.includes("?") ? "&" : "?") + qs;
  }
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  const text = await res.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    body = { raw: text.slice(0, 300) };
  }
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} ${path}: ${body?.error?.message || text.slice(0, 180)}`);
  }
  return body;
}

async function listFolder(token, folderId, folderKey) {
  const out = [];
  let skip = 0;
  for (;;) {
    const page = await owaGet(token, `/MailFolders/${folderId}/messages`, {
      $orderby: "ReceivedDateTime desc",
      $top: "50",
      $skip: String(skip),
      $select: "Id,Subject,From,ReceivedDateTime,ParentFolderId",
    });
    const batch = page.value || [];
    for (const msg of batch) {
      out.push({
        id: msg.Id,
        folderKey,
        subject: msg.Subject || "",
        from: msg.From?.EmailAddress?.Address || "",
        received: msg.ReceivedDateTime,
      });
    }
    process.stdout.write(`\rListés ${folderKey}: ${out.length}          `);
    if (batch.length < 50) break;
    skip += 50;
  }
  console.log("");
  return out;
}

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
    if (/already|same folder/i.test(text)) return;
    if (res.status === 429 || res.status >= 500) {
      await new Promise((r) => setTimeout(r, 500 * attempt * attempt));
      continue;
    }
    throw new Error(lastErr);
  }
  throw new Error(lastErr);
}

async function mapPool(items, limit, fn) {
  for (let i = 0; i < items.length; i += limit) {
    await Promise.all(items.slice(i, i + limit).map(fn));
  }
}

async function main() {
  const token = await getOwaToken();
  if (!token) {
    console.error("Session Outlook absente.");
    process.exit(1);
  }
  const moves = JSON.parse(await readFile(MOVES_PATH, "utf8"));
  const job = JSON.parse(await readFile(JOB_PATH, "utf8"));
  const failDoc = JSON.parse(await readFile(FAIL_PATH, "utf8"));
  const all = process.argv.includes("--all");
  const sweep = process.argv.includes("--sweep");
  const failedIds = new Set((failDoc.failures || []).map((f) => f.message_id));
  const targetIds = all || sweep
    ? (moves.rows || []).map((r) => r.message_id)
    : [...failedIds];
  console.log(sweep ? "Mode sweep dossiers" : all ? `Lot complet : ${targetIds.length}` : `Échecs 404 : ${targetIds.length}`);
  const byOldId = new Map((moves.rows || []).map((r) => [r.message_id, r]));
  const jobById = new Map((job.items || []).map((i) => [i.message_id, i]));

  const live = [];
  const folderKeys = sweep ? ["contact", "revoir", "rejeter"] : ["contact", "revoir", "rejeter", "recrutement"];
  for (const key of folderKeys) {
    live.push(...(await listFolder(token, FOLDERS[key], key)));
  }
  const index = new Map();
  for (const msg of live) {
    const k = keyOf(msg.received, msg.from, msg.subject);
    const arr = index.get(k) || [];
    arr.push(msg);
    index.set(k, arr);
  }

  const toMove = [];
  const unmatched = [];
  if (sweep) {
    const scoreByKey = new Map();
    for (const row of moves.rows || []) {
      const jobItem = jobById.get(row.message_id) || {};
      const k = keyOf(jobItem.received || "", row.from || jobItem.from, row.subject);
      scoreByKey.set(k, row);
    }
    for (const msg of live) {
      if (msg.folderKey === "recrutement") continue;
      const row = scoreByKey.get(keyOf(msg.received, msg.from, msg.subject));
      if (!row || row.decision === msg.folderKey) continue;
      toMove.push({
        live_id: msg.id,
        from_folder: msg.folderKey,
        destination_folder: FOLDERS[row.decision],
        decision: row.decision,
        filename: row.filename,
      });
    }
  } else {
  for (const oldId of targetIds) {
    const row = byOldId.get(oldId);
    if (!row) {
      unmatched.push({ message_id: oldId, reason: "absent du scoring" });
      continue;
    }
    const jobItem = jobById.get(oldId) || {};
    const k = keyOf(jobItem.received || row.received || "", row.from || jobItem.from, row.subject || jobItem.subject);
    const hits = index.get(k) || [];
    const destKey = row.decision;
    const destId = FOLDERS[destKey];
    const current = hits.find((h) => h.id) || null;
    if (!current) {
      unmatched.push({ filename: row.filename, reason: "introuvable dans les 4 dossiers" });
      continue;
    }
    if (current.folderKey === destKey) continue;
    toMove.push({
      live_id: current.id,
      from_folder: current.folderKey,
      destination_folder: destId,
      decision: destKey,
      filename: row.filename,
    });
  }
  }

  console.log(`À replacer : ${toMove.length}  déjà au bon endroit ignorés  non trouvés : ${unmatched.length}`);
  const ok = [];
  const failed = [];
  let done = 0;
  await mapPool(toMove, CONCURRENCY, async (item) => {
    try {
      await moveOne(token, item.live_id, item.destination_folder);
      ok.push(item.filename);
    } catch (err) {
      failed.push({ filename: item.filename, error: String(err.message || err) });
    }
    done += 1;
    if (done === 1 || done % 50 === 0 || done === toMove.length) {
      process.stdout.write(`\rReplacés ${done}/${toMove.length}  ok=${ok.length}  échecs=${failed.length}          `);
    }
  });
  console.log("");
  const result = {
    failed_ids: failedIds.size,
    to_move: toMove.length,
    moved: ok.length,
    failed: failed.length,
    unmatched: unmatched.length,
    unmatched_sample: unmatched.slice(0, 20),
    failures: failed,
  };
  await writeFile(RESULT_PATH, JSON.stringify(result, null, 2), "utf8");
  console.log(`OK ${ok.length}  échecs ${failed.length}  non trouvés ${unmatched.length}`);
  console.log(`Résultat : ${RESULT_PATH}`);
  if (failed.length) process.exitCode = 1;
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
