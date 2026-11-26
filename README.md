# Karbone Recrutement

Monorepo des outils de recrutement Karbone :

| Dossier | Rôle |
|---------|------|
| [`PDF/`](PDF/) | Tri des candidatures Outlook + vivier |
| [`boond-candidats/`](boond-candidats/) | Push BoondManager (fiches, 1er entretien, notes mail, CR) |
| [`karbone-recrutement/`](karbone-recrutement/) | Package unifié collègues + assistant d’installation |

## Installation collègues

1. Générer le ZIP (mainteneur) :

```powershell
powershell -ExecutionPolicy Bypass -File karbone-recrutement\scripts\make-unified-package.ps1
```

2. Distribuer le ZIP depuis `karbone-recrutement\releases\`
3. Le collègue dézippe et lance `Installer.cmd`

## Développement

Chaque sous-projet a son propre `README.md`. Les secrets (`data/*-credentials.json`, `tracking.json`, CVs) ne sont **pas** versionnés.
