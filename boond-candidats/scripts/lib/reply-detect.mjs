/** Accès OWA authentifié + lecture/écriture de data/tracking.json. */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..", "..");
const OWA = "https://outlook.office.com/api/v2.0";
const TRACKING_PATH = join(ROOT, "data", "tracking.json");

export function isoZ(value) {
  return new Date(value).toISOString().replace(/\.\d{3}Z$/, "Z");
}

export async function readTracking() {
  try {
    return JSON.parse(await readFile(TRACKING_PATH, "utf8"));
  } catch {
    return { updated_at: null, candidates: [] };
  }
}

export async function owaFetch(token, path, { params } = {}) {
  let url = `${OWA}/me${path}`;
  if (params) url += (url.includes("?") ? "&" : "?") + new URLSearchParams(params).toString();
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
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

export async function saveTracking(candidates) {
  await mkdir(dirname(TRACKING_PATH), { recursive: true });
  await writeFile(
    TRACKING_PATH,
    JSON.stringify({ updated_at: new Date().toISOString(), candidates }, null, 2),
    "utf8",
  );
}
