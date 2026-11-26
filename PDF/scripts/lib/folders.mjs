/**
 * Lecture de data/outlook-folders.json.
 *
 * Le fichier est écrit par scripts/setup-folders.mjs au format
 * { "recrutement": { "id": "...", "path": "..." }, ... }.
 * L'ancien format, où la valeur était directement l'identifiant, reste accepté.
 */
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = join(__dirname, "..", "..");

export const FOLDERS_PATH = join(PROJECT_ROOT, "data", "outlook-folders.json");

const SETUP_HINT =
  "Dossiers Outlook non configurés.\n" +
  "Lancez :\n" +
  "    node scripts/setup-folders.mjs";

export function folderId(entry) {
  if (!entry) return null;
  if (typeof entry === "string") return entry;
  return entry.id || null;
}

export function folderPath(entry) {
  if (!entry || typeof entry === "string") return null;
  return entry.path || null;
}

export async function readFolders() {
  let raw;
  try {
    raw = await readFile(FOLDERS_PATH, "utf8");
  } catch {
    console.error(SETUP_HINT);
    process.exit(1);
  }
  try {
    return JSON.parse(raw);
  } catch (err) {
    console.error(`${FOLDERS_PATH} illisible : ${err.message}\n${SETUP_HINT}`);
    process.exit(1);
  }
}

/**
 * Table clé -> identifiant, à plat. Les scripts qui indexent par décision
 * (`FOLDERS[row.decision]`) travaillent ainsi indifféremment sur les deux formats.
 */
export async function readFolderIds() {
  const all = await readFolders();
  return Object.fromEntries(
    Object.entries(all)
      .map(([key, entry]) => [key, folderId(entry)])
      .filter(([, id]) => id),
  );
}

/** Identifiant d'un dossier, ou sortie avec un message actionnable. */
export async function requireFolderId(key, folders = null) {
  const all = folders || (await readFolders());
  const id = folderId(all[key]);
  if (!id) {
    console.error(
      `Dossier « ${key} » absent de data/outlook-folders.json.\n${SETUP_HINT}`,
    );
    process.exit(1);
  }
  return id;
}
