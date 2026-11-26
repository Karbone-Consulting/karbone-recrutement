/**
 * Détecte les entretiens Teams planifiés dans l'agenda, pousse les fiches
 * BoondManager, crée l'action « 1er entretien », puis synchronise la Note fil mail.
 * Un RDV « Candidature Karbone - … » suffit : pas besoin d'un suivi mail préalable.
 *
 *   node scripts/push-boond.mjs
 *   node scripts/push-boond.mjs --dry-run
 *   node scripts/push-boond.mjs --event-id=AAMkAG...
 *   node scripts/push-boond.mjs --conversation-id=AAQkAG...
 *   node scripts/push-boond.mjs --skip-sync
 *   node scripts/push-boond.mjs --sync-actions-only
 *   node scripts/push-boond.mjs --cr-only --force-cr --conversation-id=AAQkAG...
 */
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, writeFile, access, readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { readCrCredentials, hasCrCredentials } from "./lib/cr-credentials.mjs";
import { fetchCandidateOneNote } from "./lib/onenote-notes.mjs";
import { generateInterviewCrWithGemini } from "./lib/gemini-cr.mjs";
import {
  findInterviewCandidates,
  interviewActionText,
} from "./lib/calendar-interview.mjs";
import { owaFetch, readTracking, saveTracking } from "./lib/reply-detect.mjs";
import { acquirePushLock } from "./lib/push-lock.mjs";
import {
  discoverConversationIds,
  listMergedConversationMessages,
} from "./lib/thread-sync.mjs";
import { recruitmentScanFolders } from "./lib/folders.mjs";
import {
  isOutlookMissingError,
  listPdfAttachments,
  relocateCandidateMessage,
  sanitizeFilename,
} from "./lib/message-locate.mjs";

const execFileAsync = promisify(execFile);
const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const CV_DIR = join(ROOT, "data", "cvs");
const TMP_DIR = join(ROOT, "data", "tmp");
const WATERMARK_PATH = join(ROOT, "data", "reports", "push-watermark.json");
const LOG_PATH = join(ROOT, "data", "reports", "boond-push.log");
const LOCK_PATH = join(ROOT, "data", "push.lock");
const PYTHON = join(ROOT, ".venv", "Scripts", "python.exe");
const PYTHON_UNIX = join(ROOT, ".venv", "bin", "python");

const DRY_RUN = process.argv.includes("--dry-run");
const SKIP_SYNC = process.argv.includes("--skip-sync");
const SYNC_ACTIONS_ONLY = process.argv.includes("--sync-actions-only");
const CR_ONLY = process.argv.includes("--cr-only");
const FORCE_CR = process.argv.includes("--force-cr");

function argOf(prefix) {
  const hit = process.argv.find((a) => a.startsWith(prefix));
  return hit ? hit.slice(prefix.length) : null;
}

async function fileExists(path) {
  try {
    await access(path);
    return true;
  } catch {
    return false;
  }
}

async function isEchangesEnabled() {
  const candidates = [
    join(ROOT, "..", "data", "modules.json"),
    join(ROOT, "..", "karbone-recrutement", "data", "modules.json"),
    join(ROOT, "data", "modules.json"),
  ];
  for (const path of candidates) {
    try {
      const doc = JSON.parse(await readFile(path, "utf8"));
      if (doc && Object.prototype.hasOwnProperty.call(doc, "echanges")) {
        return doc.echanges !== false;
      }
    } catch {
      /* fichier absent ou JSON invalide */
    }
  }
  return true;
}

async function appendLog(line) {
  await mkdir(dirname(LOG_PATH), { recursive: true });
  const ts = new Date().toISOString();
  await writeFile(LOG_PATH, `${ts} ${line}\n`, { encoding: "utf8", flag: "a" });
}

async function resolvePython() {
  if (await fileExists(PYTHON)) return PYTHON;
  if (await fileExists(PYTHON_UNIX)) return PYTHON_UNIX;
  return "python";
}

function parseLastJson(stdout) {
  const text = String(stdout || "").replace(/^\uFEFF/, "").trim();
  if (!text) throw new Error("JSON introuvable (stdout vide)");

  let last = null;
  let i = 0;
  while (i < text.length) {
    const start = text.indexOf("{", i);
    if (start < 0) break;
    let depth = 0;
    let inString = false;
    let escape = false;
    let end = -1;
    for (let j = start; j < text.length; j++) {
      const ch = text[j];
      if (inString) {
        if (escape) {
          escape = false;
          continue;
        }
        if (ch === "\\") {
          escape = true;
          continue;
        }
        if (ch === '"') inString = false;
        continue;
      }
      if (ch === '"') {
        inString = true;
        continue;
      }
      if (ch === "{") depth += 1;
      else if (ch === "}") {
        depth -= 1;
        if (depth === 0) {
          end = j;
          break;
        }
      }
    }
    if (end < 0) break;
    try {
      last = JSON.parse(text.slice(start, end + 1));
    } catch {
      // fragment non JSON, on continue
    }
    i = (end >= 0 ? end : start) + 1;
  }

  if (last && typeof last === "object") return last;
  throw new Error(`JSON introuvable:\n${text.slice(0, 400)}`);
}

function parseIsoLike(value) {
  const raw = String(value || "").trim();
  if (!raw) return null;
  const patched = raw.replace(/([+-]\d{2})(\d{2})$/, "$1:$2");
  const d = new Date(patched);
  return Number.isNaN(d.getTime()) ? null : d;
}

function sha256Hex(input) {
  return createHash("sha256").update(String(input || ""), "utf8").digest("hex");
}

function isAfterInterview(candidate, minDelayMinutes = 75) {
  const dt = parseIsoLike(candidate.interview_at);
  if (!dt) return false;
  const threshold = dt.getTime() + Math.max(0, Number(minDelayMinutes) || 0) * 60_000;
  return Date.now() >= threshold;
}

async function downloadPdf(token, candidate, used) {
  const pdfs = await listPdfAttachments(token, candidate.message_id);
  if (!pdfs.length) return null;
  const pdf = pdfs[0];

  let filename = sanitizeFilename(pdf.Name);
  if (!filename.toLowerCase().endsWith(".pdf")) filename += ".pdf";
  let destName = filename;
  let n = 2;
  while (used.has(destName.toLowerCase()) || (await fileExists(join(CV_DIR, destName)))) {
    destName = `${filename.replace(/\.pdf$/i, "")}-${n}.pdf`;
    n += 1;
  }
  used.add(destName.toLowerCase());

  const full = await owaFetch(
    token,
    `/messages/${encodeURIComponent(candidate.message_id)}/attachments/${encodeURIComponent(pdf.Id)}`,
  );
  if (!full.ContentBytes) return null;
  const dest = join(CV_DIR, destName);
  await writeFile(dest, Buffer.from(full.ContentBytes, "base64"));
  return dest;
}

async function tryDownloadPdf(token, candidate, used) {
  try {
    return { ok: true, path: await downloadPdf(token, candidate, used) };
  } catch (err) {
    if (!isOutlookMissingError(err)) throw err;
    return { ok: false, err };
  }
}

/** Télécharge le CV ; si l'ID Outlook est périmé (mail déplacé), relocalise puis réessaie. */
async function ensureCvPath(token, candidate, used) {
  if (candidate.cv_path && (await fileExists(candidate.cv_path))) {
    return candidate.cv_path;
  }
  if (!candidate.message_id && !candidate.conversation_id) return null;

  let result = candidate.message_id
    ? await tryDownloadPdf(token, candidate, used)
    : { ok: false };

  if (!result.ok && candidate.conversation_id) {
    const folders = await recruitmentScanFolders();
    if (await relocateCandidateMessage(token, candidate, folders)) {
      candidate.boond_error = null;
      console.log(`  · mail relocalisé → ${candidate.folder_path || candidate.folder_key}`);
      result = await tryDownloadPdf(token, candidate, used);
    }
  }

  if (result.ok && result.path) {
    candidate.cv_path = result.path;
    return result.path;
  }
  if (!result.ok) {
    console.log("  · CV skip (ID Outlook périmé) — fiche sans PJ");
  }
  return null;
}

async function pushToBoond(candidate, dryRun) {
  const py = await resolvePython();
  const args = ["-m", "src.cli", "push", "--candidate-json", JSON.stringify(candidate)];
  if (dryRun) args.push("--dry-run");
  const { stdout, stderr } = await execFileAsync(py, args, {
    cwd: ROOT,
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
    maxBuffer: 4 * 1024 * 1024,
  });
  if (stderr?.trim()) console.error(stderr.trim());
  return parseLastJson(stdout);
}

async function createInterviewAction(candidate, event, dryRun) {
  if (!candidate.boond_id) {
    return { skipped: true, reason: "missing boond_id" };
  }
  // Déjà une action entretien en tracking → ne pas en créer une seconde
  if (candidate.boond_interview_action_id) {
    return {
      skipped: true,
      reason: "interview action already tracked",
      boond_interview_action_id: candidate.boond_interview_action_id,
    };
  }
  const startDate = event.start_boond || event.start;
  if (!startDate) {
    return { skipped: true, reason: "missing event startDate" };
  }

  const py = await resolvePython();
  const args = [
    "-m",
    "src.cli",
    "create-interview-action",
    "--candidate-id",
    String(candidate.boond_id),
    "--start-date",
    String(startDate),
  ];
  const extra = interviewActionText(event);
  if (extra) {
    args.push("--text", extra);
  }
  if (dryRun) args.push("--dry-run");

  const { stdout, stderr } = await execFileAsync(py, args, {
    cwd: ROOT,
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
    maxBuffer: 4 * 1024 * 1024,
  });
  if (stderr?.trim()) console.error(stderr.trim());
  return parseLastJson(stdout);
}

async function extractCvText(cvPath) {
  if (!cvPath) return "";
  const py = await resolvePython();
  const args = ["-m", "src.cli", "extract-cv-text", "--cv-path", String(cvPath), "--max-chars", "12000"];
  const { stdout, stderr } = await execFileAsync(py, args, {
    cwd: ROOT,
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
    maxBuffer: 4 * 1024 * 1024,
  });
  if (stderr?.trim()) console.error(stderr.trim());
  const out = parseLastJson(stdout);
  return String(out.text || "");
}


async function syncInterviewCr(actionId, crSections, sourceHash, dryRun, force = false) {
  const py = await resolvePython();
  const args = [
    "-m",
    "src.cli",
    "sync-interview-cr",
    "--action-id",
    String(actionId),
    "--cr-sections",
    JSON.stringify(crSections),
    "--source-hash",
    String(sourceHash),
  ];
  if (dryRun) args.push("--dry-run");
  if (force) args.push("--force");
  const { stdout, stderr } = await execFileAsync(py, args, {
    cwd: ROOT,
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
    maxBuffer: 4 * 1024 * 1024,
  });
  if (stderr?.trim()) console.error(stderr.trim());
  return parseLastJson(stdout);
}

async function generateAndSyncCR(candidate, crCfg, dryRun) {
  if (!candidate.boond_interview_action_id) {
    return { skipped: true, reason: "missing boond_interview_action_id" };
  }
  if (!isAfterInterview(candidate, crCfg.minDelayMinutes)) {
    return { skipped: true, reason: "interview date not passed yet" };
  }
  const note = await fetchCandidateOneNote(candidate, crCfg);
  if (!note.found) {
    return { skipped: true, reason: note.reason || "onenote not found" };
  }

  const cvText = await extractCvText(candidate.cv_path).catch(() => "");
  const sourceHash = sha256Hex(
    JSON.stringify({
      note: note.text,
      cv: cvText,
      interview_at: candidate.interview_at || "",
    }),
  );
  if (
    !FORCE_CR &&
    candidate.cr_source_hash &&
    candidate.cr_source_hash === sourceHash
  ) {
    return { skipped: true, reason: "already generated for same sources", source_hash: sourceHash };
  }

  const gen = await generateInterviewCrWithGemini({
    geminiCfg: crCfg.gemini,
    candidate,
    interviewDate: candidate.interview_at || "",
    onenoteText: note.text,
    cvText,
  });

  const sync = await syncInterviewCr(
    candidate.boond_interview_action_id,
    gen.sections,
    sourceHash,
    dryRun,
    FORCE_CR,
  );
  return {
    ok: Boolean(sync.ok || sync.updated || sync.changed),
    model: gen.model,
    source_hash: sourceHash,
    action_id: candidate.boond_interview_action_id,
    page_title: note.page_title || "",
    result: sync,
  };
}

/**
 * Sync Note Boond = fil mail (création au 1er inbound candidat, puis append).
 */
async function syncActionThread(token, candidate, { meEmail, dryRun } = {}) {
  if (!candidate.boond_id) {
    return { skipped: true, reason: "missing boond_id" };
  }
  const calendarStub =
    candidate.calendar_only === true ||
    String(candidate.conversation_id || "").startsWith("event:");
  if (!candidate.conversation_id && !candidate.candidate_email) {
    return { skipped: true, reason: "missing conversation_id or candidate_email" };
  }
  // Candidat créé depuis l'agenda seul : tenter la découverte par email / sujet.
  if (calendarStub && !candidate.candidate_email) {
    return { skipped: true, reason: "calendar-only without candidate_email" };
  }

  const convIds = await discoverConversationIds(token, candidate);
  candidate.thread_conversation_ids = convIds;
  const messages = await listMergedConversationMessages(token, convIds, { meEmail });
  if (!messages.length) {
    return { skipped: true, reason: "aucun message Outlook" };
  }

  await mkdir(TMP_DIR, { recursive: true });
  const msgFile = join(
    TMP_DIR,
    `thread-${String(candidate.boond_id).replace(/[^\w-]+/g, "_")}.json`,
  );
  await writeFile(msgFile, JSON.stringify({ messages }, null, 2), "utf8");

  const py = await resolvePython();
  const args = [
    "-m",
    "src.cli",
    "sync-action",
    "--candidate-id",
    String(candidate.boond_id),
    "--messages-file",
    msgFile,
    "--title",
    `Échanges mail — ${candidate.firstName || ""} ${candidate.lastName || candidate.filename || candidate.boond_id}`.trim(),
  ];
  if (candidate.boond_action_id) args.push("--action-id", String(candidate.boond_action_id));
  if (candidate.action_content_hash) {
    args.push("--previous-hash", String(candidate.action_content_hash));
  }
  if (dryRun) args.push("--dry-run");

  const { stdout, stderr } = await execFileAsync(py, args, {
    cwd: ROOT,
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
    maxBuffer: 4 * 1024 * 1024,
  });
  if (stderr?.trim()) console.error(stderr.trim());
  const result = parseLastJson(stdout);

  if (result.boond_action_id) {
    candidate.boond_action_id = result.boond_action_id;
  }
  if (result.content_hash) {
    candidate.action_content_hash = result.content_hash;
  }
  if (Array.isArray(result.action_synced_msg_ids)) {
    candidate.action_synced_msg_ids = result.action_synced_msg_ids;
  } else if (Array.isArray(result.added_msg_ids) && result.added_msg_ids.length) {
    const prev = new Set(candidate.action_synced_msg_ids || []);
    for (const id of result.added_msg_ids) prev.add(id);
    candidate.action_synced_msg_ids = [...prev];
  }
  return result;
}

async function runSync() {
  const { spawnSync } = await import("node:child_process");
  const node = process.execPath;
  const res = spawnSync(node, [join(ROOT, "scripts", "sync-candidates.mjs")], {
    cwd: ROOT,
    stdio: "inherit",
    encoding: "utf8",
  });
  if (res.status !== 0) throw new Error(`sync-candidates exit ${res.status}`);
}

async function resolveMeEmail(token) {
  try {
    const res = await fetch("https://outlook.office.com/api/v2.0/me", {
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
    });
    const body = await res.json();
    return body.EmailAddress || body.mail || body.userPrincipalName || "";
  } catch {
    return "";
  }
}

async function main() {
  const eventId = argOf("--event-id=");
  const conversationId = argOf("--conversation-id=");
  let lock = null;
  if (!DRY_RUN) {
    lock = await acquirePushLock(LOCK_PATH);
  }

  try {
    await runPushPipeline({ eventId, conversationId });
  } finally {
    if (lock) await lock.release();
  }
}

async function persistTracking(candidates) {
  if (DRY_RUN) return;
  await saveTracking(candidates);
}

async function runPushPipeline({ eventId, conversationId }) {
  if (!CR_ONLY && !SKIP_SYNC && !eventId && !conversationId && !SYNC_ACTIONS_ONLY) {
    console.log("Sync candidats...");
    await runSync();
  }

  let token = null;
  let meEmail = "";
  if (!CR_ONLY) {
    token = await requireOwaToken();
    meEmail = await resolveMeEmail(token);
  }
  const doc = await readTracking();
  const candidates = doc.candidates || [];
  const crCfg = await readCrCredentials();

  if (!SYNC_ACTIONS_ONLY && !CR_ONLY) {
    console.log("Scan agenda Teams (J-7 → J+60)...");
    const matches = await findInterviewCandidates(token, candidates, {
      meEmail,
      eventId,
      conversationId,
    });

    const calendarOnly = matches.filter((m) => m.candidate?.calendar_only).length;
    console.log(`Candidats suivis : ${candidates.length}`);
    console.log(
      `Entretiens Teams à traiter : ${matches.length}` +
        (calendarOnly ? ` (${calendarOnly} sans suivi mail)` : ""),
    );

    if (!matches.length) {
      console.log("\nAucune fiche à pousser (pas de réunion Teams matchée).");
    } else if (DRY_RUN) {
      for (const { candidate, event } of matches) {
        const via = candidate.calendar_only ? "agenda seul" : "suivi mail";
        console.log(
          `  [dry-run] [${via}] ${candidate.subject?.slice(0, 50)} ↔ ${event.subject?.slice(0, 40)} @ ${event.start_boond || event.start}`,
        );
      }
    } else {
      await mkdir(CV_DIR, { recursive: true });
      const used = new Set();
      let pushed = 0;
      let interviews = 0;
      let failed = 0;

      for (const { candidate, event } of matches) {
        try {
          // 1) Fiche si pas encore poussée
          if (!candidate.boond_pushed_at || !candidate.boond_id) {
            const cvPath = await ensureCvPath(token, candidate, used);
            const payload = { ...candidate, cv_path: cvPath || null };
            const result = await pushToBoond(payload, false);
            const boondId = result.boond_id || result.duplicate_of;
            if (boondId) {
              candidate.boond_id = String(boondId);
              candidate.boond_pushed_at = new Date().toISOString();
              candidate.boond_error = result.upload_error || null;
              if (result.firstName) candidate.firstName = result.firstName;
              if (result.lastName) candidate.lastName = result.lastName;
              if (result.name_source) candidate.name_source = result.name_source;
              if (result.name_confidence != null) {
                candidate.name_confidence = result.name_confidence;
              }
              pushed += 1;
              const label = result.created ? "créé" : "lié";
              console.log(
                `  + Boond ${label} #${boondId} — ${candidate.filename || candidate.subject?.slice(0, 40)}`,
              );
              await appendLog(`OK ${boondId} event=${event.id}`);
              await persistTracking(candidates);
            } else {
              failed += 1;
              candidate.boond_error = JSON.stringify(result);
              await appendLog(`FAIL ${candidate.conversation_id} ${candidate.boond_error}`);
              continue;
            }
          }

          // 2) Action 1er entretien
          const iv = await createInterviewAction(candidate, event, false);
          if (iv.skipped) {
            console.log(`  · entretien skip #${candidate.boond_id} — ${iv.reason}`);
            if (iv.boond_interview_action_id && !candidate.boond_interview_action_id) {
              candidate.boond_interview_action_id = String(iv.boond_interview_action_id);
              candidate.outlook_event_id = event.id;
              candidate.interview_at = event.start_boond || event.start;
              await persistTracking(candidates);
            }
          } else if (iv.ok || iv.boond_interview_action_id) {
            candidate.boond_interview_action_id = String(
              iv.boond_interview_action_id || iv.boond_action_id,
            );
            candidate.outlook_event_id = event.id;
            candidate.interview_at = event.start_boond || event.start;
            interviews += 1;
            const verb = iv.reused ? "réutilisé" : "créé";
            console.log(
              `  + 1er entretien ${verb} #${candidate.boond_interview_action_id} @ ${candidate.interview_at}`,
            );
            await appendLog(
              `INTERVIEW ${candidate.boond_id} ${candidate.boond_interview_action_id} ${event.id}${iv.reused ? " reused" : ""}`,
            );
            await persistTracking(candidates);
          } else {
            console.log(
              `  ! entretien #${candidate.boond_id} : ${iv.error || JSON.stringify(iv)}`,
            );
          }
        } catch (err) {
          failed += 1;
          candidate.boond_error = String(err.message || err);
          console.log(`  ! ${candidate.subject?.slice(0, 50)} : ${candidate.boond_error}`);
          await appendLog(`ERR ${candidate.conversation_id} ${candidate.boond_error}`);
        }
      }
      console.log(
        `\n${pushed} fiche(s), ${interviews} entretien(s)${failed ? `, ${failed} échec(s)` : ""}.`,
      );
    }
    if (!DRY_RUN) await persistTracking(candidates);
  }

  let actionsUpdated = 0;
  let actionsSkipped = 0;
  if (!CR_ONLY) {
    const echangesOn = await isEchangesEnabled();
    if (!echangesOn) {
      console.log("\nSync actions mail : module « Échanges mail » désactivé (modules.json).");
      await appendLog("ACTION skip (module echanges off)");
    } else {
    // Sync Note fil mail pour tous les candidats déjà liés à Boond
    // (y compris calendar_only avec email : découverte via search Outlook)
    let actionPool = candidates.filter(
      (c) =>
        c.boond_id &&
        (c.conversation_id || c.candidate_email) &&
        !(c.calendar_only && !c.candidate_email),
    );
    if (conversationId) {
      actionPool = actionPool.filter((c) => c.conversation_id === conversationId);
    }
    console.log(`\nSync actions mail : ${actionPool.length} candidat(s) avec fiche Boond`);

    for (const candidate of actionPool) {
      try {
        const result = await syncActionThread(token, candidate, { meEmail, dryRun: DRY_RUN });
        if (result.skipped) {
          actionsSkipped += 1;
          console.log(`  · skip #${candidate.boond_id} — ${result.reason}`);
        } else if (result.dry_run) {
          console.log(
            `  [dry-run] #${candidate.boond_id} +${(result.added_msg_ids || []).length} bloc(s)`,
          );
        } else if (result.ok) {
          actionsUpdated += 1;
          const n = (result.added_msg_ids || []).length;
          const verb = result.created ? "créée" : result.reused ? "réutilisée/MAJ" : "MAJ";
          console.log(
            `  + Note #${result.boond_action_id} (candidat ${candidate.boond_id}) ${verb} +${n} bloc(s)`,
          );
          await appendLog(`ACTION ${candidate.boond_id} ${result.boond_action_id} +${n}`);
          await persistTracking(candidates);
        } else {
          console.log(`  ! Note #${candidate.boond_id} : ${result.error || JSON.stringify(result)}`);
        }
      } catch (err) {
        console.log(`  ! Note #${candidate.boond_id} : ${err.message || err}`);
        await appendLog(`ACTION_ERR ${candidate.boond_id} ${err.message || err}`);
      }
    }
    }
  }

  // Génération CR Gemini pour les entretiens passés
  const crPool = candidates.filter(
    (c) => c.boond_id && c.boond_interview_action_id && c.interview_at,
  );
  const scopedCrPool = conversationId
    ? crPool.filter((c) => c.conversation_id === conversationId)
    : crPool;
  let crUpdated = 0;
  let crSkipped = 0;
  if (!hasCrCredentials(crCfg)) {
    if (crCfg?.enabled !== false) {
      console.log("\nCR Gemini : désactivé (credentials manquants)");
    }
  } else {
    console.log(`\nCR Gemini : ${scopedCrPool.length} candidat(s) éligible(s) potentiels`);
    for (const candidate of scopedCrPool) {
      try {
        const out = await generateAndSyncCR(candidate, crCfg, DRY_RUN);
        if (out.skipped) {
          crSkipped += 1;
          candidate.cr_status = `skipped:${out.reason}`;
          console.log(`  · CR skip #${candidate.boond_id} — ${out.reason}`);
          continue;
        }
        if (out.ok) {
          crUpdated += 1;
          candidate.cr_generated_at = new Date().toISOString();
          candidate.cr_source_hash = out.source_hash;
          candidate.cr_model = out.model;
          candidate.cr_status = "ok";
          console.log(`  + CR Gemini #${candidate.boond_id} (${out.model})`);
          await appendLog(`CR_OK ${candidate.boond_id} ${out.action_id} ${out.model}`);
          await persistTracking(candidates);
        } else {
          crSkipped += 1;
          candidate.cr_status = "noop";
          console.log(`  · CR no-op #${candidate.boond_id}`);
        }
      } catch (err) {
        crSkipped += 1;
        candidate.cr_status = `error:${String(err.message || err)}`;
        console.log(`  ! CR #${candidate.boond_id} : ${err.message || err}`);
        await appendLog(`CR_ERR ${candidate.boond_id} ${err.message || err}`);
      }
    }
  }

  if (!DRY_RUN) {
    await persistTracking(candidates);
    await mkdir(dirname(WATERMARK_PATH), { recursive: true });
    await writeFile(
      WATERMARK_PATH,
      JSON.stringify({ last_success: new Date().toISOString() }, null, 2),
      "utf8",
    );
  }

  console.log(
    `\nNotes mail : ${actionsUpdated} MAJ/créée(s), ${actionsSkipped} skip (pas encore de retour candidat).`,
  );
  console.log(`CR Gemini : ${crUpdated} MAJ, ${crSkipped} skip/erreur.`);
}

main().catch(async (err) => {
  console.error(err.message || err);
  await appendLog(`FATAL ${err.message || err}`).catch(() => {});
  process.exit(1);
});
