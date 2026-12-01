# Brief phase B : socle commercial HayaFlash

Date : 01/12/2026. Décisions du fondateur (Alex) : valeurs par défaut validées le 01/12/2026.
Méthode : Spec-Driven Development avec Superpowers. Aucune question pendant la phase, sauf règle d'arrêt a à g de `docs/EXECUTION_V2.md`.

## But
Poser le socle commercial pour vendre : accès correct d'une vendeuse suspendue, formule BUSINESS prête mais non souscriptible, et les éléments commerciaux de la V2 prévus dans les specs.

## Décisions déjà prises (ne pas les rouvrir)
1. Renouvellement du contrat partenaire : NON TRANCHÉ. Ne rien implémenter, ne pas toucher aux textes juridiques ni aux CGU.
2. Vendeuse suspendue : lecture seule de ses commandes et livraisons déjà prises, avec un bandeau « boutique suspendue ». À implémenter.
3. Formule BUSINESS à 10 000 FCFA : à définir selon `docs/specs/SPEC_05*`, mais NON SOUSCRIPTIBLE tant que D6 n'est pas tranchée, avec une garde explicite dans le code et un test qui l'impose.
4. APDP avant le premier versement aux partenaires : ajouter une ligne à la liste de contrôle de lancement dans `docs/releases/`. Aucun code.
5. « Questions de la vente » : NON TRANCHÉ. Ne rien implémenter.

## Périmètre
1. Boutique suspendue, accès en lecture seule
   - Aujourd'hui une vendeuse suspendue reçoit 403 « Profil vendeur requis. » sur ses écrans de commandes et de livraisons.
   - Elle doit pouvoir CONSULTER ses commandes et livraisons existantes. Aucune action d'écriture : pas de changement de statut, pas de création ni duplication de vente, pas d'action de livraison.
   - Bandeau explicite sur ses écrans, avec un texte neutre et le contact de l'équipe.
   - Corriger le texte de confirmation de l'action admin « Suspendre la boutique » pour qu'il décrive exactement ce qui reste consultable.
2. Formule BUSINESS, non souscriptible
   - Définir le plan, ses droits via `plan_has_feature` (contrôle central) et son prix de 10 000 FCFA selon SPEC_05 (O2, O5).
   - Garde : refus à l'éligibilité d'achat et absence d'offre souscriptible. Un test doit échouer si quelqu'un rend le plan souscriptible sans lever D6.
3. Liste d'attente, bilan vendeuse, ligne de valeur, boutique personnalisée, F12 : tels que définis dans `docs/specs/SPEC_05*`, `docs/EXECUTION_V2.md` et la feuille de route. Si une définition manque ou est ambiguë, l'inscrire dans « Questions ouvertes » du spec et passer au point suivant. Ne jamais deviner.

## Hors périmètre
Renouvellement du contrat partenaire, Questions de la vente, CGU, tout paiement transitant par la plateforme (les paiements restent hors plateforme ; seule exception : l'abonnement via Orange, retenue de 1 %), déploiement, push, merge, toute action sur staging, production ou VPS.

## Contraintes
Règles de `CLAUDE.md` (section « Règles SDD ») et de `docs/EXECUTION_V2.md`, qui priment sur tout skill. Ruff exactement comme la CI : `ruff check . --select E,F,W --ignore E501`. Tests ciblés pendant le travail, une seule suite complète en fin de tâche. Couverture : ne rien baisser (global 60, modules critiques 88). Aucune migration sans la relire. Travailler dans un worktree sur la branche `task/b-socle-commercial`. À la fin : garder la branche.

## Méthode
`brainstorming` sans question (les décisions sont ici), puis `writing-plans`, puis `executing-plans` en ligne (pas de sous-agents), TDD, `verification-before-completion`. Livrables : `docs/specs/B_SPEC.md`, `docs/specs/B_PLAN.md`, `docs/releases/reports/pending/JOURNAL_B.md`, rapport final.

## Critères d'acceptation
- A1 : une vendeuse suspendue voit ses commandes et livraisons en lecture seule, avec le bandeau ; toute action d'écriture est refusée. Test par action.
- A2 : le texte de l'action admin décrit la réalité.
- A3 : la formule BUSINESS ne peut pas être souscrite ; test de garde.
- A4 : la liste de contrôle de lancement contient la ligne APDP.
- A5 : chaque autre élément du point 3 est soit implémenté avec tests, soit listé en « Questions ouvertes ».
- A6 : ruff vert avec la commande de la CI, suite complète verte, couverture non baissée.

## Rapport final
Un tableau « critère, test, résultat », la liste des fichiers modifiés, les migrations éventuelles, les questions ouvertes, ce qui n'a pas été vérifié (PostgreSQL, navigateur, staging). Aucun push.
