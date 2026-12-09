# HayaFlash — État du Codebase

> Mis à jour le 2026-09-20 (section « État au 03/12/2026 » ajoutée ensuite). Basé sur audit direct du code source (pas sur les docs).
> **Ce fichier est la source de vérité sur ce qui EXISTE et ce qui RESTE À FAIRE.**
> Mettre à jour après chaque chantier significatif.
>
> Note : la révision précédente (09-09) affirmait trois choses fausses, découvertes
> en comparant ce fichier au code réel le 18/09 : le rappel automatique `SaleInterest`
> était déjà marqué "non automatisé" dans la structure alors que la section "Résolu"
> plus bas du même fichier le disait fait ; la migration `0010_saleinterest_reminded_at`
> était marquée "toujours pas appliquée" alors qu'elle l'était ; le Web Share API était
> listé en lacune alors qu'il est implémenté depuis PR #10 (13/09). Cette révision
> corrige ces trois écarts et ajoute Phase 8.1 (Orange Money) + les chantiers
> gouvernance/sauvegardes, absents du fichier jusqu'ici.

---

## État au 03/12/2026 (mise à jour de gouvernance)

Production à `25ce9c6` (#113), phases A, B et C déployées. Les sections plus bas datent pour la plupart de septembre et
n'ont **pas** été réauditées ; en cas d'écart, le code et `docs/releases/v1.0.0-rc1.md` priment.

| Ajouté depuis | État |
|---|---|
| Saisie assistée (`assist/`), prix barré, partenaires (`partners/`), Distrib V1 (`distrib/`, actif en prod et staging) | En production |
| Marché (`/ventes/`), bilans admin, circuit unique commandes / livraison, expiration des commandes | En production |
| Vague 1 : niveaux de confiance, signalement, suspension en lecture seule, avertissement de paiement, collecte de la source de vente, BUSINESS verrouillé | En production |
| Phase C : annulation admin avec retour de stock, prolongation à la réactivation, fermeture libérant le créneau, message de compte inactif | En production (migration `flash_sales/0016`) |

Dernière CI sur `main` : 2 576 réussis, 2 ignorés, 1 xfail ; couverture 97,30 % (`docs/releases/reports/maj-gouvernance-20261203.md`).

Restent ouverts en priorité : F-174 (sauvegardes hors VPS en clair), F-168 et F-167 (juridique Distrib), F-62, F-97,
F-71, F-175 (décision Go / No-Go).

## Alertes d'inscription (04/12/2026, branche `task/d-alertes-inscription`, non fusionnée)

Origine de boutique (`SellerProfile.signup_origin`), prise en charge (`handled_at`, action d'admin),
audit `seller.registered` / `seller.handled`, tuile et filtre d'origine sur `/platform-admin/`, e-mail
à l'équipe (`TEAM_ALERT_EMAILS`, vide par défaut), alerte partenaire « essai échu ».
Spec : `docs/specs/ALERTES_SPEC.md`.

---

## Structure actuelle

```
hayaflash/
├── accounts/       ✅ Complet
├── analytics/      ✅ Complet (+ QR code, reporting)
├── config/         ✅ Complet
├── core/           ✅ Complet (+ platform-admin)
├── delivery/       ✅ Complet (+ audio_note câblé)
├── flash_sales/    ✅ Complet (+ interests, analytics)
├── notifications/  ✅ Complet (rappel SaleInterest automatisé depuis le 09-09)
├── orders/         ✅ Complet
├── payments/       ✅ Mock complet (COD V1, activer en V1.1)
├── products/       ✅ Complet
├── subscriptions/  ✅ Complet (+ admin, platform_reporting, Orange Money Phase 8.1,
│                     fixes quota fail-closed/CANCELLED/expiry — mergés 18/09, PR #15)
├── templates/      ✅ Complet
├── Dockerfile      ✅ Présent
├── docker-compose.yml              ✅ Dev
├── docker-compose.production.yml   ✅ Prod
└── .github/workflows/ci.yml + deploy.yml  ✅ Présent
```

---

## État détaillé par module

### `accounts/`
- `User` : phone E.164, `USERNAME_FIELD = "phone"`, `PhoneAuthBackend`
- `SellerProfile` : `seller_code` (auto), `public_slug`, `business_name`, `bio`, `avatar` (ImageField), `delivery_zones`, `is_active`
- Services : auth, OTP, seller_codes, slugs, SMS, users
- 4 migrations en place (dont populate slugs + bio/avatar/zones)

### `flash_sales/`
- `FlashSaleStatus` (6 valeurs) : `scheduled / live / closed / executing / completed / cancelled`
- `FlashSale` : title, description, cover_image, public_slug, start_time, end_time, status, owner, delivery_zone, max_orders, description_audio (FileField WebM), teasers
- Méthodes : `open_sale()`, `close_sale()`, `complete_sale()`, `cancel_sale()`, `accepts_orders`
- `SaleInterest` : flash_sale (FK), phone, name (optionnel), created_at — créé depuis `/f/<slug>/` (bouton "M'alerter")
- Celery tasks : `auto_open_scheduled_sales` + `auto_close_live_sales` (beat schedule 60s) + `send_pending_sale_reminders` (beat schedule 300s — **ajoutée le 09-09**, relance les `SaleInterest` non notifiés dont la vente ouvre dans l'heure)
- CRUD vendeur complet : list, create, edit, detail, open, close, cancel, clone
- Vue `sale_interests_view` (liste globale) + `flash_sale_interests_detail_view` (par vente) + `sale_interests_reset_view` — urls `interests/`, `<pk>/interests/`, `<pk>/interests/reset/`
- Vue `seller_analytics_view` : dashboard analytics MEDIUM (30j)/PRO (annuel + top produits), gate sur `sub.has_stats`

### `products/`
- **Refactor 20/09 (PR "Publication rapide")** : `Product.flash_sale` (FK) supprimé.
  `Product` appartient maintenant au vendeur (`owner` FK vers `SellerProfile`, nullable
  pour les lignes orphelines historiques) et devient un catalogue réutilisable entre
  ventes. Le lien produit ↔ vente passe par un modèle through explicite,
  `FlashSaleProduct` (`flash_sale`, `product`, `promo_price` nullable, `display_order`,
  `is_active`, `unique_together`), exposé aussi via `FlashSale.products` (M2M through,
  `related_name="+"` pour ne pas casser les `sale.products.all()` existants). Migration
  en 3 temps (additive → data migration → suppression du FK legacy), testée sur copie
  de la DB réelle avant application (78/78 lignes migrées, 0 orphelin).
- `Product` : owner (FK `SellerProfile`, nullable), name, description, price,
  stock_initial, stock_available, unit, characteristics (JSONField),
  description_audio (FileField), display_order, is_active (masquage catalogue —
  voir Publication rapide ci-dessous)
- `FlashSaleProduct` : flash_sale (FK), product (FK), promo_price (nullable —
  fallback `product.price`), display_order, is_active ; propriétés `effective_price`
  et `is_available`
- `ProductMedia` : product (FK), media_type (image/video), file (ImageField), video_url, alt_text, order — une seule photo par produit dans la grille Publication rapide (upload remplace, n'empile plus)
- `ProductVariant` : product (FK), type, value, stock, price_delta
- `StockMovement` : product, order (FK nullable), quantity_change, movement_type (reservation/release/correction/initial), notes

### `orders/`
- `Order` : flash_sale (FK), customer_name, customer_phone, status, client_request_id (unique — idempotence), total_amount, created_at
- `OrderStatus` : pending / confirmed / out_for_delivery / delivered / cancelled
- `GuardedOrderManager` bloque `Order.objects.create()` — utiliser `create_order()` uniquement
- `create_order()` : atomique, idempotent, décrémente stock avec guard `stock_available__gte`, crée `Delivery` et `StockMovement` dans la même transaction
- Dashboard LIVE HTMX : KPI (total_orders, total_quantity, total_revenue, pending_revenue) + liste commandes polling 3s
- Cache KPI TTL 4 secondes

### `delivery/`
- `Delivery` : order (OneToOne), address_text, latitude, longitude, geo_accuracy, geo_method, delivery_notes, `audio_note` (FileField WebM/OGG), status, assigned_to, cod_amount, cod_collected, cod_collected_at, cod_confirmed_by
- `Delivery.GeoMethod` : gps / manual / timeout / denied
- `create_delivery_for_order()` décode un `audio_base64` envoyé par le client et l'attache via `_attach_audio_note()` (best-effort, ne bloque jamais la commande si le décodage échoue) — **l'audio client est bien stocké en base**, pas seulement transcrit en texte
- Dashboard livraisons HTMX vendeur (`/orders/seller/deliveries/`), `advance_delivery()` gère confirm/start_delivery/mark_delivered/mark_failed avec transitions verrouillées (`select_for_update`)
- Méthodes : `get_maps_url()`, `get_waze_url()`

### `subscriptions/`
- `Plan` (TextChoices) : `free / medium / pro`
- **Tarifs administrables (26/09)** : `PlanConfig` (1 ligne par plan : prix FCFA entiers, limite mensuelle, durée, fonctionnalités, actif), admin « Configuration des plans » (édition seule, audit), lu via `services/plans.py` (cache 60 s, secours `DEFAULT_*`). Valeurs initiales (migration 0008) : FREE=0 / 3 ventes, MEDIUM=2 000 / 10, PRO=5 000 / illimité, 31 jours.
- **Tarif spécial par vendeur (26/09)** : `SellerPriceOverride` (admin « Tarifs spéciaux vendeurs », statut, « Désactiver maintenant », audit) ; `SubscriptionPayment.price_override` + `is_special_price`. Procédure du test réel : `docs/RUNBOOK_TEST_PAIEMENT.md`.
- `Subscription` : seller (OneToOne), plan, expires_at
- `SubscriptionPayment` : UUID PK, seller, plan, provider, amount, phone, status, order_id (≤24 chars), `notif_token` (unique, indexé — remplace `pay_token` depuis PR #15), txn_id, payment_url, raw_response, raw_callback, paid_at — **enregistré dans l'admin Django** (`SubscriptionPaymentAdmin`, filtres status/plan/provider)
- `WebhookLog` : audit trail des webhooks Orange Money reçus (notif_token, status, raw_payload, processed) — voir `docs/decisions/ADR-0001-strategie-sauvegardes.md` pour le contexte plus large sauvegardes
- `SubscriptionAdmin` + `SellerProfileAdmin` (accounts) : actions de simulation de plan (Gratuit perpétuel / Medium 90j / Pro 90j) sans paiement réel — PR #17
- `services/platform_reporting.py` : MRR, revenu YTD, timeline mensuelle, résumé remittance Orange, liste vendeurs abonnés — alimente `/platform-admin/`
- `services/limits.py` : `get_sale_quota()`/`can_create_flash_sale()` — **fail-closed sur exception** (`flash_sales.services.crud.can_seller_create_sale()` refuse plutôt que d'autoriser en illimité), `CANCELLED` exclu du comptage de quota (libère le slot), PRO/MEDIUM expiré retombe à FREE. **Attention** : ce fix a été écrit le 18/07 sur une branche (`feature/home-admin-seed`) jamais mergée à l'époque — il n'était **pas réellement actif sur `main` avant le 18/09** (PR #15), malgré ce que laissait penser la précédente révision de ce fichier. Tests dédiés en place (`subscriptions/tests.py`, `flash_sales/tests.py`).
- Orange Money WebPay (Phase 8.1, PR #15, 18/09) : `services/orange_money.py` (OAuth2 + WebPay client), `services/payment.py` (`create_orange_payment()`, `activate_subscription_from_payment()`), `billing_views.py` (URLs stables `/billing/return/`, `/billing/cancel/`, `/billing/webhook/orange/`, enregistrées chez Orange Money). Détail complet : `CLAUDE.md` § Orange Money Payment Integration, `subscriptions/README.md`.
- Paywall quota (`templates/flash_sales/quota_exceeded.html`) : lien vers `subscriptions:checkout` réparé le 17/09 (référençait une URL `subscriptions:upgrade` inexistante, `NoReverseMatch`/500 systématique) — voir PR mergée sur `feature/orange-money-payment-integration`.
- Providers : orange (implémenté) / moov / wave (UI présente, service non implémenté — message "disponible prochainement")

### `notifications/`
- `Notification` : recipient_phone, channel (whatsapp/sms/email), message, status (pending/sent/failed), error_message, sent_at
- Services : `dispatcher.py`, `sms.py`, `whatsapp.py`
- Celery tasks : `send_order_confirmation` (déclenchée à création commande), `send_sale_reminder(flash_sale_id, phone)` (rappel 1h avant vente) — **appelée automatiquement depuis le 09-09** par `flash_sales.send_pending_sale_reminders` (beat 300s)

### `analytics/`
- `ShareLink` : token (unique 10 chars), link_type (seller/flash_sale/product), seller, flash_sale, product, target_key, click_count, share_count, conversion_count
- `ShareEvent` : share_link, event_type (page_view/click/whatsapp_share/conversion), source, order (FK nullable)
- Services : share_links, share_tracking, view_tracking, conversion_tracking, public_pages, seo (OG + JSON-LD), abuse (anti-spam), **`qrcode.py`** (génère un QR en base64 pour une vente), **`reporting.py`** (timelines de revenu 30j/mensuel, top produits)
- `get_seller_public_stats()` : total_orders + products_sold (agrégé, mis en cache)
- Pages publiques : `/s/<slug>/` (vendeur), `/f/<slug>/` (vente flash), `/f/<slug>/qrcode/` (JSON, auth vendeur), redirect WhatsApp tracké
- `flash_sale_interest` : endpoint POST JSON qui crée un `SaleInterest`

### `payments/`
- `PaymentTransaction` (UUID PK) + `LedgerEntry`
- Mock provider en place
- En veille pour V1 (COD actif) — ne pas supprimer, sera activé en V1.1

### `core/`
- `platform_admin_dashboard` (`@staff_member_required`, url `/platform-admin/`) : total vendeurs actifs, abonnements par plan, ventes live, commandes du mois, MRR, revenu total, revenu YTD, timeline, résumé Orange, vendeurs abonnés, 20 derniers paiements
- `seed_demo` : **n'existe pas sur `main`**. Une version (juillet, `feature/home-admin-seed`) appelait `Product.objects.get_or_create(owner=...)` et `create_order(flash_sale=..., product=..., ...)` — deux signatures obsolètes (`Product` s'attache via `flash_sale`, pas `owner` ; `create_order()` prend un payload dict). Volontairement exclue lors de la récupération de cette branche (PR #17, 17/09) plutôt que rejouée telle quelle. `docs/DEMO_PLAN.md`, référencé par une précédente révision de ce fichier, n'existe pas non plus sur `main` pour la même raison.

### `config/`
- Settings multi-env : base, dev, staging, prod, test
- `celery.py` : app Celery + autodiscover ; `CELERY_BEAT_SCHEDULE` (dans `settings/base.py`) contient `auto-open-scheduled-sales`, `auto-close-live-sales` et, depuis le 09-09, `send-pending-sale-reminders` (300s)
- Docker : Dockerfile + docker-compose.yml (dev) + docker-compose.production.yml
- CI/CD : `.github/workflows/ci.yml` + `deploy.yml`

---

## Phase 7 — Terminée (vérifiée par audit code, 09/09)

| Fonctionnalité | Statut |
|---|---|
| QR Code partage vente (`analytics/services/qrcode.py`) | ✅ Fait |
| `Delivery.audio_note` (migration + capture + stockage) | ✅ Fait |
| Vue intérêts par vente `<pk>/interests/` | ✅ Fait |
| `analytics/services/reporting.py` + vue analytics MEDIUM/PRO | ✅ Fait |
| Admin plateforme `/platform-admin/` (staff only) | ✅ Fait |
| `SubscriptionPayment` dans l'admin Django | ✅ Fait |

---

## Phase 8 — Performance/SEO + Phase 8.1 Orange Money (18/09)

| Fonctionnalité | Statut |
|---|---|
| Vendoring CDN (Tailwind/HTMX/Alpine/Lucide/polices), lazy loading, sitemap/robots, CSP report-only, redimensionnement upload | ✅ Fait (PR #16, 14-17/09) |
| Orange Money WebPay (checkout, webhook idempotent, `notif_token`, `WebhookLog`) | ✅ Fait (PR #15, 18/09) — voir CLAUDE.md § Orange Money Payment Integration |
| Quota fail-closed + `CANCELLED` exclu + expiry → FREE | ✅ Fait (PR #15, 18/09 — récupéré d'une branche de juillet jamais mergée) |
| Paywall `quota_exceeded.html` (lien cassé réparé) + design aligné Tailwind | ✅ Fait (17/09) |
| Actions admin simulation de plan (accounts + subscriptions) + section marketing home | ✅ Fait (PR #17, 17/09) |
| Scripts sauvegarde DB/médias + test de restauration + copie hors-site | 🟡 Code prêt et testé en local, rien d'automatisé/exécuté en réel (PR #18/#19, 17-18/09) — voir `docs/decisions/ADR-0001-strategie-sauvegardes.md` |
| Healthcheck `/health/` vérifie DB + cache | 🟡 En revue (PR #20, 18/09) |
| Alerte admin sur webhook suspect / paiement FAILED | 🟡 En revue (PR #21, 18/09) |

---

## Phase 9 — Publication rapide (catalogue produits) (20/09)

| Fonctionnalité | Statut |
|---|---|
| Refactor `Product` en catalogue réutilisable par vendeur (`owner` + `FlashSaleProduct` through-model, remplace `Product.flash_sale`) | ✅ Fait — migration en 3 temps testée sur copie DB réelle |
| Page `/<flash_sale_pk>/quick-publish/` : grille Alpine.js/Tailwind pour publier/mettre à jour 20+ produits en une fois (prix promo, stock, ordre) | ✅ Fait |
| API DRF `FlashSaleProductViewSet` (`catalog`, `bulk-update` transactionnel tout-ou-rien, `duplicate-from`, `preview-images`, `add-image`, `assign-image`, `archive-product`, `delete-product`) | ✅ Fait |
| Upload photo groupé : rattachement auto par nom de fichier normalisé (espaces/`_`/`-` équivalents), puis par ordre de dépôt sur les lignes sans photo, puis création automatique d'une nouvelle ligne (photo déjà en place) si aucune correspondance | ✅ Fait |
| Masquer/réafficher un produit catalogue (`is_active`, sans le supprimer) et suppression définitive (protégée par `on_delete=PROTECT` sur `Order`/`OrderItem.product` — refusée avec message explicite si le produit a déjà des commandes) | ✅ Fait |
| Mode support (`/admin/sellers/<seller_id>/<flash_sale_pk>/quick-publish/`, staff only, `?seller_id=` impersonation) | ✅ Fait |
| Non-régression checkout : `price_snapshot` utilise `FlashSaleProduct.effective_price` (prix promo), pas le prix catalogue brut | ✅ Fait — testé |
| `flash_sales.services.crud.clone_flash_sale` : réutilise le catalogue existant au lieu de dupliquer `Product`/`ProductMedia` | ✅ Fait |
| Grille responsive (26/09) : l'ancienne `<table>` 8 colonnes écrasait le champ Nom à ~50px sur mobile. < 900px : une carte par produit (nom pleine largeur, libellés visibles, prix/stock/ordre 2 par ligne puis 4 dès 480px, suffixe FCFA, `inputmode="numeric"`, cibles 40–44px, bouton Publier collé en bas d'écran) ; ≥ 900px : grille alignée sur l'en-tête comme avant. Styles `.qp-*` dans la page (pas de nouvelle classe Tailwind → pas de rebuild). Aussi : champs `.hf-input` à 16px sur mobile (plus de zoom iOS au focus) ici, dans `product_form.html` et `_hf_form_styles.html` ; survol photo et fond des produits masqués réparés (classes absentes du build Tailwind statique) | ✅ Fait — vérifié en navigateur à 360/600/768/900/1280px |

---

## UX staff / admin (26/09)

| Chantier | Statut |
|---|---|
| Compte sans profil vendeur (staff ou autre) : plus de 500 sur les pages vendeur — `accounts.access.seller_required` (flash_sales, products, subscriptions), profil/paramètres, pages complètes orders/delivery → redirection ; fragments HTMX et QR (JSON) → 403 ; `/seller/` affiche une page explicative (l'ancienne redirection vers `/login/` bouclait) | ✅ Fait — tests par app |
| Lien « Pilotage HayaFlash » (staff) : menu du site + en-tête de l'admin Django (`templates/admin/base_site.html`) | ✅ Fait |
| Badges Plan en HTML brut (admins Abonnements **et** Seller profiles) → `format_html` | ✅ Corrigé |
| Boutons désactivés de Publication rapide non grisés (`disabled:opacity-40` absent du build Tailwind) + garde-fou de test | ✅ Corrigé |
| « Plan actuel : Free » → libellé (« Gratuit ») | ✅ Corrigé |
| `flash_sales/partials/_quota_warning.html` (inclus nulle part) | 🗑️ Supprimé |

---

## Tarifs administrables + tarif spécial par vendeur (26/09)

| Chantier | Statut |
|---|---|
| `PlanConfig` + migration de données (3 lignes) + service `subscriptions/services/plans.py` ; constantes `PLAN_*` / `SUBSCRIPTION_DURATION_DAYS` / `FREE_MONTHLY_SALES_LIMIT` supprimées | ✅ Fait |
| Templates sans prix ni quota en dur (modale d'upgrade, stats, abonnement, paramètres) ; garde-fou de test | ✅ Fait — la modale annonçait 3 ventes/mois pour Medium (10 réels) |
| `SellerPriceOverride` : montant serveur, référence `SPECIAL`, `uses_count` au succès, durée spéciale, refus si plan payant actif | ✅ Fait |
| `/platform-admin/` : revenus officiels / spéciaux / tests séparés, tests exclus du CA | ✅ Fait |
| Webhooks : montant notifié ≠ `payment.amount` → pas d'activation | ✅ Fait (Orange ne transmet pas de montant d'après la doc — à confirmer au 1er paiement réel) |
| Test de paiement réel à 100 FCFA | ⏳ À faire — `docs/RUNBOOK_TEST_PAIEMENT.md` |

---

## Sprint gouvernance B (26/09)

| Chantier | Statut |
|---|---|
| Sonde Celery dans `/health/` : tâche `core.celery_heartbeat` (beat, 60 s) + check `celery` (ok/stale/missing/skipped), informatif par défaut (`HEALTH_CELERY_REQUIRED`) | ✅ Fait — 8 tests |
| CSP phase 1 : 44 `on*=` + 15 `<script>` inline → `static/js/hf-base.js` (actions `data-hf-*`), `hf-public.js`, `hf-seller.js`, `hf-charts.js` ; `script-src` sans `'unsafe-inline'` ; `CSP_REPORT_URI` ; garde-fou `core/tests_csp.py` | ✅ Fait — Report-Only conservé, 0 violation en mode bloquant forcé localement |
| Chart.js 4.4.0 vendorisé (`static/vendor/chartjs/`, tarball npm vérifié sha512) — dernier CDN du projet | ✅ Fait |
| Toasts (messages Django) jamais affichés : `init()` écrasé par `{ ...toasts(), ...onlineStatus() }` → composant `hfRoot()` | ✅ Corrigé |
| `infra/scripts/vps_audit.sh` (lecture seule, Markdown, `HAYAFLASH_DIR`) + `docs/RUNBOOK_JOUR_J.md` | ✅ Fait — testé en WSL Ubuntu (mode dégradé) ; pas encore exécuté sur le VPS |
| Badge « Plan » en HTML brut dans l'admin Abonnements | 🐞 Préexistant, noté hors périmètre |

---

## Phase 10 — Audit fonctionnel, pages acheteur, PWA multi-boutiques & conversion (à venir)

Cadré le 22/09 avant la configuration du déploiement VPS automatique (voir
`GOVERNANCE_SECURITE.md` § 6). Objectif : fiabiliser et optimiser l'expérience
avant d'ouvrir le déploiement continu, pas ajouter du périmètre non maîtrisé.

### 10.0 — Audit fonctionnel navigateur (pré-requis, en cours)

Audit Playwright en deux sessions (21 et 22/09), rapport détaillé :
`Claude outputs/AUDIT_10.0_rapport_suite.md` (dossier local, ignoré par git).

| Parcours | Statut |
|---|---|
| Vendeur : connexion, création vente, ouverture, Publication Rapide (avec upload photo) | ✅ Testé (22/09) |
| Acheteur : page vente publique, commande, confirmation | ✅ Testé après correctif (22/09) |
| Acheteur : paiement Orange Money réel (abonnement vendeur) | 🟡 Redirection vers la page de paiement Orange confirmée (23/09) — reste à valider paiement → webhook → `WebhookLog` → activation du plan, et le chemin annulation |
| Vendeur : dashboard livraison | ✅ Testé (commande visible, 22/09) |
| Vendeur : paramètres, abonnement | ✅ Rejoué (25/09, Playwright) — paramètres → abonnement → checkout PRO ; sans identifiants Orange, erreur propre sans 500. Retour/annulation : correctif IDOR (voir bug 14) |
| Admin plateforme (staff) + `/admin/` Django | ✅ Testé (22/09) |
| Mode support (`quick-publish` en impersonation staff) | ✅ Testé en navigateur (25/09) — vendeur impersonné affiché, API catalogue appelée avec `?seller_id=` → 200, aucune erreur JS |

**Bugs trouvés et corrigés :**

| # | Bug | Gravité | Correctif |
|---|---|---|---|
| 1 | Formulaire de commande `/order/` sans `action` → POST sur une vue `@require_GET` → **405 pour 100 % des acheteurs** (invisible en tests unitaires, qui passaient par l'API) | Critique | `clientOrderForm()` (Alpine, `static/js/hf-components.js`) appelle `POST /api/v1/orders/` — commit `fbc171a` (23/09) |
| 2 | "Ouvrir la vente" en avance : statut LIVE affiché mais `is_live()` (basé sur `start_time`/`end_time`) refusait les commandes, message d'erreur technique en anglais | Critique | `open_sale()` avance `start_time` à maintenant en conservant la durée prévue — commit `fbc171a` |
| 3 | `/seller/` en 500 pour un compte staff sans `SellerProfile` | Majeur | Redirection vers `/platform-admin/` — commit `fbc171a` |
| 4 | Ventes programmées du calendrier public `/ventes/` sans lien (carte non cliquable) | Mineur | Carte liée à `/f/<slug>/` (gère l'état programmé + bouton "M'alerter") + test `PublicCalendarScheduledLinkTest` — 23/09 |
| 5 | Lien "Passer Pro" (paramètres) vers une mauvaise page | Mineur | commit `01550e0` (22/09) |

| 6 | Boutique publique `/s/<slug>/` n'affichait que les ventes live (décision produit 23/09 : afficher aussi les programmées) ; une vente annulée dans sa fenêtre horaire y apparaissait encore | Produit | Section "Prochainement" (6 max, liens vers `/f/<slug>/`) + exclusion `CANCELLED` + ETag incluant les ventes à venir — test `test_seller_public_page_lists_upcoming_scheduled_sales` (23/09) |
| 7 | Accents manquants dans l'UI (`Debut`, `Programmee`, `Epuise`, `Telephone`…) | Mineur | ~45 libellés corrigés dans 14 templates + onglets de `flash_sales/views.py` (23/09) |
| 8 | Couleur du badge de statut livraison jamais appliquée (le template comparait `status_label` à `'Livree'`/`'Echec'`, les libellés réels sont `Livré`/`Échec livraison`) | Mineur | Comparaison sur le code `row.status` (`delivery/services/seller_dashboard.py` expose `status`) (23/09) |
| 9 | Page `/f/<slug>/` qui se recharge et clignote toutes les 10 s sans fin : vente encore `SCHEDULED` après son heure d'ouverture (Celery beat en retard/arrêté, cas systématique en local) → page d'attente affichée alors que la vente accepte déjà les commandes (`is_live()`), + `init()` Alpine exécuté deux fois (`x-init` en double) | Majeur (UX acheteur) | État d'affichage calculé côté serveur (`page_state` = waiting/live/ended, aligné sur `is_live()`, `CANCELLED` → ended) ; poll d'ouverture en `fetch` silencieux à intervalle croissant (3 s → 30 s, arrêt après 10 min) qui ne recharge qu'une fois ; `x-init` en double retiré — test `test_flash_sale_page_state_follows_time_window` (23/09) |
| 10 | Une vente annulée (ou fermée/terminée par le vendeur) dans sa plage horaire acceptait encore des commandes via `POST /api/v1/orders/` et `/order/` : `assert_flash_sale_accepts_orders()` ne vérifiait que `is_live()` | Majeur (intégrité commandes/stock) | Garde de statut ajoutée (`ORDERABLE_STATUSES` = LIVE + SCHEDULED, ce dernier pour tolérer un Celery en retard) + messages d'erreur en français compréhensibles par l'acheteur — tests `OrderingStatusGuardTest` (4 statuts bloqués, API 400 sans commande créée) (23/09) |
| 11 | ETag des pages publiques (`/f/`, `/s/`) indépendant de la version du code : après une mise à jour, un navigateur qui avait déjà vu la page recevait un 304 et gardait l'ancien HTML (nouveaux scripts invisibles — constaté avec le bandeau d'installation) | Majeur (déploiements) | `compute_page_etag()` inclut `APP_RELEASE` (SHA git à définir au déploiement, sinon heure de démarrage du process) (23/09) |
| 12 | « M'alerter » / « M'informer » en échec (« Erreur. Reessayez. ») pour tout visiteur sans cookie `csrftoken` : les pages publiques mises en cache ne posent pas ce cookie → `POST /f/<slug>/interest/` refusé en 403 CSRF. Invisible en tests (le client de test Django désactive le CSRF par défaut) | Critique (inscriptions perdues) | `@csrf_exempt` sur `flash_sale_interest` (anonyme, sans session, déjà limité par `allow_tracking_request`) + message d'erreur serveur affiché au lieu du générique — test avec `Client(enforce_csrf_checks=True)` (23/09) |
| 13 | Service worker enregistré depuis `/static/sw.js` → portée limitée à `/static/` : il ne contrôlait aucune page (mode hors ligne inopérant) et Chrome ne jugeait pas l'app installable → bandeau/bouton « Installer » jamais proposé | Majeur (PWA) | SW servi à la racine `/sw.js` (vue `core.views.service_worker`, en-tête `Service-Worker-Allowed: /`, `Cache-Control: no-cache`), enregistré avec `scope: '/'`, ancien enregistrement `/static/` retiré côté client ; `hf-install.js` écrit dans la console pourquoi le bandeau n'est pas affiché (23/09) |
| 14 | `/billing/return/` et `/billing/cancel/` cherchaient le paiement par `order_id` seul : tout utilisateur connecté pouvait afficher ou annuler le paiement en attente d'un autre vendeur (IDOR) | Majeur (sécurité) | `_own_payment()` filtre sur le vendeur connecté — tests `BillingRedirectOwnershipTest` (échouent sur l'ancien code) (25/09) |
| 15 | Liste vendeur `/seller/flash-sales/`, fiche vente, dashboard LIVE, badge LIVE du menu, admin plateforme : classement par statut brut (vente `SCHEDULED` en cours rangée dans « Programmées », vente `LIVE` expirée affichée LIVE indéfiniment) | Majeur (UX vendeur) | Règle horaire `seller_sale_state()` / `seller_*_q()` (`flash_sales/services/ordering.py`), badge partagé `partials/_seller_state_badge.html`, onglet « En cours » ouvert par défaut, bouton « Clôturer » sur une vente expirée ; annulation refusée pour une vente commandable — tests dans `flash_sales/tests.py` (25/09) |
| 16 | Libellés sans accents dans les modèles (`choices`, `verbose_name`, `help_text`) et ~40 messages/templates vendeur | Mineur | Accents rétablis + migrations `*_libelles_accentues` (6 apps, sans effet sur les données) (25/09) |

**Restant / en attente :**
- Test Orange Money bout en bout (voir tableau ci-dessus) — en production, argent réel.


Leçon : les tests unitaires (API/services) ne voient pas les bugs de câblage
HTML/JS. Garder ce format d'audit navigateur avant chaque activation du
déploiement continu.

### 10.1 — Optimisation pages acheteur (dépend de 10.0)

| Piste identifiée | Statut |
|---|---|
| Stock restant plus visible (compte à rebours, jauge) | ✅ Fait (26/09) — le stock affiché sur `/f/<slug>/` baisse **en direct** quand d'autres acheteurs commandent : `GET /f/<slug>/pulse/` (`analytics/services/live_pulse.py`, JSON public sans donnée personnelle, cache serveur 5 s par vente, `no-store`) interrogé par `static/js/hf-live-pulse.js` toutes les 15 s (60 s en attente, pause onglet caché, espacement si réseau instable, jamais de remontée du stock côté client). Le tiroir de commande ouvert réduit la quantité max / signale « vient d'être épuisé ». Compte à rebours existant conservé. **Jauge écartée** : le stock est porté par le produit catalogue, partagé entre ventes (phase 9) — un % du `stock_initial` serait trompeur. |
| Preuve sociale live (`SaleInterest` déjà en base — "X personnes intéressées") | ✅ Fait (26/09) — vraies données uniquement : « N commandes · X ces 10 dernières min », « Dernière commande il y a N min », « N personnes attendent l'ouverture » (numéros distincts). Masquée sous les seuils (`PROOF_MIN_INTERESTED` = 3, `PROOF_MIN_ORDERS` = 1), commandes annulées exclues. Rendu serveur initial (`social_proof` dans le contexte) + mise à jour par le pouls. |
| Tunnel de commande raccourci (friction minimale avant nom/téléphone) | ✅ Fait (26/09) — après une 1re commande réussie, nom/téléphone/adresse écrite sont mémorisés **sur l'appareil uniquement** (`localStorage` `hf_buyer_v1`, rien d'envoyé) et pré-remplis ensuite (tiroir de commande + formulaires « M'alerter »), avec bouton « Pas vous ? » qui efface tout (téléphone partagé). |

### 10.2 — PWA acheteur multi-boutiques + notifications (à venir)

| Fonctionnalité | Statut |
|---|---|
| Bug à corriger : manifest unique (`start_url: /seller/`) partagé par les pages acheteur — une installation depuis une vente ouvre l'espace vendeur | ✅ Corrigé (23/09) — `static/manifest-buyer.json` (`id: /ventes/`, `start_url: /ventes/?source=pwa`), bloc `{% block pwa_manifest %}` dans `base.html` surchargé par les 5 pages acheteur (`/f/`, `/s/`, `/ventes/`, `/ventes/<slug>/`, `/order/`) ; manifest vendeur conserve `start_url: /seller/` + `id: /seller/` explicite. Tests dans `analytics/tests.py`. À vérifier sur téléphone réel (Android : installer depuis `/f/<slug>/` → doit ouvrir `/ventes/`). |
| Manifest acheteur séparé (icône/nom propres), scope dédié aux routes publiques, `start_url` vers un tableau de bord découverte | 📋 À faire |
| Champs structurés `pays`/`ville` (remplace le texte libre `delivery_zone`) pour permettre le filtrage géographique | 📋 À faire |
| Dashboard "Découvrir" : boutiques avec vente programmée/en cours uniquement, filtrées par ville, extensible pays plus tard (expansion Afrique de l'Ouest) | 📋 À faire |
| Notifications push (Web Push, clés VAPID, nouveau canal `push` dans `notifications/services/`, réutilise le pattern `send_pending_sale_reminders`) | 📋 À faire — nécessite l'installation PWA acheteur fonctionnelle (iOS : push impossible hors app installée) |
| Identité visuelle PWA : éclair vectoriel (`static/img/brand/bolt.svg`, dégradé #FFC24A→#FF4D2E) remplace l'emoji ⚡ dans les en-têtes (rendu identique sur tous les téléphones) ; icônes acheteur (éclair blanc sur orange) et vendeur (éclair dégradé sur bleu nuit) en 192/512 `any` + `maskable`, `apple-touch-icon` 180 px par app, `favicon.ico` (16/32/48) + favicon SVG, redirection `/favicon.ico` ; cache service worker passé en `hayaflash-v2` | ✅ Fait (23/09) — à vérifier sur téléphone réel (installation via HTTPS/ngrok) |
| Bandeau d'invitation à installer (Android + iOS) — `static/js/hf-install.js` : capture unique de `beforeinstallprompt` (3 copies dupliquées supprimées), `hfInstallInvite('buyer')` à la 1re visite d'une page acheteur (après 8 s, 1 fois / 24 h) puis après commande réussie ou « M'alerter » ; si le navigateur ne propose pas l'installation native, le bandeau affiche la marche à suivre manuelle (menu ⋮ / icône ⊕ / Partager sur iPhone) au lieu de rester invisible, `hfInstallInvite('seller')` sur les pages vendeur ; jamais si déjà installée, « Plus tard » = 7 jours de silence, iPhone = instructions « Partager → Sur l'écran d'accueil » ; bouton « Installer » permanent conservé | ✅ Fait (23/09) — à vérifier sur Android (HTTPS/ngrok) et iPhone |
| Invitation à installer — déclencheurs + navigateurs (24/09) | ✅ Fait — **acheteur** : uniquement après commande (`/f/`, `/order/`) ou « M'alerter » (invitation spontanée à 8 s supprimée) ; **vendeur** : uniquement après création/clonage d'une vente (flag de session `core.context_processors.request_pwa_install_invite`, consommé par `base.html` seulement — pas par un fragment HTMX), plus sur chaque page vendeur. Au plus 2 invitations par appareil et par contexte. `hfPwaInstall()` → dialogue natif (1 clic de confirmation imposé par le navigateur, incontournable) → `appinstalled` → message « HayaFlash est installée ✓ ». Marche à suivre par navigateur : iPhone, Firefox, Samsung Internet, Edge, Safari macOS, **navigateur intégré WhatsApp/Facebook/Instagram** (bouton « Ouvrir dans Chrome » via `intent://` sur Android). Marqueur `hf_installed` effacé si le navigateur repropose l'installation (app désinstallée). **Manifest choisi selon l'URL** (`core.context_processors.pwa_install`, préfixes `/f/`, `/s/`, `/ventes`, `/order/`) au lieu d'une surcharge par template : le futur dashboard « Découvrir » doit être placé sous `/ventes/` (ou un préfixe ajouté à `BUYER_PWA_PATH_PREFIXES`) pour recevoir le manifest acheteur. Test mobile HTTPS local : `runserver_https` (mkcert), voir `docs/DEV_HTTPS_MOBILE.md`. Tests : `flash_sales/tests.py::SellerInstallInviteTest`, `analytics/tests.py`. |
| Incohérences acheteur : ventes terminées affichées « EN DIRECT · termine dans 00:00:00 » dans `/ventes/`, bouton Commander actif sur `/ventes/<slug>/`, vente fermée par le vendeur affichée en direct sur `/f/` | ✅ Corrigé (24/09) — règle unique par l'heure `live_now_q()`/`upcoming_q()` (`flash_sales/services/ordering.py`) appliquée au calendrier, à `/s/`, à l'API publique, au sitemap et au dashboard vendeur ; état de `/f/` aligné sur la règle de commande ; `/ventes/<slug>/` → 301 `/f/<slug>/`. Tests `analytics/tests.py::PublicVisibilityByTimeTests`. Reste côté vendeur : la liste `/seller/flash-sales/` classe encore par statut brut. |
| Refonte `/ventes/` en liste compacte (En direct / Bientôt < 1 h / Aujourd'hui / Demain / dates), mise à jour automatique, catégorie de vente | ✅ Fait (24/09) — `flash_sales.public_views._calendar_groups` + `partials/_calendar_list.html` (rafraîchi par HTMX toutes les 45 s et dès qu'un compte à rebours franchit une limite) ; couleurs : en direct `#FF4D2E` + point pulsé, bientôt ambre, plus tard indigo (état toujours écrit en toutes lettres) ; styles locaux (build Tailwind figé). `core.choices.SaleCategory` : `SellerProfile.category` (profil) + `FlashSale.category` (vide = catégorie de la boutique, `effective_category`). |
| Page d'une vente terminée (`/f/<slug>/`, lien WhatsApp/QR) | ✅ Refaite (24/09) — plus de dates/prix/stock : preuve sociale (articles vendus en X min, clients servis, personnes en attente — chiffres nuls masqués) + carte « prochaine vente » du même vendeur (en direct ou programmée) + lien vers `/ventes/`. `_ended_sale_context` dans `analytics/services/public_pages.py`. « Tout vendu en X min » écarté : le stock est porté par le produit catalogue, partagé entre ventes (phase 9). |
| Icônes PWA acheteur nettes (écran de démarrage Android flou) | ✅ Fait (24/09) — régénérées jusqu'à 1024 px depuis le tracé vectoriel (`scripts/generate_pwa_icons.py`), même design (option « A nette » : fond orange, éclair blanc, éclair maskable 44 %). Android 12+ affiche l'icône de démarrage à ~240 dp (700-850 px) : le 512 px était agrandi. Écarté : carré arrondi sur l'écran de démarrage (Android utilise le même fichier pour l'icône d'accueil → « icône dans l'icône »), animation / nom en bas (non contrôlables par une PWA). Vendeur : même traitement (fond bleu nuit, éclair en dégradé du logo, 1024 px) — même script. |

### 10.3 — Scarcité & conversion (à venir)

Principe décidé le 23/09 : la rareté de base est **active par défaut pour tous
les vendeurs** (c'est l'essence d'une vente flash) ; seul le quota strict est
une **option activée par le vendeur**.

| Fonctionnalité | Activation | Statut |
|---|---|---|
| Rareté temporelle (compte à rebours), stock réel affiché, preuve sociale live | Par défaut, pour tous — pas d'option | ✅ Fait (26/09) — voir 10.1. Tests : `analytics/tests.py::LivePulseTests` (9) + parcours navigateur Playwright (stock qui baisse sans rechargement, preuve sociale, pré-remplissage, « Pas vous ? », 390 px sans débordement). |
| Quota de places strict (pertinent billetterie/événementiel) | **Option vendeur**, désactivée par défaut | 📋 À faire (post-audit) |

### 10.4 — Billetterie & confirmation de livraison par QR (optionnel, post-lancement)

Principe décidé le 23/09 : les deux fonctionnalités sont des **options au choix
du vendeur**, jamais imposées. Non bloquantes pour le lancement.

| Fonctionnalité | Activation | Statut |
|---|---|---|
| QR de confirmation livraison (paiement sur place) : jeton signé (`django.core.signing`) à usage unique, scan caméra navigateur (`getUserMedia` + `jsQR`) dans l'app vendeur déjà installée, lié à `Delivery` (UUID déjà en place) | **Option vendeur** (réglage boutique ou par vente), désactivée par défaut | 📋 À faire — non bloquant pour le lancement |
| Billetterie événementielle : module distinct (contrôle d'accès, pas logistique), quota strict pertinent ici | **Choix du vendeur à la création** : type de vente « Vente classique » / « Événement » (pas une simple case à cocher) | 📋 À faire — non bloquant, piste d'extension produit |

---


## Ce qui n'existe PAS (lacunes résiduelles réelles)

### 1. F3 "Sales Drawer" — statut à reconfirmer
Le code contient déjà un composant "drawer" (bottom-sheet Alpine.js `orderDrawer` +
`interest-drawer-w`/`interest-drawer-end`) dans `templates/analytics/flash_sale_public.html`,
antérieur à la note "zéro code" du 18/07. Voir `docs/PROJECT_SPEC.md` — reste à confirmer
avec le product owner si c'est bien ce que désignait le label externe "F3 Sales Drawer".

### 2. Démo — `seed_demo` et flag `is_demo`
`seed_demo`, reset automatisé hebdomadaire, badge "DÉMO" visible sur `SellerProfile` :
non implémentés. `docs/DEMO_PLAN.md` (qui les décrivait comme facultatifs) a été retiré
du dépôt (voir § `core/`) — à recréer si un usage showroom partenaires est décidé.

### 3. Passage de la CSP en mode bloquant
**Phase 1 faite au sprint gouvernance B (26/09)** : plus aucun `on*=` ni `<script>`
inline dans les templates (44 + 15 migrés vers `static/js/hf-base.js`, `hf-public.js`,
`hf-seller.js`, `hf-charts.js` ; garde-fou `core/tests_csp.py`), policy dans
`config/settings/_csp.py` : `script-src 'self' 'unsafe-eval'` (Alpine standard,
`@alpinejs/csp` écarté), `CSP_REPORT_URI` par env. **Toujours `CSP_REPORT_ONLY = True`.**
Mode bloquant testé localement sans violation (26/09) ; bascule en prod = étape 6 de
`docs/RUNBOOK_JOUR_J.md`, après 0 violation mesurée sur staging. Voir
`GOVERNANCE_SECURITE.md` catégorie 4.

### 4. Sauvegardes — exécution réelle
Code complet au 24/09 (dump, copie hors-site **chiffrée age**, orchestration
`backup_nightly.sh`, cron prêt dans `infra/cron/`) ; rien n'a encore tourné sur le VPS
(ADR-0001, décisions 3-4).

## Résolu depuis la dernière révision (09-09)

### Sprint gouvernance A (24/09)
Chiffrement age dans `copy_offsite.sh` ; `infra/scripts/backup_nightly.sh` + `infra/cron/hayaflash-backup`
(non installé) ; Sentry staging opt-in (`config/settings/_sentry.py`) ; veille CVE
`.github/workflows/deps-audit.yml` (pip-audit hebdo) ; registre `docs/INCIDENTS.md` ;
`GOVERNANCE_SECURITE.md` remis à jour (PR #16/#20/#21 n'y étaient pas reflétées).

### Rappel automatique aux inscrits (`SaleInterest`)
Ajouté : champ `SaleInterest.reminded_at` (migration `flash_sales/0010_saleinterest_reminded_at.py`),
tâche `flash_sales.send_pending_sale_reminders` (toutes les 5 min, dans `CELERY_BEAT_SCHEDULE`)
qui trouve les inscrits non relancés dont la vente `SCHEDULED` ouvre dans l'heure, appelle
`notifications.send_sale_reminder` et marque `reminded_at` pour éviter les doublons.
**Migration non appliquée automatiquement** — lancer `python manage.py migrate` après déploiement.

---

## Dépendances installées (`requirements.txt`)

```
Django==5.2.13
djangorestframework==3.16.1
django-redis==5.4.0
django-cors-headers==4.9.0
django-htmx==1.27.0
celery==5.4.0
redis==5.2.1
django-celery-beat==2.9.0
qrcode==8.2
argon2-cffi==23.1.0
sentry-sdk[django]==2.28.0
django-debug-toolbar==5.2.0
gunicorn==25.3.0
psycopg2-binary==2.9.11
python-dotenv==1.2.2
whitenoise==6.12.0
Brotli==1.1.0            # ajouté 14/09 — précompression Brotli par WhiteNoise en plus de gzip
django-csp==3.8          # ajouté 14/09 — Content-Security-Policy (Report-Only, voir § Performance & SEO)
pillow==12.2.0
dj-database-url==2.3.0
requests==2.33.1
```

---

## Tests existants

| App | État |
|-----|------|
| orders | ✅ Présent (delivery intégré) |
| delivery | ✅ Présent (dashboard tests) |
| analytics | ✅ Présent |
| payments | Présent |
| accounts | Présent |
| flash_sales | Présent |
| products | ✅ Renforcé — `products/tests_quick_publish.py` (46 tests : modèles, API bulk-update/catalog/duplicate/upload/archive/delete, mode admin, non-régression checkout) |
| core | Présent |
| subscriptions | ✅ Renforcé (fail-closed, CANCELLED, expiry, webhooks Orange Money — merge effectif 18/09) |
| notifications | À compléter |
| E2E | ❌ Absent |

> Suite complète relancée le 23/09 sur `main` après les correctifs Phase 10.0
> (`manage.py test --settings=config.settings.test`) : **173 tests, OK (3 skipped)**
> — 185 attendus avec les tests ajoutés le 23/09 (calendrier, boutique, manifests). (Le 20/09 : 169 tests au total.)
> Couverture non remesurée (`--cov-fail-under=60` dans la CI, pas de rapport détaillé
> regénéré pour ce fichier).

---

## Performance & SEO (chantier ouvert le 13/09, exécuté le 14/09)

Contexte complet : `docs/AUDIT_PERFORMANCE_SEO.md`. Détail de maintenance du
build front : `docs/FRONTEND_VENDORING.md`.

| Action | État |
|---|---|
| Vendoring Tailwind (build CLI purgé, remplace `cdn.tailwindcss.com`), HTMX 2.0.0, Alpine 3.14.9 (version figée), Lucide 0.462.0 (version figée, remplace `@latest`) | ✅ Fait (14/09) — `static/vendor/`, référencé dans `templates/base.html` |
| Auto-hébergement des polices Inter (`base.html`) et Poppins (`core/home.html`), suppression de `fonts.googleapis.com` | ✅ Fait (14/09) — `static/fonts/` |
| `loading="lazy"`/`decoding="async"` sur les images produits below-the-fold, `fetchpriority="high"` sur les covers above-the-fold | ✅ Fait (14/09) — `flash_sale_public.html`, `public_detail.html`, `public_calendar.html`, `client_order.html`, `detail.html`, `_sale_list_section.html`, `seller/home.html` |
| Redimensionnement automatique des images à l'upload (max 1600px, best-effort) | ✅ Fait (14/09) — `core/services/image_optimize.py`, câblé dans `FlashSale.save()` et `ProductMedia.save()` |
| `robots.txt` + `sitemap.xml` (home, `/ventes/`, ventes live/programmées, vendeurs actifs) | ✅ Fait (14/09) — `core/sitemaps.py`, routes dans `config/urls.py` |
| `<link rel="canonical">` sur `/ventes/<slug>/` vers `/f/<slug>/` (duplication de contenu — voir `CLAUDE.md` point 14) | ✅ Fait (14/09) |
| Brotli (en plus de gzip) sur WhiteNoise | ✅ Fait (14/09) — `Brotli` dans `requirements.txt`, activation automatique par WhiteNoise |
| Content-Security-Policy | 🟡 **Report-Only**, phase 1 faite (26/09, sprint B) — `script-src 'self' 'unsafe-eval'` sans `'unsafe-inline'`, JS inline migré vers `static/js/`, `CSP_REPORT_URI` par env, policy dans `config/settings/_csp.py`. Mode bloquant = runbook étape 6. |
| Tree-shaking Lucide (356 Ko → ~15-20 Ko estimé, ~67 icônes utilisées sur les ~1500 de la lib) | ❌ Pas fait — nécessite de pouvoir tester visuellement en live |
| Migration `flash_sales/0010_saleinterest_reminded_at` | ✅ Appliquée (confirmé `showmigrations` le 18/09) |
| Suite de tests relancée | ✅ Relancée le 18/09 — 118 passed, 3 skipped |

---

## Prochaines priorités suggérées

Recoupé avec `GOVERNANCE_SECURITE.md` § Synthèse des priorités (plus détaillé sur la partie sécurité/infra) :

1. **Brancher le disque externe sur le VPS** et lancer une première exécution réelle de `infra/scripts/backup.sh` → `copy_offsite.sh` → `restore_test.sh` (voir ADR-0001) — rien de tout ça n'a encore tourné en conditions réelles.
2. ~~Chiffrer les sauvegardes hors-site~~ — fait le 24/09 (age asymétrique, sprint gouvernance A).
3. **Retirer `if: false`** sur `deploy-staging`/`deploy-prod` (`.github/workflows/deploy.yml`) une fois le VPS prêt.
4. **Durcissement VPS** (fail2ban, ufw, SSH par clé) — à vérifier par SSH dès qu'un accès est disponible (`GOVERNANCE_SECURITE.md` catégorie 7).
5. **Passage de la CSP en mode bloquant** (`CSP_REPORT_ONLY=false` dans le `.env` prod) : décision prise (`'unsafe-eval'` conservé, JS inline retiré au sprint B) ; reste à mesurer 0 violation sur staging via `CSP_REPORT_URI` (runbook étape 6).
6. **Clarifier F3 "Sales Drawer"** avec le product owner en montrant le code existant (`orderDrawer` dans `flash_sale_public.html`) : confirme-t-il le label, ou s'agit-il d'autre chose ?
7. **Décider du sort des items démo** (`seed_demo` à réécrire pour le schéma actuel, `is_demo`, reset auto, badge DÉMO) si un usage showroom partenaires est prévu.
8. **Audit fonctionnel navigateur** (Phase 10.0, ci-dessus) avant d'activer le
   déploiement continu — corriger ce qui est cassé pendant que `deploy-staging`/
   `deploy-prod` sont encore en pause plutôt qu'après.
9. **PWA acheteur** (Phase 10.2) : corriger le bug de manifest partagé
   (`start_url: /seller/` hérité par les pages acheteur) avant toute
   communication invitant les clients à installer l'app.
