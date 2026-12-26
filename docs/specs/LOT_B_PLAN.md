# Lot B : vente assistée (PLAN)

Spec : `LOT_B_SPEC.md`. Branche `task/vente-assistee`, worktree `C:\projets\hf-vente-assistee`, base
`origin/integration/spec06-fil` à jour. Aucun push, fusion ni déploiement. TDD : test rouge, code, test vert,
commit. Aucun script inline ni attribut `on*=`. Pas avant la validation des questions du § 5 de la spec.

## Fichiers touchés (liste complète)

Créés :
- `flash_sales/services/phrases.py`, `flash_sales/services/assisted.py`, `flash_sales/services/description.py`
- `flash_sales/forms_assisted.py`, `flash_sales/signals.py`
- `flash_sales/migrations/0017_flashsale_description_auto.py`
- `templates/flash_sales/create_assisted.html`, `static/js/hf-sale-assist.js`, `static/css/hf-sale-assist.css`
- `flash_sales/tests_teasers.py`, `tests_phrases.py`, `tests_assisted_defaults.py`, `tests_description_auto.py`,
  `tests_assisted_view.py`
- `docs/releases/reports/pending/JOURNAL_LOT_B.md`

Modifiés :
- `flash_sales/models.py`, `views.py`, `services/crud.py`, `apps.py`, `admin.py`
- `templates/flash_sales/create.html` (un champ caché `description_initial`)
- `config/settings/base.py` (une ligne `HAYAFLASH_ASSISTED_SALE`)

Non touchés : `flash_sales/forms.py`, `services/rules.py`, `static/js/hf-seller.js` (chargé, pas modifié),
`static/js/hf-public.js`, `static/vendor/tailwind/`, `products/`, `orders/`, `distrib/`, `assist/`, `studio/`,
`accounts/`. `CLAUDE.md` et la gouvernance sont réservés au pilote (texte proposé dans le journal).

## Conflits possibles

| Avec | Fichier | Risque et conduite |
|---|---|---|
| Lot A (commission, `distrib/`) | aucun | Parallèle possible ; migrations dans des apps différentes |
| Lot C (variantes) | `config/settings/base.py` | ligne voisine (`VARIANTS_ENABLED`) : garder les deux |
| Lot C | aucun fichier `products/` | les signaux de B écoutent `Product` et `FlashSaleProduct` : C doit relancer `tests_description_auto.py` ; un futur `ProductVariant` ne change ni compte ni prix |
| Lot D (inscription, produit, commandes, import) | `config/settings/base.py` (numéro équipe, D1) | trivial |
| Lot D2 | pas de fichier commun | la redirection vise `products:create` : relancer `tests_assisted_view.py` après D2 |
| HayaStudio | `config/settings/base.py` | trivial |
| `hf-seller.js` | non modifié | aucun conflit : le JS neuf est dans `hf-sale-assist.js` |
| Tailwind | non reconstruite | aucune classe absente de la feuille actuelle ; style neuf dans `hf-sale-assist.css` (test T8) |

## T1. Aperçus enregistrés (si question 1 = oui)

Fichiers : `services/crud.py`, `views.py`, `tests_teasers.py`.
Signature : `create_flash_sale(..., teasers: str = "")` ; `"teasers"` ajouté à `allowed` de `update_flash_sale`.
- `test_create_view_saves_teasers` : POST valide avec deux lignes → `sale.teasers` contient les deux.
- `test_edit_view_updates_teasers` : modification → nouvelle valeur ; champ vidé → `""`.

Vérif : `pytest --ds=config.settings.test flash_sales/tests_teasers.py assist/`

## T2. Phrases de titre

Fichiers : `services/phrases.py`, `tests_phrases.py`. Listes littérales de la spec § 4.1.
Signatures : `SLOTS = ("ce_soir", "demain_midi", "demain_soir", "autre")` ; `WEEKDAYS: tuple[str, ...]` ;
`title_proposals(category: str, slot: str, day: date) -> list[str]` ;
`is_proposed_title(title: str, category: str) -> bool`.
- `test_three_distinct_titles_for_every_category_slot_and_weekday` : 3 valeurs distinctes, chacune <= 32.
- `test_unknown_or_blank_category_uses_autre`.
- `test_tomorrow_slots_never_say_demain` : aucun « demain » (insensible à la casse).
- `test_no_invented_promise` : aucune phrase ne contient « promo », « stock », « nouveau », « nouveauté », « arrivage ».
- `test_is_proposed_title` : vrai pour chaque proposition de chaque jour, faux pour « Mes robes ».

Vérif : `pytest --ds=config.settings.test flash_sales/tests_phrases.py`

## T3. Créneaux et valeurs par défaut

Fichiers : `services/assisted.py`, `tests_assisted_defaults.py` (horloge figée).
Signatures : `slot_start(slot: str, now: datetime) -> datetime | None` (None pour « autre » ou créneau passé) ;
`last_sale(seller) -> FlashSale | None` ; `default_zone(seller) -> str`.
- `test_slot_hours_in_bamako` : 19 h aujourd'hui, 12 h et 19 h demain.
- `test_ce_soir_unavailable_from_1855` : 18 h 54 → datetime ; 18 h 55 → None.
- `test_last_sale_ignores_cancelled_and_other_shops`.
- `test_default_zone_last_sale_then_shop_zones_truncated_to_200`.

Vérif : `pytest --ds=config.settings.test flash_sales/tests_assisted_defaults.py`

## T4. Champ, migration, génération

Fichiers : `models.py`, migration 0017, `services/description.py`, `tests_description_auto.py`.
Signatures : `description_auto = BooleanField(default=False, db_default=False, editable=False)` ;
`build_description(sale: FlashSale) -> str` (via `products_for_sale`) ;
`refresh_auto_description(sale_id: int) -> bool` (inactif si interrupteur faux, `description_auto` faux, statut
autre que SCHEDULED/LIVE ou fin passée ; écrit par `save(update_fields=["description", "updated_at"])`).
- `test_sentences` (sous-tests) : chaque ligne de la spec § 4.2, texte exact.
- `test_zone_sentence_only_when_zone` ; `test_inactive_products_not_counted` ; `test_zero_stock_counted`.
- `test_no_promo_word_without_struck_price` : sans promo, et avec `HAYAFLASH_PROMO_DISPLAY=False`.
- `test_max_500_characters`.
- `test_refresh_noop` : manuel, vente fermée, vente finie, interrupteur faux → texte inchangé, retour False.

Vérif : `python manage.py makemigrations --check --dry-run --settings=config.settings.test` puis
`pytest --ds=config.settings.test flash_sales/tests_description_auto.py`

## T5. Suivi des produits et marquage manuel

Fichiers : `signals.py`, `apps.py` (`ready`), `services/crud.py`, `views.py` (modification),
`create.html`, `admin.py`, `tests_description_auto.py`.
Signatures : récepteurs `post_save` et `post_delete` de `FlashSaleProduct` et `Product`, via
`transaction.on_commit` et `try/except` journalisé ; `create_flash_sale(..., description_auto: bool = False)` ;
`description_auto` ajouté à `allowed` de `update_flash_sale`, qui recalcule après sauvegarde.
Les tests utilisent `captureOnCommitCallbacks(execute=True)`.
- `test_follows_attach_price_change_deactivate_and_delete` : texte exact après chaque étape.
- `test_stock_only_save_does_not_recompute` : `save(update_fields=["stock_available"])` → 0 rappel de recalcul.
- `test_shared_product_does_not_rewrite_ended_sale`.
- `test_refresh_failure_does_not_break_product_save` : recalcul simulé en erreur → produit enregistré.
- `test_quick_publish_bulk_update_refreshes` : appel API réel → description à jour.
- `test_edit_manual_text_stops_following` : texte modifié → `description_auto` faux, ajout suivant sans effet.
- `test_edit_unchanged_stale_text_keeps_auto` : POST égal à `description_initial` mais différent de la base.
- `test_edit_emptied_returns_to_auto`.
- `test_admin_description_change_stops_following`.

Vérif : `pytest --ds=config.settings.test flash_sales/ products/ orders/`

## T6. Formulaire assisté

Fichiers : `forms_assisted.py`, `tests_assisted_view.py`.
Signature : `class AssistedSaleForm(FlashSaleForm)` avec `when = ChoiceField(SLOTS)` ;
`__init__(self, *args, seller, source_sale: FlashSale | None = None, **kwargs)`. Le `start_time` est posé dans
une copie des données avant validation ; durée « 60 » si absente ; titre vide → première proposition.
- `test_slot_sets_start_and_end` : fin = début + 60 min.
- `test_missing_when` : erreur « Choisis quand vendre. ».
- `test_past_ce_soir` : message exact de la spec.
- `test_autre_requires_start_time`.
- `test_title_limit_32` : 33 refusé ; titre long inchangé de `source_sale` accepté.
- `test_rules_still_apply` : 4e vente du jour, chevauchement et 121 min refusés avec les messages de `rules.py`.

Vérif : `pytest --ds=config.settings.test flash_sales/tests_assisted_view.py`

## T7. Vue et interrupteur

Fichiers : `views.py`, `config/settings/base.py`, `tests_assisted_view.py`, gabarit minimal.
`settings.HAYAFLASH_ASSISTED_SALE = _env_bool("HAYAFLASH_ASSISTED_SALE", default="false")`, lu par
`getattr(settings, "HAYAFLASH_ASSISTED_SALE", False)` (`test.py` a ses propres réglages).
- `test_switch_off_renders_current_screen` : gabarit `flash_sales/create.html`, `description_auto` faux.
- `test_publish_redirects_to_add_product` : `products:create` de la vente créée, message exact.
- `test_empty_description_is_auto_typed_is_manual`.
- `test_category_and_zone_prefilled` ; `test_emptied_zone_stays_empty`.
- `test_quota_reached_still_shows_paywall` ; suspension : `accounts/tests_suspension_readonly.py` reste vert.

Vérif : `pytest --ds=config.settings.test flash_sales/ accounts/tests_suspension_readonly.py`

## T8. Écran mobile

Fichiers : `create_assisted.html`, `hf-sale-assist.js`, `hf-sale-assist.css`, `tests_assisted_view.py`.
JS : `function assistedSale()` (données lues dans `{{ assist_data|json_script:"hf-assist-data" }}` : propositions
par créneau) : un changement de créneau ne remplace le titre que s'il n'a pas été saisi. Audio : `audioRec` de
`hf-seller.js`. Sans JS, le formulaire reste envoyable (boutons radio natifs).
- `test_screen_order` : « Refaire » (si vente passée), « Quand ? », titre, « Plus d'options », « Publier ».
- `test_no_when_preselected` ; `test_ce_soir_disabled_after_1855`.
- `test_options_opened_when_error_inside`.
- `test_no_inline_script` puis `core/tests_csp.py`.
- `test_classes_exist_in_stylesheets` : chaque classe du gabarit figure dans la feuille Tailwind,
  `hf-sale-assist.css` ou `_hf_form_styles.html`.
- `test_csrf_enforced_post_succeeds` : `Client(enforce_csrf_checks=True)`.

Vérif : `pytest --ds=config.settings.test flash_sales/ core/tests_csp.py` ; contrôle manuel à 375 px
(serveur de dev avec `HAYAFLASH_ASSISTED_SALE=true`), captures dans le journal.

## T9. Refaire ma dernière vente

Fichiers : `services/crud.py`, `views.py`, `forms_assisted.py`, `create_assisted.html`, `tests_assisted_view.py`.
Signature : `clone_flash_sale(*, sale, seller, start_time=None, end_time=None, overrides: dict | None = None)`.
Sans ces arguments : comportement actuel. Avec : mêmes règles, début passé refusé, teasers repris,
`description_auto` repris. Source recalculée côté serveur (`last_sale`), jamais un identifiant posté.
- `test_clone_default_unchanged` : J+1, 2 h, « Copie de … ».
- `test_redo_copies_everything_but_date` : champs de la spec § 3.2, liens produits et prix promo ; 0 commande.
- `test_redo_replaces_proposed_title_keeps_typed_title`.
- `test_redo_auto_description_recomputed`.
- `test_redo_applies_quota_daily_limit_and_overlap`.
- `test_redo_only_own_shop` ; `test_redo_redirects_to_detail`.

Vérif : `pytest --ds=config.settings.test flash_sales/`

## T10. Fin de lot

- `ruff check . --select E,F,W --ignore E501`
- `python manage.py check --settings=config.settings.test`
- Une suite complète : `pytest --ds=config.settings.test` (sans `DISTRIB_ENABLED` dans l'environnement).
- Journal : décisions, phrases livrées (renvoi à la spec), retour arrière (spec § 3.4), texte proposé pour
  `CLAUDE.md`, variable `HAYAFLASH_ASSISTED_SALE` à ajouter par le mainteneur à l'exemple d'environnement.

## T3 bis. Plages du marché (ajout du 26/12, spec § 6 ; remplace les créneaux 12 h / 19 h de T2, T3 et T8)

À faire avant T3. Fichiers : `flash_sales/models.py`, `flash_sales/admin.py`, `flash_sales/services/market_windows.py`
(nouveau), `flash_sales/services/rules.py`, `flash_sales/services/crud.py`, `config/settings/base.py`,
migration de schéma `flash_sales` (numéro suivant celui de T4), `flash_sales/tests_market_windows.py` (nouveau).

Signatures : `MarketWindow(start_time, end_time, is_active)` ;
`active_windows() -> list[tuple[time, time]]` (valeurs de départ si table vide) ;
`fits_market(start: datetime, end: datetime) -> bool` ;
`next_window_starts(now: datetime, count: int = 3) -> list[datetime]` ;
`check_market_window(start_time, end_time) -> None` (lève `SaleRuleError`, inactif si interrupteur coupé).
`enforce_creation_rules(..., market=True)` : `enforce_opening_rules` passe `market=False` ; la modification et
l'admin passent `market=False` si début et fin sont inchangés.

Tests :
- `test_switch_off_accepts_any_time`.
- `test_defaults_when_table_empty` : 9 h–10 h et 23 h–00 h acceptés ; 12 h 30, 16 h 30, 00 h 30 refusés.
- `test_sale_must_fit_entirely` : 11 h 30–12 h accepté, 11 h 30–12 h 30 refusé.
- `test_admin_windows_replace_defaults` ; `test_inactive_window_ignored`.
- `test_scheduled_sale_outside_windows_still_opens`.
- `test_edit_title_of_old_sale_accepted_edit_time_refused`.
- `test_next_window_starts_order_and_skips_past`.
- `test_rule_applies_to_vendor_form_assist_and_admin`.

Vérif : `pytest --ds=config.settings.test flash_sales/ assist/`
