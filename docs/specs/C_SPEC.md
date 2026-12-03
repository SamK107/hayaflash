# Spec phase C : Distrib et nettoyage

Date : 02/12/2026. Brief : `docs/specs/C_BRIEF.md`. Base : `origin/main` (`087129c`). Branche : `task/c-distrib-nettoyage`.
Conception menée sans question (demande du fondateur). Les choix faits par Claude sont marqués « choix ».

## 1. But et limites

Terminer ce qui est défini côté Distrib, assainir CI, tests et registre, traiter les retours de la recette de la phase B.
Hors périmètre : renouvellement du contrat partenaire, Questions de la vente, CGU, formule BUSINESS, push, merge,
déploiement, toute action sur staging, production ou VPS.

## 2. Distrib (point 1, critère C9)

| Élément | Définition trouvée | Décision |
|---|---|---|
| Allocation Distrib | `SPEC_03` § 5.3 | **Déjà livrée** avec Distrib V1 (`distrib/services/allocation.py`, `distrib/tests_allocation.py`). Rien à coder. Voir Q1. |
| « Mon stock » étapes A et B | Seulement un titre : `ROADMAP_V2_V3.md` § 1 rang 4 (« quantité mise en vente, affichage »), `SPEC_05` § 3 ligne 4 | **Définition manquante** : Q2. Rien à coder. |
| Studio photo | `SPEC_02` (complète) | **Non lancé** : D7 impose « Mon stock avant le Studio photo ». Voir Q3. |

## 3. Nettoyage

- **Test de démo instable (C1).** Le jeu `seed_demo_distrib` dépend de la date. Choix : figer `django.utils.timezone.now`
  pour tout le module de tests (instant fixe, surchargeable par `HF_SEED_TEST_NOW` pour la preuve). Les assertions restent
  identiques. La commande de démo n'est pas modifiée.
- **Durée de la CI (C2).** Mesuré dans les journaux CI : les 6 tests de `distrib/tests_seed_demo.py` font 309 s dans un
  run rapide et 7 400 à 9 700 s dans un run lent (même code, même heure) ; le reste de la suite ne bouge presque pas.
  Cause : sur PostgreSQL, l'autovacuum passe sur des tables remplies puis annulées par les tests précédents ; s'il ne
  peut pas rendre les pages (lecteur concurrent), il enregistre « 0 ligne » pour une table de plusieurs pages (reproduit
  sur PostgreSQL 16 local : `reltuples=0`, `relpages=59`, le planificateur estime 1 ligne). Le jeu de démo, qui crée des
  milliers de lignes dans une transaction, tombe alors sur de mauvais plans. Que l'autovacuum passe au mauvais moment est
  aléatoire. Choix : sur la base de **test** PostgreSQL seulement, désactiver l'autovacuum par table juste après sa
  création et remettre les statistiques à « jamais analysée » (`core/testing_pg.py`, branché dans `conftest.py`).
  Aucun seuil ni test retiré. Le lien avec les runs CI lents reste une déduction tant qu'aucun run CI n'a tourné avec
  le correctif.
- **Tests bash (C3).** `core/tests_deploy_nginx_recreate.py` résout `bash` vers le lanceur WSL de Windows. Choix : même
  recherche que `core/tests_smoke_script.py` (Git Bash ou `HF_TEST_BASH`) ; sans bash utilisable, `skip` avec message.
  Sous Linux (CI) les tests restent exécutés.
- **I001 (C4).** Réordonner les imports de `partners/public_views.py`.
- **Journal d'audit (C5).** `AuditLogAdmin.has_delete_permission` renvoie faux : plus d'action « Supprimer », plus de
  page de suppression.
- **Registre (C6).** Inscrire F-171 (défaut kombu) dans `v1.0.0-rc1.md`. Renvois d'archives inchangés.
- **.gitignore (C7).** `.env.*` ignorés sauf `.env.example` ; `app:`, `results:`, `transport:` ignorés.
- **Actions CI (C8).** Monter les actions signalées en Node 20 vers des versions Node 24 vérifiées dans leur
  `action.yml`. Aucun seuil touché.
- **Celery.** `CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True` : garde le comportement actuel (nouvel essai au
  démarrage) et supprime l'avertissement.

## 4. Retours de la recette B

### 4.1 « Annuler et libérer le stock » (C11)

Service `orders/services/admin_cancel.py` : verrou sur la commande, statut « En attente » exigé, motif obligatoire
(300 caractères au plus), stock rendu par `release_order_stock` (calculé sur les mouvements : jamais deux fois), statut
« Annulé », entrée `AuditLog` `order.cancelled_by_admin`, cache des indicateurs vendeuse invalidé. Action d'admin sur
la liste des commandes avec page de confirmation. Pas de changement sur la fiche de livraison (comme l'annulation par
la vendeuse).

### 4.2 Prolongation à la réactivation (C12)

Dans la transaction de réactivation : prendre la dernière entrée `shop.suspended` de la boutique ; durée =
réactivation moins suspension. Prolonger `Subscription.expires_at` de cette durée si l'abonnement est **actif au moment
de la réactivation** : plan payant, échéance présente et non dépassée, abonnement créé avant la suspension. Entrée
`AuditLog` `subscription.extended_after_suspension` portant l'identifiant de l'entrée de suspension : une suspension
n'est comptée qu'une fois. Sinon, aucun effet. Rien de rétroactif. Abonnement échu pendant la suspension : Q4.

### 4.3 « Fermer la vente » libère le créneau (C13)

Le défaut est antérieur à la phase B : `close_sale` ne touche pas `end_time` et le contrôle de chevauchement (F-90,
PR #54) ne regarde que l'horaire prévu.

Approches :

1. Ramener `end_time` à l'heure de fermeture. Sans migration, mais la vente fermée tôt apparaîtrait dans « Vient de se
   terminer » sur le Marché et l'horaire prévu serait perdu.
2. Ignorer les ventes fermées dans le contrôle. Contredit le test F-90 existant (une vente fermée au créneau recoupé
   compte), qu'il faudrait affaiblir.
3. **Retenue (choix)** : nouveau champ `FlashSale.closed_at` (migration additive, nullable), posé par `close_sale`.
   Pour le seul contrôle de chevauchement, une vente fermée occupe son créneau jusqu'à `closed_at` (à la minute).
   Aucun affichage ne change, `end_time` est conservé, le test F-90 reste vert.

Les ventes fermées avant la migration (`closed_at` vide) gardent l'ancien comportement jusqu'à leur fin prévue (2 h au
plus). Limite de 3 ventes par jour et quota mensuel inchangés.

### 4.4 Compte inactif à la connexion (C14)

Le backend `PhoneAuthBackend` marque la requête quand le mot de passe est **correct** et le compte inactif ; l'écran de
connexion affiche alors un message distinct. Aucun calcul de mot de passe supplémentaire (pas de différence de temps),
message inchangé dans tous les autres cas, compteurs anti-abus inchangés. Le numéro non vérifié
(`is_phone_verified`) ne bloque pas la connexion aujourd'hui : rien ne change pour lui (Q6).

### 4.5 `/media/` sur staging (C15)

Documentation seule dans `docs/releases/STAGING_V2_RUNBOOK.md`.

## 5. Questions ouvertes

| ID | Question |
|---|---|
| Q1 | « Allocation Distrib » du brief désigne-t-il autre chose que l'allocation de `SPEC_03` § 5.3, déjà en production ? L'« affectation paiement / ligne » (D9) est en vague 3 et n'a pas de spécification. |
| Q2 | « Mon stock » étapes A et B : quel écran et quelles colonnes ; que veut dire « quantité mise en vente » (champ par vente, simple calcul, lien avec l'étape C) ; qui y a accès (Business, non souscriptible, ou tous les plans) ; l'alerte de rupture en fait-elle partie ? |
| Q3 | Studio photo : `SPEC_02` peut-elle être lancée avant « Mon stock » (D7 dit non) ? Elle demande une image Docker, un worker et un modèle à télécharger : tâche coûteuse à valider à part. |
| Q4 | Q8, cas limite : un abonnement actif à la suspension mais échu avant la réactivation doit-il être prolongé ? Non traité (aucun effet) ; correction possible à la main dans l'admin. |
| Q5 | Faut-il rendre le statut « Annulé » non modifiable à la main dans l'admin des commandes (il ne rend aucun stock), et tracer les corrections manuelles de `stock_available` ? |
| Q6 | Un numéro non vérifié doit-il un jour bloquer la connexion ? Aujourd'hui non. |
