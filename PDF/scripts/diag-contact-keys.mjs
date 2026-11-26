import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { getOwaToken } from "./lib/owa-auth.mjs";
import { readFolderIds } from "./lib/folders.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const OWA = "https://outlook.office.com/api/v2.0";
const FOLDERS = await readFolderIds();
const moves = JSON.parse(await readFile(join(ROOT, "data/reports/tri-recrutement-2026-moves.json"), "utf8"));
const job = JSON.parse(await readFile(join(ROOT, "data/inbox-cvs/tri-2026-job.json"), "utf8"));

function keyOf(received, from, subject) {
  const rec = String(received || "").replace(/\.\d+Z$/, "Z");
  return `${rec}|${String(from || "").toLowerCase()}|${String(subject || "")}`;
}

const token = await getOwaToken();
const live = [];
let skip = 0;
for (;;) {
  const url = `${OWA}/me/MailFolders/${FOLDERS.contact}/messages?$top=50&$skip=${skip}&$select=Id,Subject,From,ReceivedDateTime&$orderby=ReceivedDateTime desc`;
  const res = await fetch(url, { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } });
  const body = await res.json();
  const batch = body.value || [];
  for (const msg of batch) {
    live.push({
      subject: msg.Subject || "",
      from: msg.From?.EmailAddress?.Address || "",
      received: msg.ReceivedDateTime,
    });
  }
  if (batch.length < 50) break;
  skip += 50;
}

const jobById = new Map((job.items || []).map((i) => [i.message_id, i]));
const scoreByKey = new Map();
for (const row of moves.rows || []) {
  const j = jobById.get(row.message_id) || {};
  scoreByKey.set(keyOf(j.received || "", row.from || j.from, row.subject), row.decision);
}

let matched = 0;
let matchedContact = 0;
let unmatched = 0;
const samples = [];
for (const msg of live) {
  const k = keyOf(msg.received, msg.from, msg.subject);
  const d = scoreByKey.get(k);
  if (!d) {
    unmatched += 1;
    if (samples.length < 5) samples.push({ rec: msg.received, from: msg.from, subject: msg.subject.slice(0, 70) });
  } else {
    matched += 1;
    if (d === "contact") matchedContact += 1;
  }
}
console.log("live contact", live.length, "matched", matched, "of which contact decision", matchedContact, "unmatched", unmatched);
console.log("sample unmatched", JSON.stringify(samples, null, 2));
const sampleJob = (job.items || [])[0];
console.log("sample job key", keyOf(sampleJob.received, sampleJob.from, sampleJob.subject).slice(0, 120));
console.log("sample live key", keyOf(live[0]?.received, live[0]?.from, live[0]?.subject).slice(0, 120));
