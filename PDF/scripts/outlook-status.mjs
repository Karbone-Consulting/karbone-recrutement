/**
 * État de la session Outlook. Premier réflexe quand le tri automatique ne
 * classe plus rien : c'est presque toujours la session qui a expiré.
 *
 *   node scripts/outlook-status.mjs
 *
 * Code de sortie 1 si la session est absente, pour que les scripts PowerShell
 * puissent tester l'état avant de lancer un tri.
 */
import { existsSync } from "node:fs";
import { getAuthStatus } from "./lib/owa-auth.mjs";
import { FOLDERS_PATH, folderId, folderPath, readFolders } from "./lib/folders.mjs";

async function main() {
  const status = await getAuthStatus();

  if (!status.authenticated) {
    console.log("Session Outlook : ABSENTE");
    console.log("\nConnectez-vous avec :\n    node scripts/outlook-login.mjs");
    process.exit(1);
  }

  console.log("Session Outlook : ACTIVE");
  console.log(`  Compte        : ${status.upn || "inconnu"}`);
  console.log(`  Jeton valide  : ${status.owaTokenMinutesRemaining} min restantes`);
  console.log(`  Expiration    : ${status.owaTokenExpiry}`);

  if (status.owaTokenMinutesRemaining <= 0) {
    console.log("\n  Le jeton est expiré, il sera rafraîchi automatiquement au prochain appel.");
  }

  if (!existsSync(FOLDERS_PATH)) {
    console.log("\nDossiers Outlook : NON CONFIGURÉS");
    console.log("    node scripts/setup-folders.mjs");
    return;
  }

  const folders = await readFolders();
  console.log("\nDossiers Outlook :");
  for (const key of ["recrutement", "contact", "revoir", "rejeter"]) {
    const entry = folders[key];
    if (!folderId(entry)) {
      console.log(`  ${key.padEnd(12)} : absent`);
      continue;
    }
    console.log(`  ${key.padEnd(12)} : ${folderPath(entry) || "(id enregistré)"}`);
  }
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
