/**
 * Accès à la session Outlook (msoutlook-mcp) sans chemin codé en dur.
 *
 * Le module est cherché dans l'ordre : variable MSOUTLOOK_MCP_HOME, node_modules
 * du projet, `npm root -g`, puis les emplacements d'installation Windows usuels.
 */
import { execSync } from "node:child_process";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = join(__dirname, "..", "..");
const PACKAGE = "msoutlook-mcp";
const ENTRY = join("dist", "auth", "index.js");

const INSTALL_HINT = [
  "Connecteur Outlook introuvable.",
  "",
  "Installez-le avec :",
  "    npm install -g msoutlook-mcp",
  "",
  "Si npm l'a posé ailleurs, indiquez le dossier :",
  "    setx MSOUTLOOK_MCP_HOME \"C:\\chemin\\vers\\msoutlook-mcp\"",
].join("\n");

function entryIn(packageDir) {
  if (!packageDir) return null;
  const candidate = join(packageDir, ENTRY);
  return existsSync(candidate) ? candidate : null;
}

function fromEnv() {
  const home = process.env.MSOUTLOOK_MCP_HOME?.trim();
  if (!home) return null;
  // Tolère aussi bien le dossier du paquet que le node_modules parent.
  return entryIn(home) || entryIn(join(home, PACKAGE));
}

function fromResolution() {
  try {
    const require = createRequire(join(PROJECT_ROOT, "package.json"));
    return require.resolve(`${PACKAGE}/${ENTRY.replace(/\\/g, "/")}`);
  } catch {
    return null;
  }
}

function fromNpmRoot() {
  try {
    const root = execSync("npm root -g", {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
      timeout: 15000,
    }).trim();
    return entryIn(join(root, PACKAGE));
  } catch {
    return null;
  }
}

function fromWellKnownPaths() {
  const home = homedir();
  const roots = [
    join(PROJECT_ROOT, "node_modules"),
    process.env.APPDATA ? join(process.env.APPDATA, "npm", "node_modules") : null,
    join(home, "AppData", "Roaming", "npm", "node_modules"),
    join(home, "AppData", "Local", "Programs", "nodejs", "node_modules"),
    process.env.ProgramFiles ? join(process.env.ProgramFiles, "nodejs", "node_modules") : null,
    "/usr/local/lib/node_modules",
    "/usr/lib/node_modules",
    join(home, ".npm-global", "lib", "node_modules"),
  ].filter(Boolean);
  for (const root of roots) {
    const hit = entryIn(join(root, PACKAGE));
    if (hit) return hit;
  }
  return null;
}

let cached = null;

export function resolveAuthModulePath() {
  if (cached) return cached;
  // `npm root -g` en dernier : c'est le seul candidat qui coûte un sous-processus.
  cached =
    fromEnv() || fromResolution() || fromWellKnownPaths() || fromNpmRoot() || null;
  if (!cached) {
    const err = new Error(INSTALL_HINT);
    err.code = "MSOUTLOOK_MCP_NOT_FOUND";
    throw err;
  }
  return cached;
}

let modulePromise = null;

async function auth() {
  if (!modulePromise) {
    modulePromise = import(pathToFileURL(resolveAuthModulePath()).href);
  }
  return modulePromise;
}

export async function getOwaToken() {
  return (await auth()).getOwaToken();
}

export async function getGraphToken() {
  return (await auth()).getGraphToken();
}

export async function browserLogin(forceNew = false) {
  return (await auth()).browserLogin(forceNew);
}

export async function getAuthStatus() {
  return (await auth()).getAuthStatus();
}

export async function isAuthenticated() {
  return (await auth()).isAuthenticated();
}

export async function clearSession() {
  return (await auth()).clearSession();
}

/**
 * Jeton OWA ou message d'erreur explicite puis sortie : tous les scripts de tri
 * ont besoin d'un jeton, aucun ne sait quoi faire sans.
 */
export async function requireOwaToken() {
  let token;
  try {
    token = await getOwaToken();
  } catch (err) {
    console.error(err.message);
    process.exit(1);
  }
  if (!token) {
    console.error(
      "Session Outlook absente ou expirée.\n" +
        "Reconnectez-vous avec :\n" +
        "    node scripts/outlook-login.mjs",
    );
    process.exit(1);
  }
  return token;
}
