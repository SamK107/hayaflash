# CLAUDE.md — HayaFlash

> Source de vérité technique pour Claude (Cowork / Claude Code).
> Mis à jour le 2026-09-13. Basé sur audit direct du code source.
> **Ne pas modifier sans avoir d'abord lu le code réel.**
>
> Note : la version précédente (13/07) n'avait jamais été mise à jour depuis le
> tout premier commit du projet — elle décrivait l'état d'avant la Phase 7
> (pas de QR code, pas d'admin plateforme, etc.) alors que tout ça existe et
> fonctionne depuis. Cette révision aligne le fichier sur le code réel.

---

## Release readiness (mise en production)

Tant qu'une release est en préparation (suivi ouvert dans `docs/releases/`) :

- **Au début de chaque session** : lire `GOVERNANCE_RELEASE.md`, puis le suivi
  en cours (`docs/releases/v1.0.0-rc1.md`, ou la version la plus récente de
  `docs/releases/`).
- **À chaque item traité** : mettre à jour son statut (⬜ 🔄 ✅ ❌) **et** sa
  preuve dans le suivi (fichier:ligne, nom de test, n° de PR, rapport dans
  `docs/releases/reports/`).
- **Jamais ✅ sans preuve.**
- **Tout écart constaté** (code ≠ doc, exigence non tenue, test manquant) →
  nouvelle ligne dans le « Registre des findings » du suivi, avec sa
  référence fichier:ligne ; pas de correction « au passage ».
- **Aucune action sur le VPS** (SSH, Docker, Nginx / HestiaCP, cron, pare-feu,
  base de données, fichiers) sans validation explicite du mainteneur pour
  cette action précise. services.symain.africa, sur le même VPS, ne doit
  jamais être impacté.

---

## Projet

Application Django de ventes flash mobiles (Mali). Les vendeurs créent des ventes limitées dans le temps ; les clients commandent depuis une page publique partageable via WhatsApp.

---

## Stack

```
Backend  : Django 5.2 · DRF 3.16 · Celery · Redis
Frontend : HTMX 2.0.0 · Alpine.js 3.14.9 · Tailwind CSS (build statique, vendorisé)
DB dev   : SQLite
DB prod  : PostgreSQL
Infra    : Docker · Gunicorn · Nginx · GitHub Actions CI/CD
```

> **14/09** : plus aucune dépendance front chargée depuis un CDN externe
> (unpkg / jsdelivr / cdn.tailwindcss.com / fonts.googleapis.com) — tout est
> vendorisé dans `static/vendor/` et `static/fonts/`, servi par WhiteNoise.
> Voir point 12.

---

## Structure des apps

```
accounts/       → User (phone E.164) + SellerProfile (seller_code, public_slug, bio, avatar)
analytics/      → ShareLink/ShareEvent (tracking WhatsApp), QR code (services/qrcode.py),
                  reporting MEDIUM/PRO (services/reporting.py), pages publiques SEO
config/         → Settings multi-env, Celery, URLs, API router
core/           → Home page, slugs centralisés, AuditLog, dashboard staff /platform-admin/
delivery/       → Modèle Delivery (GPS, COD, audio_note), dashboard HTMX livraisons
flash_sales/    → FlashSale + SaleInterest, CRUD vendeur, tâches Celery auto open/close +
                  rappel automatique aux inscrits (send_pending_sale_reminders)
notifications/  → Modèle Notification, services WhatsApp/SMS, tâches Celery
orders/         → Order + OrderItem, create_order() idempotent, dashboard LIVE HTMX
payments/       → PaymentTransaction + LedgerEntry (COD V1, mock provider)
products/       → Product + ProductMedia + ProductVariant + StockMovement
subscriptions/  → Plan FREE/MEDIUM/PRO (BUSINESS prévu, SPEC_05), Subscription, SubscriptionPayment
                  (Orange Money), admin Django (simulation de plan sans paiement réel)
partners/       → Programme partenaires (créateurs de contenu) : Partner, Referral (lien personnel
                  /r/<code>/, cookie hf_ref, premier lien gagnant), CommissionEntry (30 % du net),
                  Payout, acceptations immuables. Règles : docs/releases/reports/partenaires_regles.md
distrib/        → Grossistes et revendeurs (Distrib V1, interrupteur DISTRIB_ENABLED) ; spec
                  docs/specs/SPEC_03_DISTRIB_V1.md
studio/         → HayaStudio V1 (détourage rembg `silueta`, affiches, appliquer au produit, lot) : **dans `main`, désactivé** ; seul `4702bd6` (envoi fiable des photos, task/hayastudio-v1) reste hors `main` (docs/specs/SPEC_09_HAYASTUDIO_V1.md ; interrupteur `STUDIO_ENABLED` faux par défaut)
```

Décisions de référence V2 : `docs/EXECUTION_V2.md` (prévaut sur le brief de gouvernance v2).

---

## Commandes essentielles

```bash
# Dev
python manage.py runserver --settings=config.settings.dev
python manage.py migrate
python manage.py createsuperuser
# HTTPS local (mkcert, port 8443) pour tester la PWA sur téléphone — voir docs/DEV_HTTPS_MOBILE.md
python manage.py runserver_https --settings=config.settings.dev

# Celery (deux terminaux séparés)
celery -A config worker -l info
celery -A config beat -l info

# Tests
pytest --ds=config.settings.test
python manage.py check

# Docker (dev local)
docker-compose up
```

---

## URLs principales

| URL | Description |
|-----|-------------|
| `/admin/` | Django admin standard |
| `/platform-admin/` | Dashboard pilotage plateforme (staff only) — MRR, vendeurs, abonnements |
| `/seller/` | Dashboard vendeur (authentifié) |
| `/seller/flash-sales/` | CRUD ventes flash |
| `/seller/flash-sales/analytics/` | Reporting MEDIUM (30j) / PRO (annuel + top produits) |
| `/seller/flash-sales/<pk>/interests/` | Réservations d'intérêt par vente |
| `/orders/dashboard/` | Dashboard LIVE commandes |
| `/orders/seller/deliveries/` | Dashboard livraisons HTMX |
| `/f/<slug>/` | Page publique vente flash (SEO + commande) |
| `/f/<slug>/qrcode/` | QR code de la vente (JSON, auth vendeur) |
| `/s/<slug>/` | Page publique vendeur |
| `/ventes/` | Liste publique des ventes en direct / à venir (lignes compactes, rafraîchie par HTMX) — start_url de l'app acheteur |
| `/billing/` | Abonnements vendeur |
| `/health/` | Healthcheck (alias racine, anonyme — voir point 8) |
| `/api/v1/` | API REST (DRF) |

---

## Conventions

- **FBV partout** (pas de CBV). Services dans `app/services/`.
- **Pages vendeur** : décorateur `accounts.access.seller_required` (au lieu de `login_required`) dès qu'une vue lit `request.user.seller_profile`. Compte sans boutique → `/platform-admin/` (staff) ou `/seller/` (page explicative), jamais de 500 ; fragments HTMX / JSON → 403. Tests : `accounts/testing_helpers.NoSellerProfileMixin`.
- **Pas de `Model.objects.create()`** pour `Order` — utiliser uniquement `orders.services.create_order.create_order()`.
- **Migrations data séparées** des migrations schema.
- **HTMX** pour les mises à jour partielles (dashboard LIVE, livraisons).
- **Alpine.js** pour l'état local UI (countdown, GPS, vocal, modals).
- Design system : primary `#E63946`, gold `#FFB800`, success `#22C55E`, bg `#F5F5F5`.

---

## Points clés à connaître

1. **Vocal client** = deux mécanismes coexistent : `SpeechRecognition` navigateur → transcription texte dans `Delivery.address_text`, **et** un enregistrement audio réel (`audio_base64` envoyé par le client, décodé et stocké dans `Delivery.audio_note` via `_attach_audio_note()`, best-effort — un échec de décodage ne bloque jamais la commande).
2. **Audio vendeur** = `FlashSale.description_audio` et `Product.description_audio` (FileField WebM/OGG), enregistré par le vendeur, lu par les clients.
3. **Partage** = WhatsApp (`wa.me` + `api.whatsapp.com`) + QR code (`analytics/services/qrcode.py`, vue `flash_sale_qr_view`, `/f/<slug>/qrcode/`) + Web Share API (`navigator.share()`, bouton complémentaire visible si `'share' in navigator`, sur `flash_sale_public.html` et `seller_public.html`). Le bouton WhatsApp reste le seul trackable via `ShareEvent`.
4. **Admin plateforme** = `django.contrib.admin` **+ vue custom** `/platform-admin/` (`core/views.py:platform_admin_dashboard`, `@staff_member_required`) : vendeurs actifs, ventes live, MRR, revenu YTD, résumé remittance Orange, derniers paiements.
5. **`SubscriptionPayment`** **est enregistré** dans l'admin Django (`SubscriptionPaymentAdmin` — filtres status/plan/provider). `SubscriptionAdmin` expose aussi des actions de simulation de plan (Gratuit perpétuel / Medium 90j / Pro 90j) sans paiement réel — pratique pour la démo/support.
6. **Tarifs, quotas, durées, fonctionnalités des plans** : en base (`PlanConfig`, admin « Configuration des plans », sans redéploiement) et lus **uniquement** via `subscriptions/services/plans.py` (`get_official_price`, `get_price` / `get_price_quote(plan, seller)`, `get_monthly_limit`, `get_duration_days`, `get_features`, `plan_offers`) — **jamais via des constantes** (`PLAN_PRICES`, `PLAN_MONTHLY_SALES_LIMIT`, `PLAN_FEATURES`, `SUBSCRIPTION_DURATION_DAYS` n'existent plus) ni en dur dans un template (tags `{% plan_price %}` / `{% plan_quota_label %}`, garde-fou `subscriptions/tests_plans.py`). Valeurs initiales : FREE 0 / 3 ventes, MEDIUM 2 000 / 10, PRO 5 000 / illimité, 31 jours ; si la base est illisible, secours `DEFAULT_*` + `logger.error` (quota toujours appliqué). Un changement de tarif ne touche que les **nouveaux** paiements (`SubscriptionPayment.amount` fige le montant). **Montants** : FCFA entiers partout, jamais de centimes — champs monétaires en `DecimalField(decimal_places=0)`, serializers sans décimales, montant envoyé tel quel à Orange Money (2000 = 2 000 FCFA) ; ne jamais multiplier ou diviser par 100.
7. **Stats avancées MEDIUM/PRO** déclarées dans `PLAN_FEATURES`, différenciées dans l'UI via `/seller/flash-sales/analytics/` (gate sur `sub.has_stats`).
8. **Quota d'abonnement (`subscriptions/services/limits.py`)** est fail-closed : toute exception pendant la vérification bloque la création de vente plutôt que de l'autoriser silencieusement (loggé via `logger.exception`). Une vente `CANCELLED` libère son slot de quota. Un abonnement PRO/MEDIUM expiré retombe sur la limite FREE.
9. **Healthcheck** (`config/api_urls.py:health` : DB + cache + battement Celery `core.celery_heartbeat`, check `celery` informatif sauf `HEALTH_CELERY_REQUIRED=true`) doit rester `@permission_classes([AllowAny])` et accessible à la fois sous `/health/` (racine, alias dans `config/urls.py`, ciblé par Dockerfile/compose/nginx) et `/api/v1/health/` — ne pas réintroduire `IsAuthenticated` dessus, ça casse tous les healthchecks infra silencieusement (403, pas d'erreur visible sans creuser).
   **Piège lié — `{% include ... only %}` et `{% csrf_token %}`** : le mot-clé `only` isole le sous-template inclus et lui retire `request` + tous les context processors, dont celui du CSRF. `{% csrf_token %}` ne lève alors aucune erreur — il rend juste une chaîne **vide** (aucun `<input>`), avec seulement un `UserWarning` en DEBUG ("context did not provide the value"). Bug réel trouvé dans `templates/delivery/partials/delivery_list.html` (14/09, PR #13) : le formulaire POST classique "En livraison" avait donc zéro champ `csrfmiddlewaretoken`, échouant en 403 "CSRF token missing" — alors que les boutons HTMX voisins fonctionnaient (header `X-CSRFToken` poussé globalement par `base.html`, lu depuis le cookie en JS, indépendant du HTML rendu). Ne jamais mettre `only` sur un `{% include %}` qui contient (ou peut contenir, via un sous-include) un `{% csrf_token %}`. `django.test.Client` **désactive la vérification CSRF par défaut** — utiliser `Client(enforce_csrf_checks=True)` pour détecter ce type de bug en test (voir `delivery/tests.py::SellerDeliveryActionFormCsrfTests`).
10. **CI/CD** : `.github/workflows/deploy.yml` = `test → build → deploy-staging → deploy-prod` chaînés (même fichier, `needs:` — pas de dépendance inter-workflow fiable sur GitHub Actions). `deploy-staging`/`deploy-prod` ont `if: false` (**déploiement VPS mis en pause volontairement le 13/09** — retirer la ligne quand le VPS est prêt : `docker login ghcr.io`, secrets `STAGING_*`/`PROD_*`, `/srv/hayaflash/.env`). L'image est poussée sur GHCR taguée au SHA exact + tag mobile `staging-latest`. `infra/scripts/deploy.sh` gère le rollback automatique (tag précédent) si le smoke test échoue — ne défait pas les migrations DB (forward-only).
11. **F3 "Sales Drawer"** : incertitude de gouvernance non résolue — un composant drawer (`orderDrawer`, `templates/analytics/flash_sale_public.html`) existe, mais rien ne confirme que c'est ce que désignait ce label externe. Voir `docs/PROJECT_SPEC.md` § Incertitudes.
12. **Vendoring front (14/09)** : Tailwind/HTMX/Alpine/Lucide/polices Inter+Poppins ne sont plus chargés depuis un CDN — build/téléchargement figé dans `static/vendor/` et `static/fonts/`, référencés via `{% static %}` dans `base.html`/`home.html`. Pour reconstruire le CSS Tailwind après un changement de classes dans les templates : voir `docs/FRONTEND_VENDORING.md`. Une `Content-Security-Policy` est active en **Report-Only** (`CSP_REPORT_ONLY = True`, policy dans `config/settings/_csp.py`). Depuis le sprint gouvernance B (26/09), `script-src 'self' 'unsafe-eval'` **sans `'unsafe-inline'`** : **aucun `<script>` inline ni attribut `on*=` dans les templates** (garde-fou `core/tests_csp.py`). Le JS va dans `static/js/` (`hf-base.js` = commun + actions déclaratives `data-hf-confirm`/`data-hf-copy`/`data-hf-show`…, `hf-public.js`, `hf-seller.js`, `hf-charts.js`), les données serveur passent par `data-*` ou `|json_script`. Les directives Alpine (`x-data`, `@click`) restent autorisées (`'unsafe-eval'`). Mode bloquant = étape 6 de `docs/RUNBOOK_JOUR_J.md`.
13. **Images produits/couvertures** : redimensionnées automatiquement à l'upload (max 1600px, `core/services/image_optimize.py`, appelé depuis `FlashSale.save()` et `ProductMedia.save()`) — best-effort, ne bloque jamais l'upload en cas d'échec Pillow (même philosophie que `_attach_audio_note()`).
14. **`/ventes/<slug>/`** redirige en **301 vers `/f/<slug>/`** (24/09) — l'ancien doublon (`flash_sales/public_detail.html`, supprimé) affichait l'état d'après le statut brut (« EN DIRECT », prix, bouton Commander sur des ventes terminées). `/f/<slug>/` est la seule page publique d'une vente.
15. **Visibilité publique = règle de commande** : « en cours » / « programmée » se calculent par l'**heure** (`flash_sales.services.ordering.live_now_q()` / `upcoming_q()`, alignés sur `assert_flash_sale_accepts_orders`), jamais par le statut seul — le statut LIVE/SCHEDULED n'est basculé que par Celery beat (`auto_open`/`auto_close`), absent en dev et possiblement en retard en prod. À utiliser pour toute nouvelle liste de ventes (calendrier `/ventes/`, boutique `/s/`, API publique, sitemap, dashboard vendeur).
16. **Tarif spécial par vendeur** (`SellerPriceOverride`, admin « Tarifs spéciaux vendeurs ») : prix temporaire pour UN vendeur (test de paiement réel à 100 FCFA, pilote, partenaire, promo) — ≥ 100 FCFA, ≤ prix officiel, 30 j max, `max_uses`. Montant choisi **côté serveur** à l'initiation (`get_price_quote`), jamais lu du formulaire ; `uses_count` +1 seulement au succès (webhook) ; durée spéciale possible ; refusé si le vendeur a un abonnement payant actif. `SubscriptionPayment.is_special_price` / `price_override` ; les paiements de motif `test` sont **exclus du CA** (`platform_reporting.revenue_payments()`). Procédure : `docs/RUNBOOK_TEST_PAIEMENT.md`.

17. **Plusieurs piles sur le VPS (18/10)** : `docker-compose.production.yml` est unique, chaque clone a **son** `.env` à côté (`env_file: .env`). Nom de projet / port / image viennent de `HAYAFLASH_PROJECT` / `HAYAFLASH_HTTP_PORT` / `DOCKER_IMAGE` (défauts = staging : `hayaflash`, 8020, `hayaflash:latest` — ne jamais les changer, la base de staging repartirait vide). Prod : `/srv/hayaflash-prod`, `hayaflash-prod`, 8021. Contrôle : `infra/scripts/check_stack_isolation.sh <dossier>`. Déploiement manuel : `infra/scripts/deploy_vps.sh <dossier>` (l'ancien `deploy.sh` GHCR est en pause). Sauvegardes : `backup.sh` / `restore_test.sh` / `restore.sh` + `docs/SAUVEGARDES.md`. `prod.py` refuse de démarrer si `HAYAFLASH_ALLOW_DEMO_SEED=1` avec un hôte de prod. Nginx résout `web` dynamiquement (`$hf_upstream`) : plus de 502 après recréation de `web`.

18. **Avant production (18/10)** : un numéro de cliente est **bloqué après 3 livraisons en échec en 30 jours** (`orders/services/unhonored.py`, constantes `UNHONORED_ORDERS_THRESHOLD` / `UNHONORED_WINDOW_DAYS`, clé = 8 derniers chiffres ; la vendeuse débloque pour sa boutique, l'admin globalement ; une commande annulée ne compte pas). **Aucun SMS au lancement** : `SMS_NOTIFICATIONS_ENABLED` est faux par défaut (envoi et rappels inactifs), ne rien promettre de SMS dans les textes. Staging non indexable automatiquement (`SITE_NOINDEX` : tout hôte non production → `robots.txt` interdit + `X-Robots-Tag`), `www.hayaflash.com` → 301 vers `hayaflash.com` (`core/middleware.py`), HSTS 180 jours sans `includeSubDomains` ni `preload`. Sentry : `before_send` masque téléphones et e-mails (`config/settings/_sentry.py`). Sauvegardes du PC (D:) **chiffrées avec `age`** (`docs/SAUVEGARDES.md`). Suivi : `docs/releases/POINT_PRE_PROD.md` § 6-7 et `docs/releases/reports/pre-prod-lots.md`.

19. **Saisie assistée (22/10)** : app `assist`, `/platform-admin/saisie/<seller_id>/` (staff only, `@staff_member_required`). L'équipe crée une vente (même `FlashSaleForm` + `create_flash_sale` que le vendeur : début non passé, 2 h, 3/jour, chevauchement, quota) puis ses produits (une photo = un bloc ; `create_product` + `add_product_image` + `attach_product_to_sale`, **tout ou rien** dans une transaction, FCFA entiers, prix promo < prix). Référence du message WhatsApp obligatoire, journalisée dans `AuditLog` (`assist.flash_sale_created` / `assist.product_created`, `actor` = membre de l'équipe, `is_admin_action`, `acting_for_seller_id`). Aucune migration, aucune connexion « en tant que », rien sur mot de passe / téléphone / paiement. Photos réduites côté navigateur (`static/js/hf-assist.js`, 1600 px JPEG) pour rester sous la limite Nginx de 10 Mo. Entrées : lien « Saisie » dans `/platform-admin/boutiques/` et colonne « Saisie assistée » de l'admin Vendeurs. Spec : `docs/specs/SPEC_00_SAISIE_ASSISTEE.md`.

20. **Prix barré (23/10)** : `products.services.crud.apply_sale_price(product, link)` applique en mémoire le prix de la vente sur `product.price` et expose `catalog_price`, `promo_discount` (%) et `promo_saving` (FCFA) ; utilisé par `products_for_sale()` **et** par la page `/order/` (`orders/services/client_order.py`). Calcul unique du % : `promo_discount_percent()` (aussi utilisé par le Marché). Affichage : `templates/partials/_promo_price.html` sur `/f/<slug>/` et `/order/`. Interrupteur `HAYAFLASH_PROMO_DISPLAY` (env, **vrai par défaut**) : `false` masque le prix barré, le prix facturé ne change jamais. Correctif associé : `/order/` affichait et calculait le total avec le **prix catalogue** alors que `create_order` facture le prix de la vente. Tests : `orders/tests_prix_barre.py`. Spec : `docs/specs/SPEC_01_PRIX_BARRE.md`.

22. **Phase C (03/12, branche `task/c-distrib-nettoyage`, non déployée)** : (a) annuler une commande en attente côté équipe = action d'admin « Annuler et libérer le stock » (`orders/services/admin_cancel.py`, `AuditLog` `order.cancelled_by_admin`) ; changer le statut à la main ne rend aucun stock. (b) Réactiver une boutique prolonge l'abonnement **encore actif** de la durée de la suspension, une fois par suspension (`subscriptions/services/suspension_extension.py`). (c) `FlashSale.closed_at` (migration `flash_sales.0016`) : une vente fermée n'occupe son créneau que jusqu'à la fermeture ; `end_time` n'est pas modifié ; toujours fermer par `close_sale()`. (d) Compte inactif : message distinct à la connexion seulement avec le bon mot de passe (`request.hf_inactive_login`). (e) Base de test PostgreSQL : autovacuum coupé et statistiques remises à « jamais analysée » (`core/testing_pg.py`, `conftest.py`), sinon les tests du jeu de démo Distrib deviennent jusqu'à trente fois plus lents. (f) Le jeu de démo est testé avec une horloge figée (`HF_SEED_TEST_NOW`). (g) Le journal d'audit ne se supprime pas dans l'admin.

---

## Docs de référence

| Fichier | Rôle |
|---------|------|
| `docs/CODEBASE_STATUS.md` | État réel du code par module — **mettre à jour après chaque chantier** |
| `docs/PLAN_PHASES.md` | Phases P0→P6 avec statut d'avancement |
| `docs/PROJECT_SPEC.md` | Intention produit V1 |
| `docs/ARCHITECTURE.md` | Décisions d'architecture |
| `docs/API_CONTRACT.md` | Contrat API REST |
| `docs/workflows/WORKFLOW_Px_*.md` | Workflows exécutables par phase |
| `docs/AUDIT_PERFORMANCE_SEO.md` | Audit performance/SEO/CDN (13/09) + suivi des actions |
| `docs/FRONTEND_VENDORING.md` | Comment reconstruire `static/vendor/tailwind/tailwind-hayaflash.css` après un changement de classes Tailwind dans les templates |
| `docs/RUNBOOK_JOUR_J.md` | Déploiement VPS pas à pas (audit, secrets, staging, observabilité, sauvegardes, prod) |
| `docs/RUNBOOK_BOUTIQUES_MAISON.md` | Boutiques maison : réglages, confirmation sous 48 h, rattrapage, reversement |
| `docs/SAUVEGARDES.md` | Sauvegardes, restauration, copie vers le disque D: du PC |
| `docs/RUNBOOK_TEST_PAIEMENT.md` | Test de paiement réel à 100 FCFA (tarif spécial) + changer un tarif officiel |
| `docs/EXECUTION_V2.md` | Règles d'exécution et décisions retenues V2 (source de vérité) |
| `docs/specs/SPEC_05_PLANS_ET_BUSINESS.md` | Plans, BUSINESS, confiance des boutiques, avertissement de paiement |
| `docs/ROADMAP_V2_V3.md` | Feuille de route V2 / V3, phasage en trois vagues (§ 4) |

---

## État des phases (septembre 2026)

| Phase | Nom | État |
|-------|-----|------|
| P0 | Foundation & Qualité | ✅ Terminé |
| P1 | Modèles Complets | ✅ Terminé |
| P2 | Interface Vendeur CRUD | ✅ Terminé |
| P3 | LIVE Workflow Complet | ✅ Terminé |
| P4 | Design Moderne Tailwind | ✅ Terminé |
| P5 | Notifications + Subscriptions | ✅ Terminé |
| P6 | CI/CD + Production Hardening | ✅ Terminé |
| P7 | Pro Features & Admin Plateforme | ✅ Terminé (QR code, audio_note, interests par vente, analytics MEDIUM/PRO, admin plateforme, `SubscriptionPayment` admin) |
| P8 | Performance & SEO Hardening | 🟡 En cours (14/09) — voir `docs/AUDIT_PERFORMANCE_SEO.md` et `docs/CODEBASE_STATUS.md` § Performance & SEO |

→ Détail et prochaines priorités : `docs/CODEBASE_STATUS.md`

---

## Orange Money Payment Integration (Phase 8.1 — 14/09/2026)

### Vue d'ensemble

HayaFlash intègre Orange Money (WebPay) pour permettre aux vendeurs de passer de FREE (limité) à MEDIUM ou PRO (payant).

**Flow utilisateur:**
1. Vendeur clique "Passer au plan PRO" depuis `/seller/abonnement/`
2. Affichage de confirmation (`subscriptions/checkout.html`)
3. POST avec numéro téléphone → création `SubscriptionPayment` + génération `notif_token`
4. OAuth2 token fetch + appel `/orange-money-webpay/ml/v1/webpayment`
5. Redirection vers URL de paiement Orange
6. Paiement complété → redirection vers `/billing/return/`
7. Webhook asynchrone reçu sur `/billing/webhook/orange/` → activation subscription
8. User voit page de confirmation via polling ; **vérification active** en parallèle (API `transactionstatus`) au retour sur `/billing/return/` et par la tâche Celery `subscriptions.check_pending_orange_payments` (toutes les 5 min, paiements pending < 24 h) — même activation idempotente, verrouillée (`select_for_update`)

### Règles critiques (non-négociables)

**1. Authentification webhook par notif_token**
- Les webhooks font un lookup par `notif_token` UNIQUEMENT (jamais par `order_id`)
- `notif_token` est généré et stocké **AVANT** la redirection vers Orange Money (sécurité), **puis remplacé par celui qu'Orange renvoie dans la réponse d'initiation** : Orange génère SON token (32 car.) et c'est lui qui revient dans le webhook (constaté au test réel du 27/09, HF-M-D4F26BC7). Paiements antérieurs au correctif : `python manage.py regularize_orange_notif_token` (simulation par défaut, `--apply`)
- Pas d'HMAC-SHA256 ou autre vérification cryptographique requise
- Lookup SQL: `SubscriptionPayment.objects.get(notif_token=notif_token)`

**2. Idempotence webhook**
- Si `payment.status == 'success'`, le webhook ne re-traite **PAS** le paiement
- Prévient les ré-activations si Orange Money renvoie le même webhook 2 fois
- Logging dans `WebhookLog` même pour les skips (audit trail)

**3. Stockage notif_token AVANT redirection, puis token d'Orange**
- `notif_token` doit être sauvegardé dans la DB **avant** d'appeler l'API Orange Money
- Garantit que les webhooks ultérieurs peuvent faire un lookup sécurisé
- Si la réponse d'initiation contient un `notif_token`, il remplace le nôtre (c'est celui du webhook)
- Webhook orphelin (token inconnu) : `WebhookLog` avec `payment=None`, `processed=False` (migration 0009)
- Le webhook Orange ne contient **pas de montant** (`status`, `notif_token`, `txnid` seulement, confirmé le 27/09)
- Voir `subscriptions/services/payment.py:create_orange_payment()`

**4. Longueur order_id ≤ 24 caractères**
- Orange Money retourne HTTP 400 si `order_id` > 24 chars
- Validation dans `subscriptions/services/orange_money.py:initiate_payment()`
- Format: `HF-{plan[0]}-{8 random hex chars}` (ex: `HF-M-a1b2c3d4`)

**5. @csrf_exempt UNIQUEMENT sur webhook**
- `/billing/webhook/orange/` → `@csrf_exempt` (reçoit POST du serveur Orange)
- `/billing/return/` → **PAS** `@csrf_exempt` (redirection navigateur, session utilisateur valide)
- `/billing/cancel/` → **PAS** `@csrf_exempt` (redirection navigateur, session utilisateur valide)

**6. SSL verification TOUJOURS activée**
- `requests.post(..., verify=True)` dans `subscriptions/services/orange_money.py`
- `requests` active SSL par défaut, mais documenter `verify=True` explicitement
- Jamais `verify=False` ou `REQUESTS_CA_BUNDLE` à vide

### Architecture

**Models:**
- `SubscriptionPayment`: order_id (≤24 chars), notif_token (unique, indexed), status, txn_id, etc.
- `WebhookLog`: Audit trail de tous les webhooks reçus (notif_token, status, raw_payload, processed)

**Services:**
- `subscriptions/services/orange_money.py`:
  - `_get_access_token()`: OAuth2 client_credentials
  - `initiate_payment()`: POST `/orange-money-webpay/.../pay` avec notif_token
  - `verify_callback()`: Parse webhook payload, retourne notif_token (sécurité)

- `subscriptions/services/payment.py`:
  - `_generate_order_id()`: Format court ≤24 chars
  - `_generate_notif_token()`: Token 64 hex chars
  - `create_orange_payment()`: Crée payment, génère notif_token, appelle Orange Money
  - `activate_subscription_from_payment()`: Idempotent, active subscription après paiement

**Views:**
- `subscriptions/billing_views.py:billing_callback_view()`: Webhook (`@csrf_exempt`)
  - Lookup par notif_token
  - Idempotence check (status == 'success')
  - Log dans WebhookLog
  - Activation subscription atomique

- `subscriptions/views.py:payment_callback_view()`: Webhook alternatif (historique)
  - Même logique que `billing_callback_view`
  - URL historique `/seller/abonnement/callback/` (préférer `/billing/webhook/orange/`)

**URLs stables enregistrées chez Orange Money:**
```
POST   /billing/webhook/orange/      → notification async paiement
GET    /billing/return/?order_id=... → redirection post-paiement (succès)
GET    /billing/cancel/?order_id=... → redirection post-paiement (annulation)
```

### Variables d'environnement requises

```bash
# OAuth2 client credentials
ORANGE_ML_CLIENT_ID=<ID>
ORANGE_ML_CLIENT_SECRET=<SECRET>

# Merchant
ORANGE_ML_MERCHANT_KEY=<KEY>

# Base URL pour Orange Money (HTTPS publique, pas localhost)
ORANGE_ML_BASE_URL=https://example.com

# URLs fixes (optionnel, sinon générées automatiquement)
ORANGE_ML_RETURN_URL=https://example.com/billing/return/
ORANGE_ML_CANCEL_URL=https://example.com/billing/cancel/
ORANGE_ML_NOTIFY_URL=https://example.com/billing/webhook/orange/
```

### Debugging & Monitoring

**En dev** (DEBUG=True):
- Endpoint `/seller/abonnement/debug-om/` affiche l'état de la config (visible seulement en DEBUG)
- Vérification des credentials + test OAuth2 token

**WebhookLog (audit trail):**
```python
# Consulter les webhooks reçus
from subscriptions.models import WebhookLog
logs = WebhookLog.objects.filter(status='SUCCESS').order_by('-created_at')
for log in logs[:10]:
    print(f"{log.notif_token} → {log.status} ({log.created_at})")
```

**Idempotence testing:**
```bash
# Simuler un webhook dupliqué
curl -X POST http://localhost:8000/billing/webhook/orange/ \
  -H "Content-Type: application/json" \
  -d '{"notif_token":"xxx", "status":"SUCCESS", "txnid":"yyy"}'
# Log: "Webhook already processed — notif_token=... (idempotent skip)"
```

### Points de vigilance

1. **Ne jamais logguer le notif_token en clair** (secret) — utiliser `[:16] + "..."` dans les logs
2. **Ne jamais afficher l'order_id à l'utilisateur** sur la page de paiement
3. **Webhook doit TOUJOURS retourner 200 OK** même en cas d'erreur (sinon Orange Money retry infini)
4. **order_id doit être UNIQUE** — voir la validation dans `SubscriptionPayment.save()`
5. **SSL verification JAMAIS désactivée** — auditer les appels `requests.post()` régulièrement

### Migration de la DB

```bash
python manage.py makemigrations subscriptions
python manage.py migrate subscriptions
```

Ajoute:
- Champ `notif_token` (unique, indexed) à `SubscriptionPayment`
- Change `order_id` max_length de 100 à 24
- Crée table `WebhookLog` avec indexes

21. **Module Distrib (25/10 ; fusionné dans `main`, déployé le 31/10)** : app `distrib` (grossistes / revendeurs), spec `docs/specs/SPEC_03_DISTRIB_V1.md` (Avenant A §15 prioritaire), fonctionnement/réglages/retour arrière dans `distrib/README.md`, recette dans `distrib/STAGING_CHECKLIST.md`. **Interrupteur `DISTRIB_ENABLED` (faux par défaut dans le code)** : **`True` en production et en staging depuis le 31/10/2026, intentionnel** (test du parcours fictif grossiste/revendeuse ; données de test purgées depuis) ; coupé = `/distrib/*` en 404, aucun bandeau, signal et tâches inertes, planning beat non chargé (lancer la suite complète **sans** cette variable ; les tests `distrib` l'activent via `override_settings`). Règles à ne pas casser : (a) **une commande n'échoue jamais à cause de Distrib** (signal `post_save(Order)` + `on_commit` + `try/except`, réconciliation beat 5 min) ; (b) `distrib` n'écrit jamais dans `orders/`, `payments/` ni dans les services `products` (appel autorisé) — « Pas livré » ne touche ni `Order` ni stock (R1) ; (c) montants FCFA entiers, relevés **calculés** (aucun champ montant saisi), références Orange Money nettoyées/bornées ; (d) présomption de livraison à `auto_confirm_hours` (72 h) après `confirmed_at`, `paid_confirmed` jamais rétrogradé hors correction staff journalisée (`DistribCorrection`) ; (e) code à 4 chiffres de la cliente jamais visible côté grossiste/revendeur ; (f) plafonds : seules les **nouvelles** allocations/importations sont bloquées ; (g) **indice de fiabilité (§15.5) visible du staff seulement** (`/distrib/pilotage/`), aucune sanction automatique ; (h) écrans HTMX 30 s via fragments `.../direct/` (`no-store`), `static/distrib/live.js` suspend le rafraîchissement pendant la saisie ; pas de script inline (CSP), pas de saisie libre hors motif « Autre ». Hors périmètre §8 touchés avec dérogation : `templates/seller/home.html`, `templates/orders/client_order.html`, `templates/base.html` (1 ligne chacun). **Dérogations ajoutées le 26/10 (recette locale : le tiroir de `/f/<slug>/`, parcours principal, ne donnait aucun code de confirmation)** : `templates/analytics/flash_sale_public.html` (1 `include` dans le bloc « Commande envoyée » du tiroir : sans lui le tiroir n'avait aucun point d'ancrage pour afficher le code) et `static/js/hf-public.js` (`orderResult: null` + `this.orderResult = data` dans `orderDrawer` : le tiroir jetait la réponse de `/api/v1/orders/`, donc l'identifiant de commande dont `/distrib/recu/` a besoin). Page `/f/` servie en cache : aucun jeton CSRF dans son HTML, `receipt.js` le demande à `/distrib/jeton/` (60/10 min/IP). Quotas de confirmation cliente : **seuls les échecs comptent** (5/h/numéro, 20/h/IP) ; `hf_rc` / `hf_receipts` s'effacent quand plus aucun reçu n'est ouvert. P9 (filtre Distrib dans `platform-admin/boutiques/`) volontairement non faite. **Accès et filtres (06/11)** : barre de filtre côté navigateur sur Stock et Relevés (`distrib/static/distrib/filter.js`, attributs `data-dx-*`, aucune requête serveur) ; lien « Grossistes » vers `/distrib/pilotage/` dans `/platform-admin/` (si `DISTRIB_ENABLED`) ; grossiste actif redirigé vers `/distrib/` après `/login/` sans `next` (`core/views.py:_post_login_redirect_target`, staff sans boutique toujours vers `/platform-admin/`) ; lien « Espace grossiste » sur `/login/` ; manifest PWA dédié `static/manifest-distrib.json` (id/start_url `/distrib/`) choisi par `core/context_processors.pwa_install` pour `/distrib/*`. Dérogations hors §8 : `core/views.py`, `core/context_processors.py`, `templates/base.html`, `templates/accounts/login.html`, `templates/core/platform_admin.html`. Tests : `distrib/tests_filters_access.py`.

22. **Phase B (01/12)** : (a) **boutique suspendue = lecture seule** : `accounts.middleware.SuspendedShopReadOnlyMiddleware` refuse toute écriture par défaut ; une nouvelle action **cliente, de compte ou de données personnelles** doit entrer dans `WRITE_ALLOWED_VIEWS` (`/distrib/` est exempté, sauf l'import de produit `distrib:reseller_import`, listé dans `WRITE_BLOCKED_VIEWS`) ; `config/settings/test.py` a sa propre liste `MIDDLEWARE` et de context processors. Ses commandes en attente n'expirent pas ; à la réactivation, 48 h repartent de l'entrée d'audit `shop.reactivated`. (b) **BUSINESS non souscriptible** : `plans.BUSINESS_OPEN = False` ; ne le lever que selon SPEC_05 § 2.3 ; prérequis restants dans `docs/specs/B_SPEC.md` § 5.5. (c) **F12** : paramètre `s` (`wa`, `qr`, `marche`) enregistré dans `analytics.OrderSource` par `submit_public_order_api` (best-effort, hors `create_order`) ; aucun écran.

---

22. **Alertes d'inscription (04/12 ; branche `task/d-alertes-inscription`, F-179)** : `accounts/services/signup.py` (origine, audit `seller.registered`, alerte, chiffres, prise en charge). **Tout nouveau chemin qui crée un `SellerProfile` doit renseigner `signup_origin`** (`team` pour admin et seeds ; défaut `unknown`). Rien de ce service ne doit faire échouer une inscription (points de sauvegarde + `try/except`, e-mail après commit). Journaux et e-mail sans téléphone ni mot de passe. `TEAM_ALERT_EMAILS` vide = désactivé ; `HAYAFLASH_PUBLIC_BASE_URL` (désormais lu par `base.py`) prime sur l'hôte de la requête. Procédure quotidienne : `docs/RUNBOOK_JOUR_J.md`.

---
23. **Étape 1 (26/12, sur `integration/spec06-fil`, non déployée)** : tout est sous interrupteur, coupé par défaut.
(a) `DISTRIB_COMMISSION_V2_ENABLED` / `DISTRIB_CLIENT_NOTE_ENABLED` : commission calculée dans
`distrib/services/commission.py` seul, écrite par `_mark_paid` ; boutique maison = 0 non facturable ;
migration `distrib/0002` ; inventaire avant activation : `python manage.py lister_commission_lot_a`.
(b) `HAYAFLASH_ASSISTED_SALE` (écran « Publier ma vente », titres et description automatiques) et
`HAYAFLASH_MARKET_WINDOWS_ENABLED` (plages du marché, grille `MarketWindow` et case « Marché libre »
`MarketSettings` dans l'admin). Toute nouvelle liste publique de ventes applique
`flash_sales.services.sale_products.listable_sales_q()` et tout nouveau bouton de partage `is_empty_sale()`.
(c) HayaStudio reste désactivé ; étage Docker `studio` réparé (F-229).

---

## Règles SDD (priment sur tout skill Superpowers)

- Jamais de push, merge vers main/integration/v2, force push ni déploiement sans ordre explicite d'Alex.
- À la fin d'une branche (finishing-a-development-branch) : toujours « garder la branche », jamais merge ni PR.
- Aucune action sur staging/prod ni sur le VPS sans consentement explicite d'Alex. Pas d'accès SSH.
- Travail dans des worktrees C:\projets\hf-<tâche>, branches task/*.
- Lint : ruff check . --select E,F,W --ignore E501 (commande exacte de la CI). Ne jamais abaisser un contrôle CI.
- Tests : ciblés pendant le travail, une seule suite complète en fin de tâche (pytest --ds=config.settings.test).
- Specs dans docs/specs/<phase>_SPEC.md, plans dans docs/specs/<phase>_PLAN.md, journaux dans docs/releases/reports/pending/.
- Règles d'arrêt a–g de docs/EXECUTION_V2.md : s'arrêter et poser la question à Alex.
- Ne pas modifier les CGU. Paiements hors plateforme.
- Signaler à Alex toute tâche très coûteuse en jetons avant de la lancer.
