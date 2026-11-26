/**
 * Lock exclusif pour éviter deux push-boond en parallèle (doublons d'actions Boond).
 */
import { open, readFile, unlink, mkdir } from "node:fs/promises";
import { dirname } from "node:path";

const STALE_MS = 2 * 60 * 60 * 1000; // 2 h

function pidAlive(pid) {
  if (!pid || !Number.isFinite(pid)) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

/**
 * @param {string} lockPath
 * @returns {Promise<{ release: () => Promise<void> }>}
 */
export async function acquirePushLock(lockPath) {
  await mkdir(dirname(lockPath), { recursive: true });
  const payload = {
    pid: process.pid,
    started_at: new Date().toISOString(),
  };

  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const fh = await open(lockPath, "wx");
      await fh.writeFile(`${JSON.stringify(payload, null, 2)}\n`, "utf8");
      await fh.close();
      return {
        release: async () => {
          try {
            await unlink(lockPath);
          } catch {
            /* already gone */
          }
        },
      };
    } catch (err) {
      if (err?.code !== "EEXIST") throw err;
      let existing = {};
      try {
        existing = JSON.parse(await readFile(lockPath, "utf8"));
      } catch {
        existing = {};
      }
      const started = Date.parse(existing.started_at || "") || 0;
      const stale = !started || Date.now() - started > STALE_MS;
      const alive = pidAlive(Number(existing.pid));
      if (!alive || stale) {
        try {
          await unlink(lockPath);
        } catch {
          /* race */
        }
        continue;
      }
      const ageMin = started ? Math.round((Date.now() - started) / 60000) : "?";
      throw new Error(
        `push-boond déjà en cours (pid=${existing.pid}, depuis ${ageMin} min). ` +
          `Réessayez plus tard, ou supprimez ${lockPath} si le process est mort.`,
      );
    }
  }
  throw new Error(`Impossible d'acquérir le lock ${lockPath}`);
}
