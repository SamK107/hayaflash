# Audits A1, A2, A3 (SPEC_06 § A)

Date : 06/12/2026. Branche `task/spec06-confirmation`, base `c37b26d`. Lecture du code uniquement, aucun code modifié.
Les numéros de ligne marqués `~` sont approximatifs.

## Conclusions

| Audit | Conclusion |
|---|---|
| A1 | Aucune page ni aucun message destiné à la cliente n'affiche le numéro d'une boutique affiliée à un grossiste. **Audit concluant** : les numéros fictifs (F2.3, D5) peuvent être activés. |
| A2 | Personne ne peut changer un numéro de connexion aujourd'hui (ni vendeuse, ni admin Django). L'historique est rattaché par clés primaires : un changement le conserve. Aucun numéro de paiement distinct n'existe pour une vendeuse. |
| A3 | SPEC_04 n'est **pas implémentée**. F1 est réalisée sans elle (pas de suivi, pas de frais de livraison, pas de statut de paiement). |

## A1. Numéros affichés côté cliente

### Seul affichage d'un numéro à la cliente

| Endroit | Numéro affiché | Remarque |
|---|---|---|
| `analytics/services/public_pages.py:224` et `:234`, rendu par `templates/analytics/flash_sale_public.html:408` (« Paiement par Orange Money sur … », sous le bouton Commander) | `Distributor.orange_money_number`, et **seulement** pour un produit importé d'un grossiste | Rien pour un produit non importé ni si le grossiste n'a pas renseigné son numéro (`analytics/tests_paiement_om.py`). Aucun repli sur la vendeuse. Affiché même si `DISTRIB_ENABLED` est faux. |

### Endroits vérifiés : aucun numéro de boutique

| Endroit | Ce qui est affiché |
|---|---|
| Page boutique `templates/analytics/seller_public.html` | nom, bio, zones, boutons de partage |
| Calendrier `/ventes/` (`flash_sales/public_views.py`), API publique (`flash_sales/api.py`) | nom commercial, catégorie, avatar |
| Marché (`analytics/services/market.py` ~l.60-123) et vitrine | `business_name` |
| QR code, `seo.py`, sitemaps, balises Open Graph et données structurées | titres, noms, URL (slug dérivé du nom, `accounts/services/slugs.py`, `core/services/slugs.py`) |
| `/order/` (`orders/services/client_order.py`, `templates/orders/client_order.html`) | aucun numéro |
| Réponse `POST /api/v1/orders/` (`orders/api.py:29-47`, `build_referral_loop_context` dans `analytics/services/public_pages.py:302`) | `seller_name` = nom commercial ou nom d'affichage |
| Messages de partage (`analytics/services/share_links.py` ~l.92-100) | titre et lien |
| SMS (`notifications/tasks.py`) | aucun numéro de boutique dans le texte |
| Rappel aux inscrites (`flash_sales/services/notify_interests.py` ~l.138-146) | aucun numéro dans le texte ; envoyé à la main depuis le WhatsApp de la vendeuse |
| `build_whatsapp_order_message` (`notifications/services/whatsapp.py` ~l.14-28) | aucun numéro dans le texte |
| Reçus Distrib (`templates/distrib/receipt_*.html`) | aucun numéro de boutique |
| Page de suivi | n'existe pas (voir A3) |

`user.phone` n'apparaît ailleurs que sur des écrans internes : compte de la vendeuse (`templates/accounts/profile.html` ~l.126, `settings.html` ~l.116, `_nav_seller.html`), administration plateforme, pilotage Distrib, programme partenaires, accueil de l'utilisateur connecté.

### Messages ou liens dirigés VERS le numéro d'une boutique (à neutraliser pour R-M1)

- `assist/views.py:151-162` : lien `wa.me` vers `seller.user.phone` sur la page « saisie terminée ».
- `analytics/services/monthly_report.py:140`, `:168-169` : `wa_url` de la liste des boutiques (`templates/core/platform_admin_shops.html:45`).
- `core/views.py:533` : `wa_url` du rapport de boutique (`templates/core/platform_admin_shop_report.html:14`).
- Points d'envoi : `notifications/services/sms.py:18` (`send_sms`), `notifications/services/dispatcher.py:13` (`send_notification`, canal WhatsApp seulement journalisé), `accounts/services/sms.py:7` (`send_sms`, bouchon OTP).
- `partners/services/payouts.py:315` : colonne d'un export CSV interne, pas un message.

### Risque résiduel

Un texte libre saisi par une vendeuse (bio, titre, nom d'affichage) peut contenir un numéro. Pour une boutique maison, ces textes sont saisis par l'équipe : ne pas y mettre le numéro fictif.

## A2. Changement de numéro et numéro de paiement

### 1. Peut-on changer le numéro de connexion ?

- Champ : `User.phone` (`accounts/models.py:61`, unique, 16 caractères, validateur `^\+?[1-9]\d{7,14}$`, `accounts/models.py:14-15`).
- Vendeuse : non. Affichage seul (`templates/accounts/profile.html` ~l.123-129) ; `SellerProfileForm` (`accounts/forms.py`) n'a pas ce champ.
- Admin : non non plus. `UserAdmin.get_readonly_fields` (`accounts/admin.py:95-97`) met `phone` en lecture seule pour un compte existant.
- Conséquence : F3.4 demande un nouveau chemin réservé à l'admin, avec `AuditLog`.

### 2. L'historique est-il conservé ?

Oui. Toutes les relations d'historique sont des clés primaires : `SellerProfile.user` (un pour un), `FlashSale.owner`, `Subscription.seller`, `Referral.seller` (partenaires), `ResellerInvite.seller` (Distrib), `UnhonoredOrder.seller`. Commandes, livraisons et paiements suivent.

### 3. Numéro de paiement distinct

Aucun sur `SellerProfile`. Seul existe `Distributor.orange_money_number` (`distrib/models.py:40`). `SubscriptionPayment.phone` (`subscriptions/models.py:155`) est le payeur d'un abonnement, sans rapport avec les paiements des clientes. Le message `build_whatsapp_order_message` ne contient aucun numéro ; sous le bouton Commander, seul le numéro du grossiste est affiché (A1).

### 4. Le numéro sert-il de clé ailleurs ?

| Usage | Effet d'un changement |
|---|---|
| `ResellerInvite.phone`, comparaison exacte (`distrib/services/invites.py:67-86`), unique par grossiste | Une invitation acceptée garde sa clé `seller` (rien à faire). Une invitation **en attente** sur l'ancien numéro devient inaccessible : à signaler à l'admin. |
| `UnhonoredOrder.phone_key` (`orders/services/unhonored.py:34`) | Numéro de la **cliente** : aucun effet. |
| `Partner.phone` (auto-parrainage, `partners/services/attribution.py` ~l.128) | Contrôle à l'inscription seulement ; `Referral` est rattaché à la boutique. |
| Abonnements | Rattachés à la boutique. |
| Connexion (`accounts/backends.py`), blocage django-axes, limite de débit d'inscription, cache OTP | Indexés par numéro : la vendeuse se connecte avec le nouveau numéro ; compteurs repartent de zéro. |

## A3. État de SPEC_04 dans le code

Absents (recherche sur tous les fichiers Python) : `payment_status`, `payment_timing`, `payment_receiver`, `paid_at` / `paid_by` sur la commande, `delivery_mode`, `tracking_token`, page de suivi, fenêtre de livraison (`window_start` / `window_end` / révision), délai minimal de livraison, `DeliveryCorrection`, service de réalisation.

Existant : `Delivery.cod_collected`, `cod_collected_at`, `cod_confirmed_by` (`delivery/models.py:73-75`) ; `OrderStatus.DELIVERED` toujours libellé « Livré et payé » (`orders/models.py:13`) ; de SPEC_04 § 13.2, seule la ligne de paiement du grossiste (A1).

Aucun champ de frais de livraison nulle part.

### Conséquences pour F1

- La page de confirmation n'affiche pas de « frais de livraison » (aucune donnée) ; le total est `Order.total_amount`.
- La « zone de livraison » affichée est celle déclarée par la boutique (`SellerProfile.delivery_zones`), jamais l'adresse de la cliente.
- Pas de variante sur `OrderItem` au-delà du nom figé (`product_name_snapshot`).
- L'annulation par la cliente s'appuie sur la branche d'annulation existante de `delivery/services/delivery.py` ~l.294-315 (mêmes conditions, remise en stock `release_order_stock`).

## Points de vigilance pour l'implémentation

- Page `/c/<jeton>/` : le jeton est dans l'URL. Le masquage des journaux (`core/logging_mask.py`, `infra/nginx/prod.conf` `map` l.32-38) ne couvre aujourd'hui que `/partenaires/d/` : l'étendre à `/c/` côté Django et Gunicorn et dans le Nginx du conteneur. Le Nginx de l'hôte (hors dépôt, `infra/nginx/hestia_masque_jeton.conf`) reste à mettre à jour à la main par le mainteneur.
- Boutique suspendue : lecture seule (`accounts/middleware.py:24` `WRITE_ALLOWED_VIEWS`).
- `core/tests_avertissement_paiement.py` exige exactement deux occurrences de l'avertissement sur `/f/<slug>/` et `/order/`.
- `analytics/tests_paiement_om.py` : rien sous le bouton Commander pour un produit non importé. La règle F3.2 à cet endroit pour les boutiques indépendantes contredit ces tests et publierait le numéro de connexion des boutiques existantes : **point réservé au mainteneur, non implémenté en phase 1**.
