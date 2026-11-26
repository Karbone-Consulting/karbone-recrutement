/**
 * Accès session Outlook (msoutlook-mcp) — copie autonome pour boond-candidats.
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
  "Puis reconnectez-vous :",
  "    node scripts/outlook-login.mjs",
].join("\n");

function entryIn(packageDir) {
  if (!packageDir) return null;
  const candidate = join(packageDir, ENTRY);
  return existsSync(candidate) ? candidate : null;
}

function fromEnv() {
  const home = process.env.MSOUTLOOK_MCP_HOME?.trim();
  if (!home) return null;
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
  cached = fromEnv() || fromResolution() || fromWellKnownPaths() || fromNpmRoot() || null;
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

export async function browserLogin(forceNew = false) {
  return (await auth()).browserLogin(forceNew);
}

export async function getAuthStatus() {
  return (await auth()).getAuthStatus();
}

export async function isAuthenticated() {
  return (await auth()).isAuthenticated();
}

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
      "Session Outlook absente ou expirée.\nReconnectez-vous :\n    node scripts/outlook-login.mjs",
    );
    process.exit(1);
  }
  return token;
}
