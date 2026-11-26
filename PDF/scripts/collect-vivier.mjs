/**
 * Alimente le vivier uniquement quand vous répondez à un candidat.
 *
 * Signal unique : un message dans vos éléments envoyés partage le ConversationId
 * du mail de candidature suivi par le tri. Classer quelqu'un dans « A contacter »
 * ne suffit pas : il faut avoir envoyé une réponse dans le fil.
 *
 * Le CV est téléchargé dans data/reference-cvs/vivier/. Idempotent.
 *
 *   node scripts/collect-vivier.mjs
 *   node scripts/collect-vivier.mjs --since=2026-01-01T00:00:00Z
 *   node scripts/collect-vivier.mjs --dry-run
 */
import { mkdir, readFile, writeFile, access } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const OUT_DIR = join(ROOT, "data", "reference-cvs", "vivier");
const TRACKING_PATH = join(ROOT, "data", "vivier-tracking.json");
const WATERMARK_PATH = join(ROOT, "data", "reports", "vivier-watermark.json");
const FIRST_LOOKBACK_MS = 90 * 24 * 60 * 60 * 1000;
const OVERLAP_MS = 60 * 60 * 1000;

const DRY_RUN = process.argv.includes("--dry-run");

function isoZ(value) {
  return new Date(value).toISOString().replace(/\.\d{3}Z$/, "Z");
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

async function owaFetch(token, path, { method = "GET", params, body } = {}) {
  let url = `${OWA}/me${path}`;
  if (params) url += (url.includes("?") ? "&" : "?") + new URLSearchParams(params).toString();
  const res = await fetch(url, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const text = await res.text();
  let payload;
  try {
    payload = JSON.parse(text);
  } catch {
    payload = { raw: text.slice(0, 300) };
  }
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} ${path}: ${payload?.error?.message || text.slice(0, 180)}`);
  }
  return payload;
}

async function readSince() {
  const arg = process.argv.find((a) => a.startsWith("--since="));
  if (arg) return isoZ(arg.slice("--since=".length));
  try {
    const doc = JSON.parse(await readFile(WATERMARK_PATH, "utf8"));
    if (doc.last_success) return isoZ(Date.parse(doc.last_success) - OVERLAP_MS);
  } catch {
    // premier run : on regarde 90 jours en arrière
  }
  return isoZ(Date.now() - FIRST_LOOKBACK_MS);
}

/** ConversationId des messages envoyés depuis `since`. */
async function sentConversationIds(token, since) {
  const ids = new Set();
  let skip = 0;
  for (;;) {
    const page = await owaFetch(token, "/MailFolders/SentItems/messages", {
      params: {
        $filter: `SentDateTime ge ${since}`,
        $orderby: "SentDateTime desc",
        $top: "100",
        $skip: String(skip),
        $select: "Id,ConversationId,SentDateTime,ToRecipients",
      },
    });
    const batch = page.value || [];
    for (const msg of batch) {
      if (msg.ConversationId) ids.add(msg.ConversationId);
    }
    process.stdout.write(`\rMessages envoyés analysés : ${skip + batch.length}   `);
    if (batch.length < 100) break;
    skip += 100;
  }
  console.log("");
  return ids;
}

async function downloadPdf(token, messageId, used) {
  const body = await owaFetch(token, `/messages/${encodeURIComponent(messageId)}/attachments`, {
    params: { $select: "Id,Name,ContentType,Size,IsInline" },
  });
  const pdfs = (body.value || []).filter(isPdf).sort((a, b) => (b.Size || 0) - (a.Size || 0));
  if (!pdfs.length) return null;
  const pdf = pdfs[0];

  let filename = sanitizeFilename(pdf.Name);
  if (!filename.toLowerCase().endsWith(".pdf")) filename += ".pdf";
  let destName = filename;
  let n = 2;
  while (used.has(destName.toLowerCase()) || (await fileExists(join(OUT_DIR, destName)))) {
    destName = `${filename.replace(/\.pdf$/i, "")}-${n}.pdf`;
    n += 1;
  }
  used.add(destName.toLowerCase());

  const full = await owaFetch(
    token,
    `/messages/${encodeURIComponent(messageId)}/attachments/${encodeURIComponent(pdf.Id)}`,
  );
  if (!full.ContentBytes) return null;
  const dest = join(OUT_DIR, destName);
  await writeFile(dest, Buffer.from(full.ContentBytes, "base64"));
  return { filename: destName, path: dest };
}

async function main() {
  const token = await requireOwaToken();

  let doc = { candidates: [] };
  try {
    doc = JSON.parse(await readFile(TRACKING_PATH, "utf8"));
  } catch {
    console.log("Aucun suivi de candidats pour l'instant (data/vivier-tracking.json).");
  }
  const candidates = doc.candidates || [];
  const pending = candidates.filter((c) => !c.in_vivier);

  const since = await readSince();
  console.log(`Réponses envoyées depuis ${since}`);
  const sentIds = await sentConversationIds(token, since);

  const replied = pending.filter(
    (c) => c.conversation_id && sentIds.has(c.conversation_id),
  );

  console.log(`Candidats suivis : ${candidates.length}`);
  console.log(`Réponse détectée : ${replied.length}`);

  if (!replied.length) {
    console.log("\nRien de nouveau dans le vivier.");
    console.log("(Classer un candidat dans « A contacter » ne suffit pas : il faut lui avoir répondu.)");
    await saveWatermark();
    return;
  }
  if (DRY_RUN) {
    console.log("\n--dry-run : aucun téléchargement.");
    for (const c of replied) console.log(`  - ${c.subject}`);
    return;
  }

  await mkdir(OUT_DIR, { recursive: true });
  const used = new Set();
  let added = 0;
  let noPdf = 0;

  for (const candidate of replied) {
    let saved = null;
    try {
      saved = await downloadPdf(token, candidate.message_id, used);
    } catch (err) {
      console.log(`  ! ${candidate.subject} : ${err.message}`);
    }
    if (!saved) {
      noPdf += 1;
      continue;
    }
    candidate.in_vivier = true;
    candidate.vivier_added_at = new Date().toISOString();
    candidate.vivier_file = saved.filename;
    added += 1;
    console.log(`  + ${saved.filename}`);
  }

  await writeFile(
    TRACKING_PATH,
    JSON.stringify({ updated_at: new Date().toISOString(), candidates }, null, 2),
    "utf8",
  );
  await saveWatermark();

  console.log(`\n${added} CV ajouté(s) au vivier${noPdf ? `, ${noPdf} sans PDF exploitable` : ""}.`);
  if (added) {
    console.log("Mettez à jour les critères avec : python -m src.agent learn");
  }
}

async function saveWatermark() {
  await mkdir(dirname(WATERMARK_PATH), { recursive: true });
  await writeFile(
    WATERMARK_PATH,
    JSON.stringify({ last_success: new Date().toISOString() }, null, 2),
    "utf8",
  );
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
