/**
 * Connexion Outlook (navigateur) — boond-candidats.
 *   node scripts/outlook-login.mjs
 */
import { browserLogin, getAuthStatus } from "./lib/owa-auth.mjs";

const force = process.argv.includes("--force");

try {
  if (!force) {
    const status = await getAuthStatus();
    if (status?.authenticated) {
      console.log("Session Outlook déjà active.");
      process.exit(0);
    }
  }
  console.log("Ouverture du navigateur pour la connexion Microsoft...");
  await browserLogin(force);
  console.log("Connecté. Vous pouvez lancer node scripts/push-boond.mjs");
} catch (err) {
  console.error(err.message || err);
  process.exit(1);
}
