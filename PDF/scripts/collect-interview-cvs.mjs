/**
 * Collecte les CV PDF du dossier Inbox/Recrutement pour les invitations visio 2026.
 * Utilise la session msoutlook-mcp (OWA), sans Azure.
 */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { requireFolderId } from "./lib/folders.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const OUT_DIR = join(ROOT, "data", "reference-cvs", "interview-invited");
const MANIFEST_PATH = join(ROOT, "data", "interview-invited-manifest.json");
const REPORT_PATH = join(ROOT, "data", "reports", "invitations-visio-2026.md");

function fold(value) {
  return String(value || "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

function nameFromSubject(subject) {
  const text = String(subject || "")
    .replace(/^\s*(?:re|tr|fw|fwd)\s*:\s*/gi, "")
    .replace(/\[externe\]\s*/gi, "")
    .trim();
  const match = text.match(/^candidature\s+karbone\s*[-–—]\s*(.+)$/i);
  if (!match) return null;
  const name = match[1].trim().replace(/^[-–—\s]+|[-–—\s]+$/g, "");
  if (!name || name.length < 3) return null;
  if (fold(name).includes("nouvelle candidature")) return null;
  return name;
}

function searchQueries(name, subject) {
  if (name) {
    const tokens = fold(name).split(" ").filter(Boolean);
    const last = tokens[tokens.length - 1] || "";
    const queries = [name];
    if (last.length >= 4 && last !== fold(name)) queries.push(last);
    return [...new Set(queries)];
  }
  const cleaned = String(subject || "").replace(/^\s*(?:re|tr|fw|fwd)\s*:\s*/gi, "").trim();
  return cleaned ? [cleaned.slice(0, 80)] : [];
}

function hasWord(haystack, word) {
  return new RegExp(`(?:^| )${word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?: |$)`).test(
    ` ${haystack} `,
  );
}

function pdfMatchesName(filename, name, message) {
  const fileFold = fold(filename);
  if (!fileFold || !name) return false;
  const tokens = fold(name).split(" ").filter((t) => t.length >= 2);
  if (!tokens.length) return false;
  const from = message?.From?.EmailAddress || {};
  const context = fold(
    `${filename} ${message?.Subject || ""} ${from.Name || ""} ${from.Address || ""}`,
  );
  const fileTokens = fileFold.split(" ").filter(Boolean);

  function inFile(token, { wholeWordOnly }) {
    if (hasWord(fileFold, token)) return true;
    if (wholeWordOnly) return false;
    return fileTokens.some(
      (ft) => ft !== token && ft.length >= token.length + 2 && (ft.endsWith(token) || ft.startsWith(token)),
    );
  }

  const first = tokens[0];
  if (!inFile(first, { wholeWordOnly: true }) && !hasWord(context, first)) return false;
  return tokens.every((token, i) => {
    if (inFile(token, { wholeWordOnly: i === 0 })) return true;
    if (i === 0) return false;
    return hasWord(context, token);
  });
}

function sanitizeFilename(name) {
  const cleaned = String(name || "cv")
    .replace(/[^\w\-àâäéèêëïîôùûüç.]+/gi, "_")
    .replace(/_+/g, "_")
    .replace(/^[._]+|[._]+$/g, "");
  return (cleaned || "cv").slice(0, 80);
}

async function owaGet(token, path, params) {
  let url = `${OWA}/me${path}`;
  if (params) {
    const qs = new URLSearchParams(params).toString();
    url += (url.includes("?") ? "&" : "?") + qs;
  }
  const res = await fetch(url, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  const text = await res.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    body = { raw: text.slice(0, 400) };
  }
  if (!res.ok) {
    const msg = body?.error?.message || text.slice(0, 200);
    throw new Error(`HTTP ${res.status} ${path}: ${msg}`);
  }
  return body;
}

async function searchFolder(token, folderId, query) {
  const body = await owaGet(token, `/MailFolders/${folderId}/messages`, {
    $search: `"${query.replace(/"/g, "")}"`,
    $top: "50",
    $select: "Id,Subject,From,HasAttachments,ReceivedDateTime,ConversationId",
  });
  return body.value || [];
}

async function listAttachments(token, messageId) {
  const encoded = encodeURIComponent(messageId);
  const body = await owaGet(token, `/messages/${encoded}/attachments`, {
    $select: "Id,Name,ContentType,Size,IsInline",
  });
  return body.value || [];
}

async function downloadAttachment(token, messageId, attachmentId, dest) {
  const att = await owaGet(
    token,
    `/messages/${encodeURIComponent(messageId)}/attachments/${encodeURIComponent(attachmentId)}`,
  );
  if (!att.ContentBytes) {
    throw new Error(`Pas de contenu téléchargeable pour ${att.Name}`);
  }
  await writeFile(dest, Buffer.from(att.ContentBytes, "base64"));
  return dest;
}

function isPdf(att) {
  const name = String(att.Name || "");
  const type = String(att.ContentType || "").toLowerCase();
  if (att.IsInline) return false;
  if (type.startsWith("image/")) return false;
  return type.includes("pdf") || name.toLowerCase().endsWith(".pdf");
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function findPdfForCandidate(token, folderIds, name, subject) {
  const queries = searchQueries(name, subject);
  const seen = new Set();
  const candidates = [];

  for (const folderId of folderIds) {
    for (const query of queries) {
      let messages = [];
      try {
        messages = await searchFolder(token, folderId, query);
      } catch (err) {
        console.error(`  recherche « ${query} »: ${err.message}`);
        continue;
      }
      await sleep(120);
      for (const msg of messages) {
        if (seen.has(msg.Id)) continue;
        seen.add(msg.Id);
        let atts = [];
        try {
          atts = await listAttachments(token, msg.Id);
        } catch {
          continue;
        }
        for (const att of atts) {
          if (!isPdf(att)) continue;
          if (!pdfMatchesName(att.Name, name, msg)) continue;
          candidates.push({
            messageId: msg.Id,
            attachmentId: att.Id,
            filename: att.Name,
            received: msg.ReceivedDateTime || "",
            subject: msg.Subject,
            from: msg.From?.EmailAddress?.Address || "",
          });
        }
      }
    }
  }

  candidates.sort((a, b) => String(a.received).localeCompare(String(b.received)));
  return candidates[0] || null;
}

function invitationLines(manifest) {
  const rows = [...(manifest.without_pdf || []), ...(manifest.items || [])];
  const byId = new Map();
  for (const row of rows) {
    if (row.sent_id && !byId.has(row.sent_id)) byId.set(row.sent_id, row);
  }
  return [...byId.values()].sort((a, b) => String(a.subject).localeCompare(String(b.subject), "fr"));
}

async function main() {
  const token = await requireOwaToken();
  const sourceId = await requireFolderId("recrutement");

  const kids = await owaGet(token, `/MailFolders/${sourceId}/childfolders`, {
    $top: "20",
    $select: "Id,DisplayName,TotalItemCount",
  });
  const folderIds = [sourceId, ...(kids.value || []).map((f) => f.Id)];
  console.log(
    "Dossiers Recrutement:",
    ["Recrutement", ...(kids.value || []).map((f) => f.DisplayName)].join(", "),
  );

  const manifest = JSON.parse(await readFile(MANIFEST_PATH, "utf8"));
  const invitations = invitationLines(manifest);
  await mkdir(OUT_DIR, { recursive: true });

  const items = [];
  const withoutPdf = [];
  const usedFiles = new Set();

  for (let i = 0; i < invitations.length; i++) {
    const row = invitations[i];
    const name = nameFromSubject(row.subject);
    process.stdout.write(`[${i + 1}/${invitations.length}] ${row.subject}\n`);
    const hit = await findPdfForCandidate(token, folderIds, name, row.subject);
    if (!hit) {
      withoutPdf.push({
        sent_id: row.sent_id,
        subject: row.subject,
        reason: "Aucun PDF correspondant dans Inbox/Recrutement",
      });
      continue;
    }
    let filename = sanitizeFilename(hit.filename);
    if (!filename.toLowerCase().endsWith(".pdf")) filename += ".pdf";
    let destName = filename;
    let n = 2;
    while (usedFiles.has(destName.toLowerCase())) {
      destName = `${filename.replace(/\.pdf$/i, "")}-${n}.pdf`;
      n += 1;
    }
    usedFiles.add(destName.toLowerCase());
    const dest = join(OUT_DIR, destName);
    await downloadAttachment(token, hit.messageId, hit.attachmentId, dest);
    items.push({
      sent_id: row.sent_id,
      inbound_id: hit.messageId,
      subject: row.subject,
      candidate: name,
      filename: destName,
      original_filename: hit.filename,
      path: dest,
      source_folder: "Inbox/Recrutement",
      inbound_from: hit.from,
      inbound_subject: hit.subject,
    });
    console.log(`  → ${destName} (${hit.from})`);
    await sleep(80);
  }

  const out = {
    year: 2026,
    source_folder: "Inbox/Recrutement",
    source_folder_id: sourceId,
    updated_at: new Date().toISOString(),
    items,
    without_pdf: withoutPdf,
  };
  await writeFile(MANIFEST_PATH, JSON.stringify(out, null, 2), "utf8");

  const lines = [
    "# Invitations visio 2026",
    "",
    `- Fils uniques : **${invitations.length}**`,
    `- PDF téléchargés depuis Inbox/Recrutement : **${items.length}**`,
    `- Sans PDF trouvé : **${withoutPdf.length}**`,
    "",
    "Les mails d’invitation (éléments envoyés) n’ont pas de CV. Les PDF viennent du **mail initial** dans le dossier Outlook **Boîte de réception / Recrutement** (souvent JobTeaser).",
    "",
    "## Candidats avec CV",
    "",
    ...items.map((it) => `- ${it.subject} → \`${it.filename}\``),
    "",
    "## Sans PDF",
    "",
    ...(withoutPdf.length ? withoutPdf.map((it) => `- ${it.subject}`) : ["- —"]),
    "",
  ];
  await writeFile(REPORT_PATH, lines.join("\n"), "utf8");
  console.log(`\nOK ${items.length} PDF, ${withoutPdf.length} sans PDF.`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
