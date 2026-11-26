/**
 * Recole les mails A contacter hors du lot scoré (IDs OWA / job différents),
 * retrouve le PDF local, écrit un mini-job pour rescoring.
 */
import { readdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { getOwaToken } from "./lib/owa-auth.mjs";
import { readFolderIds } from "./lib/folders.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const OWA = "https://outlook.office.com/api/v2.0";
const FOLDERS = await readFolderIds();
const moves = JSON.parse(
  await (await import("node:fs/promises")).readFile(join(ROOT, "data/reports/tri-recrutement-2026-moves.json"), "utf8"),
);
const job = JSON.parse(
  await (await import("node:fs/promises")).readFile(join(ROOT, "data/inbox-cvs/tri-2026-job.json"), "utf8"),
);
const OUT_DIR = join(ROOT, "data", "inbox-cvs");
const ORPHAN_JOB = join(ROOT, "data", "inbox-cvs", "tri-2026-orphan-job.json");

function sanitizeFilename(name) {
  const cleaned = String(name || "cv")
    .replace(/[^\w\-àâäéèêëïîôùûüç.]+/gi, "_")
    .replace(/_+/g, "_")
    .replace(/^[._]+|[._]+$/g, "");
  return (cleaned || "cv").slice(0, 70);
}
function keyOf(received, from, subject) {
  const rec = String(received || "").replace(/\.\d+Z$/, "Z");
  return `${rec}|${String(from || "").toLowerCase()}|${String(subject || "")}`;
}
function isPdf(att) {
  const name = String(att.Name || "");
  const type = String(att.ContentType || "").toLowerCase();
  if (att.IsInline) return false;
  if (type.startsWith("image/")) return false;
  return type.includes("pdf") || name.toLowerCase().endsWith(".pdf");
}

const token = await getOwaToken();
const files = new Set((await readdir(OUT_DIR)).filter((f) => f.toLowerCase().endsWith(".pdf")));
const jobById = new Map((job.items || []).map((i) => [i.message_id, i]));
const scoreKeys = new Set();
for (const row of moves.rows || []) {
  const j = jobById.get(row.message_id) || {};
  scoreKeys.add(keyOf(j.received || "", row.from || j.from, row.subject));
}

const live = [];
let skip = 0;
for (;;) {
  const url = `${OWA}/me/MailFolders/${FOLDERS.contact}/messages?$top=50&$skip=${skip}&$select=Id,Subject,From,ReceivedDateTime&$orderby=ReceivedDateTime desc`;
  const res = await fetch(url, { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } });
  const body = await res.json();
  const batch = body.value || [];
  live.push(...batch);
  if (batch.length < 50) break;
  skip += 50;
}

const orphans = [];
for (const msg of live) {
  const from = msg.From?.EmailAddress?.Address || "";
  const k = keyOf(msg.ReceivedDateTime, from, msg.Subject || "");
  if (scoreKeys.has(k)) continue;
  orphans.push(msg);
}
console.log(`A contacter : ${live.length}  déjà scorés : ${live.length - orphans.length}  orphelins : ${orphans.length}`);

const items = [];
let done = 0;
for (let i = 0; i < orphans.length; i += 4) {
  const chunk = orphans.slice(i, i + 4);
  await Promise.all(
    chunk.map(async (msg) => {
      const attUrl = `${OWA}/me/messages/${encodeURIComponent(msg.Id)}/attachments?$select=Id,Name,ContentType,Size,IsInline`;
      const res = await fetch(attUrl, { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } });
      const body = await res.json();
      const pdfs = (body.value || []).filter(isPdf).sort((a, b) => (b.Size || 0) - (a.Size || 0));
      if (!pdfs.length) return;
      let filename = sanitizeFilename(pdfs[0].Name);
      if (!filename.toLowerCase().endsWith(".pdf")) filename += ".pdf";
      let destName = filename;
      if (!files.has(destName)) {
        const stem = filename.replace(/\.pdf$/i, "");
        const hit = [...files].find((f) => f.startsWith(stem));
        if (hit) destName = hit;
        else return;
      }
      items.push({
        message_id: msg.Id,
        subject: msg.Subject || "",
        from: msg.From?.EmailAddress?.Address || "",
        received: msg.ReceivedDateTime,
        filename: destName,
        original_filename: pdfs[0].Name,
        path: join(OUT_DIR, destName),
      });
    }),
  );
  done += chunk.length;
  if (done % 50 === 0 || done >= orphans.length) {
    process.stdout.write(`\rPJ ${done}/${orphans.length}  match PDF ${items.length}          `);
  }
}
console.log("");
await writeFile(ORPHAN_JOB, JSON.stringify({ items, with_pdf: items.length, listed: orphans.length }, null, 2), "utf8");
console.log(`Job orphelins : ${ORPHAN_JOB} (${items.length} PDF)`);
