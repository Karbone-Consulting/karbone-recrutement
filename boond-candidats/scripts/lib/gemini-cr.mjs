function truncate(text, maxChars) {
  const raw = String(text || "").trim();
  if (!raw) return "";
  if (raw.length <= maxChars) return raw;
  return `${raw.slice(0, maxChars)}\n\n[contenu tronqué]`;
}

const SECTION_KEYS = [
  "communication",
  "parcours",
  "motivation",
  "competences",
  "etat_recherche",
  "conclusion",
];

function buildPrompt({ candidate, interviewDate, onenoteText, cvText }) {
  return [
    "Tu es un assistant RH. Tu rédiges un compte rendu de 1er entretien.",
    "Style : professionnel, succinct, straight to the point.",
    "Faits uniquement. Style télégraphique RH : intitulé + faits concrets.",
    "N'invente JAMAIS d'information. Utilise uniquement les notes et le CV fournis.",
    "Ne recopie pas le CV mot pour mot. N'écris pas de formules vides (« démontre une capacité », « bien que », « candidat à potentiel »).",
    "Évite les adverbes et les phrases d'introduction.",
    "Si une information manque pour une section (sauf conclusion), écris « Non renseigné ».",
    "",
    "Tu dois retourner un objet JSON valide (et rien d'autre) avec exactement ces 6 clés :",
    '- "communication" : Communication / Savoir-être',
    '- "parcours" : formation puis expériences',
    '- "motivation" : Ce que le candidat recherche',
    '- "competences" : Compétences utiles au poste',
    '- "etat_recherche" : Disponibilité, process, localisation',
    '- "conclusion" : TOUJOURS une chaîne vide "" — ne rédige ni GO ni NO GO. Cette section est remplie manuellement après relecture.',
    "",
    "Règles de structure (identiques pour communication, parcours, motivation, competences, etat_recherche) :",
    "- Un thème = un bloc. Ligne vide entre deux blocs.",
    "- Ligne 1 du bloc : Intitulé — précisions (durée, lieu, contexte si connu).",
    "- Lignes suivantes : UN fait concret par ligne (livrable, outil, exemple, observation). Pas de « ; » pour coller plusieurs faits sur la même ligne.",
    "- Ordre : du plus récent ou du plus important au moins important.",
    "- Pas de markdown (#, *, -). Pas de paragraphe unique compacté. Pas de remplissage.",
    "",
    "Exemple de bloc :",
    "La Prairie — Stage Supply Chain / Procurement, Suisse (6 mois, fév–juil 2026)",
    "Planification de matières premières (or, caviar) vers la manufacture de Berneck",
    "Portefeuille de 72 fournisseurs",
    "Outil Power Automate pour le suivi des commandes",
    "",
    "Contenu attendu par section :",
    "- communication : un bloc par observation (langues, aisance orale, clarté, posture, etc.).",
    "- parcours : un premier bloc Formation (école, diplôme, spécialité) ; ensuite un bloc par expérience (Entreprise — poste).",
    "- motivation : un bloc par axe (cible de poste, secteur, ce qui attire, attentes). Les notes d'entretien restent des blocs distincts.",
    "- competences : un bloc par famille (outils, techno, métier).",
    "- etat_recherche : un bloc par item (disponibilité, process en cours, localisation, prétentions).",
    "- conclusion : chaîne vide uniquement. N'écris jamais GO, NO GO, ni une recommandation.",
    "",
    "Chaque valeur est une chaîne de texte brut (pas de HTML, pas de markdown).",
    "Échappe correctement les guillemets dans le JSON.",
    "",
    `CANDIDAT: ${(candidate.firstName || "").trim()} ${(candidate.lastName || "").trim()}`.trim(),
    `DATE_ENTRETIEN: ${interviewDate || "Non renseigné"}`,
    "",
    "NOTES D'ENTRETIEN (OneNote) :",
    onenoteText || "Non renseigné",
    "",
    "CV (EXTRAIT TEXTE) :",
    cvText || "Non renseigné",
    "",
    "Retourne UNIQUEMENT le JSON, sans explication ni commentaire autour.",
  ].join("\n");
}

function extractGeminiText(payload) {
  const parts = payload?.candidates?.[0]?.content?.parts || [];
  return parts
    .map((p) => String(p?.text || "").trim())
    .filter(Boolean)
    .join("\n\n")
    .trim();
}

function extractJsonObject(rawText) {
  let cleaned = rawText.trim();
  if (cleaned.startsWith("```")) {
    cleaned = cleaned.replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "").trim();
  }
  const start = cleaned.indexOf("{");
  const end = cleaned.lastIndexOf("}");
  if (start >= 0 && end > start) {
    return cleaned.slice(start, end + 1);
  }
  return cleaned;
}

function extractSectionByKey(raw, key) {
  const re = new RegExp(`"${key}"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"`, "s");
  const match = raw.match(re);
  if (!match) return "";
  try {
    return JSON.parse(`"${match[1]}"`);
  } catch {
    return match[1].replace(/\\n/g, "\n").replace(/\\"/g, '"');
  }
}

function parseGeminiSections(rawText) {
  const cleaned = extractJsonObject(rawText);
  let obj = {};
  try {
    obj = JSON.parse(cleaned);
  } catch {
    obj = {};
    for (const key of SECTION_KEYS) {
      const value = extractSectionByKey(cleaned, key);
      if (value) obj[key] = value;
    }
  }
  const sections = {};
  let filled = 0;
  for (const key of SECTION_KEYS) {
    if (key === "conclusion") {
      sections[key] = "";
      continue;
    }
    const value = String(obj[key] || "").trim();
    sections[key] = value || "Non renseigné";
    if (value) filled += 1;
  }
  if (!filled) {
    throw new Error("Gemini a renvoyé un JSON invalide ou sans sections");
  }
  return sections;
}

async function callGeminiGenerate(apiKey, model, body) {
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent?key=${encodeURIComponent(apiKey)}`;
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await res.json().catch(() => ({}));
  return { res, payload, model };
}

async function sleep(ms) {
  await new Promise((r) => setTimeout(r, ms));
}

export async function generateInterviewCrWithGemini({
  geminiCfg,
  candidate,
  interviewDate,
  onenoteText,
  cvText,
}) {
  const primary = geminiCfg.model || "gemini-3.8-flash";
  // Pas de gemini-2.x : retirés pour les nouvelles clés (404).
  const fallbacks = Array.isArray(geminiCfg.fallbackModels)
    ? geminiCfg.fallbackModels
    : ["gemini-flash-latest", "gemini-3.6-flash"];
  const models = [primary, ...fallbacks.filter((m) => m && m !== primary)];
  const apiKey = geminiCfg.apiKey;
  if (!apiKey) throw new Error("Gemini API key manquante");

  const prompt = buildPrompt({
    candidate,
    interviewDate,
    onenoteText: truncate(onenoteText, 14000),
    cvText: truncate(cvText, 12000),
  });

  const body = {
    contents: [{ role: "user", parts: [{ text: prompt }] }],
    generationConfig: {
      temperature: 0.2,
      topP: 0.9,
      maxOutputTokens: 4096,
      responseMimeType: "application/json",
    },
  };

  let lastErr = null;
  for (const model of models) {
    // Sur 503/429 : plusieurs essais sur le même modèle avant de basculer
    for (let attempt = 1; attempt <= 4; attempt += 1) {
      try {
        const { res, payload } = await callGeminiGenerate(apiKey, model, body);
        if (!res.ok) {
          const msg = payload?.error?.message || "erreur inconnue";
          lastErr = new Error(`Gemini HTTP ${res.status}: ${msg}`);
          if (res.status === 404) break; // modèle mort → suivant
          if (res.status === 503 || res.status === 429) {
            if (attempt < 4) {
              await sleep(2500 * attempt);
              continue;
            }
            break; // essayer le modèle suivant
          }
          throw lastErr;
        }
        const rawText = extractGeminiText(payload);
        if (!rawText) {
          lastErr = new Error("Gemini a renvoyé une réponse vide");
          break;
        }
        try {
          return { model, sections: parseGeminiSections(rawText) };
        } catch (err) {
          const retryBody = {
            ...body,
            generationConfig: { ...body.generationConfig, temperature: 0 },
          };
          const retry = await callGeminiGenerate(apiKey, model, retryBody);
          if (!retry.res.ok) {
            lastErr = new Error(
              `Gemini HTTP ${retry.res.status}: ${retry.payload?.error?.message || "erreur inconnue"}`,
            );
            if (retry.res.status === 503 || retry.res.status === 429) {
              if (attempt < 4) {
                await sleep(2500 * attempt);
                continue;
              }
              break;
            }
            if (retry.res.status === 404) break;
            throw lastErr;
          }
          const retryText = extractGeminiText(retry.payload);
          if (!retryText) throw err;
          return { model, sections: parseGeminiSections(retryText) };
        }
      } catch (err) {
        lastErr = err;
        const m = String(err.message || err);
        if (m.includes("HTTP 503") || m.includes("HTTP 429")) {
          if (attempt < 4) {
            await sleep(2500 * attempt);
            continue;
          }
          break;
        }
        if (m.includes("HTTP 404")) break;
        throw err;
      }
    }
  }
  throw lastErr || new Error("Gemini indisponible (tous les modèles ont échoué)");
}
