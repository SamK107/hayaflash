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

Vérifications : `core/tests_dockerignore.py`, `core/tests_ui_icons.py`, `assist/tests.py`, `orders/tests_prix_barre.py`,
`products/tests_adjust_stock_concurrency.py` (modules qui citent des documents) : 53 réussis, 2 ignorés ; ruff (commande
CI) « All checks passed! » ; `git diff --check` OK ; aucune ligne de tableau n'a changé de nombre de colonnes, aucun
identifiant en double. Pas de suite complète pour un changement sans code.
