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
