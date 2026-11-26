# Boond candidats — push automatique

> **Version 1.3.0** (2026-09-17) — package collègues unifié. Voir **[FREEZE.md](FREEZE.md)**.
>
> **Installation collègues (recommandé) :** dézipper `../karbone-recrutement/releases/…` puis double-cliquer **`Installer.cmd`** (assistant graphique Tri + Boond).

Projet **indépendant** du tri de candidatures (`../PDF/`). Crée une fiche candidat dans **BoondManager** quand une **réunion Teams** avec le candidat est planifiée dans votre agenda Outlook, avec une action **« 1er entretien »** datée.

## Installation rapide

**Collègues sans Cursor** → package unifié [`../karbone-recrutement/`](../karbone-recrutement/) (`Installer.cmd`).

Développeurs / mise à jour locale :

1. Double-cliquez **`Installer.cmd`** (ou `powershell -File scripts/setup.ps1`)
2. `npm install -g msoutlook-mcp`
3. `node scripts/outlook-login.mjs`
4. `node scripts/setup-folders.mjs` — choisir le dossier recrutement
5. Copier `config/boond-credentials.example.json` → `data/boond-credentials.json` et renseigner **login + mot de passe** Boond (BasicAuth)
6. `.venv\Scripts\python.exe -m src.cli test-connection`

## Commandes

```bash
# Push manuel (sync + agenda Teams → fiche + 1er entretien + Note mail)
node scripts/push-boond.mjs

# Simulation
node scripts/push-boond.mjs --dry-run

# Un événement agenda précis
node scripts/push-boond.mjs --event-id=AAMkAG... --skip-sync

# Filtrer sur un fil tracking
node scripts/push-boond.mjs --conversation-id=AAQkAG... --skip-sync

# Scan seul du dossier recrutement
node scripts/sync-candidates.mjs

# Test API Boond
python -m src.cli test-connection
```

## Planification

Tâche Windows **`Karbone-Boond-Push`** — lun–ven **8h–19h** (même créneau que le tri CV) **+ à la connexion Windows** (+3 min) :

```powershell
# Recommandé : depuis le projet Tri (installe Tri + Boond + Vivier)
powershell -ExecutionPolicy Bypass -File ..\PDF\scripts\install-scheduler.ps1

# Ou uniquement Boond
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler.ps1
```

Journal : `data/reports/scheduled.log`

## Power Automate

Voir [docs/outlook-boond-trigger.md](docs/outlook-boond-trigger.md) — déclenchement sur **nouvel événement agenda** (Teams), filet horaire sinon.
## Credentials Boond

**Mode simple (recommandé)** — votre compte Boond :

1. Activer sur votre fiche : *Autoriser l'appel aux API Rest via BasicAuth*
2. Dans `data/boond-credentials.json` :
   - `login` — email / identifiant Boond
   - `password` — mot de passe Boond

**Mode JWT** (optionnel) : `auth: "jwt"` + `user_token` / `client_token` / `client_key`.

## Rédaction CR Gemini (optionnel)

Le batch peut enrichir l'action Boond `1er entretien` avec un CR généré par Gemini, à partir des notes OneNote (section `Recrutement`) et du CV.

1. Copier `config/cr-credentials.example.json` vers `data/cr-credentials.json`
2. Renseigner les accès:
   - `gemini.api_key` (modèle gratuit recommandé: `gemini-3.6-flash`)
   - `graph.client_id`, `graph.client_secret`, `graph.refresh_token`
3. Lancer le batch (`node scripts/push-boond.mjs`)

Le CR n'est généré que si l'entretien est passé (`interview_at`) avec une marge (`min_delay_minutes`, défaut 75 = 1h15, durée d'entretien 1h).

## Champs préremplis à l'import

| Zone Boond | Règle |
|---|---|
| Civilité | Heuristique prénom → `M.` / `Mme.` (vide si doute) |
| Étape | `Non contacté` |
| Provenance | JobTeaser → `Annonce école` |
| Contrat souhaité | `Stage` si stage/SFE détecté, sinon `CDI` |
| Expérience | `Débutant` si pas d'XP CDI, sinon vide |
| Formation | Dernière école détectée (dictionnaire Boond) |
| Action entretien | **`1er entretien`** (modèle Boond *Choisir un modèle*) à la création fiche, date = réunion Teams |
| Action fil mail | **Pas** à l'import : créée au **1er retour candidat**, puis blocs datés à chaque échange |

```bash
# Simulation fiche
.venv\Scripts\python.exe -m src.cli push --dry-run --candidate-file data/meriem-haddaoui.json

# Mise à jour d'une fiche existante
.venv\Scripts\python.exe -m src.cli push --candidate-file data/meriem-haddaoui.json --update-id 865

# Sync Note = fil mail (après push, ou seul)
node scripts/push-boond.mjs --sync-actions-only
node scripts/push-boond.mjs --sync-actions-only --dry-run
```

Chaque nouvel échange (reçu/envoyé, hors JobTeaser) est ajouté en bloc HTML daté sur **la même** Note (`boond_action_id` dans `data/tracking.json`).


## Flux

1. `sync-candidates.mjs` — mails avec PDF dans **Recrutement + sous-dossiers** (A contacter, Vivier, …) → `data/tracking.json`
2. Vous planifiez une **réunion Teams** avec le candidat dans Outlook
3. `push-boond.mjs` — match agenda + tracking → fiche Boond + action **1er entretien** (+ Note mail si retour déjà reçu)
## Isolation

Ce projet **ne modifie pas** le projet de tri. Token Outlook partagé possible (même `msoutlook-mcp` global).

## MCP Boond (optionnel, Cursor)

Complément d’**exploration manuelle** uniquement — le pipeline automatisé reste sur `BoondClient` + `src.cli`.

- Décision : [docs/architecture-boond.md](docs/architecture-boond.md)
- Install : [docs/mcp-boond.md](docs/mcp-boond.md) + exemple [`config/mcp-boond.example.json`](config/mcp-boond.example.json)
