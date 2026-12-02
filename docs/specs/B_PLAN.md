# Phase B — Socle commercial : plan d'exécution

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans, **en ligne, sans sous-agents** (méthode fixée par le brief), avec superpowers:test-driven-development et superpowers:verification-before-completion. Cases `- [ ]` pour le suivi.

**Goal:** Lecture seule pour une boutique suspendue, plan BUSINESS verrouillé, collecte F12, ligne APDP.

**Architecture:** Un middleware ferme par défaut toutes les écritures d'une boutique suspendue ; les vues de lecture acceptent la suspendue et retirent les boutons. BUSINESS est verrouillé par une constante lue par le contrôle central. F12 écrit dans un modèle séparé, hors de `create_order`.

**Tech Stack:** Django 5.2, DRF 3.16, HTMX, Alpine, pytest-django. SQLite en local.

**Spec:** `docs/specs/B_SPEC.md` (à lire en entier ; les textes à l'écran s'y copient mot pour mot).

## Global Constraints

- Travail dans `C:\projets\hf-phase-b`, branche `task/b-socle-commercial`. Python : `C:\projets\hayaflash\.venv\Scripts\python.exe` (noté `$PY`).
- **Jamais de push, merge, déploiement, ni action staging / prod / VPS.** À la fin : garder la branche.
- Commits atomiques, `git add` fichier par fichier, avec la ligne `Co-Authored-By` de la session.
- Aucun changement visible pour FREE, MEDIUM, PRO. FCFA entiers. Aucun message sortant automatique. CGU et `templates/core/legal/` intouchés.
- Aucun `<script>` inline ni attribut `on*=` ; jamais `{% include ... only %}` sur un fragment contenant `{% csrf_token %}`.
- Aucun test supprimé ni affaibli (règle d). `subscriptions/tests_plan_features.py` doit passer **sans modification**.
- Règles d'arrêt a–g de `docs/EXECUTION_V2.md` : s'arrêter et demander. La migration `0012` est couverte seulement si le feu vert la nomme.
- Lint : `ruff check . --select E,F,W --ignore E501`. Tests ciblés pendant le travail, **une seule** suite complète (tâche 8). Sans variable `DISTRIB_ENABLED`.
- Commande de test ciblé : `& $PY -m pytest --ds=config.settings.test <fichiers> -q`

## Review Focus

1. Suspendue qui garde un onglet ouvert : les fragments HTMX continuent de répondre 200 sans bouton, et un clic ancien reçoit 403 avec le message lisible (tâches 1 et 2).
2. Suspendue qui commande comme cliente chez une autre boutique, en étant connectée : la commande passe (tâche 1).
3. Autre vendeuse : la lecture seule n'ouvre aucune donnée d'autrui (export, fragments) (tâche 2).
4. `PlanConfig` illisible ou ligne BUSINESS absente : BUSINESS reste inactif, FREE/MEDIUM/PRO gardent leurs secours (tâche 4).
5. `?s=` forgé (liste, nombre, très long) ou panne d'écriture F12 : la commande est créée, source `direct` ou aucune ligne (tâche 5).

---

### Task 1 : Refus des écritures d'une boutique suspendue

**Files:**
- Create: `accounts/middleware.py`, `templates/seller/shop_suspended.html`, `accounts/tests_suspension_readonly.py`
- Modify: `config/settings/base.py` (`MIDDLEWARE`, après `django_htmx.middleware.HtmxMiddleware`, avant `AxesMiddleware`)

**Interfaces — Produces:**
- `accounts.middleware.SuspendedShopReadOnlyMiddleware` (logique dans `process_view`, nom lu dans `request.resolver_match.view_name`)
- `accounts.middleware.SUSPENDED_WRITE_MESSAGE: str` (texte du spec § 4.2)
- `accounts.middleware.WRITE_ALLOWED_VIEWS: frozenset[str]` et `WRITE_ALLOWED_NAMESPACES = frozenset({"distrib"})` (exemptions du spec § 4.2)

- [ ] **Step 1 : tests rouges.** Classe `SuspendedFixture(DeliveryTestFixture)` (de `delivery.tests`) : une commande passée par `POST /api/v1/orders/` **avant** `suspend_shop(self.seller, actor=None, reason="Test")`, puis `self.client.force_login(self.seller_user)`. `cache.clear()` en `setUp`.

`SuspendedWritesRefusedTests` :

```python
def _writes(self):
    o, d, s, p = self.order.pk, self.delivery.pk, self.sale.pk, self.product.pk
    delivery_url = reverse("orders:seller_delivery_action", args=[d])
    api = {"flash_sale_pk": s}
    yield "confirmer commande", "post", reverse("orders:seller_order_advance_status", args=[o]), {}
    yield "annuler commande", "post", reverse("orders:seller_order_cancel", args=[o]), {}
    yield "débloquer numéro", "post", reverse("orders:seller_unblock_phone", args=[o]), {}
    yield "confirmer en lot", "post", reverse("orders:bulk_confirm_orders"), {"order_ids": [o]}
    yield "livrer en lot", "post", reverse("orders:bulk_mark_delivered"), {}
    for action in ("confirm", "start_delivery", "mark_delivered", "mark_failed"):
        yield f"livraison {action}", "post", delivery_url, {"action": action, "assigned_to": "Ali", "cod_collected": "true"}
    yield "API livraison", "patch", reverse("api-v1-delivery-advance", args=[d]), {"action": "mark_failed"}
    yield "créer vente", "post", reverse("flash_sales:create"), {}
    for name in ("edit", "open", "close", "cancel", "clone", "interests_reset"):
        yield f"vente {name}", "post", reverse(f"flash_sales:{name}", args=[s]), {}
    yield "inscrite contactée", "post", reverse("flash_sales:interest_contacted"), {}
    yield "créer produit", "post", reverse("products:create", args=[s]), {}
    yield "modifier produit", "post", reverse("products:edit", args=[s, p]), {}
    for name in ("bulk-update", "duplicate-from", "bulk-upload-images", "assign-image", "archive-product", "delete-product"):
        yield f"API produits {name}", "post", reverse(f"flashsaleproduct-{name}", kwargs=api), {}
    yield "profil", "post", reverse("seller_profile"), {"business_name": "Autre nom"}
    yield "paiement abonnement", "post", reverse("subscriptions:checkout", args=["pro"]), {"phone": "70000000"}

def test_every_write_is_refused_and_changes_nothing(self):
    before = self._snapshot()
    for label, method, url, data in self._writes():
        with self.subTest(action=label):
            resp = getattr(self.client, method)(url, data, **({"content_type": "application/json"} if method == "patch" else {}))
            self.assertEqual(resp.status_code, 403)
            self.assertIn("consultation seule", resp.content.decode())
            self.assertEqual(self._snapshot(), before)
```

`_snapshot()` rend un tuple : `values_list` triés de `Order(pk,status)`, `Delivery(pk,status,assigned_to,cod_collected)`, `FlashSale(pk,title,status,start_time,end_time)`, `Product(pk,name,price,stock_available,is_active)`, `SellerProfile(pk,business_name)`, et les `count()` de `SubscriptionPayment`, `SaleInterest`, `FlashSaleProduct`.

Autres tests du même fichier :
- `test_refusal_shapes` : sur « annuler commande », avec `HTTP_HX_REQUEST="true"`, corps égal à `SUSPENDED_WRITE_MESSAGE` ; sur l'API livraison, `resp.json() == {"detail": SUSPENDED_WRITE_MESSAGE}` ; sans HTMX, gabarit `seller/shop_suspended.html` utilisé.
- `test_suspended_seller_can_still_order_as_buyer` : une seconde vente en cours d'une autre boutique, `POST /api/v1/orders/` en étant connectée → 201.
- `test_password_change_and_logout_allowed` : `POST seller_settings` (`action=change_password`, champs valides lus dans `accounts.forms.ChangePasswordForm`) → 302 et mot de passe changé ; `POST logout` → pas 403.
- `test_active_shop_and_staff_untouched` : après `reactivate_shop`, « annuler commande » n'est plus 403 ; un utilisateur staff avec boutique suspendue n'est pas filtré.
- `test_distrib_role_not_blocked` : `POST distrib:reseller_import` d'une suspendue ne répond jamais le message de suspension.
- `test_allowlist_names_exist` : chaque nom de `WRITE_ALLOWED_VIEWS` se résout avec `reverse` (dictionnaire d'arguments factices dans le test).
- `test_seller_writes_are_not_in_allowlist` : aucun nom produit par `_writes()` (via `resolve(url).view_name`) n'est dans la liste.

- [ ] **Step 2 :** lancer `accounts/tests_suspension_readonly.py`. Attendu : échec à l'import de `accounts.middleware`. Puis, avec le middleware vide, noter dans le journal quelles actions passent aujourd'hui (preuve de l'écart, dont l'API livraison).
- [ ] **Step 3 :** écrire le middleware. Ordre des sorties rapides : méthode sûre → anonyme → staff → nom en liste blanche → `get_seller_or_none(user)` absent ou actif. Réponses selon le spec § 4.2 (`request.path.startswith("/api/")`, `request.headers.get("HX-Request")`, sinon `render(..., status=403)`). Le gabarit étend `base.html` et affiche le message et un lien vers `orders:seller_dashboard`.
- [ ] **Step 4 :** relancer le fichier, plus `accounts/tests_suspension.py accounts/tests_suspension_admin.py analytics/tests_boutique_suspendue.py flash_sales/tests_suspension_opening.py delivery orders` → tout vert.
- [ ] **Step 5 :** commit `feat(suspension): ecritures refusees pour une boutique suspendue`.

---

### Task 2 : Consultation des commandes et livraisons

**Files:**
- Modify: `orders/views.py`, `delivery/views.py`, `orders/services/dashboard.py`, `delivery/services/seller_dashboard.py`, `templates/orders/partials/order_row.html`
- Test: `accounts/tests_suspension_readonly.py`

**Interfaces — Produces:**
- `_has_shop(user) -> bool` dans `orders/views.py` et `delivery/views.py` (boutique, active ou non), à côté de `_require_seller` **inchangé**
- `orders.services.dashboard.as_read_only_order_row(row: dict) -> dict` : copie avec `can_confirm=False`, `can_cancel=False`, `read_only=True`
- `delivery.services.seller_dashboard.as_read_only_delivery_row(row: dict) -> dict` : copie avec `can_confirm`, `can_start_delivery`, `can_mark_delivered`, `can_mark_failed`, `can_cancel_order`, `awaiting_confirmation` à `False`

- [ ] **Step 1 : tests rouges**, classe `SuspendedReadAccessTests(SuspendedFixture)`. Préparer une seconde commande confirmée avant suspension, pour que les boutons de livraison existent chez une active.
  - `test_pages_and_partials_are_readable` (sous-test par route du spec § 4.1) : statut 200 ; dashboard, fragment commandes, fragment livraisons et CSV contiennent `Client X` ; le fragment livraisons exige `?flash_sale_id=`. Vider le cache entre deux fragments.
  - `test_no_action_button_in_read_only` : sur dashboard et ses deux fragments, deliveries et ses fragments, le HTML ne contient ni `advance-status/`, ni `/cancel/`, ni `unblock-phone/`, ni `name="action"`, ni `"action": "mark_`, ni « Fermer la vente ».
  - `test_active_shop_still_has_buttons` : mêmes pages après `reactivate_shop` → `advance-status/` présent.
  - `test_delivery_api_list_still_readable` : `GET /api/v1/delivery/?flash_sale_id=` → 200.
  - `test_foreign_data_stays_hidden` : avec une vente d'une autre boutique, export → 404 ; fragment livraisons → 403 ; le dashboard ne contient pas le nom de sa cliente.
- [ ] **Step 2 :** lancer → échec (302 / 403, boutons présents).
- [ ] **Step 3 :** dans les 7 vues de lecture (`seller_dashboard`, `seller_dashboard_kpi_partial`, `seller_dashboard_orders_partial`, `export_orders_csv`, `seller_deliveries_dashboard`, `seller_deliveries_summary_partial`, `seller_deliveries_list_partial`), remplacer `_require_seller` par `_has_shop`. Lecture seule = `not request.user.seller_profile.is_active` ; passer les lignes dans les deux fonctions ; mettre `actions_sale=None`. Dans `order_row.html`, masquer le bouton « Débloquer ce numéro » si `row.read_only` (le reste de l'encadré reste). `delivery_row.html` se pilote par les drapeaux, sans modification.
- [ ] **Step 4 :** tests du fichier + `orders delivery` → verts.
- [ ] **Step 5 :** commit `feat(suspension): consultation des commandes et livraisons en lecture seule`.

---

### Task 2 bis : Expiration 48 h suspendue

**Files:** Modify `orders/services/expiration.py` ; Test `orders/tests_expiration_suspension.py`.

**Interfaces — Consumes:** `suspend_shop`, `reactivate_shop`, `REACTIVATE_ACTION`. `expire_pending_orders(*, now=None) -> int` inchangée.

- [ ] Tests rouges : suspendue, commande de 49 h et de 500 h → 0 expirée, statut `pending`, stock inchangé ; suspension survenue entre la sélection et le verrou (patch de `_candidate_ids`) → 0 ; réactivée à l'instant → 0 ; 49 h après la réactivation → expirée une fois, stock rendu ; autre boutique active → expirée comme avant ; commande sans vente → expirée comme avant.
- [ ] Implémenter un filtre unique `_exclude_suspended_shops(qs, cutoff)` appliqué dans `_candidate_ids` et `_expire_one`.
- [ ] `orders distrib/tests_settlement.py` verts. Commit.

---

### Task 3 : Bandeau, accueil et texte admin (A2)

**Files:**
- Create: `templates/partials/_shop_suspended_banner.html`
- Modify: `core/context_processors.py`, `config/settings/base.py` (liste des context processors), `templates/base.html`, `templates/seller/home.html`, `templates/admin/accounts/sellerprofile/suspension_form.html`, `accounts/services/suspension.py` (docstring)
- Test: `accounts/tests_suspension_readonly.py`

**Interfaces — Produces:** `core.context_processors.shop_suspension(request) -> {"shop_suspended": bool}` ; faux si anonyme, sans boutique, requête HTMX, ou chemin dans `BUYER_PWA_PATH_PREFIXES`.

- [ ] **Step 1 : tests rouges**
  - `test_banner_on_seller_pages` : sur `seller_home`, les deux pages commandes / livraisons, `flash_sales:list`, `seller_profile`, `subscriptions:subscription` : contient `Boutique suspendue.` et `contact@hayaflash.com`.
  - `test_no_banner_for_active_shop_or_buyer_pages` : absent chez une active ; absent de `/ventes/` pour la suspendue ; absent d'un fragment avec `HTTP_HX_REQUEST`.
  - `test_home_hides_create_button` : `reverse("flash_sales:create")` absent de la zone principale de `seller_home` suspendu (vérifier avec le texte « Créer une vente flash » et « Créer ma première vente »).
  - `test_admin_confirmation_text` : GET de la page de confirmation de l'action `suspend_shops` (même POST que `accounts/tests_suspension.py::test_two_step_suspend_with_reason`) contient « en lecture seule ses commandes et ses livraisons », « Seul le changement de mot de passe reste possible », « restent en attente pendant la suspension » ; ne contient plus « les ventes et commandes existantes restent consultables ».
- [ ] **Step 2 :** lancer → échec.
- [ ] **Step 3 :** implémenter. Bandeau inclus dans `base.html` juste avant `<main>`, sans `only`, `role="status"`, classes Tailwind **déjà présentes** dans le CSS compilé (`bg-amber-50 border-amber-200 text-amber-900 text-sm px-4 py-3`). Textes : spec § 4.3 et § 4.4, mot pour mot.
- [ ] **Step 4 :** tests + `core` → verts (`core/tests_csp.py` compris).
- [ ] **Step 5 :** commit `feat(suspension): bandeau et texte admin conformes`.

---

### Task 4 : Plan BUSINESS verrouillé (A3)

**Files:**
- Create: `subscriptions/migrations/0011_plan_business_choices.py`, `subscriptions/migrations/0012_seed_plan_business.py`, `subscriptions/tests_business_locked.py`
- Modify: `subscriptions/models.py`, `subscriptions/services/plans.py`, `templates/subscriptions/subscription.html`, `templates/accounts/settings.html`

**Interfaces — Produces:**
- `Plan.BUSINESS = "business", "Business"`
- `plans.BUSINESS_OPEN: bool = False`
- `plans.PLAN_INHERITS: dict[str, str] = {Plan.BUSINESS: Plan.PRO}`
- `plan_has_feature` et `is_plan_active` : signatures inchangées, `BUSINESS_OPEN` lu **à chaque appel** (donc patchable)
- `DEFAULT_PRICES[Plan.BUSINESS] = 10000`, `DEFAULT_MONTHLY_LIMITS[Plan.BUSINESS] = None`, `DEFAULT_FEATURES[Plan.BUSINESS] = []`, `_default(BUSINESS).is_active is False`

- [ ] **Step 1 : tests rouges** (`cache.clear()` + `invalidate_plan_cache()` en `setUp` ; `force_active()` = `PlanConfig.objects.filter(plan="business").update(is_active=True)` puis invalidation, pour contourner `clean`).

`BusinessLockGuardTests` (le test de garde, message d'échec : « D6 n'est pas levée : voir SPEC_05 § 2.3 ») :
```python
self.assertIs(plans.BUSINESS_OPEN, False, D6_MESSAGE)
self.assertNotIn(Plan.BUSINESS, plans.PAID_PLANS, D6_MESSAGE)
self.force_active()
self.assertFalse(plans.is_plan_active("business"), D6_MESSAGE)
for feature in plans.PLAN_FEATURES:
    self.assertFalse(plans.plan_has_feature("business", feature), D6_MESSAGE)
self.assertNotIn("business", [o["plan"] for o in plans.plan_offers()], D6_MESSAGE)
```
Avec `force_active()` aussi :
  - `test_checkout_redirects` : GET et POST `subscriptions:checkout` `["business"]` → 302 vers `subscriptions:subscription`, `SubscriptionPayment.objects.count() == 0`.
  - `test_create_payment_refused` : `create_orange_payment(seller=..., plan="business", phone="70000000", request=RequestFactory().get("/"))` lève `ValueError` ; `initiate_payment` patché n'est pas appelé ; aucun paiement.
  - `test_not_shown_to_seller` : page abonnement et paramètres d'une FREE : ni « Business » ni « 10 000 » / « 10000 ».

`BusinessDefinitionTests` :
  - ligne migrée : `(price, monthly_sales_limit, duration_days, features, is_active) == (10000, None, 31, [], False)` ; les lignes free / medium / pro valent 0/3, 2000/10, 5000/None ;
  - ligne BUSINESS supprimée puis invalidation → prix 10000, `is_plan_active` faux ; `_load_from_db` levant une exception (patch) → idem, et PRO garde 5000 et actif ;
  - `PlanConfig.full_clean()` avec `is_active=True` → `ValidationError` dont le message contient `D6` ; avec faux → passe ;
  - `Subscription(seller=…, plan="business").full_clean()` → `ValidationError` contenant `D6` ;
  - `"business" not in dict(SellerPriceOverride._meta.get_field("plan").choices)`.

`BusinessOpenedRightsTests`, sous `patch.object(plans, "BUSINESS_OPEN", True)` (comportement préparé, SPEC_05 § 13) :
  - chaque droit de `business` égal à celui de `pro` ; un abonnement BUSINESS actif a `has_stats`, `has_advanced_stats`, `is_paid`, `is_pro` vrais ; expiré → tous faux.

`BusinessClosedSubscriptionTests` : un abonnement BUSINESS créé par l'ORM, verrou fermé : `has_stats`, `is_paid`, `is_pro` faux.

`SeedBusinessMigrationTests(TransactionTestCase)` avec `MigrationExecutor` (modèle : `partners/tests_migration_0004.py`) : retour à `0011` → pas de ligne business, les trois autres lignes inchangées (valeurs et `updated_at`) ; avance à `0012` → ligne créée, les trois autres toujours inchangées ; une ligne business préexistante n'est pas écrasée.

- [ ] **Step 2 :** lancer → échec.
- [ ] **Step 3 :** implémenter le spec § 5. Dans `plan_has_feature` : garder la `ValueError` sur droit inconnu, puis si `plan in PLAN_INHERITS` : `False` tant que verrouillé, sinon évaluer le plan hérité. `is_pro` → `plan_has_feature(self.current_plan, "advanced_stats")`. `0011` : `& $PY manage.py makemigrations subscriptions -n plan_business_choices --settings=config.settings.test`, puis **relire** (3 `AlterField` seulement). `0012` à la main, valeurs écrites en dur (comme `0008`). Vérifier que le numéro 0011 est libre dans les autres worktrees (sinon arrêt, règle b). Gabarits : `subscription.html` bloc « Vous êtes sur le plan Pro » → `{{ sub.plan_label }}`, lien « Renouveler » vers `sub.plan` ; `settings.html` « Plan Pro » → `Plan {{ sub.plan_label }}`.
- [ ] **Step 4 :** `subscriptions partners analytics flash_sales/tests.py` → verts, `tests_plan_features.py` **non modifié** (`git diff --exit-code subscriptions/tests_plan_features.py`) ; `makemigrations --check --dry-run`.
- [ ] **Step 5 :** commit `feat(plans): BUSINESS defini et verrouille (D6)`.

---

### Task 5 : F12, enregistrement de la source

**Files:**
- Create: `analytics/models/order_source.py`, `analytics/services/sale_source.py`, `analytics/migrations/0003_ordersource.py`, `analytics/tests_sale_source.py`
- Modify: `analytics/models/__init__.py`, `orders/services/client_order.py` (`submit_public_order_api`)

**Interfaces — Produces:**
- `SaleSource(models.TextChoices)` : `DIRECT="direct"`, `WHATSAPP="wa"`, `QR="qr"`, `MARKET="marche"`
- `OrderSource` : champs du spec § 7.2, `verbose_name="Source de commande"`
- `normalize_sale_source(raw: object) -> str` (seules les chaînes exactes `wa`, `qr`, `marche` ; tout le reste `direct`)
- `record_order_source(order, raw: object) -> None` (ne lève jamais ; `transaction.atomic()` + `get_or_create` ; `logger.exception` sans donnée de commande autre que son identifiant)
- `with_sale_source(url: str, source: str) -> str` (ajoute ou remplace `s`, garde les autres paramètres et le fragment)

- [ ] **Step 1 : tests rouges** (base `DeliveryTestFixture`, `cache.clear()`)
```python
for raw, expected in [("wa","wa"),("qr","qr"),("marche","marche"),(None,"direct"),("","direct"),
                      ("partenaire","direct"),("WA","direct"),(["wa"],"direct"),(3,"direct"),("w"*5000,"direct")]:
    self.assertEqual(normalize_sale_source(raw), expected)
self.assertEqual(with_sale_source("https://x/f/a/#p-3", "marche"), "https://x/f/a/?s=marche#p-3")
self.assertEqual(with_sale_source("/order/?flash_sale_id=1&product_id=2&ref=ab", "wa"),
                 "/order/?flash_sale_id=1&product_id=2&ref=ab&s=wa")
```
  - API : `s="qr"` → une ligne `qr` ; sans `s` → `direct` ; `s={"x":1}` → 201, `direct`.
  - Rejeu même `client_request_id` avec un autre `s` → 200, une seule ligne, valeur inchangée.
  - `patch("analytics.models.OrderSource.objects.get_or_create", side_effect=DatabaseError)` → 201, commande et livraison présentes, aucune ligne.
  - Commande refusée (stock insuffisant) → aucune ligne.
  - Champs du modèle exactement `{id, order, source, created_at}`.
- [ ] **Step 2 :** lancer → échec.
- [ ] **Step 3 :** implémenter ; appel après `record_conversion_for_order`, dans le bloc `if created_new`. Générer la migration (`makemigrations analytics -n ordersource`), la relire : un seul `CreateModel`, aucune dépendance autre que `orders` et `analytics`.
- [ ] **Step 4 :** `analytics orders delivery` → verts ; `git diff --exit-code orders/services/create_order.py`.
- [ ] **Step 5 :** commit `feat(F12): enregistrer la source des commandes publiques`.

---

### Task 6 : F12, liens marqués et envoi par le navigateur

**Files:**
- Modify: `analytics/services/qrcode.py`, `analytics/services/share_links.py` (`build_order_share_urls`), `analytics/services/public_pages.py`, `flash_sales/views.py` (`_public_sale_url_builder`), `templates/flash_sales/partials/_calendar_list.html`, `templates/flash_sales/partials/_calendar_thumbs.html`, `static/js/hf-public.js` (`orderDrawer.submitOrder`), `static/js/hf-components.js` (`clientOrderForm`)
- Test: `analytics/tests_sale_source.py`

**Interfaces — Consumes:** `with_sale_source` (tâche 5).

- [ ] **Step 1 : tests rouges**
  - QR : patcher `qrcode.QRCode.add_data`, l'URL reçue finit par `/f/<slug>/?s=qr`.
  - `build_order_share_urls` : `whatsapp_message` contient `&s=wa` ; `order_url`, `flash_sale_url` et `seller_url` ne contiennent pas `s=`.
  - Page `/f/<slug>/` : les messages décodés (`unquote`) de `whatsapp_mobile_url` de la vente contiennent `/f/<slug>/?s=wa` ; `flash_sale_url`, `rel="canonical"` et `og:url` ne contiennent pas `s=`.
  - `build_referral_loop_context` : `whatsapp_invite_url` et `whatsapp_url` décodés contiennent `s=wa`.
  - `flash_sales:interests` avec une inscrite et une vente programmée : le message `wa.me` décodé contient `?s=wa`.
  - `/ventes/` avec une vente en cours et un produit : tout `href` commençant par `/f/<slug>/` contient `?s=marche`, et `?s=marche#p-` précède chaque ancre produit.
  - `/s/<slug>/` : liens vers `/f/` sans `s=` (Q6).
  - Statique : le texte de `hf-public.js` et de `hf-components.js` contient `URLSearchParams(window.location.search).get('s')`.
- [ ] **Step 2 :** lancer → échec.
- [ ] **Step 3 :** implémenter selon le spec § 7.4. Dans les gabarits, écrire `{% url ... %}?s=marche` avant `#p-…`. En JS, ajouter `s: new URLSearchParams(window.location.search).get('s') || ''` au corps envoyé. Ne pas toucher `assist/views.py`, le bouton « Partager », « Copier le lien ».
- [ ] **Step 4 :** `analytics flash_sales orders core` → verts. Si un test existant compare une URL exacte et échoue à cause de `?s=`, mettre à jour la valeur attendue en la gardant exacte, et le noter au journal.
- [ ] **Step 5 :** Vérification navigateur (si un serveur local est possible depuis le worktree) : ouvrir `/f/<slug>/?s=wa`, commander avec des données de test, lire la ligne `OrderSource`. Sinon, l'écrire en « non vérifié » au rapport.
- [ ] **Step 6 :** commit `feat(F12): marquer les liens WhatsApp, QR et Marche`.

---

### Task 7 : Documents (A4, A5)

**Files:**
- Modify: `docs/releases/PREREQUIS_PROD.md`, `docs/releases/v1.0.0-rc1.md`, `docs/specs/SPEC_05_PLANS_ET_BUSINESS.md`, `CLAUDE.md`, `docs/releases/reports/pending/JOURNAL_B.md` (**ajout en fin de fichier**), `docs/specs/B_SPEC.md` (statut)

- [ ] **Step 1 :** section 8 et ligne APDP, texte du spec § 8, mot pour mot.
- [ ] **Step 2 :** finding « API livraison sans contrôle de suspension » avec le premier numéro `F-` libre (le chercher dans le fichier), référence `delivery/api.py`, preuve = nom du test, statut ✅ « en branche, non fusionné, non déployé ».
- [ ] **Step 3 :** SPEC_05, une ligne d'état en tête ; CLAUDE.md, un point numéroté (lecture seule et liste blanche à tenir à jour ; `BUSINESS_OPEN` ; `OrderSource` et paramètre `s`).
- [ ] **Step 4 :** journal : section « Phase B » (décisions avec date, raison, alternative écartée ; questions Q1 à Q9).
- [ ] **Step 5 :** vérifier `grep -n "APDP" docs/releases/PREREQUIS_PROD.md` et `git diff --stat` (rien sous `templates/core/legal/` ni `partners/legal_docs.py`). Commit `docs: phase B (APDP, finding, journal)`.

---

### Task 8 : Vérification finale (A6) et rapport

- [ ] **Step 1 :** `ruff check . --select E,F,W --ignore E501` → `All checks passed!`
- [ ] **Step 2 :** `& $PY manage.py check --settings=config.settings.test` puis `& $PY manage.py makemigrations --check --dry-run --settings=config.settings.test` → aucun problème.
- [ ] **Step 3 :** **une seule** suite complète, en arrière-plan, couverture dans le scratchpad (`COVERAGE_FILE`) :
  `& $PY -m pytest --ds=config.settings.test --cov=. --cov-report=term --cov-fail-under=60 -q`
  puis, sur le même fichier de couverture :
  `& $PY -m coverage report --include="orders/*,payments/*,products/*,flash_sales/*" --omit="*/tests*.py,*/migrations/*" --fail-under=88`
  Attendu : 0 échec. Échec connu possible lié au poste : `flash_sales/tests_sms_disabled.py::...test_valeur_par_defaut_du_reglage_hors_tests` (voir JOURNAL_E) ; le signaler tel quel s'il apparaît. Pas de mesure de référence avant les changements : « couverture non baissée » se prouve par les seuils de la CI, à dire dans le rapport.
- [ ] **Step 4 :** relire `git diff integration/v2...HEAD` (aucun secret, aucun fichier hors périmètre).
- [ ] **Step 5 :** rapport final dans le journal et en réponse : tableau « critère, test, résultat », fichiers modifiés, 3 migrations, questions ouvertes, non vérifié (PostgreSQL, navigateur, staging). Commit du journal. **Garder la branche. Aucun push.**
