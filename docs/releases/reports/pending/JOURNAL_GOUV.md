# Journal — Mise à jour de la gouvernance (03/12/2026)

Branche `task/gouvernance-maj`, base `origin/main` `25ce9c6`. Documents seuls. Aucun push, merge ni accès au serveur.

| Décision | Raison | Alternative écartée |
|---|---|---|
| Mise à jour ciblée, sans réaudit de la matrice ni de tous les constats ⬜ | Réaudit très coûteux, non demandé explicitement | Cocher en bloc sans preuve |
| ✅ seulement si fusionné, en production, avec test ou attestation citée | « Jamais ✅ sans preuve » | Fermer tout ce qui est « en attente de déploiement » |
| F-83, F-112, F-127, F-129, F-133, F-161, F-166, F-171 laissés 🔄 | Il reste un contrôle manuel non constaté | — |
| GS-5.2 passé à ❌, nouveaux constats F-174 à F-178 | Écarts observés ; « bloquant » laissé « à qualifier » pour F-174 à F-176 | Les corriger au passage |
| Aucune décision Go / No-Go écrite | Elle appartient au mainteneur | — |

Preuves : `docs/releases/reports/maj-gouvernance-20261203.md`.

Tests : seuls les modules qui lisent des documents ou des fichiers d'infrastructure ont été relancés (voir le rapport de
session) ; pas de suite complète pour un changement sans code.
