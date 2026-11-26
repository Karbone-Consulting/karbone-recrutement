# Karbone Recrutement — package unifié

Assistant d’installation graphique pour collègues (**sans Cursor**) :

- **Tri** (`tri/`) — filtrage des candidatures Outlook + vivier + règles YAML
- **Boond** (`boond-candidats/`) — fiches candidat + 1er entretien Teams + Notes mail

## Installation

1. Dézipper ce dossier
2. Double-cliquer **`Installer.cmd`**
3. Suivre l’assistant (prérequis → Outlook → dossiers → **vivier / règles** → Boond → option CR)

Documentation détaillée : [docs/installation.md](docs/installation.md)

## Tester sur votre machine (sandbox)

Ne lancez **pas** l’installateur dans votre copie de travail Cursor.  
Générez le zip, dézippez ailleurs (ex. Bureau `\karbone-recrutement-test`), lancez `Installer.cmd` dans ce sandbox.  
Laissez les tâches planifiées **décochées** au premier essai.

Voir [docs/installation.md](docs/installation.md#test-sandbox).

## Générer le zip (mainteneur)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make-unified-package.ps1
```

Le zip apparaît dans `releases/`.
