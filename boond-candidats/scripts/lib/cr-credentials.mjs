import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..", "..");
const CREDS_PATH = join(ROOT, "data", "cr-credentials.json");

export async function readCrCredentials() {
  let raw;
  try {
    raw = await readFile(CREDS_PATH, "utf8");
  } catch {
    return { enabled: false, reason: `credentials introuvables: ${CREDS_PATH}` };
  }
  // PowerShell 5.1 / Bloc-notes peuvent laisser un BOM ; JSON.parse le refuse.
  if (raw.charCodeAt(0) === 0xfeff) raw = raw.slice(1);
  const doc = JSON.parse(raw);
  const enabled = doc.enabled !== false;
  const minDelayMinutes = Number.isFinite(Number(doc.min_delay_minutes))
    ? Number(doc.min_delay_minutes)
    : 75;

  const gemini = doc.gemini || {};
  const graph = doc.graph || {};
  const onenote = doc.onenote || {};

  return {
    enabled,
    minDelayMinutes,
    onenote: {
      sectionName: String(onenote.section_name || "Recrutement"),
    },
    gemini: {
      apiKey: String(gemini.api_key || "").trim(),
      model: String(gemini.model || "gemini-3.8-flash").trim(),
    },
    graph: {
      tenantId: String(graph.tenant_id || "common").trim(),
      clientId: String(graph.client_id || "").trim(),
      clientSecret: String(graph.client_secret || "").trim(),
      refreshToken: String(graph.refresh_token || "").trim(),
      scope: String(graph.scope || "offline_access Notes.Read User.Read").trim(),
    },
  };
}

export function hasCrCredentials(cfg) {
  if (!cfg || !cfg.enabled) return false;
  if (!cfg.gemini?.apiKey) return false;
  if (!cfg.graph?.clientId || !cfg.graph?.clientSecret || !cfg.graph?.refreshToken) return false;
  return true;
}
