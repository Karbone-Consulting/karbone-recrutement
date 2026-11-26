/** Test end-to-end : télécharge un CV + dry-run payload Boond. */
import { execFile } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { requireOwaToken } from "./lib/owa-auth.mjs";
import { owaFetch } from "./lib/reply-detect.mjs";

const execFileAsync = promisify(execFile);
const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, "..");

async function main() {
  const token = await requireOwaToken();
  const doc = JSON.parse(await readFile(join(ROOT, "data/tracking.json"), "utf8"));
  const c = doc.candidates[0];
  if (!c) throw new Error("Aucun candidat dans tracking.json");

  const body = await owaFetch(token, `/messages/${encodeURIComponent(c.message_id)}/attachments`, {
    params: { $select: "Id,Name,ContentType,Size,IsInline" },
  });
  const pdfs = (body.value || [])
    .filter((a) => !a.IsInline && String(a.ContentType || "").toLowerCase().includes("pdf"))
    .sort((a, b) => (b.Size || 0) - (a.Size || 0));
  if (!pdfs.length) throw new Error("Pas de PDF sur le mail test");

  const full = await owaFetch(
    token,
    `/messages/${encodeURIComponent(c.message_id)}/attachments/${encodeURIComponent(pdfs[0].Id)}`,
  );
  await mkdir(join(ROOT, "data/cvs"), { recursive: true });
  const dest = join(ROOT, "data/cvs", c.filename);
  await writeFile(dest, Buffer.from(full.ContentBytes, "base64"));
  c.cv_path = dest;

  const testPath = join(ROOT, "data/test-one.json");
  await writeFile(testPath, JSON.stringify(c, null, 2), "utf8");

  const py = join(ROOT, ".venv/Scripts/python.exe");
  const { stdout } = await execFileAsync(
    py,
    ["-m", "src.cli", "push", "--dry-run", "--candidate-file", testPath],
    { cwd: ROOT, encoding: "utf8" },
  );
  console.log("Candidat test :", c.filename);
  console.log("CV :", dest);
  console.log(stdout);
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
