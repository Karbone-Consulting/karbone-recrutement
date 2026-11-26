# Déclencher le push Boond depuis Outlook (réunion Teams)

La fiche candidat Boond est créée lorsqu’une **réunion Microsoft Teams** avec le candidat apparaît dans votre **agenda Outlook** (pas sur une simple réponse mail).

Une action Boond **« 1er entretien »** est alors créée avec la **date/heure** de l’événement, en copiant le modèle d’action **« 1er Entretien »** (UI Boond *Choisir un modèle* : grille Communication / Parcours / Motivation…). Le lien Teams est ajouté sous la grille.

## Prérequis

- Projet `boond-candidats` installé (`Installer.cmd`)
- Session Outlook active (`node scripts/outlook-login.mjs`)
- Credentials Boond dans `data/boond-credentials.json`
- Candidat présent dans `data/tracking.json` (`node scripts/sync-candidates.mjs` — scan Recrutement **et** sous-dossiers de tri)

## Comportement

1. Scan agenda **J-7 → J+60** (`/me/calendarview`)
2. Filtre : réunion Teams (online / lien Teams) + au moins un invité externe
3. Match candidat :
   - email invité = `candidate_email` (déduit du fil mail), **ou**
   - sujet événement ≈ sujet tracking (`Candidature Karbone - …`)
4. `push` fiche + CV (si pas déjà poussé)
5. Action **1er entretien** : modèle Boond homonyme + `startDate` = début réunion
6. Sync Note fil mail si retour candidat déjà reçu

**Idempotent** : `outlook_event_id` + `boond_interview_action_id` dans le tracking évitent les doublons.

## Filet planifié (recommandé)

Tâche Windows **`Karbone-Boond-Push`** — lun–ven **8h–19h** (même créneau que `Karbone-Tri-Recrutement`) **+ à la connexion Windows** (+3 min) :

```powershell
# Depuis le projet Tri (installe Tri + Boond + Vivier)
powershell -ExecutionPolicy Bypass -File ..\PDF\scripts\install-scheduler.ps1

# Ou depuis boond-candidats
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler.ps1
```

```bash
node scripts/push-boond.mjs
```

Journal : `data/reports/scheduled.log` (et `boond-push.log` si utilisé)

## Power Automate (optionnel, plus réactif)

Trigger calendrier plutôt que Sent Items :

1. [Power Automate](https://make.powerautomate.com) → flux cloud
2. Trigger : **Office 365 Outlook — When an event is added, updated or deleted (V3)** (ou équivalent « nouvel événement »)
3. Action desktop : lancer `scripts\run-push-boond.ps1`

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\VOTRE_USER\Desktop\Cursor\boond-candidats\scripts\run-push-boond.ps1" -EventId "%EventId%"
```

Paramètres acceptés : `-EventId` et/ou `-ConversationId`.

Le filet horaire (même créneau que le tri CV) couvre le reste.

## Ciblage manuel

```bash
# Un événement précis
node scripts/push-boond.mjs --event-id=AAMkAG... --skip-sync

# Filtrer le matching sur un fil tracking
node scripts/push-boond.mjs --conversation-id=AAQkAG...

# Simulation
node scripts/push-boond.mjs --dry-run
```

## Dépannage

| Problème | Action |
|----------|--------|
| Session Outlook expirée | `node scripts/outlook-login.mjs` |
| Boond 401 | Vérifier `data/boond-credentials.json` |
| Aucun match | Vérifier tracking + que l’invité / le sujet correspond ; relancer `sync-candidates.mjs` |
| Pas d’action entretien | Voir `boond_error` / log ; type **et** modèle d’action `1er entretien` doivent exister |
| CV non attaché | Fiche créée quand même ; `--reupload-cv` via CLI Python si besoin |

## Note fil mail

Indépendante de l’entretien : créée/enrichie au **1er retour candidat** (hors JobTeaser, hors notifications d’agenda : Accepté/Refusé, invitation Teams, transfert de rendez-vous) via `sync-action`. Le contenu de la Note est **reconstruit** à chaque sync (pas d’append) pour éviter les doublons.
