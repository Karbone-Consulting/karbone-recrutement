# MCP BoondManager (complément Cursor)

Serveur : [fauguste/boondmanager-mcp-server](https://github.com/fauguste/boondmanager-mcp-server).

**Rôle :** exploration / debug dans Cursor uniquement.  
**Hors rôle :** ne pas brancher `push-boond.mjs` ni `src.cli` dessus. Voir [architecture-boond.md](architecture-boond.md).

## Prérequis

Même compte que le pipeline : BasicAuth activé sur la fiche Boond  
(*Autoriser l'appel aux API Rest via BasicAuth*), credentials dans `data/boond-credentials.json`.

## Installation Cursor (user)

Ajouter le serveur dans **`%USERPROFILE%\.cursor\mcp.json`** (pas dans le dépôt) :

```json
{
  "mcpServers": {
    "boondmanager": {
      "command": "npx",
      "args": ["-y", "boondmanager-mcp-server"],
      "env": {
        "BOOND_USER": "votre_login_boond",
        "BOOND_PASSWORD": "votre_mot_de_passe",
        "BOOND_BASE_URL": "https://ui.boondmanager.com/api",
        "BOOND_MCP_PROFILE": "recruiting",
        "BOOND_MCP_ICONS": "0"
      }
    }
  }
}
```

Exemple versionné (sans secrets) : [`config/mcp-boond.example.json`](../config/mcp-boond.example.json).

Puis **recharger les MCP** dans Cursor (Settings → MCP).

## Usage typique

- Vérifier une fiche : `boond_candidates_get` (ex. id `861`)
- Lister les Notes / actions d’un candidat
- Consulter le dictionnaire (`boond_application_dictionary`)

Le push CV local + sync fil mail restent :

```bash
node scripts/push-boond.mjs
# ou
.venv\Scripts\python.exe -m src.cli push --candidate-file …
.venv\Scripts\python.exe -m src.cli sync-action …
```

## Sécurité

- Ne jamais committer login/mot de passe ni `mcp.json` user avec secrets.
- `BOOND_MCP_PROFILE=recruiting` limite les outils visibles (pas un cloisonnement Boond strict).
- Pour du debug sans écriture : `BOOND_MCP_READ_ONLY=true`.
