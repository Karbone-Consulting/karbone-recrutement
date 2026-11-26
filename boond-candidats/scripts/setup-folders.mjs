/**
 * Choisir le dossier Outlook où arrivent les candidatures.
 *   node scripts/setup-folders.mjs
 *   node scripts/setup-folders.mjs --list
 *   node scripts/setup-folders.mjs --source "Boite de reception/Recrutement"
 */
import { writeFile } from "node:fs/promises";
import { createInterface } from "node:readline/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { FOLDERS_PATH } from "./lib/folders.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OWA = "https://outlook.office.com/api/v2.0";
const MAX_DEPTH = 4;

const argOf = (name) => {
  const hit = process.argv.find((a) => a.startsWith(`--${name}=`));
  if (hit) return hit.slice(name.length + 3);
  return null;
};

async function owaFetch(token, path, { params } = {}) {
  let url = `${OWA}/me${path}`;
  if (params) url += (url.includes("?") ? "&" : "?") + new URLSearchParams(params).toString();
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  const text = await res.text();
  const payload = JSON.parse(text);
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${payload?.error?.message || text.slice(0, 120)}`);
  return payload;
}

const SELECT = "Id,DisplayName,TotalItemCount,ChildFolderCount";

async function childFolders(token, folderId) {
  const out = [];
  let skip = 0;
  for (;;) {
    const page = await owaFetch(token, `/MailFolders/${folderId}/childfolders`, {
      params: { $top: "100", $skip: String(skip), $select: SELECT },
    });
    const batch = page.value || [];
    out.push(...batch);
    if (batch.length < 100) break;
    skip += 100;
  }
  return out;
}

async function walk(token) {
  const roots = await owaFetch(token, "/mailfolders", { params: { $top: "100", $select: SELECT } });
  const flat = [];
  async function visit(folder, path, depth) {
    flat.push({
      id: folder.Id,
      name: folder.DisplayName,
      path,
      count: folder.TotalItemCount ?? 0,
      depth,
    });
    if ((folder.ChildFolderCount || 0) > 0 && depth < MAX_DEPTH) {
      for (const kid of await childFolders(token, folder.Id)) {
        await visit(kid, `${path}/${kid.DisplayName}`, depth + 1);
      }
    }
  }
  for (const root of roots.value || []) {
    await visit(root, root.DisplayName, 0);
  }
  return flat;
}

function printTree(flat) {
  const width = String(flat.length).length;
  flat.forEach((f, i) => {
    const num = String(i + 1).padStart(width);
    const indent = "  ".repeat(f.depth);
    console.log(`[${num}] ${indent}${f.name}`.padEnd(50).slice(0, 50), String(f.count).padStart(5));
  });
}

function findByPath(flat, wanted) {
  const norm = (s) =>
    String(s || "")
      .normalize("NFD")
      .replace(/\p{M}/gu, "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .replace(/\s*\/\s*/g, "/")
      .trim();
  const target = norm(wanted);
  return flat.find((f) => norm(f.path) === target) || flat.find((f) => norm(f.name) === target) || null;
}

async function main() {
  const token = await requireOwaToken();
  console.log("Lecture de l'arborescence Outlook...\n");
  const flat = await walk(token);
  if (process.argv.includes("--list")) {
    printTree(flat);
    return;
  }

  let source = null;
  const wanted = argOf("source");
  if (wanted) {
    source = findByPath(flat, wanted);
    if (!source) {
      console.error(`Dossier « ${wanted} » introuvable.`);
      process.exit(1);
    }
  } else {
    printTree(flat);
    const suggestion = findByPath(flat, "Recrutement");
    console.log("\nDossier où arrivent les candidatures (JobTeaser, etc.) :");
    if (suggestion) console.log(`(entrée vide = ${suggestion.path})`);
    const rl = createInterface({ input: process.stdin, output: process.stdout });
    try {
      for (;;) {
        const answer = (await rl.question("Numéro : ")).trim();
        if (!answer && suggestion) {
          source = suggestion;
          break;
        }
        const n = Number(answer);
        if (Number.isInteger(n) && n >= 1 && n <= flat.length) {
          source = flat[n - 1];
          break;
        }
        console.log(`Entrez un nombre entre 1 et ${flat.length}.`);
      }
    } finally {
      rl.close();
    }
  }

  const mapping = { recrutement: { id: source.id, path: source.path } };
  await writeFile(FOLDERS_PATH, JSON.stringify(mapping, null, 2) + "\n", "utf8");
  console.log(`\nOK — dossier recrutement : ${source.path}`);
  console.log(`Config : ${FOLDERS_PATH}`);
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
