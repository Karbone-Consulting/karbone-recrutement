const GRAPH_BASE = "https://graph.microsoft.com/v1.0";

function fold(text) {
  return String(text || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function stripHtml(html) {
  return String(html || "")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<\/(p|div|li|h1|h2|h3|h4|h5|h6)>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/\r/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .replace(/[ \t]{2,}/g, " ")
    .trim();
}

function extractNameFromFilename(filename) {
  const raw = String(filename || "")
    .replace(/\.pdf$/i, "")
    .replace(/_/g, " ")
    .trim();
  if (!raw) return [];
  const words = raw.split(/\s+/);
  const schoolWords = new Set([
    "ensam", "centrale", "nantes", "lyon", "paris", "lille", "bordeaux",
    "toulouse", "marseille", "grenoble", "strasbourg", "rennes", "montpellier",
    "mines", "polytechnique", "edhec", "essec", "hec", "insa", "ensc", "edc",
    "supelec", "telecom", "ensta", "ensae", "ensai", "ens", "epita", "epitech",
    "ece", "efrei", "esiee", "estp", "entpe", "enpc", "isae", "supaero",
    "cv", "resume", "candidature", "karbone", "club", "entreprises",
    "universite", "université", "savoie", "mont", "blanc", "arts", "metiers",
  ]);
  const nameWords = words.filter((w) => !schoolWords.has(fold(w)) && w.length > 1);
  return nameWords;
}

function candidateTitleVariants(candidate) {
  const first = String(candidate.firstName || "").trim();
  const last = String(candidate.lastName || "").trim();
  const variants = [];
  if (first || last) {
    const full = `${first} ${last}`.trim();
    const rev = `${last} ${first}`.trim();
    if (full) variants.push(full);
    if (rev && rev !== full) variants.push(rev);
  }
  const nameWords = extractNameFromFilename(candidate.filename);
  if (nameWords.length >= 2) {
    variants.push(nameWords.join(" "));
    variants.push([...nameWords].reverse().join(" "));
    if (nameWords.length === 2) {
      variants.push(nameWords[0]);
      variants.push(nameWords[1]);
    }
  }
  const fromFile = String(candidate.filename || "")
    .replace(/\.pdf$/i, "")
    .replace(/_/g, " ")
    .trim();
  if (fromFile) variants.push(fromFile);
  return variants.filter(Boolean);
}

async function graphFetch(token, path, { absolute = false } = {}) {
  const url = absolute ? path : `${GRAPH_BASE}${path}`;
  const res = await fetch(url, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });
  const contentType = String(res.headers.get("content-type") || "");
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`Graph HTTP ${res.status}: ${body.slice(0, 240)}`);
  }
  if (contentType.includes("text/html")) {
    return await res.text();
  }
  return await res.json();
}

async function getGraphToken(graphCfg) {
  const tenant = graphCfg.tenantId || "common";
  const body = new URLSearchParams({
    grant_type: "refresh_token",
    client_id: graphCfg.clientId,
    client_secret: graphCfg.clientSecret,
    refresh_token: graphCfg.refreshToken,
    scope: graphCfg.scope || "offline_access Notes.Read User.Read",
  });
  const res = await fetch(`https://login.microsoftonline.com/${tenant}/oauth2/v2.0/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: body.toString(),
  });
  const payload = await res.json().catch(() => ({}));
  if (!res.ok || !payload.access_token) {
    throw new Error(`OAuth Graph impossible: ${payload.error_description || payload.error || res.status}`);
  }
  return payload.access_token;
}

export async function fetchCandidateOneNote(candidate, crCfg) {
  const token = await getGraphToken(crCfg.graph);
  const sectionName = crCfg.onenote.sectionName || "Recrutement";

  const sections = await graphFetch(token, `/me/onenote/sections?$top=100&$select=id,displayName`);
  const section = (sections.value || []).find((s) => fold(s.displayName) === fold(sectionName));
  if (!section?.id) {
    return { found: false, reason: `section introuvable: ${sectionName}` };
  }

  const pages = await graphFetch(
    token,
    `/me/onenote/sections/${encodeURIComponent(section.id)}/pages?$top=100&$select=id,title,lastModifiedDateTime,contentUrl`,
  );
  const variants = candidateTitleVariants(candidate).map((v) => fold(v));
  const allPages = pages.value || [];
  const page =
    allPages.find((p) => variants.includes(fold(p.title))) ||
    allPages.find((p) => variants.some((v) => fold(p.title).includes(v))) ||
    allPages.find((p) => {
      const titleWords = fold(p.title).split(/\s+/).filter((w) => w.length > 1);
      if (titleWords.length < 2) return false;
      return variants.some((v) => titleWords.every((tw) => v.includes(tw)));
    }) ||
    allPages.find((p) => {
      const titleWords = fold(p.title).split(/\s+/).filter((w) => w.length > 1);
      if (titleWords.length < 2) return false;
      return variants.some((v) => {
        const vw = v.split(/\s+/).filter((w) => w.length > 1);
        return titleWords.every((tw) => vw.some((w) => w.includes(tw) || tw.includes(w)));
      });
    });

  if (!page?.contentUrl) {
    return {
      found: false,
      reason: `page OneNote introuvable (${variants[0] || "nom candidat"})`,
      section_id: section.id,
    };
  }

  const html = await graphFetch(token, page.contentUrl, { absolute: true });
  const text = stripHtml(html);
  return {
    found: true,
    section_id: section.id,
    page_id: page.id,
    page_title: page.title,
    page_last_modified: page.lastModifiedDateTime || null,
    text,
  };
}
