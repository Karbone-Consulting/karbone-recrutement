/**
 * Détection d'entretiens Teams dans l'agenda Outlook,
 * matching avec les candidats de tracking.json.
 */
import { readFolders, folderId } from "./folders.mjs";
import { isoZ, owaFetch } from "./reply-detect.mjs";
import { fromAddr, isJobteaserAddress, isJobteaserMessage } from "./thread-sync.mjs";

const DAY_MS = 24 * 60 * 60 * 1000;
const LOOKBACK_DAYS = 7;
const LOOKAHEAD_DAYS = 60;
const INTERNAL_DOMAINS = [
  "karbone.eu",
  "jobteaser.com",
  "externe.bnpparibas.com",
  "ca-cib.com",
];

function normalizeSubject(s = "") {
  return String(s)
    .toLowerCase()
    .replace(/^(re|tr|fw|fwd)\s*:\s*/gi, "")
    .replace(/\s+/g, " ")
    .trim();
}

function normalizeEmail(addr = "") {
  return String(addr || "")
    .trim()
    .toLowerCase();
}

function isInternalEmail(addr) {
  const e = normalizeEmail(addr);
  if (!e) return true;
  if (isJobteaserAddress(e)) return true;
  if (e.includes("-prestataire@")) return true;
  return INTERNAL_DOMAINS.some((d) => e.endsWith(`@${d}`));
}

function eventStartIso(ev) {
  const start = ev?.Start;
  if (!start) return null;
  if (typeof start === "string") return start;
  const dt = start.DateTime || start.dateTime;
  if (!dt) return null;
  const raw = String(dt);
  const ms = Date.parse(raw.includes("T") ? raw : raw.replace(" ", "T"));
  if (!Number.isNaN(ms)) return new Date(ms).toISOString();
  return raw;
}

/** Format Boond startDate (ex. 2026-09-01T13:00:00+0200). */
function toBoondStartDate(ev) {
  const start = ev?.Start;
  if (!start) return null;
  if (typeof start === "string") {
    const d = new Date(start);
    if (Number.isNaN(d.getTime())) return start;
    return formatBoondOffset(d);
  }
  const dt = String(start.DateTime || start.dateTime || "");
  const tz = String(start.TimeZone || start.timeZone || "UTC");
  if (!dt) return null;

  let d;
  const cleaned = dt.replace(/\.\d+$/, "").replace(" ", "T");
  if (/^[Uu][Tt][Cc]$/.test(tz) || tz === "GMT") {
    const withZ = /Z$/i.test(cleaned) ? cleaned : `${cleaned}Z`;
    d = new Date(withZ);
  } else if (/[+-]\d{2}:?\d{2}$/.test(cleaned) || /Z$/i.test(cleaned)) {
    d = new Date(cleaned);
  } else {
    // Wall time in named zone — best effort via local parse
    d = new Date(cleaned);
  }
  if (Number.isNaN(d.getTime())) {
    const base = cleaned.length >= 19 ? cleaned.slice(0, 19) : cleaned;
    return `${base}+0200`;
  }
  return formatBoondOffset(d);
}

function formatBoondOffset(d) {
  const pad = (n) => String(n).padStart(2, "0");
  const y = d.getFullYear();
  const m = pad(d.getMonth() + 1);
  const day = pad(d.getDate());
  const h = pad(d.getHours());
  const min = pad(d.getMinutes());
  const s = pad(d.getSeconds());
  const offsetMin = -d.getTimezoneOffset();
  const sign = offsetMin >= 0 ? "+" : "-";
  const oh = pad(Math.floor(Math.abs(offsetMin) / 60));
  const om = pad(Math.abs(offsetMin) % 60);
  return `${y}-${m}-${day}T${h}:${min}:${s}${sign}${oh}${om}`;
}

function isTeamsInterviewEvent(ev) {
  if (!ev || ev.IsCancelled) return false;
  const type = String(ev.Type || "SingleInstance");
  if (type === "SeriesMaster") return false;

  const subject = String(ev.Subject || "");
  // Invitations entretien Karbone : sujet type « Candidature Karbone - NOM »
  if (!/candidature\s+karbone/i.test(subject)) return false;

  const location = String(ev.Location?.DisplayName || ev.Location || "");
  const body = String(ev.BodyPreview || "");
  const online =
    ev.IsOnlineMeeting === true ||
    Boolean(ev.OnlineMeetingUrl) ||
    /teams\.microsoft\.com|réunion microsoft teams|reunion microsoft teams|microsoft teams meeting/i.test(
      `${location} ${body}`,
    );
  if (!online) return false;

  const attendees = Array.isArray(ev.Attendees) ? ev.Attendees : [];
  const external = attendees
    .map((a) => normalizeEmail(a.EmailAddress?.Address || ""))
    .filter((e) => e && !isInternalEmail(e));
  return external.length > 0;
}

function eventExternalEmails(ev) {
  const attendees = Array.isArray(ev.Attendees) ? ev.Attendees : [];
  return [
    ...new Set(
      attendees
        .map((a) => normalizeEmail(a.EmailAddress?.Address || ""))
        .filter((e) => e && !isInternalEmail(e)),
    ),
  ];
}

function teamsJoinUrl(ev) {
  if (ev.OnlineMeetingUrl) return ev.OnlineMeetingUrl;
  const body = String(ev.BodyPreview || "");
  const m = body.match(/https:\/\/teams\.microsoft\.com\/[^\s<>"]+/i);
  return m ? m[0] : null;
}

/**
 * Liste les événements agenda (J-7 → J+60), filtrés entretien Teams.
 */
async function listUpcomingInterviewEvents(token, { eventId } = {}) {
  if (eventId) {
    const ev = await owaFetch(token, `/events/${encodeURIComponent(eventId)}`, {
      params: {
        $select:
          "Id,Subject,BodyPreview,Start,End,Location,Organizer,Attendees,IsAllDay,IsCancelled,IsOnlineMeeting,OnlineMeetingUrl,Type,WebLink",
      },
    });
    return isTeamsInterviewEvent(ev) ? [ev] : [];
  }

  const start = isoZ(Date.now() - LOOKBACK_DAYS * DAY_MS);
  const end = isoZ(Date.now() + LOOKAHEAD_DAYS * DAY_MS);
  const page = await owaFetch(token, "/calendarview", {
    params: {
      startDateTime: start,
      endDateTime: end,
      $top: "100",
      $select:
        "Id,Subject,BodyPreview,Start,End,Location,Organizer,Attendees,IsAllDay,IsCancelled,IsOnlineMeeting,OnlineMeetingUrl,Type,WebLink",
    },
  });
  return (page.value || []).filter(isTeamsInterviewEvent);
}

async function messagesInFolderByConversation(token, folderPath, conversationId) {
  try {
    const filtered = await owaFetch(token, folderPath, {
      params: {
        $filter: `ConversationId eq '${conversationId.replace(/'/g, "''")}'`,
        $top: "30",
        $select: "Id,Subject,From,Sender,ConversationId,ReceivedDateTime",
      },
    });
    return filtered.value || [];
  } catch {
    return [];
  }
}

/**
 * Email candidat léger : SentItems + Recrutement seulement (pas Inbox/tous dossiers).
 */
async function enrichCandidateEmail(token, candidate) {
  if (candidate.candidate_email && !isInternalEmail(candidate.candidate_email)) {
    return normalizeEmail(candidate.candidate_email);
  }
  if (!candidate.conversation_id) return null;

  const folders = ["/MailFolders/SentItems/messages"];
  try {
    const all = await readFolders();
    const rid = folderId(all.recrutement);
    if (rid) folders.push(`/MailFolders/${encodeURIComponent(rid)}/messages`);
  } catch {
    // ignore
  }

  for (const path of folders) {
    const msgs = await messagesInFolderByConversation(token, path, candidate.conversation_id);
    for (const raw of msgs) {
      const from = normalizeEmail(fromAddr(raw));
      if (!from || isInternalEmail(from)) continue;
      if (isJobteaserMessage({ from, subject: raw.Subject })) continue;
      candidate.candidate_email = from;
      return from;
    }
  }
  return null;
}

function subjectsMatch(eventSubject, candidateSubject) {
  const a = normalizeSubject(eventSubject);
  const b = normalizeSubject(candidateSubject);
  if (!a || !b) return false;
  if (a === b) return true;
  if (a.includes(b) || b.includes(a)) return true;
  const strip = (s) => s.replace(/^candidature\s+karbone\s*[-–:]?\s*/i, "").trim();
  const na = strip(a);
  const nb = strip(b);
  return Boolean(na && nb && (na === nb || na.includes(nb) || nb.includes(na)));
}

function nameTokens(s) {
  return normalizeSubject(s)
    .replace(/\.pdf$/i, "")
    .split(/[^a-z0-9àâäéèêëïîôùûüç]+/i)
    .filter((t) => t.length > 2 && !["candidature", "karbone", "cv", "centrale"].includes(t));
}

/** Tokens égaux, ou préfixe net (évite amine ⊂ lamine). */
function tokensCompatible(a, b) {
  if (!a || !b) return false;
  if (a === b) return true;
  // Autoriser seulement un préfixe vraiment net (ex. alex / alexandre), min 4 car.
  const short = a.length <= b.length ? a : b;
  const long = a.length <= b.length ? b : a;
  if (short.length < 4) return false;
  return long.startsWith(short);
}

/** Match event « Candidature Karbone - NOM » ↔ tracking (souvent sujet JobTeaser + filename). */
export function eventMatchesCandidate(eventSubject, candidate) {
  if (subjectsMatch(eventSubject, candidate.subject || "")) return true;

  const eventName = normalizeSubject(eventSubject).replace(
    /^candidature\s+karbone\s*[-–:]?\s*/i,
    "",
  );
  if (!eventName) return false;

  const hints = [
    candidate.filename,
    candidate.original_filename,
    candidate.lastName && candidate.firstName
      ? `${candidate.firstName} ${candidate.lastName}`
      : null,
    candidate.lastName,
  ].filter(Boolean);

  for (const hint of hints) {
    const h = normalizeSubject(String(hint).replace(/\.pdf$/i, "").replace(/_/g, " "));
    if (!h) continue;
    // Contenu exact du nom événement dans le hint (ou inverse), pas un sous-mot fortuit
    if (eventName.length >= 8 && (h.includes(eventName) || eventName.includes(h))) {
      return true;
    }
    const et = nameTokens(eventName);
    const ht = nameTokens(h);
    const overlap = et.filter((t) => ht.some((x) => tokensCompatible(t, x)));
    // Exiger le nom de famille événement (dernier token) + au moins un autre token
    const eventLast = et[et.length - 1];
    const lastOk = eventLast && ht.some((x) => tokensCompatible(eventLast, x));
    if (lastOk && overlap.length >= 2) return true;
  }
  return false;
}

function wrapEvent(ev) {
  const emails = eventExternalEmails(ev);
  return {
    id: ev.Id,
    subject: ev.Subject || "",
    start: eventStartIso(ev),
    start_boond: toBoondStartDate(ev),
    end: eventStartIso({ Start: ev.End }),
    teams_url: teamsJoinUrl(ev),
    attendee_emails: emails,
    web_link: ev.WebLink || null,
  };
}

function candidateKey(c) {
  if (!c) return null;
  if (c.conversation_id) return String(c.conversation_id);
  if (c.message_id) return String(c.message_id);
  if (c.outlook_event_id) return `event:${c.outlook_event_id}`;
  return null;
}

/** Candidat minimal créé depuis un RDV Teams (sans fil mail préalable). */
export function buildCandidateFromEvent(event) {
  const email = event?.attendee_emails?.[0] || null;
  return {
    conversation_id: `event:${event.id}`,
    message_id: null,
    subject: event.subject || "",
    filename: null,
    original_filename: null,
    candidate_email: email,
    outlook_event_id: event.id,
    interview_at: event.start_boond || event.start || null,
    source: "calendar",
    calendar_only: true,
  };
}

/**
 * Associe événements Teams ↔ candidats tracking.
 * Si aucun suivi mail, crée un candidat « calendar_only » pour pousser la fiche / l'action.
 * Mutates `candidates` when inserting calendar-only stubs.
 * @returns {Promise<Array<{ candidate, event }>>}
 */
export async function findInterviewCandidates(
  token,
  candidates,
  { eventId, conversationId } = {},
) {
  const events = await listUpcomingInterviewEvents(token, { eventId });
  const all = Array.isArray(candidates) ? candidates : [];
  let pool = all.filter((c) => candidateKey(c));
  if (conversationId) {
    pool = pool.filter((c) => c.conversation_id === conversationId);
  }

  const matches = [];
  const usedCandidateKeys = new Set();
  const matchedEventIds = new Set();

  // 0) Déjà lié à cet événement agenda
  for (const ev of events) {
    const event = wrapEvent(ev);
    const bound = all.find((c) => c.outlook_event_id === event.id);
    if (!bound) continue;
    matchedEventIds.add(event.id);
    // Fiche + action déjà posées → rien à refaire pour ce RDV
    if (bound.boond_id && bound.boond_interview_action_id) continue;
    const key = candidateKey(bound);
    if (key) usedCandidateKeys.add(key);
    if (!bound.candidate_email && event.attendee_emails[0]) {
      bound.candidate_email = event.attendee_emails[0];
    }
    matches.push({ candidate: bound, event });
  }

  // 1) Match par sujet (rapide, sans réseau)
  for (const ev of events) {
    if (matchedEventIds.has(ev.Id)) continue;
    const event = wrapEvent(ev);
    for (const c of pool) {
      const key = candidateKey(c);
      if (!key || usedCandidateKeys.has(key)) continue;
      if (c.boond_interview_action_id) continue;
      if (!eventMatchesCandidate(event.subject, c)) continue;
      usedCandidateKeys.add(key);
      matchedEventIds.add(event.id);
      if (!c.candidate_email && event.attendee_emails[0]) {
        c.candidate_email = event.attendee_emails[0];
      }
      if (!c.outlook_event_id) c.outlook_event_id = event.id;
      matches.push({ candidate: c, event });
      break;
    }
  }

  // 2) Match par email pour les events restants
  const remainingEvents = events.filter((ev) => !matchedEventIds.has(ev.Id));
  if (remainingEvents.length) {
    const needEmail = pool.filter((c) => {
      const key = candidateKey(c);
      return key && !usedCandidateKeys.has(key) && !c.boond_interview_action_id;
    });

    for (const c of needEmail) {
      if (!c.candidate_email) {
        await enrichCandidateEmail(token, c);
      }
    }

    for (const ev of remainingEvents) {
      const event = wrapEvent(ev);
      const emails = new Set(event.attendee_emails);
      for (const c of needEmail) {
        const key = candidateKey(c);
        if (!key || usedCandidateKeys.has(key)) continue;
        const email = normalizeEmail(c.candidate_email || "");
        if (!email || !emails.has(email)) continue;
        usedCandidateKeys.add(key);
        matchedEventIds.add(event.id);
        if (!c.outlook_event_id) c.outlook_event_id = event.id;
        matches.push({ candidate: c, event });
        break;
      }
    }
  }

  // 3) Pas de suivi mail : créer un candidat depuis le RDV seul
  // (désactivé si --conversation-id : on cible uniquement un fil existant)
  if (!conversationId) {
    for (const ev of events) {
      if (matchedEventIds.has(ev.Id)) continue;
      const event = wrapEvent(ev);
      if (!event.attendee_emails?.length) continue;
      const synthetic = buildCandidateFromEvent(event);
      all.push(synthetic);
      matches.push({ candidate: synthetic, event });
      matchedEventIds.add(event.id);
    }
  }

  return matches;
}

export function interviewActionText(event) {
  const lines = [];
  if (event.start_boond || event.start) {
    lines.push(`Entretien planifié : ${event.start_boond || event.start}`);
  }
  if (event.teams_url) lines.push(`Teams : ${event.teams_url}`);
  if (event.web_link) lines.push(`Agenda : ${event.web_link}`);
  if (event.attendee_emails?.length) {
    lines.push(`Invité(s) : ${event.attendee_emails.join(", ")}`);
  }
  return lines.join("\n") || "1er entretien (Teams)";
}
