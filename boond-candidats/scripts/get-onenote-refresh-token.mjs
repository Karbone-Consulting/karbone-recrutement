/**
 * Obtient un refresh_token Graph (OneNote) et l'écrit dans data/cr-credentials.json.
 *
 * Prérequis Azure Portal (Inscription d'application) :
 *   - Type d'app : Web (confidentielle, avec secret)
 *   - URI de redirection : http://localhost:8765/callback
 *   - Autorisations déléguées : Notes.Read, User.Read, offline_access
 *
 * Usage :
 *   node scripts/get-onenote-refresh-token.mjs
 */
import { createServer } from "node:http";
import { readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { exec } from "node:child_process";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");
const CREDS_PATH = join(ROOT, "data", "cr-credentials.json");
const PORT = 8765;
const REDIRECT_URI = `http://localhost:${PORT}/callback`;
const SCOPE = "offline_access Notes.Read User.Read";

function openBrowser(url) {
  const cmd =
    process.platform === "win32"
      ? `start "" "${url}"`
      : process.platform === "darwin"
        ? `open "${url}"`
        : `xdg-open "${url}"`;
  exec(cmd);
}

async function main() {
  let raw = await readFile(CREDS_PATH, "utf8");
  if (raw.charCodeAt(0) === 0xfeff) raw = raw.slice(1);
  const doc = JSON.parse(raw);
  const graph = doc.graph || {};
  const clientId = String(graph.client_id || "").trim();
  const clientSecret = String(graph.client_secret || "").trim();
  const tenant = String(graph.tenant_id || "common").trim() || "common";

  if (!clientId || !clientSecret) {
    throw new Error("client_id / client_secret manquants dans data/cr-credentials.json");
  }

  const authUrl =
    `https://login.microsoftonline.com/${encodeURIComponent(tenant)}/oauth2/v2.0/authorize` +
    `?client_id=${encodeURIComponent(clientId)}` +
    `&response_type=code` +
    `&redirect_uri=${encodeURIComponent(REDIRECT_URI)}` +
    `&response_mode=query` +
    `&scope=${encodeURIComponent(SCOPE)}` +
    `&prompt=select_account`;

  console.log("1) Ajoutez si besoin cette URI de redirection dans Azure (type Web) :");
  console.log(`   ${REDIRECT_URI}`);
  console.log("");
  console.log("2) Connexion Microsoft dans le navigateur...");
  console.log(authUrl);
  console.log("");

  const code = await new Promise((resolve, reject) => {
    const server = createServer(async (req, res) => {
      try {
        const u = new URL(req.url, `http://localhost:${PORT}`);
        if (u.pathname !== "/callback") {
          res.writeHead(404);
          res.end("Not found");
          return;
        }
        const err = u.searchParams.get("error");
        if (err) {
          const desc = u.searchParams.get("error_description") || err;
          res.writeHead(400, { "Content-Type": "text/html; charset=utf-8" });
          res.end(`<h1>Échec OAuth</h1><pre>${desc}</pre>`);
          server.close();
          reject(new Error(desc));
          return;
        }
        const authCode = u.searchParams.get("code");
        if (!authCode) {
          res.writeHead(400, { "Content-Type": "text/plain" });
          res.end("Code manquant");
          return;
        }
        res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
        res.end(
          "<h1>OK</h1><p>Refresh token récupéré. Vous pouvez fermer cet onglet et revenir au terminal.</p>",
        );
        server.close();
        resolve(authCode);
      } catch (e) {
        reject(e);
      }
    });
    server.listen(PORT, "127.0.0.1", () => {
      openBrowser(authUrl);
    });
    server.on("error", reject);
    setTimeout(() => {
      server.close();
      reject(new Error("Timeout 5 min — aucun consentement reçu"));
    }, 5 * 60 * 1000);
  });

  console.log("3) Échange du code contre les tokens...");
  const body = new URLSearchParams({
    client_id: clientId,
    client_secret: clientSecret,
    grant_type: "authorization_code",
    code,
    redirect_uri: REDIRECT_URI,
    scope: SCOPE,
  });
  const tokenRes = await fetch(
    `https://login.microsoftonline.com/${encodeURIComponent(tenant)}/oauth2/v2.0/token`,
    {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString(),
    },
  );
  const payload = await tokenRes.json().catch(() => ({}));
  if (!tokenRes.ok || !payload.refresh_token) {
    throw new Error(
      `Échange token échoué: ${payload.error_description || payload.error || tokenRes.status}`,
    );
  }

  doc.graph = doc.graph || {};
  doc.graph.refresh_token = payload.refresh_token;
  doc.graph.scope = SCOPE;
  doc.enabled = true;
  await writeFile(CREDS_PATH, JSON.stringify(doc, null, 2), "utf8");

  console.log("");
  console.log(`Refresh token enregistré (${payload.refresh_token.length} caractères).`);
  console.log(`Fichier : ${CREDS_PATH}`);
  if (payload.access_token) {
    // Smoke test Graph
    const me = await fetch("https://graph.microsoft.com/v1.0/me", {
      headers: { Authorization: `Bearer ${payload.access_token}` },
    });
    if (me.ok) {
      const profile = await me.json();
      console.log(`Graph OK — connecté : ${profile.displayName || profile.userPrincipalName}`);
    } else {
      console.log(`Graph smoke test HTTP ${me.status}`);
    }
  }
}

main().catch((err) => {
  console.error("ERREUR:", err.message || err);
  process.exit(1);
});
