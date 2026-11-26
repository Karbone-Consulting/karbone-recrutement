# Version figée — boond-candidats 1.3.0

**Date de gel :** 2026-09-17  
**Statut :** package unifié collègues (`../karbone-recrutement/`) + assistant graphique ; cœur 1.2.0 (CR / Note mail) inchangé.

## 1.3.0 — livraison collègues

| Composant | État |
|-----------|------|
| Package unifié Tri + Boond | OK — `karbone-recrutement/scripts/make-unified-package.ps1` |
| Assistant WinForms | OK — `karbone-recrutement/scripts/setup-wizard.ps1` |
| Snapshot Boond (sans secrets / tracking) | OK — `scripts/create-snapshot.ps1` |

Le prompting CR, l’injection template et le filtre Note mail restent ceux de **1.2.0** (ci-dessous).

---

# Historique — gel 1.2.0 (2026-09-10)

**Statut :** CR Gemini (Pauline #866 / action #3843) et Note fil mail (Pauline #3845, Tedjeddine #3846, Vassily #3847) validés dans Boond.

Ne pas modifier le prompting CR, l’injection template, ni le filtre Note mail tant que le format n’a pas été revu. Reprendre à partir de la section « Reprise » ci-dessous.

---

## Ce qui est livré et testé

| Composant | État |
|-----------|------|
| Client API Boond (`src/boond_client.py`) | OK |
| Push fiche + action `1er entretien` | OK — relocation ItemId Outlook après déplacement de dossier |
| Sync Note fil mail | OK — reconstruction (pas d’append), hors JobTeaser / notifs agenda |
| Fusion de fils Outlook | OK — JobTeaser + « Candidature Karbone » + email candidat |
| CR Gemini → remplissage template existant | OK — JSON 6 sections, pas de nouvelle action |
| OneNote (section Recrutement) + texte CV | OK |
| Prompt CR (blocs toutes sections) | OK — `scripts/lib/gemini-cr.mjs` |
| HTML CR (titre gras + puces, titres 16 pt) | OK — `src/cli.py` `_section_text_to_html` |
| Conclusion / GO–NO GO | OK — jamais générée, remplissage manuel |

## CR Gemini — règles figées

Voir README et `scripts/lib/gemini-cr.mjs` (`buildPrompt`).

- Déclenchement : entretien passé (`interview_at` + `min_delay_minutes`, défaut **75**)
- Cible : action Boond existante `boond_interview_action_id` (jamais de création)
- Idempotence : `cr_source_hash` (notes + CV + date) ; `--force-cr` pour régénérer
- Sections factuelles : un thème par bloc (`Intitulé — précisions` + un fait par ligne)
- Conclusion : chaîne vide uniquement

## Note fil mail — règles figées

Voir `src/action_thread.py` et `scripts/lib/thread-sync.mjs`.

- Création / MAJ au 1er inbound **réel** (hors JobTeaser)
- Exclus : Accepté / Refusé / Tentative, invitation Teams, transfert de rendez-vous (`TR:`)
- Le HTML de la Note est **reconstruit** à chaque sync (`action_content_hash`) — ne pas revenir à l’append (Boond retire `data-msg-id` → doublons)

## Hors gel

- Credentials (`data/boond-credentials.json`, `data/cr-credentials.json`)
- `data/tracking.json` (runtime)

## Reprise

1. Ne pas retoucher `buildPrompt` ni le filtre Note mail sans revalider un cas réel dans Boond
2. Batch : `node scripts/push-boond.mjs` (CR seul : `--cr-only` ; forcer un CR : `--force-cr`)
3. Snapshot précédent : `releases/boond-candidats-1.1.0-2026-09-03.zip`

## Archive snapshot

`releases/boond-candidats-1.2.0-2026-09-10.zip`

Pour recréer l'archive :
```powershell
powershell -ExecutionPolicy Bypass -File scripts\create-snapshot.ps1
```
