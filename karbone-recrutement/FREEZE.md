# Freeze — karbone-recrutement 1.3.0

**Date :** 2026-09-17  
**Contenu :** assistant d’installation unifié Tri + Boond pour collègues (hors Cursor).

## Inclus

- `Installer.cmd` → `scripts/setup-wizard.ps1` (WPF, vues dans `scripts/ui/*.xaml`)
- `tri/` — filtrage + vivier + `init-rules` (YAML `manual` à l’install)
- `boond-candidats/` — push Teams / Note mail / CR optionnel
- Docs : `docs/installation.md`, `docs/azure-onenote.md`
- Fabrication zip : `scripts/make-unified-package.ps1`

## Test sandbox (obligatoire avant partage)

1. `powershell -File scripts\make-unified-package.ps1`
2. Dézipper vers `%USERPROFILE%\Desktop\karbone-recrutement-test`
3. Lancer `Installer.cmd` dans le sandbox
4. À l’étape vivier : cocher des écoles → vérifier `tri\config\recruitment-rules.yaml`
5. À l’étape Modules : désactiver « Automatiser avec les tâches planifiées Windows » au 1er essai
6. Confirmer que `Desktop\Cursor\PDF` et `boond-candidats` sont intacts
