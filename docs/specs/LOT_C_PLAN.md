# Lot C : variantes (PLAN)

Spec : `LOT_C_SPEC.md`. **Ne rien coder avant la réponse aux questions du § 6.** Branche `task/variantes`, worktree
`C:\projets\hf-variantes`, base `integration/spec06-fil` à jour **après** fusion de A, B, D, F-247 et HayaStudio.
TDD : test rouge, code, test vert, commit par tâche. Aucun push, fusion ni déploiement. Aucun script inline ni `on*=`.
Un seul arrêt : **après C2**. Commande de test : `pytest --ds=config.settings.test <chemin> -q`.

## Fichiers touchés (liste complète)

Créés :
- `products/services/variants.py`, `products/migrations/0014_productvariant_disponibilite.py`
- `orders/migrations/0010_orderitem_variant_snapshot.py`, `distrib/migrations/0003_wholesaleproductvariant.py`
- `templates/products/_variant_picker.html`, `templates/partials/_variant_buttons.html`
- `static/js/hf-variants.js`, `static/css/hf-variants.css`
- `products/tests_variants.py`, `products/tests_variants_saisie.py`, `orders/tests_variantes.py`,
  `orders/tests_variantes_affichage.py`, `distrib/tests_variants.py`
- `docs/releases/reports/pending/JOURNAL_LOT_C.md`

Modifiés :
- `config/settings/base.py`, `config/settings/test.py`
- `products/models.py`, `admin.py`, `forms.py`, `views.py`, `api.py`, `serializers.py`, `services/crud.py`
- `templates/products/product_form.html`, `quick_publish.html` ; `static/js/hf-seller.js`
- `assist/services.py`, `assist/views.py`, `templates/assist/products.html`, `static/js/hf-assist.js`
- `orders/models.py`, `orders/admin.py`, `orders/views.py`, `orders/services/create_order.py`, `client_order.py`
- `orders/js_tests/order_retry_harness.js`, `orders/tests_double_commande.py` (créés par F-247)
- `static/js/hf-components.js`, `static/js/hf-public.js`
- `templates/analytics/flash_sale_public.html`, `templates/orders/client_order.html`, `confirmation.html`,
  `templates/orders/partials/order_row.html`, `templates/delivery/partials/delivery_row.html`
- `analytics/signals.py`, `analytics/services/public_pages.py`, `analytics/services/sale_feed.py`
- `notifications/services/whatsapp.py`
- `distrib/models.py`, `admin.py`, `forms.py`, `views_catalog.py`, `views_orders.py`, `views_stock.py`,
  `services/catalog.py`, `services/allocation.py`, `README.md`
- `templates/distrib/catalog_form.html`, `reseller_catalog.html`, `_orders_live.html`

Non touchés : `studio/`, `flash_sales/`, `accounts/`, `payments/`, `delivery/` (Python), feuille Tailwind, CGU,
Docker, dépendances. `CLAUDE.md` et la gouvernance : texte proposé dans le journal, réservé au pilote.

## Conflits possibles

| Avec | Fichiers communs | Conduite |
|---|---|---|
| F-247 | `hf-components.js`, `hf-public.js`, harnais et tests | Fort : partir après sa fusion ; T11 étend la clé |
| Lot A | `distrib/models.py`, `migrations/` (0002 pris), `forms.py`, `admin.py`, `views_orders.py`, `_orders_live.html`, `README.md`, settings | Fort : migration C = 0003 ; le choix se place près de la « Note de la cliente » |
| Lot B | `config/settings/base.py` ; signaux `flash_sales` sur `Product` | Faible : relancer `flash_sales/tests_description_auto.py` |
| Lot D2 (produit) | `products/forms.py`, `views.py`, `serializers.py`, `api.py`, `product_form.html`, `quick_publish.html`, `hf-seller.js` | **Très fort** : C après D ; le composant se place hors « Plus d'options » et dans le mode simple |
| Lot D3 (commandes) | `order_row.html`, `delivery_row.html` | Fort : ajouter des lignes sans toucher aux boutons de D |
| Lot D4 (import) | `views_stock.py`, `reseller_catalog.html` | Moyen : une ligne de texte en lecture seule |
| Lot D1 (inscription) | settings | Trivial |
| HayaStudio | aucun | |

## C1. Saisie

### T1. Interrupteur, champs, service
Fichiers : settings, `products/models.py`, migration 0014, `admin.py`, `services/variants.py`, `tests_variants.py`.
Signatures : `VARIANTS_ENABLED: bool` ; `variants_enabled() -> bool` ; `axis_of(type_name: str) -> str` ;
`SIZE_LISTS: dict`, `COLORS: tuple` ; `size_list_for_category(category: str) -> str` ;
`parse_variants(raw: str) -> list[VariantSpec]` (JSON `{"sizes":[{"value","available"}],"colors":[...]}`, vide = []) ;
`set_product_variants(*, product, specs) -> None` ; `variant_groups(product) -> list[dict]` ;
`last_variants(owner, exclude_pk: int | None = None) -> list[dict]`.
- `test_switch_off_by_default` : faux.
- `test_lists_match_spec` : valeurs exactes de chaque liste.
- `test_category_mapping` : `chaussures`→`shoes`, `beaute`→`perfume`, `mode`→`clothes`, `maison`→`""`.
- `test_parse_refuses_invalid` : JSON cassé, 31 valeurs, valeur de 31 caractères, doublon « m »/« M » → `ValidationError`.
- `test_set_replaces_and_orders` : ordre conservé, anciennes valeurs supprimées, liste vide = aucune variante.
- `test_legacy_types_read_as_axis` : « Coloris » → couleur, « pointure » → taille.
- `test_last_variants_same_owner_only`.
Vérif : `python manage.py makemigrations --check --dry-run --settings=config.settings.test` ;
`sqlmigrate products 0014` (ajouts seulement) ; `pytest ... products/`.

### T2. Composant et formulaire produit
Fichiers : `_variant_picker.html`, `hf-variants.js`, `hf-variants.css`, `products/forms.py`, `views.py`,
`product_form.html`, `tests_variants_saisie.py`.
Signatures : `ProductForm.variants = CharField(required=False)` ; `clean_variants() -> list[VariantSpec] | None` (None =
champ absent : ne rien changer) ; JS `function hfVariantPicker(config)` (données par `|json_script`, résultat dans un
champ caché `variants`).
- `test_switch_off_no_picker_and_post_ignored` : page sans composant ; POST avec `variants` → 0 variante.
- `test_picker_unchecked_by_default` : case décochée, `previous` fourni, liste proposée selon la vente.
- `test_create_saves_variants` ; `test_edit_marks_unavailable` ; `test_post_without_field_keeps_variants`.
- `test_live_sale_availability_allowed_list_frozen` : ajout refusé avec message, disponibilité enregistrée.
- `test_no_inline_script` puis `core/tests_csp.py`.
Vérif : `pytest ... products/ core/tests_csp.py`.

### T3. Publication rapide
Fichiers : `serializers.py`, `api.py`, `quick_publish.html`, `hf-seller.js`, `views.py`, `tests_variants_saisie.py`.
Signatures : `NewProductPayloadSerializer.variants = CharField(required=False, allow_blank=True)` ; dans
`bulk_update`, `set_product_variants` après `create_product`, dans la transaction.
- `test_bulk_new_row_saves_variants` ; `test_bulk_invalid_variants_writes_nothing` (400, 0 produit).
- `test_bulk_switch_off_ignores_variants`.
- `test_admin_quick_publish_saves_for_seller`.
Vérif : `pytest ... products/`.

### T4. Saisie assistée
Fichiers : `assist/services.py`, `views.py`, `templates/assist/products.html`, `hf-assist.js`.
Signature : `ProductRow.variants: list` lue dans `variants_{i}`.
- `test_assist_saves_variants_per_row` ; `test_assist_invalid_variants_all_or_nothing` ;
  `test_assist_without_variants_unchanged`.
Vérif : `pytest ... assist/ products/tests_variants_saisie.py` ; contrôle manuel à 375 px des trois écrans
(`VARIANTS_ENABLED=true`), captures au journal.

## C2. Commande

### T5. Ligne de commande et `create_order`
Fichiers : `orders/models.py`, migration 0010, `create_order.py`, `services/variants.py`, `orders/tests_variantes.py`.
Signatures : `OrderItem.variant_snapshot` ; `resolve_choice(product, variant_ids: list[int]) -> str` ; ligne du
payload : `{"product_id", "quantity", "variant_ids"}` (facultatif) ; validation avant toute écriture.
- `test_snapshot_frozen` : « Taille 42 · Noir », inchangé après suppression de la variante.
- `test_missing_axis_refused` (messages exacts, 0 commande, stock intact).
- `test_unavailable_foreign_or_two_same_axis_refused`.
- `test_product_without_variants_unchanged` ; `test_switch_off_ignores_ids`.
- `test_two_choices_share_global_stock` : stock 1, deux couleurs → la 2e refusée.
- `test_replay_returns_existing_order_even_if_now_unavailable`.
Vérif : `pytest ... orders/ distrib/tests_settlement.py`.

### T6. API publique
Fichiers : `client_order.py`, `tests_variantes.py`.
Signature : `_clean_variant_ids(value: Any) -> list[int]` (liste d'entiers positifs, 2 au plus).
- `test_api_201_with_choice` ; `test_api_400_without_choice` ; `test_api_400_bad_ids` (texte, booléen, 3 valeurs).
Vérif : `pytest ... orders/`.

### T7. Boutons cliente
Fichiers : `_variant_buttons.html`, `flash_sale_public.html`, `client_order.html`, `client_order.py` (contexte),
`public_pages.py` (`variant_groups` par produit, interrupteur dans l'empreinte), `services/crud.py`
(`products_for_sale` précharge `variants` si actif), `analytics/signals.py`, `hf-variants.css`.
Signature : récepteurs `post_save` / `post_delete` de `ProductVariant` → `_invalidate_sales_public_cache`.
- `test_f_and_order_pages_show_buttons` ; `test_unavailable_button_disabled_and_struck`.
- `test_axis_fully_unavailable_shows_indisponible`.
- `test_switch_off_pages_unchanged` ; `test_variant_change_bumps_public_page_version`.
- `test_no_query_per_product` : même nombre de requêtes pour 1 et 3 produits.
Vérif : `pytest ... orders/ analytics/ core/tests_csp.py`.

### T8. Envoi et idempotence
Fichiers : `hf-public.js`, `hf-components.js`, `order_retry_harness.js`, `tests_double_commande.py`.
Signatures : `hfOrderKey(saleId, productId, phone, qty, variantIds)` (ids triés ajoutés seulement s'il y en a) ;
`orderDrawer.choices[productId]`, `pick(productId, axis, variantId)` ; `clientOrderForm.pick(axis, variantId)`.
Envoi bloqué côté navigateur tant qu'un axe manque.
- `test_autre_variante_est_une_nouvelle_commande` (tiroir et page) : identifiants différents, 2 commandes.
- `test_meme_variante_apres_reponse_perdue_une_seule_commande`.
- `test_cle_sans_variante_inchangee`.
- `test_choix_manquant_aucun_envoi`.
Vérif : `pytest ... orders/` avec Node présent ; parcours manuel `/f/` et `/order/` à 375 px.

### ARRÊT après C2
Présenter au mainteneur : résultat, captures, sortie de
`pytest ... products/ orders/ assist/ analytics/ distrib/ core/tests_csp.py`, `ruff`, et la commande de comptage
avant activation (lecture seule, à lancer par lui) :
`python manage.py shell -c "from products.models import ProductVariant as V; print(V.objects.count())"`.
Attendre son accord.

## C3. Affichage

### T9. Vendeuse, livreur, cliente
Fichiers : `order_row.html`, `delivery_row.html`, `confirmation.html`, `client_order.html` et
`flash_sale_public.html` (récapitulatif), `orders/views.py`, `orders/admin.py`, `whatsapp.py`,
`orders/tests_variantes_affichage.py`.
- `test_seller_card_csv_whatsapp_show_choice`.
- `test_delivery_card_shows_name_quantity_and_choice` (carte et fragment HTMX).
- `test_delivery_card_unchanged_without_choice`.
- `test_confirmation_page_shows_choice` ; `test_shown_even_when_switch_off`.
- `test_suspended_shop_still_sees_choice`.
Vérif : `pytest ... orders/ delivery/ notifications/ accounts/tests_suspension_readonly.py`.

### T10. Fil de vente
Fichiers : `sale_feed.py`, `orders/tests_variantes_affichage.py`.
- `test_feed_colors_use_availability_when_on` (stock 0, disponible → annoncée ; indisponible → absente).
- `test_feed_colors_unchanged_when_off` : `analytics/tests_sale_feed.py` reste vert.
Vérif : `pytest ... analytics/`.

## C4. Distrib

### T11. Catalogue de gros
Fichiers : `distrib/models.py`, migration 0003, `admin.py`, `forms.py`, `services/catalog.py`, `views_catalog.py`,
`catalog_form.html`, `distrib/tests_variants.py`.
Signatures : `class WholesaleProductVariant` ; `WholesaleProductForm.variants` ;
`set_wholesale_variants(*, wholesale_product, specs) -> None` ; `create/update_wholesale_product(..., variants=None)`.
- `test_create_and_edit_variants` ; `test_previous_article_same_distributor_only`.
- `test_switch_off_no_picker`.
Vérif : `sqlmigrate distrib 0003` (création de table seule) ; `pytest ... distrib/`.

### T12. Héritage et vue grossiste
Fichiers : `services/allocation.py`, `services/catalog.py`, `views_orders.py`, `views_stock.py`,
`reseller_catalog.html`, `_orders_live.html`, `products/views.py` et `product_form.html` (lecture seule si importé).
Signatures : `copy_variants(wholesale_product, product) -> None` (appelle `set_product_variants`) ; propagation dans
`update_wholesale_product` (selon Q2) ; `_orders_context` ajoute `order_item` au `select_related`.
- `test_import_copies_variants` ; `test_update_propagates_to_imports` ;
  `test_reseller_cannot_edit_imported_variants` (POST forcé sans effet, formulaire et grille).
- `test_distributor_card_shows_choice` ; `test_other_distributor_cannot_see` ; `test_no_query_per_line`.
- `test_order_never_fails_because_of_distrib` : suite `distrib/tests_settlement.py` verte avec variantes.
Vérif : `pytest ... distrib/ products/`.

## Fin de lot
- `distrib/README.md` ; journal : décisions, textes affichés à relire, activation et retour arrière, texte proposé pour
  `CLAUDE.md`, SPEC_03 (avenant), `EXECUTION_V2`, `ROADMAP_V2_V3`, variable à ajouter à l'exemple d'environnement.
- `ruff check . --select E,F,W --ignore E501`
- `python manage.py check --settings=config.settings.test`
- Une suite complète : `pytest --ds=config.settings.test` (sans `DISTRIB_ENABLED` ni `VARIANTS_ENABLED`).
- `git diff --stat` : uniquement les fichiers listés. Fin de branche : la garder.
