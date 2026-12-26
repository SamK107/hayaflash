# Lot D : plan d'exécution TDD

Spec : `LOT_D_SPEC.md`. **Ne rien coder avant la réponse aux questions du §7.**
Worktree `C:\projets\hf-ecrans-simples`, branche `task/ecrans-simples`, base `origin/integration/spec06-fil` après fusion de A et B par Alex (`git fetch`). Ni push ni fusion. TDD : test rouge, code, test vert, commit par tâche. Aucun script inline ni attribut `on*=`. Pas d'arrêt entre sous-lots : compte rendu au pilote après chacun.

## Fichiers touchés (liste complète)

Créés :
- `accounts/services/support.py`, `accounts/tests_simple_accounts.py`
- `products/services/naming.py`, `products/tests_simple_product.py`, `products/tests_simple_quick_publish.py`
- `templates/products/_field_name.html`, `_field_description.html`, `_field_price_stock.html`, `_field_unit_order.html`
- `orders/tests_simple_actions.py`, `delivery/tests_simple_actions.py`, `distrib/tests_simple_import.py`
- `static/css/hf-simple.css`, `static/js/hf-simple.js`
- `docs/releases/reports/pending/JOURNAL_LOT_D.md`

Modifiés :
- `config/settings/base.py` (cinq réglages)
- D1 : `core/views.py`, `templates/accounts/register.html`, `login.html`, `docs/RUNBOOK_JOUR_J.md`
- D2 : `products/forms.py`, `products/views.py`, `templates/products/product_form.html`, `quick_publish.html`, `static/js/hf-seller.js`
- D3 : `orders/services/dashboard.py`, `orders/views.py`, `templates/orders/partials/order_row.html`, `delivery/services/seller_dashboard.py`, `delivery/views.py`, `templates/delivery/partials/delivery_row.html`, `delivery_list.html` si besoin, `templates/delivery/deliveries_dashboard.html`
- D4 : `distrib/services/pricing.py`, `distrib/views_stock.py`, `templates/distrib/reseller_catalog.html`, `distrib/README.md`

Non touchés : `accounts/middleware.py`, `products/api.py`, `serializers.py`, `services/crud.py`, `orders/services/create_order.py`, `delivery/services/delivery.py`, `distrib/services/allocation.py`, tous les `models.py`, migrations, `test.py`, Tailwind, Docker, dépendances, CGU.
Réservés au pilote (texte proposé dans le journal) : `CLAUDE.md`, `EXECUTION_V2`, `ROADMAP`, `SPEC_03`, `SPEC_06`. Les variables d'environnement d'exemple sont ajoutées par le mainteneur.

## Conflits avec les lots A, B, C

| Lot | Fichiers communs | Risque et parade |
|---|---|---|
| A (commission) | `config/settings/base.py`, `distrib/README.md` | Faible : A est fusionné avant ; lignes voisines. `views_orders.py`, `forms.py`, `admin.py` de A non touchés |
| B (vente assistée) | `config/settings/base.py` | Faible. B redirige vers `products:create` (écran D2) et recalcule la description sur `Product` / `FlashSaleProduct` : relancer `flash_sales/tests_assisted_view.py` et `tests_description_auto.py` après T5-T7 |
| C, saisie produit | `products/forms.py`, `views.py`, `product_form.html` et ses partiels, `quick_publish.html`, `hf-seller.js`, `settings` | **Fort** : C part après D ; il ajoute son bloc tailles/couleurs dans le formulaire et dans les deux modes de la grille |
| C, commande (cartes et livraison) | `order_row.html`, `delivery_row.html`, `orders/services/dashboard.py` | **Moyen** : C ajoute la variante sur la ligne d'article, D change les boutons |
| C, Distrib (import) | `reseller_catalog.html`, `views_stock.py`, `distrib/README.md` | **Moyen** : C rebase sur les boutons de D4 |
| HayaStudio | `config/settings/base.py` au plus | Faible |

Commande de test : `pytest --ds=config.settings.test <fichiers> -q`. Chaque test « activé » utilise `override_settings`.

## D1 : comptes

### T1. Réglages et lien équipe
- Fichiers : `config/settings/base.py`, `accounts/services/support.py`, `accounts/tests_simple_accounts.py`.
- Réglages : `HAYAFLASH_SIMPLE_ACCOUNTS`, `_PRODUCT`, `_ORDERS`, `_IMPORT` : `_env_bool`, `"false"` ; `HAYAFLASH_TEAM_WHATSAPP: str`.
- Signature : `team_whatsapp_url(message: str) -> str` (vide si numéro absent ou non numérique après retrait de `+` et espaces).
- `test_switches_off_by_default` : les quatre valent `False`.
- `test_url_contains_digits_and_encoded_message` ; `test_empty_or_invalid_number_gives_empty_string`.

### T2. Inscription
- Fichiers : `core/views.py` (`register_view`), `register.html`, tests.
- Signature inchangée ; activé : `password2 = password`, contexte `simple_accounts`.
- « Voir » : `x-data="{ show: false }"`, `:type`.
- `test_one_password_field_with_show_button` : `name="password2"` absent, « Voir » présent.
- `test_register_without_password2_creates_account`.
- `test_password_rules_unchanged` : « 123 » refusé avec le message Django, aucun compte.
- `test_partner_code_from_cookie_is_visible_and_filled` ; `test_no_cookie_shows_button_field_hidden` ; `test_typed_code_stays_open_after_error` ; `test_hidden_typed_code_is_still_attributed`.
- `test_switch_off_unchanged` : deux champs, mots de passe différents refusés.

### T3. Mot de passe oublié
- Fichiers : `core/views.py` (`login_view`, contexte `forgot_url` sur les trois rendus), `login.html`, `RUNBOOK_JOUR_J.md` (procédure spec §6 D1), tests.
- `test_forgot_link_opens_whatsapp` : `https://wa.me/223…?text=` et texte visible.
- `test_no_link_when_number_empty` ; `test_no_link_when_switch_off`.
- `test_rate_limited_page_keeps_link` ; `test_suspended_seller_can_login`.
- Vérif D1 : `pytest --ds=config.settings.test accounts/ partners/ core/tests_csp.py -q`.

## D2 : produit

### T4. Nom proposé et formulaire
- Fichiers : `naming.py`, `forms.py`, `products/tests_simple_product.py`.
- Signatures : `propose_product_name(seller) -> str` ; `ProductForm.__init__(self, *args, simple_for=None, **kwargs)` (vendeur : initial nom proposé, quantité 1, `name`, `unit`, `display_order` non obligatoires) ; `clean_name`, `clean_unit`, `clean_display_order` (vide : proposition, « piece », 0).
- `test_name_is_article_n_per_shop` : « Article 1 », puis « Article 2 » ; les produits d'une autre boutique ne comptent pas.
- `test_simple_form_accepts_price_and_quantity_only` : valide, valeurs par défaut exactes.
- `test_classic_form_still_requires_name`.

### T5. Écran « Nouveau produit »
- Fichiers : `views.py` (`product_create_view`, contexte `simple`), `product_form.html` (blocs déplacés tels quels dans les quatre partiels ; ordre selon `simple`), `hf-simple.css`, tests.
- Ordre simple : photo, prix + quantité (Alpine − / +, minimum 0), nom, `<div x-show>` « Plus d'options » (champs toujours envoyés, ouvert si erreur).
- `test_simple_field_order_and_more_options`.
- `test_post_minimal_creates_and_attaches_product` : nom « Article 1 », stock 1, `promo_price` nul, mouvement `INITIAL`.
- `test_more_options_values_saved` ; `test_more_options_opens_on_error`.
- `test_edit_screen_unchanged` ; `test_switch_off_unchanged`.
- `test_suspended_post_refused` : 403, aucun produit.

### T6. Publication rapide : affichage
- Fichiers : `views.py` (`quick_publish_view` : `simple` ; vue admin : jamais), `quick_publish.html` (`data-simple`, `data-name-base` sur `#qp-config`), tests.
- Grille actuelle visible si `advanced` ; lignes simples sinon (mêmes `rows`, même `publish()`).
- `test_simple_mode_shows_photo_price_old_price_quantity` + « Mode avancé ».
- `test_admin_support_page_stays_advanced` ; `test_switch_off_renders_current_grid` ; `test_no_inline_script`.

### T7. Publication rapide : prix
- Fichiers : `hf-seller.js` (`quickPublishApp`), tests.
- Signatures JS : `simplePrice(row)`, `setSimplePrice(row, value)`, `oldPrice(row)`, `setOldPrice(row, value)`, `oldPriceError(row)` ; `addBlankRow` en mode simple : nom « Article N », stock 1. Règles : tableau de la spec §2. `publish()` bloqué si une ligne a une erreur. Prix désactivé pour un produit existant d'une vente en cours ; « Ancien prix » en lecture seule pour un produit existant.
- Tests serveur (contrat de l'API, un par ligne du tableau) : `test_new_without_old_price` ; `test_new_with_old_price` (`price=7000`, `promo_price=5000`) ; `test_existing_lower_price` (catalogue inchangé) ; `test_existing_back_to_catalog` (promo nulle) ; `test_existing_above_catalog` (ni barré ni catalogue modifié). Chacun crée une commande et vérifie `price_snapshot`.
- `test_live_sale_price_still_frozen` ; `test_suspended_bulk_update_refused`.
- Pas d'outil de test JS : contrôle manuel à 375 px (chaque ligne du tableau, bascule simple/avancé, photo groupée), captures dans le journal.
- Vérif D2 : `pytest --ds=config.settings.test products/ orders/tests_prix_barre.py flash_sales/ core/tests_csp.py -q`.

## D3 : commandes

### T8. Carte Commandes
- Fichiers : `orders/services/dashboard.py`, `orders/views.py`, `order_row.html`, `orders/tests_simple_actions.py`.
- Signatures : `next_step(row: dict) -> str` (`"confirm"`, `"send"`, `"result"`, `""`) ; la clé `row["next_step"]` est posée quand `HAYAFLASH_SIMPLE_ORDERS` est actif (liste et rechargement d'une ligne) ; `as_read_only_order_row` la met à `""`. Les liens « send » / « result » utilisent `delivery_page_url(order)`.
- `test_one_primary_button_per_state` : sous-tests des états de la spec §6 D3 (au plus un élément `hf-primary` par carte, libellé exact).
- `test_cancel_still_available_pending_and_confirmed` ; `test_htmx_row_after_confirm_shows_send`.
- `test_read_only_has_no_action` ; `test_suspended_post_refused` ; `test_switch_off_unchanged`.

### T9. Carte Livraison
- Fichiers : `seller_dashboard.py`, `delivery/views.py`, `delivery_row.html`, `deliveries_dashboard.html`, `hf-simple.js`, `hf-simple.css`, `delivery/tests_simple_actions.py`.
- Signatures : `recent_couriers(user, limit: int = 4) -> list[str]` (hors « Moi-même », sans doublon de casse) ; `_row_dict_from_delivery(delivery, couriers: list[str] | None = None) -> dict` (`row["simple"]`, `row["couriers"]` ; calculé une fois par liste).
- Boutons : `<button type="submit" name="assigned_to" value="…">` dans un formulaire avec `{% csrf_token %}` ; « Autre nom » dans un second formulaire.
- JS : `htmx:beforeRequest` annulé si la liste contient un champ actif ou `[data-hf-editing]`.
- `test_couriers_recent_distinct_own_shop_only` ; `test_no_extra_query_per_row`.
- `test_tap_moi_meme_starts_delivery` : statut `out_for_delivery`, `assigned_to == "Moi-même"`.
- `test_tap_known_name` ; `test_other_name_required`.
- `test_three_result_buttons_with_icons` ; `test_each_result_keeps_current_status_and_cod`.
- `test_read_only_rows_have_no_buttons` ; `test_suspended_post_refused`.
- `test_csrf_enforced_post_succeeds` (`Client(enforce_csrf_checks=True)`) ; `test_switch_off_unchanged`.
- Vérif D3 : `pytest --ds=config.settings.test orders/ delivery/ core/tests_csp.py -q` ; manuel : saisie d'un nom plus de 10 s.

## D4 : revendeur

### T10. Prix en un toucher
- Fichiers : `pricing.py`, `views_stock.py` (`_render_catalog`, `reseller_import`), `reseller_catalog.html`, `hf-simple.css`, `distrib/README.md`, `distrib/tests_simple_import.py`.
- Signatures : `QUICK_MARGINS = (500, 1000, 1500)` ; `quick_prices(wholesale_product) -> list[dict]` (`add`, `price`, `gain`, `allowed`) ; `minimum_price_error(wholesale_product, price) -> str` (vide si accepté ou saisie non numérique : la validation actuelle s'applique).
- Activé : la vue refuse avant `import_product` (option « bloquer », question 1 ; si « alerte », supprimer `minimum_price_error`, `allowed` et ses tests).
- `test_quick_prices_values` : gros 3000, minimum 4000 : 3500 non, 4000 oui, 4500 oui ; gains 500, 1000, 1500.
- `test_buttons_and_gain_text_shown` ; `test_free_field_kept`.
- `test_post_below_minimum_refused` : aucun produit, message exact, même avec `price_confirm`.
- `test_post_at_minimum_imports` : prix enregistré exact.
- `test_switch_off_keeps_confirmation` ; `test_suspended_import_refused` ; `test_only_own_invite`.
- Vérif : `pytest --ds=config.settings.test distrib/ core/tests_csp.py -q`.

## T11. Fin de lot
- `ruff check . --select E,F,W --ignore E501`
- `python manage.py check --settings=config.settings.test`
- `python manage.py makemigrations --check --dry-run --settings=config.settings.test` (aucune migration)
- Une suite complète : `pytest --ds=config.settings.test -q` (sans `DISTRIB_ENABLED` dans l'environnement).
- `git diff --stat origin/integration/spec06-fil` : seulement les fichiers listés.
- Journal : textes livrés (spec §6), captures à 375 px des parcours en mode simple, retour arrière (spec §4), texte proposé pour `CLAUDE.md` et la gouvernance, variables à ajouter. Garder la branche.
