# Fil de vente (chantier B) : plan d'implémentation

> **For agentic workers:** exécution directe (superpowers:executing-plans), TDD, commits atomiques.

**Goal:** un fil de messages réels, animé, sur `/f/<slug>/` (vente en cours) et sur `/s/<slug>/` quand la boutique a une vente en cours.

**Architecture:** `GET /f/<slug>/feed/` (JSON public, lecture seule, messages mis en cache 12 s) interrogé toutes les 20 s ; rotation et animation côté client (Alpine + feuille CSS dédiée). La page boutique utilise le fil de sa vente en cours la plus récente.

**Tech Stack:** Django 5.2, Alpine.js 3.14.9, CSS dédié (aucune reconstruction Tailwind), Playwright pour les captures.

**Spec:** spécification du chantier B (message du coordinateur, reprise ci-dessous) et `docs/specs/PROMPT_SPEC06_ET_FIL_DE_VENTE.md`.

## Global Constraints

- Zone fixe en bas à gauche, messages qui montent et s'effacent en fondu flou ; `pointer-events:none` ; au-dessus de toute barre fixe du bas ; `prefers-reduced-motion` ; pause onglet caché.
- Messages 100 % réels : produits et couleurs disponibles ; « Plus que N en stock » si stock <= 3 ; prix promo ; total des commandes non annulées si >= 3 ; « Il te reste X min pour commander » (depuis `end_time`). Aucun faux compteur, aucune identité d'acheteuse.
- Cache 10 à 15 s, rafraîchissement 20 s.
- Toast de bienvenue une fois par session et par boutique : « Bienvenue 76******87… » via `window.hfBuyer` seulement, sinon « Bienvenue chez <boutique> ». Numéro jamais envoyé au serveur.
- Aucun numéro de téléphone dans le fil. Aucune migration, rien dans `orders/`. Aucun `<script>` inline ni `on*=`. FCFA entiers. Aucun cookie.

## Review Focus

- Nom de produit, de couleur ou de boutique contenant un numéro : retiré côté serveur (test T1).
- Horloge du téléphone fausse : le temps restant part de `seconds_left` du serveur (test T1, hors cache).
- Boutique suspendue avec fil déjà en cache : 404 (test T1).
- Tout épuisé : pas de « Il te reste X min pour commander » (test T1).
- Bandeau d'installation fixe en bas : le fil se décale au-dessus (script de captures, T3).

## Décisions

- Endpoint par vente (une boutique ne peut pas programmer deux ventes qui se chevauchent) ; `/s/` prend `active_sales.0`.
- Seuls les messages sont en cache ; état et `seconds_left` sont recalculés à chaque requête, le client décompte lui-même.
- Couleurs : `ProductVariant` de type couleur/coloris, `stock > 0`, et seulement si le produit a du stock.
- Pas de « Il te reste X min » si aucun produit n'est disponible, ni sous 1 minute.
- Masque : 2 premiers + `******` + 2 derniers chiffres du numéro national ; indicatif connu (`core.countries`) retiré ; indicatif inconnu ou numéro douteux : toast générique.
- `z-index: 40` : les tiroirs, la visionneuse et l'écran de fin passent devant le fil.

---

### Task 1: Service et endpoint du fil

**Files:** Create `analytics/services/sale_feed.py`, `analytics/tests_sale_feed.py` ; Modify `analytics/views.py`, `analytics/urls.py`.

**Produces:** `get_sale_feed(flash_sale) -> dict` ; `strip_phone_numbers(text) -> str` ; `FEED_CACHE_SECONDS = 12` ; URL nommée `flash_sale_feed` ; JSON `{state, seconds_left, time_template, messages:[{id,kind,text}], shop_name, shop_key, countries:[{code,length}]}` ; `state` vaut `live` ou `closed` ; `kind` : `product`, `stock`, `promo`, `orders`.

- [ ] Tests d'abord (échec attendu : URL `flash_sale_feed` inconnue), valeurs exactes : « Plus que 2 en stock : Sac wax », « Sac wax disponible en Rouge, Bleu », « Prix promo : Sac wax à 12 000 FCFA au lieu de 15 000 FCFA », « 3 commandes déjà passées sur cette vente », « Il te reste {min} min pour commander ».
- [ ] Implémenter ; `pytest analytics/tests_sale_feed.py --ds=config.settings.test` vert.
- [ ] Commit.

### Task 2: Interface (partial, JS, CSS, pages)

**Files:** Create `templates/analytics/partials/_sale_feed.html`, `static/js/hf-sale-feed.js`, `static/css/hf-sale-feed.css` ; Modify `templates/analytics/flash_sale_public.html`, `templates/analytics/seller_public.html`, `analytics/tests_sale_feed.py`.

**Produces:** include avec `feed_sale` et `load_buyer` ; `window.hfSaleFeed()` (composant Alpine) ; `window.hfSaleFeedMask(phone, countries) -> string` (vide si impossible).

- [ ] Tests de rendu d'abord : `/f/` en direct et `/s/` avec vente en cours contiennent `data-feed-url`, `hf-sale-feed.js`, `hf-sale-feed.css`, `hf-live-pulse.js` une seule fois ; absents si attente, fin ou aucune vente en cours.
- [ ] Implémenter ; tests verts, `core/tests_csp.py` vert.
- [ ] Commit.

### Task 3: Captures et vérification navigateur

**Files:** Create `scripts/captures_fil_vente.py`, `docs/releases/reports/pending/captures_fil_vente/*.png`.

- [ ] Script autonome (settings de test, base SQLite temporaire, CSP active) avec assertions : masque, une fois par session, `pointer-events`, pause onglet caché, décalage au-dessus du bandeau d'installation, aucune erreur console, numéro jamais présent dans une requête.
- [ ] Lire les images ; corriger ; commit.
- [ ] Tests `analytics` et `core`, ruff `--select E,F,W --ignore E501`, arbre propre.
