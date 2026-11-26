/** Lecture de data/outlook-folders.json (format { id, path } ou string). */
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = join(__dirname, "..", "..");

export const FOLDERS_PATH = join(PROJECT_ROOT, "data", "outlook-folders.json");

const SETUP_HINT =
  "Dossier recrutement non configuré.\nLancez :\n    node scripts/setup-folders.mjs";

export function folderId(entry) {
  if (!entry) return null;
  if (typeof entry === "string") return entry;
  return entry.id || null;
}

export async function readFolders() {
  let raw;
  try {
    raw = await readFile(FOLDERS_PATH, "utf8");
  } catch {
    console.error(SETUP_HINT);
    process.exit(1);
  }
  return JSON.parse(raw);
}

/**
 * Dossiers à scanner pour le tracking CV :
 * racine Recrutement + sous-dossiers de tri (A contacter, Vivier, …).
 */
export async function recruitmentScanFolders(folders = null) {
  const all = folders || (await readFolders());
  const preferred = ["recrutement", "contact", "revoir", "vivier", "rejeter"];
  const keys = [
    ...preferred.filter((k) => all[k]),
    ...Object.keys(all).filter((k) => !preferred.includes(k)),
  ];
  const out = [];
  const seen = new Set();
  for (const key of keys) {
    const id = folderId(all[key]);
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const path = typeof all[key] === "object" ? all[key].path || key : key;
    out.push({ key, id, path });
  }
  if (!out.length) {
    console.error(SETUP_HINT);
    process.exit(1);
  }
  return out;
}
