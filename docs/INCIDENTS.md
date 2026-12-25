# Registre des incidents & correctifs de sécurité — HayaFlash

> Référencé par `GOVERNANCE_SECURITE.md` (catégorie 10). Une ligne par
> incident de production, alerte de sécurité ou CVE corrigée — même mineure.
> Objectif : qu'un repreneur du projet sache ce qui s'est déjà produit et
> pourquoi certains garde-fous existent.
>
> Les bugs trouvés en audit **avant** la mise en production restent dans
> `docs/CODEBASE_STATUS.md` (ex. Phase 10.0) ; ici, uniquement ce qui a touché
> (ou aurait pu toucher) un environnement réel ou une donnée réelle.

## Comment remplir

| Champ | Contenu |
|---|---|
| Date | Date de détection (AAAA-MM-JJ) |
| Env | prod / staging |
| Type | panne · sécurité · données · paiement · CVE |
| Gravité | critique · majeure · mineure |
| Résumé | Ce qui s'est passé, en une phrase |
| Impact | Qui/quoi a été touché, combien de temps |
| Cause | Cause racine, pas le symptôme |
| Correctif | Commit/PR + action préventive ajoutée (test, alerte, doc) |

Sources de détection à surveiller : alertes Sentry (`environment=prod`/`staging`),
échec du workflow « Audit dépendances (CVE) » (email GitHub du lundi),
heartbeat des sauvegardes manquant, monitoring externe `/health/`.

## Journal

Tableau complété le 03/12/2026 d'après le registre de release ; il ne couvre pas forcément tous les événements depuis
la mise en production. Voir aussi les sections détaillées ci-dessous.

| Date | Env | Type | Gravité | Résumé | Impact | Cause | Correctif |
|---|---|---|---|---|---|---|---|
| 2026-11-09 | prod / staging | CVE | majeure | Audit des dépendances en échec : 49 vulnérabilités dans 4 paquets (runs des 09/11 et 16/11) | Pillow traite les images envoyées par les vendeuses ; aucune exploitation constatée | Dépendances en retard | #108 (`b9e8964`), F-170 |
| 2026-12-24 | staging | panne | majeure | Staging répondait 400 à l'adresse publique (200 sur le serveur) | Staging indisponible ; début non daté ; production et symain non touchés | Récidive de F-169 : vhost HestiaCP revenu sur `127.0.0.1:8002`, bloc `/media/` réapparu | Correction manuelle par le mainteneur ; modèle de vhost personnalisé toujours à faire |
| 2026-11-17 | staging | panne | majeure | Staging répondait 400 sur toutes les pages, `/health/` compris | Staging indisponible ; durée non relevée ; production non touchée | Vhost HestiaCP pointé sur `127.0.0.1:8002` au lieu de 8020 | Correction manuelle par le mainteneur ; bloc `/media/` restant, F-169 |
| 2026-11-17 | staging | panne | majeure | Worker Celery en redémarrage en boucle après le déploiement de #108 | Tâches de fond de staging arrêtées (17-18/11) | `kombu` non figé, version 5.7.0 tirée à la reconstruction | `kombu==5.6.2` (`requirements.txt`), F-171 (revalidation à confirmer) |

## À évaluer — hors Distrib

> Défauts latents constatés à la lecture du code, sans incident réel connu.
> Constaté le 2026-10-24 pendant la phase P0 de `feature/distrib` ; corrigé sur
> `fix/adjust-stock-lock`, fusionné dans `main` et déployé en staging puis en
> production le 2026-10-25.

### `adjust_stock` : mise à jour perdue (lost update) face à une commande simultanée

| Champ | Contenu |
|---|---|
| Fichiers | `products/services/crud.py` (`adjust_stock`) ; seul appelant : `products/api.py:166` (Publication rapide, mutation avec `stock`) |
| Gravité proposée | **majeure** (stock faux ⇒ historique de mouvements faux, survente ou stock fantôme) ; probabilité faible à moyenne (fenêtre de quelques ms, mais Publication rapide est utilisée pendant les lives, quand les commandes arrivent) |
| Cause | `adjust_stock` ne verrouillait pas la ligne : il calculait `delta = new - product.stock_available` sur l'instance reçue (lue sans verrou par `products/api.py:161`), puis écrivait une valeur absolue. `create_order` (`orders/services/create_order.py:123`) et `release_order_stock` (`orders/services/stock_release.py:32`) verrouillent, pas lui. |
| Scénario | Stock 20 lu par la vue ; 3 commandes passent (base : 17) ; la vendeuse enregistre 25. Ancien code : mouvement `CORRECTION` de +5 (25 − 20) au lieu de +8 (25 − 17) ; somme des mouvements 22 ≠ stock 25. Deux ajustements simultanés, ou un ajustement et une commande, produisent le même écart. |
| Effets | Écart entre `stock_available` et la somme des `StockMovement`, sans alerte. Le stock final affiché égale la valeur saisie ; c'est l'historique qui est faux (et, selon l'ordre des écritures, des unités commandées peuvent « revenir » ou disparaître). |
| Correctif | `adjust_stock` s'exécute dans `transaction.atomic()`, verrouille le `Product` (`select_for_update`), calcule le delta sur la valeur relue sous verrou et met à jour en `F("stock_available") + delta`. Signature, validation (stock négatif refusé), contenu du `StockMovement` (`CORRECTION`, mêmes notes) et retour (même instance, rafraîchie) inchangés. Aucune migration. |
| Preuves | Avant : `products/tests_adjust_stock_concurrency.py` marqué xfail strict (commit `b4e3d94`) ; sur PostgreSQL (`--ds=config.settings.test_pg`) 3 tests échouent (ex. « 22 != 25 », « 4 != 9 »). Après : 5 tests verts sur PostgreSQL, 4 exécutions consécutives ; tests de concurrence existants (`orders/tests.py`, `orders/tests_expiration.py`, `payments/tests.py`, `core/tests_celery_beat.py`) verts sur PostgreSQL ; suite SQLite 1935 passés, 6 ignorés ; test de concurrence 10/10 sur PostgreSQL. |
| Interblocage (traité) | Le verrou est tenu jusqu'à la fin de la transaction de `bulk_update`. Pour éviter un interblocage avec une commande multi-produits (`create_order` verrouille les produits par id croissant), `bulk_update` verrouille d'abord les produits existants du lot par id croissant (`_lock_existing_products_ascending`, `products/api.py`) ; le traitement et la réponse restent dans l'ordre d'envoi. Preuve : `BulkUpdateDeadlockTests` (25 tours, PostgreSQL) échoue sans ce verrouillage préalable et passe avec ; `BulkUpdateLockOrderTests` vérifie l'ordre des verrous (SQL) et l'ordre inchangé de la réponse. |
| Ordre de fusion | 1) fusionner `fix/adjust-stock-lock` dans `main` ; 2) fusionner `main` dans `feature/distrib` en **gardant la version « corrigé »** de cette section (la section existe aussi, au statut « à évaluer », sur `feature/distrib`). |
| À prévoir : CI PostgreSQL | Les tests de concurrence sont ignorés en SQLite ; ils n'ont tourné qu'en local (conteneur `hf-pg-test`, `--ds=config.settings.test_pg`). Ajouter un job CI PostgreSQL (service `postgres`, mêmes variables `TEST_PG_*`) pour `products/tests_adjust_stock_concurrency.py`, `orders/tests.py`, `orders/tests_expiration.py`, `payments/tests.py`, `core/tests_celery_beat.py`. |
| Statut | **Corrigé.** Fusionné dans `main` (25/10/2026), déployé en staging puis en production le 25/10/2026. Verifie en production par un test de concurrence manuel (shell Django, compte de test cree puis supprime) : stock coherent, aucune erreur. |

### `staff_correct` : `FOR UPDATE` refusé par PostgreSQL (jointure externe)

| Champ | Contenu |
|---|---|
| Fichiers | `distrib/services/settlement.py` (`staff_correct`, ~ligne 355) ; appelé par `distrib/views_pilotage.py:pilotage_correct` |
| Gravité proposée | **majeure** : la correction staff d'une ligne de règlement (Distrib) était **impossible en PostgreSQL** (erreur 500), alors qu'elle fonctionne en SQLite ; aucune donnée faussée |
| Cause | `DistribSettlement.objects.select_for_update().select_related("distributor", "statement")` : `statement` est une clé étrangère nullable, donc Django la joint en `LEFT OUTER JOIN`, et PostgreSQL refuse `FOR UPDATE` sur le côté nullable d'une jointure externe (`NotSupportedError`). SQLite ne verrouille pas les lignes : le défaut ne se voyait pas en local. |
| Scénario | Une équipe corrige le statut d'une ligne depuis `/distrib/pilotage/` ; en prod (PostgreSQL) la requête échoue. |
| Effets | Erreur 500 à chaque correction staff. Détecté par la CI (job « Tests Django », PostgreSQL) : 3 tests de `distrib/tests_settlement.py::CancelAfterConfirmationTests` en échec sur `main` (`07c4207`) puis sur la PR du stock plafonné, sans lien avec elle. |
| Correctif | `select_for_update(of=("self",))` : seule la ligne `DistribSettlement` est verrouillée ; `select_related` conservé, donc mêmes objets chargés, même verrou utile (la ligne corrigée). Aucune migration, aucun changement de comportement métier. `auto_confirm_due` (même motif, mais `distributor` et `order` non nullables) n'est pas concerné et n'est pas modifié. |
| Preuves | Avant : sur PostgreSQL 16 (`--ds=config.settings.test_pg`) `distrib/tests_settlement.py` : 3 échoués, 48 passés. Après : `distrib` complet sur PostgreSQL 16 : 321 passés. Aucun test ajouté : les 3 tests existants couvrent le chemin et échouent sans le correctif. |
| Statut | **Corrigé sur la branche `fix/distrib-settlement-lock`**, en attente de revue et de fusion. Jamais atteint la production (Distrib non fusionné en prod à cette date). |

### Stock d'un produit importé (Distrib) supérieur à la quantité allouée (F-158)

| Champ | Contenu |
|---|---|
| Fichiers | `products/api.py` (`bulk_update` → `adjust_stock`), `distrib/services/allocation.py` ; correctif `fix(distrib): le stock d'un produit importe ne vient que de l'allocation` (#88) |
| Gravité proposée | **moyenne** : la revendeuse peut afficher et vendre plus que ce que le grossiste lui a alloué (survente possible) ; aucune commande concernée à ce jour |
| Cause | La grille « Publication rapide » acceptait un stock sans rapport avec `allocated_qty` pour un produit importé. |
| Constat (staging, 30/10/2026, requête lecture seule après déploiement de `2354200`) | **1 écart sur 3 produits importés** : `ImportedProduct #3`, revendeuse Bassitan SOUCKO, produit #283, `stock_available` 35 pour `allocated_qty` 5. |
| Datation | `StockMovement` #92 `correction +30` (« Ajustement stock (Publication rapide) ») le 2026-10-28 07:43 UTC, puis `AllocationMovement` #2 `+5` / `StockMovement` #93 `+5` à 07:47 UTC. Écart **antérieur de ~2 jours** au correctif, déployé le 30/10 vers 18:57 UTC (19:57 heure du VPS, UTC+1) ; il n'a pas été créé par le code corrigé. Somme des `StockMovement` = 35 = stock : le journal est cohérent, c'est la valeur qui est trop haute. Aucune ligne de commande sur le produit. |
| Correction appliquée | Staging, 2026-10-30 19:18 UTC, accord du mainteneur : `adjust_stock` du produit #283 à 5 → `StockMovement` #95 `CORRECTION −30`. Vérifié : `stock_available` = 5, somme des mouvements = 5, requête `stock_available > allocated_qty` = 0 résultat. Dry-run : `scripts/dryrun_distrib_stock_cap.py`. |
| Prod (31/10/2026, accord du mainteneur) | Déploiement de `/srv/hayaflash-prod` de `5fddc85` à `11ec93b` ; `DISTRIB_ENABLED=False` confirmé au moment du déploiement (activé ensuite, voir ci-dessous) ; `distrib.0001_initial` appliquée ; `/health/` 200 ; `/distrib/` en 404 depuis l'extérieur. `scripts/dryrun_distrib_stock_cap.py` sur la prod : **0 écart**. Aucune correction nécessaire. **Mise à jour 01/11/2026 :** `DISTRIB_ENABLED=True` dans le `.env` de la prod et du staging (relevé du mainteneur), activé volontairement le 31/10 pour le test du parcours fictif grossiste/revendeuse ; données de test purgées depuis. `/distrib/*` n'est donc plus en 404 depuis l'extérieur (F-164, clos). |
| Statut | **Clos.** Staging corrigé (1 donnée) ; prod vérifiée, 0 écart. |

### Suivi : `deploy_vps.sh` affiche un mauvais commit de retour arrière après un `git pull` manuel (F-160)

| Champ | Contenu |
|---|---|
| Fichiers | `infra/scripts/deploy_vps.sh` (`PREV_SHA`, ligne 94 ; commande de retour arrière, ligne 205) |
| Gravité proposée | **mineure, non bloquante** : aucun dégât constaté ; risque seulement si la commande affichée est copiée telle quelle en cas de retour arrière |
| Cause | `PREV_SHA="$(git rev-parse HEAD)"` est lu quand le script démarre. Si un `git pull` a déjà été fait, `HEAD` est déjà la cible : `PREV_SHA = NEW_SHA`. |
| Constat | Staging le 30/10 (retour arrière affiché `2354200`, cible du déploiement) ; prod le 31/10 (affiché `11ec93b`, service réellement sur `5fddc85`). Même cause : l'étape 3 affiche « Deja a jour » sans liste de commits ni changements sensibles (migrations, compose, nginx). |
| Contournement | Relever `git rev-parse HEAD` avant le `pull` (fait pour les deux piles) et utiliser ce commit, pas celui affiché, pour un retour arrière. L'image `<image>:previous` est, elle, correcte. |
| Piste (à traiter plus tard) | Que `deploy_vps.sh` ne dépende pas de l'état du clone : soit capturer `HEAD` avant tout `pull`, soit déduire le commit en service de l'image (tag `<image>:<sha court>` déjà posé par le script, ou label `org.opencontainers.image.revision` au `docker build`). |
| Statut | **Ouvert, hors urgence** (F-160). |

### `stock_initial` incohérent sur deux produits importés (F-162 / F-163)

| Champ | Contenu |
|---|---|
| Fichiers | `products/services/crud.py` (`update_product`, corrigé en F-162) ; données : `Product.stock_initial` |
| Gravité proposée | **mineure** : seul l'affichage « X/Y » et le pourcentage de stock restant sont faux ; `stock_available`, les ventes et les commandes ne sont pas touchés |
| Constat (01/11/2026, lecture seule, `scripts/dryrun_stock_initial_consistency.py`) | Staging : produit #283 « MONTRE » (vendeur #50, import #3) `stock_initial` 20 pour 5 alloués, mouvements initial +0, correction +30, +5, −30. Prod : produit #5 « SAC LUXE » (vendeur #3, import #1) `stock_initial` 10 pour 5 alloués, mouvements initial +0, correction +5. Somme des mouvements = `stock_available` sur toutes les piles (0 écart). |
| Valeur correcte | 5 dans les deux cas (`allocated_qty` = `stock_available` = somme des mouvements). |
| Correction | `scripts/fix_stock_initial.py` (simulation par défaut, `APPLY=1`) : vérifie 0 commande et la cohérence de l'historique avant d'écrire, trace `AuditLog` `products.stock_initial_regularized`. |
| Correction appliquée (01/11/2026, accord du mainteneur, simulation puis `APPLY=1`) | 0 commande sur chaque produit avant correction. Staging 00:28 UTC : produit #283 `stock_initial` 20 → 5 ; contrôle `dryrun_stock_initial_consistency.py` : 0 incohérence sur 97 produits. Prod 00:29 UTC : produit #5 `stock_initial` 10 → 5 ; contrôle : 0 incohérence sur 5 produits. `AuditLog` `products.stock_initial_regularized` écrit sur chaque pile. Stock réel et mouvements inchangés. |
| Correctif de code (F-162) | `update_product` (`products/services/crud.py`) n'écrit plus que les champs modifiés (`save(update_fields=[..., "updated_at"])`) : il ne peut plus écraser `stock_initial` ni `stock_available`. Test `products/tests_edit_stock_initial.py` (échoue avant : `99 != 5`, passe après). Fusionné : PR #93 (`03f7e2a`, 01/11/2026). Déployé le 01/11/2026 avec l'accord du mainteneur : staging 00:50 UTC et prod 00:55 UTC, sans migration. Vérifié en staging et en prod : 0 incohérence `stock_initial` (PR #94, `24952f1`). |
| Statut | **Clos.** Données corrigées sur les deux produits (01/11/2026) et correctif de code fusionné (#93), déployé et vérifié en staging et en prod (#94). Limite : 61 produits de staging sans import ni mouvement INITIAL ne sont pas évaluables par le contrôle `dryrun_stock_initial_consistency.py`. |

