# Lot A — Plan d'exécution TDD

Spec : `LOT_A_SPEC.md`. **Ne rien coder avant la réponse aux questions du §6.**
Worktree `C:\projets\hf-commission`, branche `task/commission-maison-note`, base `origin/integration/spec06-fil` (après `git fetch`). Ni push ni fusion.

## Fichiers touchés (liste complète)

Dans `distrib/` :
- `distrib/models.py`, `distrib/migrations/0002_commission_petit_minimum.py` (nouveau)
- `distrib/services/commission.py`, `distrib/services/settlement.py`
- `distrib/forms.py`, `distrib/admin.py`, `distrib/views_orders.py`, `distrib/views_money.py`
- `distrib/management/commands/lister_commission_lot_a.py` (nouveau)
- `distrib/tests_commission_lot_a.py`, `distrib/tests_client_note.py` (nouveaux)
- `distrib/README.md`, `distrib/STAGING_CHECKLIST.md`

Hors `distrib/` :
- `config/settings/base.py`, `config/settings/test.py` (deux interrupteurs)
- `templates/distrib/_orders_live.html`, `templates/distrib/statements.html`
- `docs/releases/reports/pending/JOURNAL_LOT_A.md` (nouveau)

Réservés au pilote (texte proposé dans le journal) : `CLAUDE.md`, `docs/EXECUTION_V2.md`, `docs/ROADMAP_V2_V3.md`, `SPEC_03`, `SPEC_06`.
Non touchés : `receipts.py` (passe par `_mark_paid`), `ceilings.py`, `orders/`, `products/`, `delivery/`, `accounts/`, CGU, Docker, dépendances, CSS Tailwind.

## Conflits possibles

| Lot | Fichiers | Risque et parade |
|---|---|---|
| B (vente assistée) | `config/settings/base.py`, `test.py` si B ajoute un réglage | Faible : ajouter à côté du bloc Distrib. Rien dans `flash_sales/`. |
| C (variantes) | `distrib/models.py`, `distrib/migrations/` (numéro 0002), `forms.py`, `admin.py`, `views_orders.py`, `_orders_live.html`, `settings`, `README.md` | Fort : C part après la fusion de A ; sa migration devient 0003 ; il ajoute taille/couleur sous la ligne « note ». |
| D (écrans simples) | `settings` (numéro de l'équipe) ; D4 touche l'import revendeur (`views_stock.py`, non touché par A) | Faible : D part après A. D3 vise les commandes vendeuse, pas celles du grossiste. |

## Tâches (dans l'ordre ; un commit par tâche)

Commande de test : `pytest --ds=config.settings.test <fichier> -q`.
Base des tests : `distrib.tests_money.MoneyBase` ; boutique maison = `self.seller.is_house_shop = True; save()`.

### T1 — Interrupteurs
- Fichiers : `config/settings/base.py`, `config/settings/test.py`, `distrib/tests_commission_lot_a.py`.
- Réglages : `DISTRIB_COMMISSION_V2_ENABLED: bool`, `DISTRIB_CLIENT_NOTE_ENABLED: bool` (`_env_bool`, `"false"` ; `False` en test).
- Test `test_switches_are_off_by_default` : les deux réglages valent `False`.

### T2 — Champs et migration
- Fichiers : `distrib/models.py`, `distrib/migrations/0002_commission_petit_minimum.py`.
- Signature : `Distributor.commission_small_threshold = _fcfa(default=3000, db_default=3000)` ; `commission_min_small = _fcfa(default=100, db_default=100)` ; libellé et aide de `pilot_until` neutres (« Commission offerte jusqu'au », « Vide = aucune période offerte. »).
- Test `test_new_distributor_has_small_threshold_defaults` : valeurs 3000 et 100 ; `pilot_until is None`.
- Vérifier : `python manage.py makemigrations distrib --check --dry-run --settings=config.settings.test` ; `python manage.py sqlmigrate distrib 0002 --settings=config.settings.test` (ajouts seulement).

### T3 — Barème et boutique maison
- Fichiers : `distrib/services/commission.py`, `distrib/services/settlement.py` (`_mark_paid` seul).
- Signatures : `commission_for(distributor, sale_amount, on_date: date, *, house_shop: bool = False) -> tuple[Decimal, bool]` ; `is_house_line(line: DistribSettlement) -> bool` (lit `imported_product.product.owner`). Les deux règles sont sous `DISTRIB_COMMISSION_V2_ENABLED`. Pas de `select_related` ajouté aux requêtes `select_for_update` (éviter de verrouiller produit et boutique).
- Tests (`override_settings` activé sauf mention) :
  - `test_below_threshold_uses_small_minimum` : 1 000 → 100.
  - `test_2999_and_3000` : 2 999 → 180 ; 3 000 → 250.
  - `test_maximum_1500_unchanged` : 40 000 → 1 500.
  - `test_threshold_and_small_minimum_are_per_distributor` : seuil 5000, petit 150, vente 4 000 → 240 ; vente 1 000 → 150.
  - `test_house_shop_is_zero_and_not_billable_on_every_path` : sous-tests grossiste, automatique (`auto_confirm_due`), cliente (`receipts`), correction staff → `(0, False)`, statut `paid_confirmed`, encours 0.
  - `test_reseller_2999_and_3000_end_to_end` : `confirmed(..., promo=2999)` → 180 facturable ; `promo=3000` → 250.
  - `test_recorded_pilot_until_is_still_honoured` : date future → montant 288, non facturable, encours 0 ; date passée → facturable.
  - `test_switch_off_keeps_current_rule` : 1 000 → 250 ; boutique maison 4 800 → 288 facturable.
  - `test_existing_settled_lines_are_not_recalculated` : ligne confirmée coupé, puis activé + `reconcile()` + `auto_confirm_due()` → 288 inchangé.
- Vérifier : `pytest --ds=config.settings.test distrib/tests_commission_lot_a.py distrib/tests_money.py distrib/tests_settlement.py distrib/tests_receipts.py -q`.

### T4 — Plafonds et relevés inchangés
- Fichiers : tests seuls.
  - `test_ceilings_ignore_house_lines_only` : plafond 500, 3 ventes maison → encours 0, `commission_level == "ok"` ; 2 ventes d'un 2e revendeur → `"blocked"`.
  - `test_blocked_commission_still_blocks_house_shop` : `allocation_block_reason(d, invite_maison) == COMMISSION_BLOCK_MESSAGE` (documente l'existant).
  - `test_statement_amount_unchanged_for_house_shop` : `close_weekly_statements` → `amount` = somme des marges (1 800 par vente à 4 800).

### T5 — Fin de l'essai par défaut
- Fichier : `distrib/forms.py` (`DistributorCreateForm.__init__`).
- Activé : `initial = None`, libellé « Commission offerte jusqu'au (période déjà promise) », aide « Vide = commission due dès la première vente. ». Coupé : inchangé.
  - `test_pilot_until_empty_by_default` : `initial is None`, aide sans le mot « essai » ; POST sans date → `pilot_until is None`.
  - `test_pilot_until_keeps_60_days_when_off` : `initial == localdate() + 60 j`.
  - `test_entered_date_is_saved` : la date saisie est enregistrée.
- Vérifier aussi `distrib/tests_p2.py`.

### T6 — Écrans
- Fichiers : `views_orders.py` (`_orders_context` : `select_related` + `"imported_product__product__owner"`, `row["house_shop"]`, `commission_v2`), `views_money.py` (`statements_list` : `commission_v2`, `promise_until`), `_orders_live.html`, `statements.html`.
- Règle d'affichage : spec §2.4-2.5 ; coupé = gabarit actuel.
  - `test_house_shop_card_says_no_commission` : contient « Aucune commission », pas « période d'essai » (page et fragment).
  - `test_legacy_billed_house_line_still_shows_amount` : contient « commission 288 FCFA ».
  - `test_promised_period_still_labelled` : « Commission offerte (période d'essai) ».
  - `test_statements_hides_expired_promise` : date passée absente ; date future affichée.
  - `test_home_and_pilotage_outstanding_exclude_house` : encours 0 sur `/distrib/`, `/distrib/releves/`, `/distrib/pilotage/`.

### T7 — Admin
- Fichier : `distrib/admin.py`.
- Signatures : `class DistribSettlementAdminForm(forms.ModelForm)` avec `clean()` ; `DistribSettlementAdmin.house_shop(obj) -> bool` ; `list_select_related` ; champs de seuil dans le bloc « Commission ».
  - `test_admin_refuses_new_commission_on_house_line` : formulaire invalide avec montant 250.
  - `test_admin_allows_editing_legacy_house_line` : montant inchangé 288 → valide.
  - `test_admin_lists_house_column_and_threshold_fields` : pages admin 200, libellés présents.

### T8 — Note de la cliente
- Fichiers : `views_orders.py` (`row["note"]`), `_orders_live.html` (sous l'adresse), `distrib/tests_client_note.py` (base `SettlementBase`).
  - `test_note_shown_to_owner` : « Note de la cliente : » + texte, page et fragment.
  - `test_note_absent_when_empty_or_blank` : libellé absent.
  - `test_note_is_escaped` : `<script>` rendu `&lt;script&gt;`.
  - `test_note_invisible_to_other_distributor` : absente pour le 2e grossiste.
  - `test_note_hidden_when_switch_off`.
  - `test_receipt_code_still_absent` : code et jeton absents.
  - `test_no_extra_query_per_line` : avec 3 lignes, aucune requête séparée `FROM "delivery_delivery"` ni `FROM "accounts_sellerprofile"` par ligne (`CaptureQueriesContext`, comparaison 1 ligne / 3 lignes).

### T9 — Inventaire (lecture seule)
- Fichier : `distrib/management/commands/lister_commission_lot_a.py`.
- Signatures : `pilot_dates() -> list[dict]` ; `concerned_settled_lines() -> list[dict]` ; `Command.handle(*args, **options) -> None`. Critères : spec §5. Fonctionne interrupteur coupé.
  - `test_lists_recorded_pilot_dates` : id, date, « en cours »/« passée » ; grossiste sans date absent.
  - `test_lists_house_and_small_sale_lines` : ligne maison et ligne 1 000 F à 250 listées ; ligne 4 800 F absente.
  - `test_command_writes_nothing_and_prints_no_phone` : montants inchangés, sortie sans « +223 ».

### T10 — Documentation et clôture
- `distrib/README.md` (§ commission, réglages, interrupteurs, retour arrière, commande), `STAGING_CHECKLIST.md` (l.27, 63-64).
- `JOURNAL_LOT_A.md` : texte proposé pour SPEC_03 (avenant daté), SPEC_06 (R-M5), EXECUTION_V2, ROADMAP, CLAUDE.md, avec le tableau ; signalements (spec §1.5, §7) ; procédure d'activation et de retour arrière.
- Vérifications finales (superpowers:verification-before-completion) :
  - `ruff check . --select E,F,W --ignore E501`
  - `python manage.py check --settings=config.settings.test`
  - `pytest --ds=config.settings.test -q` (une seule suite complète, **sans** `DISTRIB_ENABLED` dans l'environnement)
  - `git diff --stat origin/integration/spec06-fil` : uniquement les fichiers listés ci-dessus.
- Fin de branche : la garder. Compte rendu au pilote avec la liste des textes affichés.
