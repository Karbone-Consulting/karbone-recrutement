# Installation Karbone Recrutement (collègues)

## En 30 secondes

1. Recevoir le zip `karbone-recrutement-…zip`
2. Dézipper
3. Double-cliquer **`Installer.cmd`**
4. Suivre la fenêtre graphique

## Runtimes inclus

Le ZIP embarque **Node.js LTS** et **Python 3.12** sous `vendor/` (portables, sans droits admin).

- Si Node/Python sont déjà installés sur le poste (versions suffisantes), l’assistant les utilise.
- Sinon, il bascule automatiquement sur `vendor/node` et `vendor/python`.
- L’étape **Environnement** crée ensuite les `.venv` et installe le connecteur Outlook (`msoutlook-mcp`).

## Ce que fait chaque étape

| Étape | Pourquoi |
|-------|----------|
| **Modules** | Choix des briques (Tri, Vivier, Boond, CR) |
| **Environnement** | Détecte Node/Python (`vendor/` ou système) + prépare `.venv` et le connecteur Outlook |
| **Outlook** | Auth Microsoft pour scanner Recrutement et l’agenda Teams |
| **Dossiers** | Où arrivent les CV ; où le tri range A contacter / A definir / Exclus |
| **Vivier / règles** | **YAML prêt avant le 1er mail** : écoles, seuils, mots-clés (`manual`) |
| **Boond** | Crée les fiches + action « 1er entretien » quand une réunion Teams matche |
| **CR Gemini** *(optionnel)* | Parcours guidé dans l’assistant (Gemini → Azure → OneNote) — mémo IT : [azure-onenote.md](azure-onenote.md) |
| **Tâches planifiées** | Filet horaire lun–ven (tri + Boond) et 19h30 (collecte vivier) |

## Configurer le filtrage avant le 1er recrutement

Trois modes dans l’assistant :

1. **Configurer mes règles maintenant** *(recommandé)*  
   Cochez les écoles cibles, ajustez les seuils (défaut Exclus &lt; 40, Contacter ≥ 65).  
   Écrit `tri/config/recruitment-rules.yaml` section **`manual`**.

2. **Importer des CV de référence**  
   Dossier de PDF « bons profils » → index + apprentissage → suggestions d’écoles.

3. **Seed Karbone tel quel**  
   Critères anonymisés fournis dans le package, sans formulaire.

### `manual` vs `auto`

- **`manual`** : posé à l’install (ou édité à la main) — **jamais écrasé**
- **`auto`** : régénéré le soir quand vous répondez à des candidats (`collect-vivier` + `learn`)

Tant que `manual.preferred_schools` est renseigné, il prime sur `auto`.

## Après l’install

- Le **tri** classe les mails du dossier Recrutement
- Quand vous **répondez** à un candidat, son CV rejoint **votre** vivier
- À **19h30**, les critères `auto` s’affinent
- Quand vous planifiez une **réunion Teams**, Boond crée la fiche + « 1er entretien »

## Identifiants Boond

1. Sur votre fiche utilisateur Boond : cocher *Autoriser l’appel aux API Rest via BasicAuth*
2. Dans l’assistant : login + mot de passe
3. Fichier local : `boond-candidats/data/boond-credentials.json` (jamais dans le zip)

## Session Outlook expirée

```text
node tri\scripts\outlook-login.mjs
```

(Token SPA ~24 h. Si Node n’est pas dans le PATH : `vendor\node\node.exe tri\scripts\outlook-login.mjs`.)

## Test sandbox

<a id="test-sandbox"></a>

Sur la machine du mainteneur :

```powershell
powershell -File scripts\make-unified-package.ps1
# Dézipper releases\karbone-recrutement-*.zip vers %USERPROFILE%\Desktop\karbone-recrutement-test
# Lancer Installer.cmd dans ce dossier
# Laisser les tâches planifiées décochées au 1er essai
# Vérifier tri\config\recruitment-rules.yaml après l’étape vivier
# Confirmer que Desktop\Cursor\PDF et boond-candidats n’ont pas changé
```

Le build télécharge Node/Python une fois dans `karbone-recrutement\vendor\` (cache réutilisé).

## Dépannage

| Problème | Action |
|----------|--------|
| Node / Python manquant alors que `vendor/` est présent | Autoriser `vendor\node` et `vendor\python` dans l’antivirus, puis « Relancer la détection » |
| Node / Python manquant (ZIP sans vendor / mode dev) | Liens dans l’assistant, puis « Relancer la détection » |
| Outlook login échoue | Ouvrir Outlook Web / Edge, réessayer |
| Boond 401 | BasicAuth + login/mdp corrects |
| Aucun tri | Vérifier `tri/data/outlook-folders.json` |
| CR non généré | Terminer l’étape CR auto dans l’assistant ; mémo IT [azure-onenote.md](azure-onenote.md) |
