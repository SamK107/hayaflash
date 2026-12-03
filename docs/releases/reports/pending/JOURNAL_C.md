# Journal — Tâche C : contrôle du stock négatif et migration `products.0011`

Branche : `task/c-stock-0011` (worktree `C:\projets\hf-c`). Base : `0d2b9e1`.

## 2026-11-22 — Décisions

| Décision | Raison | Alternative écartée |
|---|---|---|
| Commande `controle_stock_negatif` **en lecture seule** : liste les produits (`stock_available < 0`) et les variantes (`stock < 0`), code d'erreur si au moins une ligne. | Demande de la tâche. Le code d'erreur permet un contrôle scripté avant déploiement. | Corriger automatiquement les lignes : écarté, une correction de stock est une décision humaine (EXECUTION_V2 § 1, b). |
| Option `--database` (alias Django) en plus de `--settings`. | Permet de cibler une base sans changer de réglage (ex. base de test). | Lire l'URL de base depuis l'environnement : écarté, moins explicite. |
| Aucune donnée personnelle affichée : identifiants, nom du produit, stock. | Journal et sortie peuvent être partagés. | Afficher le téléphone de la vendeuse : écarté. |
| Test de détection sur SQLite avec `PRAGMA ignore_check_constraints` (désactivé aussitôt après). | La contrainte CHECK empêche d'écrire une ligne négative ; sans ce moyen, le chemin « échec » ne serait pas testé. | Mock des requêtes seulement : écarté, ne prouve pas la requête réelle. Le test est marqué `sqlite_only`. |
| Migration `0011` **non modifiée**. | Demande de la tâche (déjà commitée). | — |

## Fichiers

- `products/management/commands/controle_stock_negatif.py` (nouveau) : commande + fonctions `negative_products()` et `negative_variants()`.
- `products/tests_controle_stock_negatif.py` (nouveau) : base saine (succès, rien modifié), produit négatif, variante négative, alias inconnu, zéro non négatif.

## Vérifications (SQLite)

- `pytest --ds=config.settings.test products/tests_controle_stock_negatif.py products/tests_stock_contrainte.py` : 9 passed.
- `ruff check --select E,F,W --ignore E501` sur la commande et son test : OK.
- `makemigrations --check` et suite complète : voir le rapport de fin de tâche.

## Procédure de contrôle puis d'application de la migration 0011

**Principe.** La migration `0011` vérifie elle-même les données dans la même transaction : si une ligne a un stock négatif, elle échoue en `RuntimeError` et rien n'est modifié (transaction annulée). Le contrôle préalable évite donc un échec en production, et permet de corriger les lignes avant.

**Rappel :** cette procédure ne s'exécute **pas** sans validation explicite du fondateur pour chaque cible distante (EXECUTION_V2 § 1, a). Aucune action n'a été faite à distance.

### Étape 0 — Prérequis (toutes cibles)

1. Le commit contenant `0011` et la commande est sur la branche qui sera déployée (`integration/v2` après fusion validée, ou la branche de déploiement désignée par le fondateur). Pas de fusion dans `main` par cette tâche.
2. Suite de tests verte en SQLite (`config.settings.test`) sur ce commit.
3. Aucun `migrate` ni `runserver` sur une base partagée depuis un worktree de tâche.

### Étape 1 — Contrôle en lecture seule, locale (poste de développement)

Sur une base **locale** dédiée (jamais la base PostgreSQL de développement partagée) :

```
cd C:\projets\hf-c
C:\projets\hayaflash\.venv\Scripts\python.exe manage.py controle_stock_negatif --settings=config.settings.dev
```

Code de sortie 0 : la migration peut être appliquée localement. Code 1 : corriger les lignes listées (voir étape 4).

### Étape 2 — Staging (action distante : validation du fondateur requise)

**Stop : demander l'accord avant chaque commande ci-dessous.**

1. **Sauvegarde datée** de la base staging avant toute opération (procédure `docs/SAUVEGARDES.md`).
2. **Contrôle** (lecture seule) dans le conteneur de staging, dossier `/srv/hayaflash` (projet `hayaflash`) :
   `docker compose -p hayaflash -f docker-compose.production.yml exec web python manage.py controle_stock_negatif --settings=config.settings.staging`
   *(commande à confirmer par le fondateur avant exécution : nom du fichier compose et du service.)*
3. Si code 0 : déployer le commit (procédure staging `infra/scripts/deploy_vps.sh /srv/hayaflash`, validation du fondateur). La migration `0011` s'applique au démarrage ou par `migrate` dans le conteneur.
4. **Vérification** : `python manage.py showmigrations products` doit lister `0011_stock_non_negatif` appliquée ; tests de non-régression stock (`products/tests_stock_contrainte.py`) rejoués sur staging si la procédure le prévoit.
5. Laisser staging tourner **48 h** sans incident (règle commune ROADMAP § 0).

### Étape 3 — Production (action distante : validation du fondateur requise)

**Stop : demander l'accord avant chaque commande ci-dessous.** Procédure de production distincte de celle du staging (ROADMAP § 0) : ne jamais réutiliser les commandes de staging.

1. Staging vert pendant 48 h.
2. **Tag git de retour** posé sur le commit précédant la 0011 ; **sauvegarde datée** de la base prod (`/home/sam/hf-backup-prod.sh` ou procédure validée), copie sur le disque D:.
3. **Contrôle** lecture seule dans le conteneur prod, dossier `/srv/hayaflash-prod` (projet `hayaflash-prod`, port 8021) :
   `docker compose -p hayaflash-prod -f docker-compose.production.yml exec web python manage.py controle_stock_negatif --settings=config.settings.prod`
   *(à confirmer : nom du fichier compose de prod et du service.)*
4. Si code 1 : **ne pas déployer**. Corriger à la main les lignes listées, sur validation écrite du fondateur, avec trace ; relancer le contrôle jusqu'au code 0.
5. Si code 0 : déployer le commit (`infra/scripts/deploy_vps.sh /srv/hayaflash-prod`, validation du fondateur). La migration s'applique dans une transaction.
6. **Vérification** : `showmigrations products` ; lecture de la page produit et d'une commande test (sans montant réel) ; surveiller les logs 30 min.

### Étape 4 — Correction d'un stock négatif (si le contrôle échoue)

- Ne jamais corriger par une requête SQL directe sans validation écrite : une correction de stock est une décision humaine.
- Cause probable : une vente ou une commande a décrémenté au-delà du stock disponible (survente) avant la contrainte. Identifier la cause avant de corriger.
- Correction proposée : `adjust_stock` (services existants, mouvement tracé dans `StockMovement`) ou décision du fondateur sur la valeur cible.
- Relancer le contrôle après chaque correction.

### Retour arrière

- Migration réversible : `migrate products 0010` retire les deux contraintes (`reverse_code` = noop pour la vérification, `AddConstraint` inversé). Données inchangées.
- Retour applicatif : redéployer le tag posé à l'étape 3.2.
- Tout retour en arrière en production demande la validation du fondateur.

## Incertitudes notées

- Les noms exacts du fichier `docker-compose` et du service `web` sont repris de `CLAUDE.md` et du `ROADMAP` ; **non vérifiés sur le VPS**. À confirmer avant toute exécution.
- Le contrôle ne couvre que les stocks **négatifs** : il ne détecte pas une incohérence entre `stock_available` et la somme des `StockMovement` (test `tests_adjust_stock_concurrency.py` couvre ce point côté applicatif).

## Non fait / hors périmètre

- Aucune exécution distante, aucun `migrate`, aucune modification de la migration `0011`.
- Pas de correction automatique des lignes négatives.

## Commandes de validation pour le fondateur

```
cd C:\projets\hf-c
C:\projets\hayaflash\.venv\Scripts\python.exe -m pytest --ds=config.settings.test products -q
C:\projets\hayaflash\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test
```

---

# Journal — Phase C : Distrib et nettoyage (03/12/2026)

Ce fichier contenait déjà le journal de l'ancienne « tâche C » (stock 0011), conservé ci-dessus.
Branche : `task/c-distrib-nettoyage` (worktree `C:\projets\hf-phase-c`). Base : `origin/main` (`087129c`).
Spec : `docs/specs/C_SPEC.md`. Plan : `docs/specs/C_PLAN.md`. Aucun push, merge, déploiement ni accès au serveur.

## Décisions

| Date | Décision | Raison | Alternative écartée |
|---|---|---|---|
| 03/12 | Brief pris dans la copie du worktree (14 points) | La copie du dépôt principal est plus ancienne (9 points, 01/12) ; elle n'a pas été touchée | Fusionner les deux |
| 03/12 | Point 1 : rien codé | Allocation déjà livrée ; « Mon stock » non défini ; Studio après Mon stock (D7) | Deviner un écran « Mon stock » |
| 03/12 | Horloge figée dans le module de tests du jeu de démo | Écart reproduit : 576 commandes à 23:59:30, 564 à 00:00:30 | Rendre la commande de démo indépendante de la date |
| 03/12 | Autovacuum coupé sur la base de test PostgreSQL (`core/testing_pg.py`) | Voir « Durée de la CI » | `ANALYZE` au milieu des tests ; réduire le jeu de démo ou ses tests |
| 03/12 | Actions : première majeure Node 24 (checkout v5, setup-python v6, setup-buildx v4, login v4, build-push v7), gitleaks v3 | Changement minimal ; `runs.using` lu dans chaque `action.yml` | Dernières majeures (checkout v7, setup-python v7) |
| 03/12 | Actions Docker de `deploy.yml` montées aussi | Signalées en Node 20 dans le run 46992999932 | Se limiter aux trois actions du brief |
| 03/12 | Q8 : prolongation seulement si l'abonnement est actif à la réactivation | Lecture prudente de « sans effet si aucun abonnement actif » ; cas d'échéance pendant la suspension en Q4 | Prolonger aussi un abonnement échu pendant la suspension |
| 03/12 | Point 12 : champ `closed_at` (migration additive) | Aucun affichage changé, fin prévue conservée, test F-90 intact | Ramener `end_time` (la vente passerait dans « Vient de se terminer ») ; ignorer toute vente fermée (obligeait à affaiblir un test) |
| 03/12 | F-171 laissé à 🔄 | Revalidation du worker non vérifiée par l'assistant | ✅ sans preuve |
| 03/12 | Exécution en ligne sans sous-agent ; relecture finale faite par l'auteur | Aucun sous-agent demandé | Relecteur indépendant |
| 03/12 | Registre de tâches tenu dans ce journal et les commits, sans les scripts `task-start` / `task-done` | Plan court, un commit par tâche | Fichier `progress.md` séparé |

## Durée de la CI (point 3)

Mesure : horodatages des lignes `PASSED` des journaux `gh run view` (aucun `--durations` dans ces runs).

| Run | Date UTC | Tests Django | dont `distrib/tests_seed_demo.py` |
|---|---|---|---|
| 46992999923 (CI, `main`) | 02/12 23:16 | 460 s | 309 s |
| 46777304643 (CI, `integration/phase-b`) | 02/12 00:15 | 7 705 s | 7 466 s |
| 46533384648 (CI, `main`) | 30/11 23:05 | 7 640 s | 7 411 s |
| 46318814826 (CI, `integration/v2`) | 29/11 22:37 | 9 705 s environ | 9 500 s environ |

Dans les runs lents, les 6 tests du jeu de démo prennent de 400 à 4 900 s chacun ; aucun autre test ne dépasse 9 s.

20 tests les plus lents du run lent 46777304643 (secondes) : `test_reset_only_removes_demo_data` 3846 ;
`test_v2_is_reproducible` 1926 ; `test_v2_resellers_profiles_and_history` 429 ; `test_seed_is_consistent` 427 ;
`test_rerun_without_reset_changes_nothing` 424 ; `test_no_brand_names_in_demo_texts` 413 (tous dans
`distrib/tests_seed_demo.py`) ; puis `accounts/tests.py::test_create_seller_profile_generates_human_readable_code` 8,3 ;
`subscriptions/tests_plan_features.py::test_only_paid_plans_pass_the_purchase_check` 7,1 ; douze tests de
`core/tests_seed_marche_demo.py`, `partners/tests_migration_0004.py` et
`products/tests_adjust_stock_concurrency.py` entre 3,0 et 6,2.

Cause : après des tests annulés, un `VACUUM` pendant qu'un autre lecteur tient la table ne peut pas la tronquer et
écrit « 0 ligne » pour des pages pleines. Reproduit sur PostgreSQL 16 local : 2 000 lignes insérées puis annulées,
`VACUUM` avec lecteur concurrent, `reltuples=0`, `relpages=59`, estimation du planificateur `rows=1`. Jeu de démo
profilé avec ces statistiques fausses sur toutes les tables : 30 001 requêtes en 241 s (arrêt à la limite), contre
59 930 requêtes en 211 s (jeu complet) avec des statistiques jamais calculées.

Limite : le lien entre ce mécanisme et les runs CI lents est une déduction. Seul un run CI avec le correctif le
confirmera. La variation propre aux machines de GitHub reste hors de notre portée.

## Preuve de l'horloge figée (C1)

`pytest --ds=config.settings.test distrib/tests_seed_demo.py`, deux fois, de part et d'autre du minuit qui donnait
l'écart reproduit : `HF_SEED_TEST_NOW=2026-11-29T23:59:30+00:00` : 9 réussis (784,81 s) ;
`HF_SEED_TEST_NOW=2026-11-30T00:00:30+00:00` : 9 réussis (491,21 s). Le plan citait le 30/11 et le 01/12 ; les
instants retenus sont ceux de la reproduction.

## Vérifications finales (03/12)

| Contrôle | Résultat |
|---|---|
| Suite complète, une fois : `pytest --ds=config.settings.test --cov=. --cov-fail-under=60 -rs --durations=20` | 2 569 réussis, 9 ignorés, 1 xfail, 0 échec, 1 159 s ; couverture 96,63 % (SQLite) |
| Tests PostgreSQL ciblés (les 8 ignorés faute de PostgreSQL, plus les modules voisins), `--cov-append` | 66 réussis, aucun ignoré |
| Couverture cumulée des deux passages | 36 036 instructions, 951 manquées : 97,36 % (CI `main` 46992999923 : 35 499 / 984, 97,23 %) |
| Modules critiques (`--fail-under=88`) | 2 987 / 230 : 92,30 % (CI `main` : 2 929 / 242, 91,74 %) |
| `ruff check . --select E,F,W --ignore E501` | All checks passed |
| `manage.py check`, `makemigrations --check` | aucun problème, aucun changement |

Les 9 tests ignorés sur SQLite (concurrence et statistiques PostgreSQL) sont dans les modules rejoués sur PostgreSQL.
La comparaison de couverture mêle une machine Windows (SQLite plus
passage PostgreSQL ciblé) et la CI Linux (PostgreSQL) : le prochain run CI donnera le chiffre de référence.

Dans cette suite locale, les 6 tests du jeu de démo restent les plus lents (760 s sur 1 159 s, SQLite sous Windows) :
le correctif de statistiques ne concerne que PostgreSQL.

## Relecture finale (par l'auteur)

- Mineur non traité : `stabilize_planner_stats` demande un superutilisateur PostgreSQL (vrai en CI et sur le conteneur
  de test local) ; avec un autre rôle la préparation de la base échouerait.
- Mineur non traité : si l'équipe renouvelle à la main (simulation admin) un abonnement pendant la suspension, la
  réactivation ajoute quand même la durée de la suspension.
- Mineur non traité : une vente non commencée fermée par une requête forgée libère son créneau (aucun bouton ne le propose).
