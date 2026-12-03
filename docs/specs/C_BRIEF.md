# Brief phase C : Distrib et nettoyage

Date : 02/12/2026. Phase B fusionnée dans main (PR #112), recette staging validée ; déploiement de la production en attente. Partir de `origin/main`.
Méthode : Spec-Driven Development avec Superpowers. Aucune question pendant la phase, sauf règle d'arrêt a à g de `docs/EXECUTION_V2.md`.

## But
Terminer Distrib (allocation, stock A/B, Studio) et assainir la CI, les tests et le registre des findings.

## Périmètre : Distrib
1. Allocation Distrib, stock A/B (« Mon stock »), Studio : tels que définis dans `docs/specs/SPEC_03*`, `docs/EXECUTION_V2.md` et la feuille de route. Si une définition manque ou est ambiguë : « Questions ouvertes » du spec, puis on passe au point suivant. Ne jamais deviner.

## Périmètre : nettoyage (chaque point avec preuve)
2. Test instable `distrib/tests_seed_demo.py:352` : le jeu de démo dépend de la date du jour. Constaté en CI le 30/11/2026 (564 commandes contre 576), run passé minuit UTC. Figer l'horloge dans le test ou rendre le jeu de démo déterministe. Ne pas relâcher l'assertion.
3. Durée de Tests Django très irrégulière (10 min à 2 h 11 pour le même code). Mesurer les 20 tests les plus lents (`--durations=20`), identifier ce qui varie, corriger ce qui est de notre côté. Ne baisser aucun contrôle de CI.
4. Sept tests bash qui échouent sous WSL : les rendre indépendants de l'environnement ou les marquer proprement.
5. `partners/public_views.py` : erreur I001 (ordre des imports).
6. Journal d'audit : retirer l'action « Supprimer » et le droit de suppression dans l'admin de `core.AuditLog` (un journal d'audit ne doit pas être effaçable depuis l'admin). Test.
7. Registre des findings : numérotation. F-170 = audit CVE (déjà validé). F-172 = écart staging/prod. F-171 = défaut kombu : l'inscrire au registre, les renvois d'archives restent tels quels.
8. `.gitignore` : ignorer `.env.*` (sauf `.env.example`) et les dossiers parasites vus sur staging (`app:`, `results:`, `transport:`), pour que les copies de secrets ne puissent jamais être commitées.
9. CI : mise à jour des actions déclarées en Node 20 (checkout, setup-python, gitleaks-action) vers des versions compatibles Node 24, sans toucher aux seuils.

## Périmètre : retours de la recette de la phase B (02/12/2026)
10. Q7 : action d'admin « Annuler et libérer le stock » pour une commande en attente, avec motif obligatoire, entrée dans `core.AuditLog`, stock rendu une seule fois (aucun double retour avec l'expiration à 48 h). Les statuts « Annulé » changés à la main dans l'admin ne rendent aucun stock aujourd'hui ; la correction manuelle de `stock_available` n'est pas tracée dans les mouvements de stock. Tests.
11. Q8 : à la réactivation d'une boutique, prolonger l'abonnement de la durée de la suspension (dates prises dans `AuditLog` : `shop.suspended` puis `shop.reactivated`). Une seule fois par suspension, sans effet si aucun abonnement actif. Tests, dont la double réactivation.
12. « Fermer la vente » ne libère pas le créneau : la vente fermée garde sa `end_time` prévue et bloque l'ouverture d'une autre vente (« Vous avez déjà une vente de … »). Constaté sur staging le 02/12 (ventes 106 et 107). Vérifier d'abord si le défaut existe avant la phase B ; ramener `end_time` à l'heure de fermeture ou ignorer les ventes fermées/annulées dans le contrôle de chevauchement. Tests.
13. Connexion d'un compte inactif ou au numéro non vérifié : l'écran dit « Numéro de téléphone ou mot de passe incorrect », ce qui trompe une vendeuse dont le compte est en attente. Afficher un message distinct **uniquement quand le mot de passe saisi est correct** (jamais à qui ne le connaît pas : ne rien révéler de l'existence d'un compte). Tests, dont le cas mot de passe faux.
14. Documentation seulement : staging, le nginx du serveur (Hestia) a une règle `location /media/` qui sert un dossier local vide, donc toutes les images répondent 404 sur staging.hayaflash.com ; la production n'a pas cette règle. Décrire le constat et la correction proposée dans `docs/releases/STAGING_V2_RUNBOOK.md`. Ne toucher à aucun serveur.

## Hors périmètre
Renouvellement du contrat partenaire, Questions de la vente, CGU, formule BUSINESS (reste non souscriptible), déploiement, push, merge, toute action sur staging, production ou VPS.

## Contraintes
Règles de `CLAUDE.md` (section « Règles SDD ») et de `docs/EXECUTION_V2.md`. Ruff exactement comme la CI : `ruff check . --select E,F,W --ignore E501`. Une seule suite complète en fin de tâche. Couverture inchangée ou meilleure. Branche `task/c-distrib-nettoyage` en worktree. À la fin : garder la branche.

## Méthode
`brainstorming` sans question, `writing-plans`, `executing-plans` en ligne, TDD, `verification-before-completion`. Livrables : `docs/specs/C_SPEC.md`, `docs/specs/C_PLAN.md`, `docs/releases/reports/pending/JOURNAL_C.md`, rapport final.

## Critères d'acceptation
- C1 : le test `tests_seed_demo` passe quelle que soit l'heure (preuve : exécution avec horloge figée avant et après minuit).
- C2 : la durée de la CI est expliquée, les tests lents listés, au moins la cause principale traitée ou documentée.
- C3 : les 7 tests bash sont verts ou explicitement conditionnels.
- C4 : I001 corrigé, ruff vert avec la commande de la CI.
- C5 : l'admin ne propose plus de suppression du journal d'audit ; test.
- C6 : le registre contient F-170, F-171 et F-172, sans doublon.
- C7 : `.gitignore` couvre les `.env.*` et les dossiers parasites.
- C8 : les actions de la CI ne sont plus signalées en Node 20.
- C9 : chaque élément du point 1 est implémenté avec tests, ou listé en « Questions ouvertes ».
- C10 : suite complète verte, couverture non baissée.
- C11 : l'action « Annuler et libérer le stock » existe, journalisée, sans double retour (tests).
- C12 : la réactivation prolonge l'abonnement une seule fois (tests).
- C13 : après « Fermer la vente », une autre vente peut être ouverte sans attendre l'ancienne fin (test).
- C14 : message distinct pour compte inactif seulement avec le bon mot de passe ; aucun message nouveau pour un mot de passe faux (tests).
- C15 : le constat nginx/`media` est documenté dans le runbook ; aucun serveur touché.

## Rapport final
Un tableau « critère, preuve, résultat », les fichiers modifiés, les migrations éventuelles, les questions ouvertes, ce qui n'a pas été vérifié. Aucun push.
