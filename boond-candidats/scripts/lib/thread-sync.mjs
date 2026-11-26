/**
 * Liste et normalise les messages d'un fil Outlook (ConversationId),
 * hors JobTeaser, pour sync vers une Note Boond.
 *
 * Scanne Inbox + SentItems + dossiers configurés (recrutement, contact, …).
 */
import { readFolders, folderId } from "./folders.mjs";
import { owaFetch } from "./reply-detect.mjs";

export function isJobteaserAddress(addr = "") {
  return String(addr).toLowerCase().includes("jobteaser");
}

export function isJobteaserMessage(msg) {
  const from = msg.from || msg.From?.EmailAddress?.Address || "";
  const subject = msg.subject || msg.Subject || "";
  // Uniquement l'émetteur / le mot « jobteaser » : une réponse candidat
  // sur l'objet JobTeaser (« Re: Vous avez une nouvelle candidature… »)
  // ne doit pas être écartée.
  return (
    isJobteaserAddress(from) || String(subject).toLowerCase().includes("jobteaser")
  );
}

const CALENDAR_SUBJECT_RE =
  /^\s*(accepted|accepté|declined|refus[ée]e?|tentative|tentatif|canceled|cancelled|annul[ée]e?|updated|mis à jour)\s*:/i;

function plainText(value) {
  return String(value || "")
    .replace(/\u00a0/g, " ")
    .replace(/\u202f/g, " ");
}

function isMostlyTeamsInvite(body) {
  const raw = plainText(body);
  if (!/microsoft teams meeting|r[ée]union microsoft teams/i.test(raw)) return false;
  const stripped = raw
    .replace(/microsoft teams meeting|r[ée]union microsoft teams/gi, " ")
    .replace(/https?:\/\/\S+/g, " ")
    .replace(/_+/g, " ")
    .replace(/\d[\d\s]{8,}/g, " ")
    .replace(
      /join\s*:|rejoindre\s*:|meeting id|num[ée]ro de r[ée]union|passcode|code secret|besoin d'aide|options de r[ée]union|system reference|r[ée]f[ée]rence syst[èe]me|for organizers|pour les organisateurs/gi,
      " ",
    )
    .replace(/\s+/g, " ")
    .trim();
  return stripped.length < 80;
}

function isHeaderOnlyForward(subject, body) {
  if (!/^(?:tr|fw|fwd)\s*:/i.test(String(subject || "").replace(/\u00a0/g, " ").trim())) {
    return false;
  }
  const blob = plainText(body).replace(/\s+/g, " ").trim().toLowerCase();
  if (/\b(bonjour|bonsoir|hello|merci|cordialement)\b/.test(blob)) return false;
  return true;
}

/** Invitations Teams, transferts d'agenda, Accepté/Refusé — pas un échange mail. */
function isMeetingNotification(msg) {
  const subject = plainText(msg?.subject || msg?.Subject || "");
  const body = plainText(msg?.body || msg?.body_preview || msg?.BodyPreview || "");
  const blob = `${subject} ${body}`.toLowerCase();
  if (CALENDAR_SUBJECT_RE.test(subject)) return true;
  if (blob.includes("rendez-vous d'origine") || blob.includes("rendez-vous d’origine")) {
    return true;
  }
  if (
    blob.includes("organisateur:") &&
    (blob.includes("oui, je serai présent") || blob.includes("yes, i will attend"))
  ) {
    return true;
  }
  if (isMostlyTeamsInvite(body)) return true;
  if (isHeaderOnlyForward(subject, body)) return true;
  return false;
}

export function fromAddr(msg) {
  return (
    msg.From?.EmailAddress?.Address ||
    msg.Sender?.EmailAddress?.Address ||
    msg.from ||
    ""
  );
}

function stripHtml(html) {
  return String(html || "")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/\s+/g, " ")
    .trim();
}

async function listFolderByConversation(token, folderPath, conversationId, { top = 50 } = {}) {
  // Essai filtre ConversationId (rapide), sinon scan paginé borné.
  try {
    const filtered = await owaFetch(token, folderPath, {
      params: {
        $filter: `ConversationId eq '${conversationId.replace(/'/g, "''")}'`,
        $orderby: "ReceivedDateTime asc",
        $top: "100",
        $select: "Id,Subject,From,Sender,ReceivedDateTime,SentDateTime,ConversationId,BodyPreview",
      },
    });
    if (Array.isArray(filtered.value)) return filtered.value;
  } catch (err) {
    const msg = String(err?.message || err);
    // Ne pas basculer en scan massif sur rate-limit / erreurs serveur.
    if (/HTTP 429|MailboxConcurrency|HTTP 5\d\d/.test(msg)) throw err;
    // sinon fallback scan
  }

  const out = [];
  let skip = 0;
  for (;;) {
    const page = await owaFetch(token, folderPath, {
      params: {
        $orderby: "ReceivedDateTime desc",
        $top: String(top),
        $skip: String(skip),
        $select: "Id,Subject,From,Sender,ReceivedDateTime,SentDateTime,ConversationId,BodyPreview",
      },
    });
    const batch = page.value || [];
    for (const msg of batch) {
      if (msg.ConversationId === conversationId) out.push(msg);
    }
    if (batch.length < top) break;
    skip += top;
    if (skip >= 500) break;
  }
  return out;
}

async function configuredFolderPaths() {
  try {
    const folders = await readFolders();
    // Priorité : recrutement (là où atterrissent les réponses).
    // Les autres dossiers restent utiles si un mail a été classé ailleurs.
    const preferred = ["recrutement", "contact", "vivier", "revoir", "rejeter"];
    const keys = [
      ...preferred.filter((k) => folders[k]),
      ...Object.keys(folders).filter((k) => !preferred.includes(k)),
    ];
    return keys
      .map((key) => {
        const id = folderId(folders[key]);
        return id
          ? { key, path: `/MailFolders/${encodeURIComponent(id)}/messages` }
          : null;
      })
      .filter(Boolean);
  } catch {
    return [];
  }
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

/**
 * Charge Inbox + SentItems + dossiers config pour un ConversationId,
 * normalise direction/body.
 * @returns {Promise<object[]>}
 */
async function listConversationMessages(token, conversationId, { meEmail } = {}) {
  if (!conversationId) return [];

  const extra = await configuredFolderPaths();
  const folderJobs = [
    { key: "inbox", path: "/MailFolders/Inbox/messages", role: "inbox" },
    { key: "sent", path: "/MailFolders/SentItems/messages", role: "sent" },
    ...extra.map((f) => ({
      key: f.key,
      path: f.path,
      role: f.key === "sent" ? "sent" : "inbox",
    })),
  ];

  // Séquentiel : Outlook limite la concurrence mailbox (~4).
  const pages = [];
  for (const f of folderJobs) {
    let attempt = 0;
    for (;;) {
      try {
        const msgs = await listFolderByConversation(token, f.path, conversationId);
        pages.push(msgs.map((msg) => ({ raw: msg, folder: f.role, folderKey: f.key })));
        break;
      } catch (err) {
        attempt += 1;
        const msg = String(err?.message || err);
        if (/HTTP 429|MailboxConcurrency/.test(msg) && attempt < 4) {
          await sleep(1500 * attempt);
          continue;
        }
        // Dossier inaccessible : on continue avec les autres.
        // stdout (pas stderr) : PowerShell Stop transforme stderr natif en erreur fatale.
        console.log(`thread-sync: skip ${f.key}: ${msg}`);
        pages.push([]);
        break;
      }
    }
    await sleep(200);
  }

  const byId = new Map();
  for (const batch of pages) {
    for (const item of batch) {
      // SentItems gagne si le même Id apparaît ailleurs.
      const prev = byId.get(item.raw.Id);
      if (!prev || item.folder === "sent") byId.set(item.raw.Id, item);
    }
  }

  const me = String(meEmail || "").toLowerCase();
  const normalized = [];

  for (const { raw, folder } of byId.values()) {
    if (isJobteaserMessage({ from: fromAddr(raw), subject: raw.Subject })) continue;

    let body = raw.BodyPreview || "";
    try {
      const full = await owaFetch(token, `/messages/${encodeURIComponent(raw.Id)}`, {
        params: { $select: "Id,Body,BodyPreview,UniqueBody" },
      });
      const html =
        full.UniqueBody?.Content ||
        full.Body?.Content ||
        full.BodyPreview ||
        "";
      body = stripHtml(html) || body;
    } catch {
      // preview only
    }

    const from = fromAddr(raw);
    const isSent = folder === "sent" || (me && from.toLowerCase() === me);
    const datetime = isSent
      ? raw.SentDateTime || raw.ReceivedDateTime
      : raw.ReceivedDateTime || raw.SentDateTime;

    normalized.push({
      id: raw.Id,
      message_id: raw.Id,
      conversation_id: raw.ConversationId,
      subject: raw.Subject || "",
      from,
      datetime,
      direction: isSent ? "outbound" : "inbound",
      body,
      body_preview: raw.BodyPreview || "",
    });
    await sleep(100);
  }

  normalized.sort((a, b) => String(a.datetime || "").localeCompare(String(b.datetime || "")));
  return normalized;
}

/** Index du 1er inbound réel (hors JobTeaser déjà filtré, hors notifs agenda). */
export function firstInboundIndex(messages) {
  return messages.findIndex(
    (m) => m.direction === "inbound" && !isMeetingNotification(m),
  );
}

function karboneSubjectHint(candidate) {
  const file = String(candidate?.filename || "")
    .replace(/\.pdf$/i, "")
    .trim();
  const parts = file.split(/[_\s]+/).filter(Boolean);
  if (parts.length >= 2) return `Candidature Karbone - ${parts[0]} ${parts[1]}`;
  return null;
}

function fromMatchesEmail(msg, email) {
  const from = String(
    msg.from || msg.From?.EmailAddress?.Address || msg.Sender?.EmailAddress?.Address || "",
  ).toLowerCase();
  return Boolean(email && from === email);
}

/**
 * Le tracking pointe souvent le fil JobTeaser, alors que la prise de contact
 * « Candidature Karbone - NOM » est un autre ConversationId. On fusionne.
 */
export async function discoverConversationIds(token, candidate) {
  const ids = new Set(
    [candidate?.conversation_id, ...(candidate?.thread_conversation_ids || [])]
      .filter(Boolean)
      // Stub agenda (pas un ConversationId Outlook)
      .filter((id) => !String(id).startsWith("event:")),
  );
  const email = String(candidate?.candidate_email || "")
    .trim()
    .toLowerCase();
  const queries = [];
  if (email) queries.push(email);
  const hint = karboneSubjectHint(candidate);
  if (hint) queries.push(hint);

  for (const query of queries) {
    try {
      const page = await owaFetch(token, "/messages", {
        params: {
          $search: `"${String(query).replace(/"/g, "")}"`,
          $top: "30",
          $select: "Id,Subject,From,Sender,ConversationId,ReceivedDateTime",
        },
      });
      for (const m of page.value || []) {
        if (!m.ConversationId) continue;
        const sub = String(m.Subject || "");
        const related =
          fromMatchesEmail(m, email) || /candidature\s+karbone/i.test(sub);
        if (related) ids.add(m.ConversationId);
      }
    } catch (err) {
      // stdout (pas stderr) : PowerShell Stop transforme stderr natif en erreur fatale.
      console.log(`thread-sync: search « ${query} »: ${err.message || err}`);
    }
    await sleep(200);
  }
  return [...ids].slice(0, 6);
}

export async function listMergedConversationMessages(token, conversationIds, { meEmail } = {}) {
  const unique = [...new Set((conversationIds || []).filter(Boolean))];
  const byId = new Map();
  for (const cid of unique) {
    const msgs = await listConversationMessages(token, cid, { meEmail });
    for (const m of msgs) byId.set(m.id || m.message_id, m);
    await sleep(250);
  }
  return [...byId.values()].sort((a, b) =>
    String(a.datetime || "").localeCompare(String(b.datetime || "")),
  );
}
