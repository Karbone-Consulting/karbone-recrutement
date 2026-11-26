/**
 * Relocalise un mail suivi après un déplacement de dossier Outlook
 * (l'ItemId change, l'ancien ID répond 404).
 */
import { owaFetch } from "./reply-detect.mjs";

function isPdf(att) {
  const name = String(att.Name || "");
  const type = String(att.ContentType || "").toLowerCase();
  if (att.IsInline) return false;
  if (type.startsWith("image/")) return false;
  return type.includes("pdf") || name.toLowerCase().endsWith(".pdf");
}

export function sanitizeFilename(name) {
  const cleaned = String(name || "cv")
    .replace(/[^\w\-àâäéèêëïîôùûüç.]+/gi, "_")
    .replace(/_+/g, "_")
    .replace(/^[._]+|[._]+$/g, "");
  return (cleaned || "cv").slice(0, 70);
}

export function isOutlookMissingError(err) {
  const msg = String(err?.message || err || "");
  return /HTTP 404\b|not found in the store|ErrorItemNotFound/i.test(msg);
}

export function needsOutlookRelocation(candidate) {
  if (!candidate?.conversation_id) return false;
  if (candidate.boond_id && candidate.boond_pushed_at) return false;
  return isOutlookMissingError(candidate.boond_error);
}

export function applyMessageToCandidate(candidate, { msg, folder, pdf } = {}) {
  if (msg?.Id) candidate.message_id = msg.Id;
  if (msg?.ConversationId) candidate.conversation_id = msg.ConversationId;
  if (folder?.key) {
    candidate.folder_key = folder.key;
    candidate.folder_path = folder.path || candidate.folder_path;
  }
  if (pdf?.Id) {
    candidate.attachment_id = pdf.Id;
    const name = String(pdf.Name || candidate.filename || "cv");
    const base = sanitizeFilename(name);
    candidate.filename = base.toLowerCase().endsWith(".pdf") ? base : `${base}.pdf`;
  }
  return candidate;
}

export async function listPdfAttachments(token, messageId) {
  const body = await owaFetch(token, `/messages/${encodeURIComponent(messageId)}/attachments`, {
    params: { $select: "Id,Name,ContentType,Size,IsInline" },
  });
  return (body.value || []).filter(isPdf).sort((a, b) => (b.Size || 0) - (a.Size || 0));
}

async function messagesInFolderByConversation(token, folderId, conversationId) {
  const page = await owaFetch(token, `/MailFolders/${folderId}/messages`, {
    params: {
      $filter: `ConversationId eq '${String(conversationId).replace(/'/g, "''")}'`,
      $top: "10",
      $select: "Id,Subject,From,ReceivedDateTime,ConversationId,HasAttachments",
    },
  });
  return page.value || [];
}

/**
 * Retrouve le mail dans Recrutement / A contacter / … et met à jour
 * message_id + attachment_id. Retourne true si un message a été trouvé.
 */
export async function relocateCandidateMessage(token, candidate, folders) {
  const conversationId = candidate?.conversation_id;
  if (!token || !conversationId || !folders?.length) return false;

  let fallback = null;
  for (const folder of folders) {
    let msgs = [];
    try {
      msgs = await messagesInFolderByConversation(token, folder.id, conversationId);
    } catch {
      continue;
    }
    for (const msg of msgs) {
      let pdf = null;
      try {
        pdf = (await listPdfAttachments(token, msg.Id))[0] || null;
      } catch (err) {
        if (isOutlookMissingError(err)) continue;
      }
      if (pdf) {
        applyMessageToCandidate(candidate, { msg, folder, pdf });
        return true;
      }
      if (!fallback) fallback = { msg, folder };
    }
  }
  if (fallback) {
    applyMessageToCandidate(candidate, fallback);
    return true;
  }
  return false;
}
