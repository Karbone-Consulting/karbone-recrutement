/**
 * Trouver le groupe Recrutement et les sous-dossiers Inbox.
 */
import { getOwaToken, getGraphToken } from "./lib/owa-auth.mjs";

const MAILBOX = process.env.RECRUTEMENT_MAILBOX || "recrutement@karbone.eu";
const OWA = "https://outlook.office.com/api/v2.0";
const GRAPH = "https://graph.microsoft.com/v1.0";

async function getJson(url, token, extraHeaders = {}) {
  const res = await fetch(url, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
      ...extraHeaders,
    },
  });
  const text = await res.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    body = { raw: text.slice(0, 500) };
  }
  return { status: res.status, body };
}

function summarizeError(body) {
  return body?.error?.code
    ? `${body.error.code}: ${body.error.message}`
    : JSON.stringify(body).slice(0, 300);
}

function folderLine(f) {
  return `${f.DisplayName || f.displayName} | ${f.TotalItemCount ?? f.totalItemCount} msgs | child=${f.ChildFolderCount ?? f.childFolderCount} | ${f.Id || f.id}`;
}

async function main() {
  const owa = await getOwaToken();
  const graph = await getGraphToken();

  const inboxKids = await getJson(
    `${OWA}/me/MailFolders/Inbox/childfolders?$top=50&$select=Id,DisplayName,TotalItemCount,ChildFolderCount`,
    owa,
  );
  console.log("\n=== Inbox child folders", inboxKids.status, "===");
  for (const f of inboxKids.body.value || []) console.log(folderLine(f));
  if (!inboxKids.body.value) console.log(summarizeError(inboxKids.body));

  const roots = await getJson(
    `${OWA}/me/mailfolders?$top=50&$select=Id,DisplayName,TotalItemCount,ChildFolderCount`,
    owa,
  );
  console.log("\n=== Root folders with children ===");
  for (const f of roots.body.value || []) {
    if ((f.ChildFolderCount || 0) > 0) console.log(folderLine(f));
  }

  const owaGroupPaths = [
    `${OWA}/me/joinedgroups`,
    `${OWA}/Me/JoinedGroups`,
    `${OWA}/groups`,
    `${OWA}/me/groups`,
    `${OWA}/Users/${encodeURIComponent(MAILBOX)}/mailfolders`,
    `${OWA}/groups/${encodeURIComponent(MAILBOX)}/conversations`,
    `${OWA}/groups/${encodeURIComponent(MAILBOX)}/threads`,
    `${OWA}/groups/${encodeURIComponent(MAILBOX)}/messages?$top=3`,
  ];
  console.log("\n=== OWA group-ish paths ===");
  for (const url of owaGroupPaths) {
    const r = await getJson(url, owa, { "X-AnchorMailbox": MAILBOX });
    const n = (r.body.value || []).length;
    const preview = n
      ? (r.body.value || []).slice(0, 3).map((x) => x.DisplayName || x.displayName || x.Subject || x.subject || x.mail || x.Id).join(" | ")
      : summarizeError(r.body);
    console.log(`${r.status} n=${n} ${url.replace(OWA, "")} :: ${preview}`);
  }

  const graphPaths = [
    `${GRAPH}/groups?$filter=mail eq '${MAILBOX}'&$select=id,displayName,mail,groupTypes`,
    `${GRAPH}/groups?$search="mail:${MAILBOX}"&$select=id,displayName,mail,groupTypes`,
    `${GRAPH}/me/memberOf?$select=id,displayName,mail,groupTypes`,
    `${GRAPH}/me/joinedTeams?$select=id,displayName,mail`,
    `${GRAPH}/groups/${encodeURIComponent(MAILBOX)}/conversations?$top=3`,
    `${GRAPH}/groups/${encodeURIComponent(MAILBOX)}/threads?$top=3`,
    `${GRAPH}/groups/${encodeURIComponent(MAILBOX)}/messages?$top=3`,
  ];
  console.log("\n=== Graph group paths ===");
  for (const url of graphPaths) {
    const r = await getJson(url, graph, { ConsistencyLevel: "eventual" });
    const n = (r.body.value || []).length;
    const preview = n
      ? (r.body.value || [])
          .slice(0, 5)
          .map((x) => `${x.displayName || x.subject || ""} <${x.mail || ""}> ${x.id || ""}`.trim())
          .join(" || ")
      : summarizeError(r.body);
    console.log(`${r.status} n=${n} ${url.replace(GRAPH, "")} :: ${preview}`);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
