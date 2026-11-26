/**
 * Liste les nouveaux mails Recrutement (depuis le watermark), télécharge le plus gros PDF.
 * N’écrit pas le watermark : l’orchestrateur le met à jour après un run réussi.
 */
import { mkdir, readFile, writeFile, access } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { requireFolderId } from "./lib/folders.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const OUT_DIR = join(ROOT, "data", "inbox-cvs");
const JOB_PATH = join(ROOT, "data", "inbox-cvs", "tri-new-job.json");
const WATERMARK_PATH = join(ROOT, "data", "reports", "tri-watermark.json");
const TRACKING_PATH = join(ROOT, "data", "vivier-tracking.json");
const OVERLAP_MS = 15 * 60 * 1000;
const FIRST_LOOKBACK_MS = 2 * 60 * 60 * 1000;
// Au-delà, une candidature sans réponse ne rejoindra plus le vivier.
const TRACKING_RETENTION_MS = 180 * 24 * 60 * 60 * 1000;

function isoZ(date) {
  return new Date(date).toISOString().replace(/\.\d{3}Z$/, "Z");
}

function sanitizeFilename(name) {
  const cleaned = String(name || "cv")
    .replace(/[^\w\-àâäéèêëïîôùûüç.]+/gi, "_")
    .replace(/_+/g, "_")
    .replace(/^[._]+|[._]+$/g, "");
  return (cleaned || "cv").slice(0, 70);
}

function isPdf(att) {
  const name = String(att.Name || "");
  const type = String(att.ContentType || "").toLowerCase();
  if (att.IsInline) return false;
  if (type.startsWith("image/")) return false;
  return type.includes("pdf") || name.toLowerCase().endsWith(".pdf");
}

async function fileExists(path) {
  try {
    await access(path);
    return true;
  } catch {
    return false;
  }
}

async function readWatermarkSince() {
  const arg = process.argv.find((a) => a.startsWith("--since="));
  if (arg) return isoZ(arg.slice("--since=".length));
  try {
    const doc = JSON.parse(await readFile(WATERMARK_PATH, "utf8"));
    const last = doc.last_success || doc.updated_at;
    if (last) return isoZ(new Date(last).getTime() - OVERLAP_MS);
  } catch {
    // premier run : 2 h en arrière, pas le stock 2026
  }
  return isoZ(Date.now() - FIRST_LOOKBACK_MS);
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

async function listPage(token, folderId, since, skip) {
  return owaGet(token, `/MailFolders/${folderId}/messages`, {
    $filter: `ReceivedDateTime ge ${since} and HasAttachments eq true`,
    $orderby: "ReceivedDateTime desc",
    $top: "50",
    $skip: String(skip),
    $select: "Id,Subject,From,HasAttachments,ReceivedDateTime,ConversationId",
  });
}

async function listAttachments(token, messageId) {
  const body = await owaGet(token, `/messages/${encodeURIComponent(messageId)}/attachments`, {
    $select: "Id,Name,ContentType,Size,IsInline",
  });
  return body.value || [];
}

async function downloadAttachment(token, messageId, attachmentId, dest) {
  const att = await owaGet(
    token,
    `/messages/${encodeURIComponent(messageId)}/attachments/${encodeURIComponent(attachmentId)}`,
  );
  if (!att.ContentBytes) throw new Error(`Pas de contenu : ${att.Name}`);
  await writeFile(dest, Buffer.from(att.ContentBytes, "base64"));
}

function fromAddr(msg) {
  return msg.From?.EmailAddress?.Address || "";
}

async function mapPool(items, limit, fn) {
  const out = [];
  for (let i = 0; i < items.length; i += limit) {
    const chunk = items.slice(i, i + limit);
    out.push(...(await Promise.all(chunk.map(fn))));
  }
  return out;
}

async function uniqueDestName(baseName, used) {
  let filename = sanitizeFilename(baseName);
  if (!filename.toLowerCase().endsWith(".pdf")) filename += ".pdf";
  let destName = filename;
  let n = 2;
  while (used.has(destName.toLowerCase()) || (await fileExists(join(OUT_DIR, destName)))) {
    destName = `${filename.replace(/\.pdf$/i, "")}-${n}.pdf`;
    n += 1;
  }
  used.add(destName.toLowerCase());
  return destName;
}

async function main() {
  const token = await requireOwaToken();
  const folderId = await requireFolderId("recrutement");
  const since = await readWatermarkSince();
  await mkdir(OUT_DIR, { recursive: true });

  const messages = [];
  let skip = 0;
  for (;;) {
    const page = await listPage(token, folderId, since, skip);
    const batch = page.value || [];
    messages.push(...batch);
    process.stdout.write(`\rMails depuis ${since} : ${messages.length}          `);
    if (batch.length < 50) break;
    skip += 50;
  }
  console.log("");

  const withPdf = [];
  const withoutPdf = [];
  await mapPool(messages, 6, async (msg) => {
    let atts = [];
    try {
      atts = await listAttachments(token, msg.Id);
    } catch {
      withoutPdf.push({ id: msg.Id, subject: msg.Subject, reason: "pj illisibles" });
      return;
    }
    const pdfs = atts.filter(isPdf).sort((a, b) => (b.Size || 0) - (a.Size || 0));
    if (!pdfs.length) {
      withoutPdf.push({ id: msg.Id, subject: msg.Subject, from: fromAddr(msg) });
      return;
    }
    withPdf.push({ msg, pdf: pdfs[0] });
  });

  console.log(`Avec PDF : ${withPdf.length} / ${messages.length}`);
  const items = [];
  const used = new Set();
  for (let i = 0; i < withPdf.length; i++) {
    const { msg, pdf } = withPdf[i];
    const destName = await uniqueDestName(pdf.Name, used);
    const dest = join(OUT_DIR, destName);
    try {
      await downloadAttachment(token, msg.Id, pdf.Id, dest);
      items.push({
        message_id: msg.Id,
        conversation_id: msg.ConversationId || "",
        subject: msg.Subject || "",
        from: fromAddr(msg),
        received: msg.ReceivedDateTime,
        filename: destName,
        original_filename: pdf.Name,
        attachment_id: pdf.Id,
        path: dest,
      });
      process.stdout.write(`\rPDF ${items.length}/${withPdf.length}  ${destName.slice(0, 50)}          `);
    } catch (err) {
      withoutPdf.push({ id: msg.Id, subject: msg.Subject, reason: String(err.message || err) });
    }
  }
  if (withPdf.length) console.log("");

  const job = {
    incremental: true,
    since,
    folder: "Inbox/Recrutement",
    listed: messages.length,
    with_pdf: items.length,
    without_pdf_count: withoutPdf.length,
    items,
    without_pdf_sample: withoutPdf.slice(0, 30),
  };
  await writeFile(JOB_PATH, JSON.stringify(job, null, 2), "utf8");
  console.log(`Job : ${JOB_PATH} (${items.length} PDF)`);

  const tracked = await trackCandidates(items);
  console.log(`Suivi vivier : ${tracked} candidat(s) surveillé(s) au total.`);
}

/**
 * Mémorise les candidats vus, pour que collect-vivier.mjs puisse détecter plus
 * tard une réponse dans le même fil de discussion. Cumulatif, borné dans le temps.
 */
async function trackCandidates(items) {
  let doc = { updated_at: null, candidates: [] };
  try {
    doc = JSON.parse(await readFile(TRACKING_PATH, "utf8"));
  } catch {
    // premier run
  }
  const byConversation = new Map(
    (doc.candidates || []).map((c) => [c.conversation_id || c.message_id, c]),
  );
  for (const item of items) {
    const key = item.conversation_id || item.message_id;
    if (!key || byConversation.has(key)) continue;
    byConversation.set(key, {
      conversation_id: item.conversation_id,
      message_id: item.message_id,
      attachment_id: item.attachment_id,
      subject: item.subject,
      from: item.from,
      received: item.received,
      filename: item.filename,
      in_vivier: false,
    });
  }
  const cutoff = Date.now() - TRACKING_RETENTION_MS;
  const candidates = [...byConversation.values()].filter((c) => {
    if (c.in_vivier) return true;
    const t = Date.parse(c.received || "");
    return Number.isNaN(t) || t >= cutoff;
  });
  await writeFile(
    TRACKING_PATH,
    JSON.stringify({ updated_at: new Date().toISOString(), candidates }, null, 2),
    "utf8",
  );
  return candidates.length;
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
