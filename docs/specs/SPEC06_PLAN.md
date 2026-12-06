# SPEC_06 phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (exécution en ligne). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Confirmation de commande par la cliente (F1), boutiques maison (F2), numéro de paiement distinct et changement de numéro (F3).

**Architecture:** Un axe de confirmation ajouté sur `Order`, indépendant de `OrderStatus`, porté par un service dans `orders/` et des vues publiques `/c/<jeton>/`. Un service unique détermine le numéro de paiement. Les gardes « boutique maison » sont dans les points d'envoi et d'affichage existants.

**Tech Stack:** Django 5.2, DRF, Celery beat, HTMX, Alpine.js (aucun script inline).

**Spec:** `docs/specs/SPEC_06_CONFIRMATION_CLIENTE_NUMEROS.md` ; audits : `docs/releases/reports/pending/AUDIT_SPEC06.md`.

## État actuel

- Phase 1 terminée (tâches 1 à 6). Tests voisins : 1914 réussis, 1 échec intermittent hors chantier (voir journal).
- Branche gardée : aucun push, aucun merge, aucun déploiement.
- Reste : point réservé F3.2 (mainteneur), phase 2 (tiroir de `/f/<slug>/`), contrôles sur staging.

## Global Constraints

- Drapeaux faux par défaut : `CLIENT_CONFIRMATION_ENABLED`, `CLIENT_CONFIRMATION_AUTO_CANCEL`. Drapeau faux : aucun changement visible côté cliente et vendeuse (y compris l'interface du numéro de paiement).
- Migrations additives (`orders/0008`, `accounts/0010`), `db_default` sur les colonnes non nulles (retour à l'image précédente possible), aucun `RunPython`.
- D1 pas de `UnhonoredOrder` ; D2 délai 120 min réglable dans l'admin ; D3 numéro figé ; D4 pas d'annulation automatique ; D5 numéros fictifs (A1 concluant).
- Une commande n'échoue jamais à cause de ces fonctions. `distrib` n'écrit jamais dans `orders/`.
- Interdits : `templates/analytics/flash_sale_public.html`, `templates/analytics/seller_public.html`, `analytics/urls.py`, `analytics/views.py`, `analytics/services/public_pages.py`, `CLAUDE.md`, `JOURNAL_SPEC06_FIL.md`.
- Rien sous le bouton Commander (point réservé au mainteneur).
- Textes en français accentué, FCFA entiers, CSP sans script inline, aucun envoi automatique.

## Review Focus

- Confirmation après échéance, commande encore ouverte : acceptée.
- Annulation par la cliente après sa propre confirmation, double clic, commande déjà annulée ou expédiée : aucun double retour de stock, message clair.
- Numéro de cliente saisi sans indicatif (`70 00 00 01`) : le lien WhatsApp reçoit `22370000001`.
- Commande mêlant produit du grossiste et produit propre : aucun numéro de paiement affiché plutôt qu'un mauvais.
- Réglage de délai illisible ou absent : 120 minutes, la commande passe.

---

### Task 1: Modèles, drapeaux, numéro de paiement, snapshot (commit 3124745)

**Files:** Create `accounts/services/house_shops.py`, `accounts/services/payment_number.py`, `orders/services/client_confirmation.py`, migrations ; Modify `accounts/models.py`, `orders/models.py`, `orders/services/create_order.py`, `config/settings/base.py`, `config/settings/test.py`, `.env.example` ; Test `accounts/tests_payment_number.py`, `orders/tests_client_confirmation.py`.

**Interfaces (Produces):**
- `payment_number_for(seller, product_ids=()) -> PaymentNumber(phone: str, source: str)` ; sources `distributor`, `payment_phone`, `login`, `""`.
- `HOUSE_PHONE_PREFIX = "+2230100"` (plage `+223 01 00 00 00` à `+223 01 00 99 99`), `is_reserved_house_phone(phone) -> bool`, `is_house_destination(phone) -> bool`.
- `Order.client_confirmation` (`""`, `awaiting`, `confirmed`, `declined`, `expired`), `client_confirmation_token`, `client_confirmed_at`, `client_confirmation_deadline`, `payment_phone_snapshot` ; `ClientConfirmationSettings(delay_minutes=120)`.
- `confirmation_enabled()`, `confirmation_delay() -> timedelta`, `prepare_new_order(order, product_ids)` (ne lève jamais).

- [x] Tests : trois cas du numéro de paiement, grossiste sans numéro sans repli, maison sans numéro de connexion, commande mixte vide ; jeton et échéance à la commande ; drapeau faux sans jeton ; snapshot figé après changement ; délai réglé ou illisible ; panne du calcul sans échec de commande ; plage fictive acceptée par `validate_international` et `phone_validator`.
- [x] Échec constaté, implémentation, succès, commit.

### Task 2: Page publique, confirmation, annulation, échéance (commit c5b8f19)

**Files:** Create `orders/public_urls.py`, `orders/public_views.py`, `templates/orders/confirmation.html` ; Modify `config/urls.py`, `delivery/services/delivery.py` (extraction `cancel_open_order`), `orders/tasks.py`, `orders/api.py`, `orders/services/client_order.py`, `templates/orders/client_order.html`, `accounts/middleware.py`, `core/context_processors.py`, `core/services/rate_limit.py`, `core/logging_mask.py`, `infra/nginx/prod.conf`, `infra/nginx/hestia_masque_jeton.conf`, `config/settings/base.py` ; Test `orders/tests_confirmation_page.py`.

**Interfaces (Produces):** routes `order_confirmation`, `order_confirmation_confirm`, `order_confirmation_decline` (`/c/<token>/…`) ; `confirm_by_client(order_id)`, `decline_by_client(order_id)` (lève `ValidationError` si plus annulable), `expire_client_confirmations(now=None) -> int` ; `confirmation_url` dans la réponse de `POST /api/v1/orders/` quand le drapeau est vrai.

- [x] Tests : 404 drapeau faux ; page sans nom, téléphone, adresse ; noindex, `no-store`, avertissement ; confirmer ; annuler avec stock rendu une seule fois ; livraison commencée refusée ; aucun `UnhonoredOrder` ; POST sans CSRF refusé ; boutique suspendue ; limite de débit ; échéance sans puis avec annulation ; réponse API et `/order/` selon le drapeau ; masquage du jeton dans les journaux.
- [x] Échec, implémentation, succès, commit.

### Task 3: Tableau de bord vendeuse et écran grossiste (commit da6b047)

**Files:** Modify `orders/services/dashboard.py`, `orders/views.py`, `templates/orders/dashboard.html`, `templates/orders/partials/order_row.html`, `notifications/services/whatsapp.py`, `distrib/views_orders.py`, `templates/distrib/_orders_live.html` ; Test `orders/tests_confirmation_dashboard.py`.

**Interfaces (Produces):** `build_confirmation_request_message(order, url) -> str`, `international_digits(phone) -> str` ; ligne de tableau de bord `row["confirmation"] = {"label", "tone", "send_url", "by_distributor"}` ou `None`.

- [x] Tests : badges ; filtre `?relance=1` conservé par le fragment HTMX ; bouton absent drapeau faux ; commande Distrib : pas de bouton vendeuse, bouton grossiste, message avec le numéro du grossiste et sans celui de la revendeuse.
- [x] Implémentation, succès, commit (tests écrits avant le code ; échec préalable non constaté).

### Task 4: Boutiques maison (F2) (commit e68057d)

**Files:** Modify `accounts/admin.py`, `notifications/services/sms.py`, `notifications/services/dispatcher.py`, `accounts/services/sms.py`, `assist/views.py`, `analytics/services/monthly_report.py`, `core/views.py`, `templates/core/platform_admin*.html`, `subscriptions/services/payment.py`, `accounts/views.py`, `templates/accounts/settings.html` ; Create `core/services/shop_stats.py` ; Test `accounts/tests_house_shops.py`.

- [x] Tests : `is_house_shop` non modifiable par la vendeuse, visible et filtrable dans l'admin ; aucun envoi (SMS activés, passerelle simulée) ; aucun lien `wa.me` ; paiement Orange refusé ; mot de passe géré par l'équipe ; invitation Distrib puis inscription sur un numéro fictif ; statistiques séparées ; nouvelles inscriptions.
- [x] Implémentation, succès, commit (tests écrits avant le code ; échec préalable non constaté).

### Task 5: Numéro de paiement et numéro de connexion (F3.3, F3.4) (commit e68057d)

**Files:** Create `accounts/services/login_phone.py`, `templates/accounts/payment_phone.html`, `templates/accounts/_payment_phone_link.html`, `templates/admin/accounts/user/change_phone_form.html` ; Modify `accounts/forms.py`, `accounts/views.py`, `accounts/seller_urls.py`, `accounts/admin.py`, `core/views.py`, `templates/accounts/register.html`, `settings.html`, `profile.html` ; Test `accounts/tests_payment_phone_ui.py`, `accounts/tests_login_phone.py`.

**Interfaces (Produces):** `set_payment_phone(seller, phone, *, actor, request=None) -> bool`, `mask_phone(phone) -> str`, `change_login_phone(user, new_phone, *, actor, reason, ip=None) -> list[str]` (avertissements) ; route `seller_payment_phone` (`/seller/numero-paiement/`).

- [x] Tests : drapeau faux (404, aucune case) ; texte exact ; refus sans mot de passe ; `AuditLog` masqué ; boutique suspendue refusée ; case à l'inscription ; changement par l'admin sans perte d'historique, refus non-staff, doublon, invitations en attente signalées.
- [x] Implémentation, succès, commit (tests écrits avant le code ; échec préalable non constaté).

### Task 6: Vérification et documents (commit e68057d + commit de vérification)

- [x] Plage fictive notée dans SPEC_06 § F2.3 ; journal `docs/releases/reports/pending/JOURNAL_SPEC06.md`.
- [x] Tests voisins, `makemigrations --check --dry-run`, `ruff check . --select E,F,W --ignore E501`, arbre propre, commit.
