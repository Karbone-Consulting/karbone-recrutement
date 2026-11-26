/**
 * Scan Recrutement + sous-dossiers de tri → data/tracking.json
 * (sans tri ni déplacement des mails).
 *
 *   node scripts/sync-candidates.mjs
 *   node scripts/sync-candidates.mjs --since=2026-01-01T00:00:00Z
 */
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { recruitmentScanFolders } from "./lib/folders.mjs";
import { isoZ, owaFetch, readTracking } from "./lib/reply-detect.mjs";
import { fromAddr } from "./lib/thread-sync.mjs";
import {
  applyMessageToCandidate,
  listPdfAttachments,
  needsOutlookRelocation,
  relocateCandidateMessage,
  sanitizeFilename,
} from "./lib/message-locate.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const TRACKING_PATH = join(ROOT, "data", "tracking.json");
const WATERMARK_PATH = join(ROOT, "data", "reports", "sync-watermark.json");
const OVERLAP_MS = 15 * 60 * 1000;
const FIRST_LOOKBACK_MS = 90 * 24 * 60 * 60 * 1000;
const RETENTION_MS = 180 * 24 * 60 * 60 * 1000;

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function readSince() {
  const arg = process.argv.find((a) => a.startsWith("--since="));
  if (arg) return isoZ(arg.slice("--since=".length));
  try {
    const doc = JSON.parse(await readFile(WATERMARK_PATH, "utf8"));
    if (doc.last_success) return isoZ(Date.parse(doc.last_success) - OVERLAP_MS);
  } catch {
    // premier run
  }
  return isoZ(Date.now() - FIRST_LOOKBACK_MS);
}

async function listPage(token, folderId, since, skip) {
  return owaFetch(token, `/MailFolders/${folderId}/messages`, {
    params: {
      $filter: `ReceivedDateTime ge ${since} and HasAttachments eq true`,
      $orderby: "ReceivedDateTime desc",
      $top: "50",
      $skip: String(skip),
      $select: "Id,Subject,From,ReceivedDateTime,ConversationId",
    },
  });
}

/** Liste les mails avec PJ d'un dossier (pagination bornée). */
async function listFolderMessages(token, folder, since) {
  const messages = [];
  let skip = 0;
  for (;;) {
    let page;
    try {
      page = await listPage(token, folder.id, since, skip);
    } catch (err) {
      const msg = String(err?.message || err);
      if (/HTTP 429|MailboxConcurrency/.test(msg)) {
        await sleep(2000);
        page = await listPage(token, folder.id, since, skip);
      } else {
        throw err;
      }
    }
    const batch = page.value || [];
    for (const m of batch) {
      messages.push({ ...m, _folder_key: folder.key, _folder_path: folder.path });
    }
    process.stdout.write(`\r  ${folder.key}: ${messages.length} mail(s)   `);
    if (batch.length < 50) break;
    skip += 50;
    if (skip >= 500) break;
    await sleep(150);
  }
  process.stdout.write("\n");
  return messages;
}

async function main() {
  const token = await requireOwaToken();
  const folders = await recruitmentScanFolders();
  const since = await readSince();

  console.log(
    `Scan ${folders.length} dossier(s) : ${folders.map((f) => f.key).join(", ")}`,
  );
  console.log(`Depuis ${since}`);

  const messages = [];
  for (const folder of folders) {
    const batch = await listFolderMessages(token, folder, since);
    messages.push(...batch);
    await sleep(250);
  }
  console.log(`Total : ${messages.length} mail(s) avec PJ`);

  const doc = await readTracking();
  const byKey = new Map(
    (doc.candidates || []).map((c) => [c.conversation_id || c.message_id, c]),
  );

  let added = 0;
  for (const msg of messages) {
    let pdfs = [];
    try {
      pdfs = await listPdfAttachments(token, msg.Id);
    } catch {
      continue;
    }
    if (!pdfs.length) continue;
    const pdf = pdfs[0];
    const key = msg.ConversationId || msg.Id;
    if (!key) continue;

    const folder = { key: msg._folder_key, path: msg._folder_path, id: null };
    if (byKey.has(key)) {
      applyMessageToCandidate(byKey.get(key), { msg, folder, pdf });
      continue;
    }

    byKey.set(key, {
      conversation_id: msg.ConversationId || "",
      message_id: msg.Id,
      attachment_id: pdf.Id,
      subject: msg.Subject || "",
      from: fromAddr(msg),
      received: msg.ReceivedDateTime,
      filename:
        sanitizeFilename(pdf.Name) + (pdf.Name.toLowerCase().endsWith(".pdf") ? "" : ".pdf"),
      folder_key: msg._folder_key || "recrutement",
      folder_path: msg._folder_path || null,
      boond_id: null,
      boond_pushed_at: null,
      boond_error: null,
      cv_path: null,
    });
    added += 1;
  }

  let relocated = 0;
  for (const existing of byKey.values()) {
    if (!needsOutlookRelocation(existing)) continue;
    if (await relocateCandidateMessage(token, existing, folders)) {
      existing.boond_error = null;
      relocated += 1;
    }
  }
  if (relocated) {
    console.log(`${relocated} ID Outlook rafraîchi(s) (mail déplacé).`);
  }

  const cutoff = Date.now() - RETENTION_MS;
  const candidates = [...byKey.values()].filter((c) => {
    if (c.boond_pushed_at) return true;
    const t = Date.parse(c.received || "");
    return Number.isNaN(t) || t >= cutoff;
  });

  await mkdir(dirname(TRACKING_PATH), { recursive: true });
  await writeFile(
    TRACKING_PATH,
    JSON.stringify({ updated_at: new Date().toISOString(), candidates }, null, 2),
    "utf8",
  );
  await mkdir(dirname(WATERMARK_PATH), { recursive: true });
  await writeFile(
    WATERMARK_PATH,
    JSON.stringify({ last_success: new Date().toISOString() }, null, 2),
    "utf8",
  );

  console.log(`${added} nouveau(x) candidat(s) — total suivi : ${candidates.length}`);
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
