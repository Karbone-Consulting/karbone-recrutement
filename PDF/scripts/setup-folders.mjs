/**
 * Configuration des dossiers Outlook, en interactif ou pilotée par JSON (wizard).
 *
 *   node scripts/setup-folders.mjs
 *   node scripts/setup-folders.mjs --source "Boite de reception/Recrutement"
 *   node scripts/setup-folders.mjs --list
 *   node scripts/setup-folders.mjs --list-json
 *   node scripts/setup-folders.mjs --apply-json=path.json
 *   node scripts/setup-folders.mjs --yes       aucune question (avec --source)
 *
 * Format --apply-json :
 *   { "source_path": "…/Recrutement", "parent_path": null|"…",
 *     "create_dest": true, "also_write": ["../boond-candidats/data/outlook-folders.json"] }
 */
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createInterface } from "node:readline/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { FOLDERS_PATH } from "./lib/folders.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const OWA = "https://outlook.office.com/api/v2.0";
const MAX_DEPTH = 4;
const DEST_KEYS = ["contact", "revoir", "rejeter"];

const argOf = (name) => {
  const hit = process.argv.find((a) => a.startsWith(`--${name}=`));
  if (hit) return hit.slice(name.length + 3);
  const idx = process.argv.indexOf(`--${name}`);
  return idx !== -1 ? process.argv[idx + 1] : null;
};

function defaultNames() {
  const python = existsSync(join(ROOT, ".venv", "Scripts", "python.exe"))
    ? join(ROOT, ".venv", "Scripts", "python.exe")
    : existsSync(join(ROOT, ".venv", "bin", "python"))
      ? join(ROOT, ".venv", "bin", "python")
      : null;
  const fallback = {
    source_folder: "Recrutement",
    folders: {
      contact: "A contacter",
      revoir: "A definir",
      rejeter: "Exclus",
    },
  };
  if (!python) return fallback;
  try {
    const out = execFileSync(python, ["-m", "src.agent", "outlook-config"], {
      cwd: ROOT,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
      timeout: 30000,
    });
    return JSON.parse(out);
  } catch {
    return fallback;
  }
}

async function owaFetch(token, path, { method = "GET", params, body } = {}) {
  let url = `${OWA}/me${path}`;
  if (params) url += (url.includes("?") ? "&" : "?") + new URLSearchParams(params).toString();
  const res = await fetch(url, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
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
  const roots = await owaFetch(token, "/mailfolders", {
    params: { $top: "100", $select: SELECT },
  });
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
    const label = `${indent}${f.name}`.padEnd(46).slice(0, 46);
    console.log(`[${num}] ${label} ${String(f.count).padStart(5)} messages`);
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
  return (
    flat.find((f) => norm(f.path) === target) ||
    flat.find((f) => norm(f.name) === target) ||
    null
  );
}

async function ensureChild(token, parent, name, existing) {
  const hit = existing.find(
    (f) => String(f.DisplayName).toLowerCase() === name.toLowerCase(),
  );
  if (hit) {
    console.log(`  = ${name} (déjà présent)`);
    return { id: hit.Id, created: false };
  }
  const created = await owaFetch(token, `/MailFolders/${parent.id}/childfolders`, {
    method: "POST",
    body: { DisplayName: name },
  });
  console.log(`  + ${name} (créé)`);
  return { id: created.Id, created: true };
}

async function writeMapping(mapping, alsoWrite = []) {
  await mkdir(dirname(FOLDERS_PATH), { recursive: true });
  const text = JSON.stringify(mapping, null, 2) + "\n";
  await writeFile(FOLDERS_PATH, text, "utf8");
  const written = [FOLDERS_PATH];
  for (const extra of alsoWrite || []) {
    const target = resolve(String(extra).match(/^[A-Za-z]:[\\/]/) ? extra : join(ROOT, extra));
    await mkdir(dirname(target), { recursive: true });
    await writeFile(target, text, "utf8");
    written.push(target);
  }
  return written;
}

async function buildDestMapping(token, source, parent, config) {
  console.log(`\nDossiers de tri sous « ${parent.path} » :`);
  const existing = await childFolders(token, parent.id);
  const mapping = {
    recrutement: { id: source.id, path: source.path },
  };
  for (const key of DEST_KEYS) {
    const name = config.folders[key];
    const { id } = await ensureChild(token, parent, name, existing);
    mapping[key] = { id, path: `${parent.path}/${name}` };
  }
  return mapping;
}

async function applyFromJson(token, flat, config) {
  const applyPath = argOf("apply-json");
  if (!applyPath) throw new Error("--apply-json=chemin requis");
  const raw = await readFile(resolve(applyPath), "utf8");
  const spec = JSON.parse(raw.replace(/^\uFEFF/, ""));
  const sourcePath = spec.source_path || spec.source || config.source_folder;
  const source =
    (spec.source_id && flat.find((f) => f.id === spec.source_id)) ||
    findByPath(flat, sourcePath);
  if (!source) {
    throw new Error(`Dossier source « ${sourcePath} » introuvable`);
  }
  let parent = source;
  if (spec.parent_path) {
    parent = findByPath(flat, spec.parent_path);
    if (!parent) throw new Error(`Dossier parent « ${spec.parent_path} » introuvable`);
  }
  const createDest = spec.create_dest !== false;
  let mapping;
  if (createDest) {
    mapping = await buildDestMapping(token, source, parent, config);
  } else if (spec.mapping) {
    mapping = spec.mapping;
  } else {
    mapping = { recrutement: { id: source.id, path: source.path } };
  }
  const written = await writeMapping(mapping, spec.also_write || []);
  console.log(JSON.stringify({ ok: true, mapping, written }, null, 2));
}

async function main() {
  const token = await requireOwaToken();
  const config = defaultNames();

  console.error("Lecture de l'arborescence de votre boîte...");
  const flat = await walk(token);
  if (!flat.length) {
    console.error("Aucun dossier lisible dans la boîte.");
    process.exit(1);
  }

  if (process.argv.includes("--list-json")) {
    const payload = { folders: flat, defaults: config };
    const outPath = argOf("out-json");
    const text = JSON.stringify(payload, null, 2);
    if (outPath) {
      await mkdir(dirname(resolve(outPath)), { recursive: true });
      await writeFile(resolve(outPath), text, "utf8");
      console.error(`JSON écrit : ${resolve(outPath)}`);
    }
    console.log(text);
    return;
  }

  if (process.argv.includes("--list")) {
    printTree(flat);
    return;
  }

  if (argOf("apply-json")) {
    await applyFromJson(token, flat, config);
    return;
  }

  let source = null;
  const wanted = argOf("source");
  if (wanted) {
    source = findByPath(flat, wanted);
    if (!source) {
      console.error(`Dossier « ${wanted} » introuvable. Lancez --list pour voir l'arborescence.`);
      process.exit(1);
    }
  }

  const rl = createInterface({ input: process.stdin, output: process.stdout });
  try {
    if (!source) {
      printTree(flat);
      const suggestion = findByPath(flat, config.source_folder);
      console.log("\nDans quel dossier arrivent les candidatures ?");
      if (suggestion) {
        console.log(`(entrée vide = ${suggestion.path})`);
      }
      for (;;) {
        const answer = (await rl.question("Numéro du dossier : ")).trim();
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
    }

    console.log(`\nDossier source : ${source.path} (${source.count} messages)`);

    let parent = source;
    const answer = process.argv.includes("--yes")
      ? "o"
      : (
          await rl.question(
            `\nCréer les dossiers de tri sous « ${source.path} » ? [O/n] `,
          )
        )
          .trim()
          .toLowerCase();
    if (answer === "n" || answer === "non") {
      printTree(flat);
      for (;;) {
        const pick = (await rl.question("Numéro du dossier parent : ")).trim();
        const n = Number(pick);
        if (Number.isInteger(n) && n >= 1 && n <= flat.length) {
          parent = flat[n - 1];
          break;
        }
        console.log(`Entrez un nombre entre 1 et ${flat.length}.`);
      }
    }

    const mapping = await buildDestMapping(token, source, parent, config);
    await writeMapping(mapping);
    console.log(`\nConfiguration écrite : ${FOLDERS_PATH}`);
    console.log("Vérifiez avec : node scripts/outlook-status.mjs");
  } finally {
    rl.close();
  }
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
