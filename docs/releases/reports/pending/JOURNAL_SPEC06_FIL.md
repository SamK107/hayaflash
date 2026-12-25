# Journal : SPEC_06 (chantier A) et fil de vente animé (chantier B)

Prompt : `docs/specs/PROMPT_SPEC06_ET_FIL_DE_VENTE.md`.

## Point de départ (06/12/2026)

| Élément | Valeur |
|---|---|
| `main` avant le chantier | `cd966dc` (= `origin/main`) |
| Commit des deux documents | `0a6aff9` |
| Tag de sauvegarde | `v-avant-spec06-fil` sur `0a6aff9` |
| Ancien brouillon écarté | `C:\projets\C_BRIEF_ancien_01-12.md` (hors dépôt, rien supprimé) |

Consignes ajoutées par le mainteneur : étapes 0 à 2 en local seulement ; aucun push ni connexion au serveur ; les commandes de push et de staging sont remises au mainteneur, qui les lance lui-même.

## Étape 0 : analyse des fichiers

### Chantier B (fil de vente)

| Fichier | Nature |
|---|---|
| `analytics/services/sale_feed.py` (ou `flash_sales/services/`) | nouveau : messages réels, masque, cache |
| `analytics/views.py`, `analytics/urls.py` | endpoint public en lecture seule, à côté de `/f/<slug>/pulse/` (`flash_sales/urls.py` est monté sous `/seller/`, il ne convient pas à une page publique) |
| `templates/analytics/partials/_sale_feed.html` | nouveau |
| `templates/analytics/flash_sale_public.html` | inclusion du fil (**commun**) |
| `templates/analytics/seller_public.html` | inclusion du fil quand une vente est en cours |
| `static/js/hf-sale-feed.js`, `static/css/hf-sale-feed.css` | nouveaux, dédiés |
| `analytics/tests_sale_feed.py`, script de captures Playwright | nouveaux |
| Modèles, migrations, settings, `base.html`, `orders/` | aucun |

### Chantier A (SPEC_06)

| Fichier | Nature |
|---|---|
| `orders/models.py`, `orders/migrations/0008_*` | axe `client_confirmation`, jeton, délai, `payment_phone_snapshot` |
| `orders/services/` (nouveau service, `create_order.py`, `dashboard.py`), `orders/api.py`, `orders/views.py`, `orders/admin.py`, `orders/tasks.py` | confirmation, annulation, échéance, relance |
| `orders/public_urls.py`, `orders/public_views.py`, `config/urls.py` | page `/c/<token>/` |
| `templates/orders/` (nouvelle page, `client_order.html`, `partials/`) | page publique, badges, filtre |
| `templates/analytics/flash_sale_public.html` | numéro de paiement sous « Commander », bouton de confirmation dans le tiroir (**commun**) |
| `static/js/hf-public.js` | lien de confirmation dans le tiroir |
| `analytics/services/public_pages.py` | règle d'affichage du numéro de paiement |
| `accounts/` (modèle, migration `0010_*`, formulaires, vues, admin, `middleware.py`) | `is_house_shop`, `payment_phone`, écritures autorisées |
| `templates/accounts/`, `templates/core/platform_admin*.html`, `core/views.py` | interface vendeuse, statistiques, nouvelles inscriptions |
| `distrib/views_orders.py`, `templates/distrib/` | bouton d'envoi côté grossiste |
| `notifications/services/` | garde « boutique maison » |
| `config/settings/base.py`, `config/settings/test.py`, `.env.example` | drapeaux faux par défaut |
| `core/tests_matrice_autorisation.py` et tests dédiés | tests |

### Croisement

| Fichier | B | A | Traitement |
|---|---|---|---|
| `templates/analytics/flash_sale_public.html` | oui | oui | **en séquence** : B d'abord ; A après la fusion de B dans `main` et son rebasage |
| `static/js/hf-public.js` | non (fichier dédié imposé) | oui | pas commun |
| `analytics/urls.py`, `analytics/views.py`, `templates/analytics/seller_public.html` | oui | non (routes de A dans `orders/`) | réservés à B |
| `analytics/services/public_pages.py` | non | oui | réservé à A |
| `flash_sales/urls.py`, `templates/base.html` | non | non prévu | à signaler si l'un des deux en a besoin |
| `config/settings/*`, `config/urls.py` | non | oui | réservés à A |
| `static/vendor/tailwind/tailwind-hayaflash.css` (build figé) | **non** : B utilise sa propre feuille | possible | pas de conflit possible |

Un seul fichier commun : `templates/analytics/flash_sale_public.html`.

## Décisions de conduite

| Date | Décision | Raison | Alternative écartée |
|---|---|---|---|
| 06/12 | Worktrees `C:\projets\hayaflash-spec06` et `C:\projets\hayaflash-fil-vente` | demandés par le prompt | `C:\projets\hf-<tâche>` (règle SDD générale) |
| 06/12 | Suites complètes lancées par le coordinateur, en arrière-plan | une suite peut durer 2 h, plus que la vie utile d'un sous-agent | suite lancée par chaque sous-agent |
| 06/12 | Couverture de référence mesurée sur `v-avant-spec06-fil` (worktree détaché) | critère « inchangée ou meilleure » | reprendre un ancien chiffre |
| 06/12 | Aucune lecture du fichier `.env` | une commande qui le mentionnait a été refusée ; les tests ne le chargent pas | contourner le refus |
| 06/12 | **Décision du mainteneur** (règle d'arrêt c et d) : sous « Commander », une boutique indépendante n'affiche un numéro que si `payment_phone` est renseigné ; la page de confirmation applique la règle complète de F3.2 | appliquer F3.2 telle quelle publiait le numéro de connexion des boutiques existantes et contredisait `analytics/tests_paiement_om.py` | spec telle quelle ; rien sous le bouton |

## Étape 1 : exécution parallèle (lancée le 06/12)

Un sous-agent par chantier. A est en phase 1 : il ne touche ni au fichier commun ni aux fichiers réservés à B.

## Étape 2 : fusions (06/12)

| Étape | Résultat |
|---|---|
| Fusion de B dans `main` (`6ab12c2`) | suite complète : 2593 réussis, 9 ignorés, 1 xfail, couverture 97 % (36316 instructions, 1214 manquantes) |
| Rebase de A sur `main`, phase 2 de A (`90e8c2d`) | tiroir de commande + numéro de paiement sous « Commander » ; 22 tests ciblés verts, ruff vert |
| Suite complète de la branche A | 2695 réussis, 1 échec (sous-test `core/tests_smoke_script.py::test_health_endpoint_is_checked`, délai du sous-processus dépassé pendant une exécution de 7 h 15 ; relancé seul : 8 réussis, deux fois), couverture 97 % (37872 / 1223 manquantes) |
| Fusion de A dans `main` (`a78e528`) | suite finale : voir récapitulatif |

## Décision du mainteneur : le numéro de connexion n'est jamais affiché

Écart assumé avec SPEC_06 F3.2 règle 3 : le numéro de connexion n'est jamais montré aux clientes, ni sous « Commander » ni sur la page de confirmation `/c/<jeton>/`. Une boutique indépendante n'affiche un numéro que si elle a saisi `payment_phone`. Mise en œuvre sous « Commander » : `analytics/services/public_pages.py` (clé `payment_phone` par produit) et `templates/analytics/flash_sale_public.html` ; tests : `analytics/tests_paiement_boutique.py`.

Corrigé le 07/12 (voir « reste à faire », ligne 1) : le numéro de connexion n'est ni affiché ni enregistré sur la commande.

## Reste à faire avant la production

| # | Point | Nature |
|---|---|---|
| 1 | ✅ **Fait (07/12, `5e6cd37`, branche `task/numero-connexion`)** : `payment_number_for` ne retourne plus jamais le numéro de connexion (`accounts/services/payment_number.py`) ; sans numéro de paiement, rien n'est figé sur la commande et la page `/c/<jeton>/` (`templates/orders/confirmation.html`) comme le message de demande (`notifications/services/whatsapp.py`) affichent « La boutique te contactera pour le paiement. ». Preuve : `orders/tests_numero_connexion.py` (le numéro n'apparaît sous aucune écriture ni sur la page ni dans le message), `accounts/tests_payment_number.py` | code + test |
| 2 | ✅ **Fait (07/12, `5e6cd37`)** : bandeau « Ajoute le numéro où tes clientes te paient » sur `/seller/` (`templates/seller/home.html`, contexte `payment_phone_banner` dans `core/views.py`), lien vers `/seller/numero-paiement/` ; masqué si numéro renseigné, boutique maison, boutique suspendue ou drapeau coupé. Preuve : `orders/tests_numero_connexion.py::PaymentPhoneBannerTests` (4 cas) | code + test |
| 3 | Valider la plage de numéros fictifs `+223 01 00 00 00` à `+223 01 00 99 99` (plan de numérotation du Mali non vérifié à la source officielle) | vérification |
| 4 | Arbitrer le stock des variantes (`ProductVariant.stock` n'est pas décrémenté par les commandes : une couleur épuisée peut être annoncée par le fil de vente) | décision |
| 5 | Fil de vente : essai sur vrais téléphones iOS et Android, `collectstatic` réel ; le fil se superpose au contenu sur mobile (les touchers passent à travers) | recette |
| 6 | Nginx de l'hôte : voir le récapitulatif (aucune application avant décision du mainteneur ; non requis pour le staging) | maintenance, mainteneur |
| 7 | Test instable `core/tests_smoke_script.py` (fichier fixe `/tmp/hf_smoke_body`, délai de sous-processus) | à corriger séparément |
| 8 | Éléments d'administration de A visibles sans drapeau ; l'écran vendeur du numéro de paiement seulement avec drapeau ; `payment_phone_snapshot` écrit même drapeau faux | à connaître |
| 9 | Rien n'a été testé sur PostgreSQL ni dans un navigateur pour les nouvelles pages `/c/<jeton>/` et `/seller/numero-paiement/` | recette staging |

## Correctif du 07/12 (numéro de connexion et bandeau)

| Contrôle | Résultat |
|---|---|
| Tests ciblés (`accounts orders notifications analytics`) | 552 réussis, 3 ignorés, 1 xfail |
| Ruff (`--select E,F,W --ignore E501`) | vert |
| Suite complète (branche `task/numero-connexion`, arbre identique à `main` après avance rapide) | **2701 réussis, 9 ignorés, 1 xfail, 0 échec ; couverture 97 % (37941 instructions, 1222 manquantes)** |

Effet sur la recette staging : une boutique indépendante sans numéro de paiement affiche « La boutique te contactera pour le paiement. » sur `/c/<jeton>/` et dans le message ; avec un numéro de paiement, seul ce numéro apparaît.

## Intégration avec les alertes d'inscription (07/12)

Branche `integration/spec06-fil`, créée depuis `main` local (`2526ef0`), fusion de `origin/integration/alertes` (`21a4010`, déjà déployée sur le staging, absente de `main`). Commit de fusion : `9c78a36`.

| Sujet | Décision | Preuve |
|---|---|---|
| Alerte d'inscription (SPEC_06 F2.2) | **Une seule implémentation : celle des alertes** (`accounts/services/signup.py` : origine, prise en charge, tuile « Nouvelles inscriptions (7 jours) », e-mail à l'équipe). Retrait de la liste « Nouvelles inscriptions à prendre en charge » de SPEC_06 (`core/services/shop_stats.py::new_signups`, bloc de `templates/core/platform_admin.html`, clés de contexte `new_signups` et `new_signups_count`, test `test_new_signups_to_take_care_of`). Le reste de F2.2 est conservé (répartition par type, boutiques maison et leurs compteurs) | `accounts/tests_house_shops.py::StatisticsTests::test_platform_dashboard_shows_the_breakdown_and_the_single_signup_alert` (la tuile des alertes apparaît une fois, l'ancienne liste jamais) |
| Collision de migrations | `accounts/0010_boutique_maison_numero_paiement` renumérotée en **`0012_boutique_maison_numero_paiement`**, dépendance sur `0011_backfill_signup_origin`. Les migrations des alertes (0010, 0011) sont déjà appliquées sur le staging ; celle de SPEC_06 n'était déployée nulle part | `git mv` + dépendance ; aucune autre référence au nom |
| Contrôle de toutes les apps | `makemigrations --check --dry-run` : « No changes detected ». Graphe des migrations : 18 apps, **aucune n'a deux feuilles**, `detect_conflicts()` vide ; feuille de `accounts` : `0012_boutique_maison_numero_paiement` | commandes lancées dans `C:\projets\hf-integration-spec06` |
| Conflits de texte (2) | `accounts/admin.py` : imports, `readonly_fields` et colonnes/filtres des deux branches réunis ; `save_model` pose `signup_origin = TEAM` à la création **et** date/trace le numéro de paiement. `core/views.py` : imports réunis, contexte du tableau de bord = `signups` (alertes) + répartition par type (SPEC_06) | tests ciblés `accounts core orders analytics partners` : 1692 réussis, 5 ignorés, 1 xfail ; ruff vert |
| `CLAUDE.md` mis à jour par la fusion (règle 22 des alertes) | Règle appliquée : **tout nouveau chemin qui crée un `SellerProfile` doit renseigner `signup_origin`**. Vérification : le code de SPEC_06 et du fil de vente ne crée aucun `SellerProfile` (les boutiques maison sont créées par l'admin, qui pose `team`) | recherche de `SellerProfile.objects.create` / `SellerProfile(` |

## Rappels de déploiement (information du mainteneur, 07/12)

- `main` a été poussé sur `origin` par le mainteneur (`origin/main` = `2526ef0`). On ne revient pas en arrière.
- **La production reste sur `25ce9c6`.** Aucun déploiement en production avant validation du staging.
- Le futur déploiement en production se fera avec **`--ref` sur un tag validé**, jamais avec `origin/main` par défaut (`deploy_vps.sh` utilise `origin/main` sans option : à ne pas utiliser tel quel pour la production).
