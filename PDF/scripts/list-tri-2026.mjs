/**
 * Liste Recrutement 2026, télécharge le plus gros PDF de chaque mail.
 */
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { requireFolderId } from "./lib/folders.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const OUT_DIR = join(ROOT, "data", "inbox-cvs");
const JOB_PATH = join(ROOT, "data", "inbox-cvs", "tri-2026-job.json");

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

async function listPage(token, folderId, skip) {
  return owaGet(token, `/MailFolders/${folderId}/messages`, {
    $filter:
      "ReceivedDateTime ge 2026-01-01T00:00:00Z and ReceivedDateTime lt 2027-01-01T00:00:00Z",
    $orderby: "ReceivedDateTime desc",
    $top: "50",
    $skip: String(skip),
    $select: "Id,Subject,From,HasAttachments,ReceivedDateTime",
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

async function main() {
  const token = await requireOwaToken();
  const folderId = await requireFolderId("recrutement");
  await mkdir(OUT_DIR, { recursive: true });

  const messages = [];
  let skip = 0;
  for (;;) {
    const page = await listPage(token, folderId, skip);
    const batch = page.value || [];
    messages.push(...batch);
    process.stdout.write(`\rMails 2026 listés : ${messages.length}`);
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
    let filename = sanitizeFilename(pdf.Name);
    if (!filename.toLowerCase().endsWith(".pdf")) filename += ".pdf";
    let destName = filename;
    let n = 2;
    while (used.has(destName.toLowerCase())) {
      destName = `${filename.replace(/\.pdf$/i, "")}-${n}.pdf`;
      n += 1;
    }
    used.add(destName.toLowerCase());
    const dest = join(OUT_DIR, destName);
    try {
      await downloadAttachment(token, msg.Id, pdf.Id, dest);
      items.push({
        message_id: msg.Id,
        subject: msg.Subject || "",
        from: fromAddr(msg),
        received: msg.ReceivedDateTime,
        filename: destName,
        original_filename: pdf.Name,
        path: dest,
      });
      process.stdout.write(`\rPDF ${items.length}/${withPdf.length}  ${destName.slice(0, 50)}          `);
    } catch (err) {
      withoutPdf.push({ id: msg.Id, subject: msg.Subject, reason: String(err.message || err) });
    }
  }
  console.log("");

  const job = {
    year: 2026,
    folder: "Inbox/Recrutement",
    listed: messages.length,
    with_pdf: items.length,
    without_pdf_count: withoutPdf.length,
    items,
    without_pdf_sample: withoutPdf.slice(0, 30),
  };
  await writeFile(JOB_PATH, JSON.stringify(job, null, 2), "utf8");
  console.log(`Job : ${JOB_PATH} (${items.length} PDF)`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
