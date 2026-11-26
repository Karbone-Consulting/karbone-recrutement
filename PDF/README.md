# Tri automatique des candidatures

Classe les candidatures reçues par mail en comparant chaque CV au **vivier** des personnes déjà recrutées ou contactées, plus des règles éditables. Outlook est lu et rangé via la session du navigateur, sans Azure ni inscription d'application.

Le tri tourne tout seul, du lundi au vendredi, de 8h à 19h. Sur le **même créneau**, le projet voisin `boond-candidats` crée les fiches Boond lorsqu’une réunion Teams est planifiée. Chaque soir, les candidats auxquels vous avez répondu rejoignent le vivier et affinent les critères.

## Installation

Décompressez le ZIP, puis **double-cliquez `Installer.cmd`**.

L'installateur pose Node.js et Python s'ils manquent, prépare l'environnement, ouvre votre navigateur pour la connexion Outlook, vous fait choisir votre dossier de candidatures, et installe le tri automatique.

Deux moments demandent votre attention : la validation de votre compte dans le navigateur, et le choix du dossier où arrivent les candidatures.

Prérequis : Windows avec Edge, et le droit d'installer des logiciels (une fenêtre d'autorisation peut s'afficher).

## Vérifier que tout tourne

```powershell
node scripts\outlook-status.mjs
```

Affiche le compte connecté, la validité du jeton et les dossiers surveillés.

| Fichier | Contenu |
|---|---|
| `data/reports/tri-scheduled.log` | Journal du tri horaire |
| `../boond-candidats/data/reports/scheduled.log` | Journal push Boond (même créneau) |
| `data/reports/vivier-scheduled.log` | Journal de la collecte du vivier |
| `data/reports/tri-incremental.md` | Rapport du dernier lot trié |
| `data/reports/tri-watermark.json` | Horodatage du dernier tri réussi |

Si le journal signale une session Outlook absente :

```powershell
node scripts\outlook-login.mjs
```

## Comment un candidat est classé

Chaque CV reçoit un score de 0 à 100, moyenne pondérée de quatre critères comparés au vivier :

| Critère | Poids | Comparé à |
|---|---|---|
| Écoles | 0.50 | La liste des écoles cibles |
| Intitulés de poste | 0.20 | Les intitulés du vivier |
| Compétences | 0.20 | Les compétences du vivier |
| Expérience | 0.10 | La fourchette d'années du vivier |

La décision qui en découle :

- **A contacter** : score ≥ 65, **et** parcours prépa + école d'ingénieurs cible.
- **A definir** : entre 40 et 65, ou score élevé sans le parcours prépa + école cible.
- **Exclus** : score sous 40, ou règle bloquante (mot-clé exclu, stage ou alternance hors fin d'études).

Le duo prépa + école d'ingénieurs est la condition d'entrée dans « A contacter ». Un très bon score ne suffit pas sans lui.

## Ajuster les critères

Tout se passe dans [`config/recruitment-rules.yaml`](config/recruitment-rules.yaml), section **`manual`**. Ce que vous y écrivez **prime toujours** sur ce que le vivier apprend tout seul, et n'est jamais écrasé.

| Clé de `manual` | Rôle |
|---|---|
| `preferred_schools` | Les écoles considérées comme cibles |
| `weights` | Le poids des quatre critères |
| `thresholds` | `reject` (40) et `contact` (65) |
| `required_keywords` | Absents du CV = rejet |
| `excluded_keywords` | Présents dans le CV = rejet |
| `min_years` / `max_years` | Fourchette d'expérience acceptée |
| `intern` | Stages et alternances : ce qui est gardé ou exclu |
| `karbone_hints` | Mots métier qui donnent un bonus |
| `outlook.folders` | Noms des dossiers créés dans Outlook |

Après modification, rien à relancer : le tri suivant les prend en compte.

Pour voir l'effet des règles sur le vivier :

```powershell
.venv\Scripts\python -m src.agent report
```

## Le vivier qui s'enrichit

Chaque soir à 19h30, **seule une réponse envoyée** au candidat l'ajoute au vivier : le système repère un message dans vos éléments envoyés qui partage le fil de discussion du mail de candidature.

**Classer un candidat dans « A contacter » ne suffit pas.** Le tri le range là parce qu'il correspond aux critères, mais le vivier n'enregistre que les personnes auxquelles vous avez réellement écrit.

Son CV rejoint `data/reference-cvs/vivier/`, et les critères se recalculent.

Les compétences et la fourchette d'expérience se mettent à jour seules. Les **écoles cibles** sont seulement proposées :

```
Écoles suggérées par le vivier (2 nouvelle(s)) :
  + ENSAM       4 candidat(s) dans le vivier
  + NEOMA       2 candidat(s) dans le vivier
```

Elles ne sont pas appliquées, car les écoles pèsent la moitié du score et conditionnent la décision « A contacter » : quelques réponses à des profils hors cible suffiraient à diluer le critère sans que personne ne le remarque. Pour les accepter :

```powershell
.venv\Scripts\python -m src.agent learn --accept-schools
```

Ou, plus simplement, ajoutez les écoles voulues à `manual.preferred_schools`.

## Commandes manuelles

Utiles pour dépanner ou relancer une étape isolée.

```powershell
node scripts\outlook-login.mjs              # se reconnecter à Outlook
node scripts\outlook-login.mjs --force      # repartir de zéro
node scripts\outlook-status.mjs             # état de la session et des dossiers
node scripts\setup-folders.mjs              # rechoisir le dossier de candidatures
node scripts\setup-folders.mjs --list       # voir l'arborescence de la boîte
node scripts\collect-vivier.mjs --dry-run   # voir qui rejoindrait le vivier
```

```powershell
.venv\Scripts\python -m src.agent learn                 # réapprendre les critères
.venv\Scripts\python -m src.agent report                # rapport du vivier
.venv\Scripts\python -m src.agent screen <fichier.pdf>  # scorer un CV isolé
```

Lancer un tri immédiatement, sans attendre l'heure :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-tri-scheduled.ps1
```

Réinstaller ou retirer les tâches planifiées (Tri + Boond + Vivier) :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler.ps1
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler.ps1 -Uninstall
```

Tâches installées :

| Tâche | Créneau |
|---|---|
| `Karbone-Tri-Recrutement` | lun–ven 8h–19h (toutes les heures) **+ à la connexion Windows** (+3 min) |
| `Karbone-Boond-Push` | lun–ven 8h–19h (même créneau, si `../boond-candidats` présent) **+ à la connexion Windows** (+3 min) |
| `Karbone-Vivier` | lun–ven 19h30 |

Ajoutez `-WakeComputer` pour que le PC sorte de veille afin de trier.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make-share-package.ps1
```

Produit un ZIP daté sur le Bureau. Le vivier part sous forme **anonymisée** : écoles, compétences, intitulés et années sont conservés, les noms de candidats et les CV ne le sont pas. Le script refuse de fabriquer le paquet s'il y trouve un PDF ou un chemin personnel.

Le collègue décompresse, double-clique `Installer.cmd`, et repart de votre vivier comme socle. Son propre vivier s'y ajoute ensuite, sans jamais l'écraser.

## Si vous utilisez Cursor

Cursor n'est pas nécessaire, mais reste utilisable pour piloter Outlook en conversation. Copiez `.cursor/mcp.json.example` en `.cursor/mcp.json`, puis :

```powershell
.venv\Scripts\python -m src.agent outlook-playbook
```

## Limites

Pas d'OCR : un CV scanné est indexé mais signalé comme peu exploitable. Aucun mail n'est envoyé aux candidats. Le PC doit être allumé et la session Windows ouverte pour que le tri s'exécute.
