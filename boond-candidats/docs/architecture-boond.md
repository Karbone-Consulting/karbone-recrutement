# Architecture Boond — client maison vs MCP

## Décision

Le flux automatisé **Outlook → fiche candidat → Note fil mail** reste sur :

- [`src/boond_client.py`](../src/boond_client.py) + [`src/cli.py`](../src/cli.py)
- orchestration [`scripts/push-boond.mjs`](../scripts/push-boond.mjs)

**Déclencheur fiche :** réunion Teams « Candidature Karbone - … » dans l’agenda (`scripts/lib/calendar-interview.mjs`), puis action Boond **1er entretien** datée (corps = modèle d’action homonyme).  
La Note fil mail reste gérée à part (`sync-action`).

Le serveur MCP open-source [boondmanager-mcp-server](https://github.com/fauguste/boondmanager-mcp-server) est un **complément Cursor** (exploration / debug manuels). Il **ne remplace pas** le pipeline et n’est **pas** appelé par les scripts.

## Pourquoi

| Besoin | Pipeline (`BoondClient`) | MCP |
|--------|--------------------------|-----|
| Batch déterministe | Oui | Non (agent interactif) |
| Upload CV fichier local | Oui (multipart) | URL distante seulement |
| Mapping Karbone + fil mail | Oui | Hors scope |
| Tracking Outlook | Oui | Hors scope |

Voir aussi [mcp-boond.md](mcp-boond.md) pour l’installation Cursor.
