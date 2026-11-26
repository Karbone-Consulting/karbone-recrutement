# Mémo IT — CR Gemini / OneNote (optionnel)

La procédure complète se fait **dans l’assistant d’installation** (étape **CR auto**), sous-étape par sous-étape avec validation.

Sans cette config, le reste fonctionne (tri, vivier, fiches Boond, échanges mail). Seul le compte-rendu auto est désactivé.

## Mémo technique

| Élément | Valeur |
|---------|--------|
| URI de redirection | `http://localhost:8765/callback` (type **Web**) |
| Scopes Graph | `Notes.Read`, `User.Read`, `offline_access` |
| Section OneNote | `Recrutement` (page dont le titre contient le nom du candidat) |
| Fichier local | `boond-candidats/data/cr-credentials.json` |
| Script OAuth | `boond-candidats/scripts/get-onenote-refresh-token.mjs` |

Type d’appli Azure : **confidentielle** (secret client). Éviter une SPA seule (refresh tokens SPA trop courts — AADSTS700084).

Délai avant génération du CR : `interview_at` + `min_delay_minutes` (défaut 75 = 1 h 15).
