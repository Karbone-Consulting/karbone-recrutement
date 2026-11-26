/**
 * Connexion à Outlook Web, sans Cursor.
 *
 * Ouvre le navigateur, réutilise les cookies SSO Microsoft du poste et met en
 * cache le jeton dans %APPDATA%\msoutlook-mcp-server\. À relancer seulement si
 * la session expire : le rafraîchissement est automatique le reste du temps.
 *
 *   node scripts/outlook-login.mjs           connexion (silencieuse si possible)
 *   node scripts/outlook-login.mjs --force   repart de zéro, efface la session
 */
import { browserLogin, getAuthStatus } from "./lib/owa-auth.mjs";

const force = process.argv.includes("--force");

async function main() {
  if (!force) {
    const current = await getAuthStatus();
    if (current.authenticated && current.owaTokenMinutesRemaining > 5) {
      console.log(`Déjà connecté : ${current.upn || "compte inconnu"}`);
      console.log(`Jeton valide encore ${current.owaTokenMinutesRemaining} min.`);
      console.log("Pour forcer une reconnexion : node scripts/outlook-login.mjs --force");
      return;
    }
  }

  console.log(
    force
      ? "Reconnexion complète : une fenêtre de navigateur va s'ouvrir..."
      : "Connexion à Outlook : une fenêtre de navigateur peut s'ouvrir...",
  );

  const result = await browserLogin(force);
  if (!result) {
    console.error(
      "\nÉchec de la connexion.\n" +
        "Vérifiez que vous êtes connecté à Outlook dans Edge, puis réessayez :\n" +
        "    node scripts/outlook-login.mjs --force",
    );
    process.exit(1);
  }

  console.log(`\nConnecté : ${result.upn}`);
  console.log("Vous pouvez maintenant lancer : node scripts/setup-folders.mjs");
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
