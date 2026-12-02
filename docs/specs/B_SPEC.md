# B_SPEC — Phase B : socle commercial HayaFlash

Date : 2026-12-01. Brief : `docs/specs/B_BRIEF.md`. Règles : `CLAUDE.md` (Règles SDD) et `docs/EXECUTION_V2.md`, qui priment sur tout skill.
Branche : `task/b-socle-commercial` (worktree `C:\projets\hf-phase-b`). Plan : `docs/specs/B_PLAN.md`.
Statut : **implémenté le 2026-12-01** (feu vert avec les conditions du § 9) ; non fusionné, non déployé.

---

## 1. Intention

Poser ce qu'il faut pour vendre sans promettre ce qui n'existe pas :
- une vendeuse suspendue garde la vue sur ses commandes prises, sans pouvoir rien modifier ;
- la formule BUSINESS existe dans le code et la base, mais personne ne peut y souscrire ;
- les éléments commerciaux de la V2 sont codés seulement quand une spec les définit.

**Non-buts** : renouvellement du contrat partenaire, « Questions de la vente », CGU, tout paiement de vente par la plateforme, tarif fondateur (P3, SPEC_05 § 6), déploiement, push, merge.

**Anti-buts** (échec même si les tests passent) : un changement visible pour FREE, MEDIUM ou PRO ; BUSINESS ouvrable par une case de l'admin ; une commande cliente qui échoue à cause de F12 ; un écran qui annonce une fonction Business.

---

## 2. Constat dans le code (lu le 2026-12-01)

| Constat | Référence |
|---|---|
| Les écrans commandes et livraisons exigent `is_active=True` : la suspendue est renvoyée vers `/seller/` (pages) ou reçoit 403 « Profil vendeur requis. » (fragments, actions). | `orders/views.py:40-43`, `delivery/views.py:50-53` |
| **Écart** : `PATCH /api/v1/delivery/<id>/advance/` ne contrôle pas la suspension. Une suspendue connectée peut aujourd'hui faire avancer une livraison. | `delivery/api.py:56-103`, `delivery/services/delivery.py:245` |
| Seules la création, la duplication et l'ouverture de vente sont gardées. Modification, fermeture, annulation, produits (pages et API), profil, abonnement et inscrites restent écrivables. | `flash_sales/services/crud.py:25`, `flash_sales/services/rules.py:135` |
| L'export CSV est une lecture mais passe par le même contrôle strict. | `orders/views.py:160-204` |
| Le texte admin dit seulement « les ventes et commandes existantes restent consultables », ce qui est faux aujourd'hui. | `templates/admin/accounts/sellerprofile/suspension_form.html:19-20` |
| BUSINESS n'existe nulle part. `plan_has_feature` refuse un plan inconnu. | `subscriptions/services/plans.py:55-73` |
| `_default()` rend `is_active=True` : un BUSINESS ajouté sans précaution serait actif si la base est illisible. | `subscriptions/services/plans.py:91-101` |
| `is_active` de `PlanConfig` est modifiable dans l'admin : il ne peut pas être la garde de D6. | `subscriptions/models.py:315-319` |
| Aucune liste d'attente, aucun bilan vendeuse, aucune ligne de valeur, aucune boutique personnalisée. Le bilan existant est réservé au staff. | `analytics/services/monthly_report.py`, `AUDIT_BRIEF_V2.md:162` |
| Aucune source de vente sur les commandes. | `orders/services/client_order.py` (`submit_public_order_api`) |

---

## 3. Approches

### 3.1 Refus des écritures d'une boutique suspendue

| Approche | Pour | Contre |
|---|---|---|
| A. Contrôle dans chaque vue et service | Explicite | Plus de 25 points d'écriture ; tout futur point est ouvert par défaut |
| B. **Middleware : toute méthode d'écriture est refusée, sauf une liste blanche de noms de vues** (retenue) | Fermé par défaut, un seul endroit, couvre pages, HTMX et API de session | La liste blanche doit être tenue à jour ; un effet d'écriture sur un GET n'est pas couvert |
| C. Contrôle dans les services métier | Couvre aussi les appels hors HTTP | Les appels hors HTTP (Celery, admin, saisie assistée) sont des actions de l'équipe ou du système, déjà gardées là où il faut |

**Retenue : B**, et les contrôles stricts existants des vues d'écriture commandes et livraisons restent en place (seconde barrière).

### 3.2 Verrou de BUSINESS

| Approche | Pour | Contre |
|---|---|---|
| A. `PlanConfig.is_active=False` seul | Rien à coder | Une case dans l'admin lève D6 |
| B. Variable d'environnement | Réversible sans code | Une ligne de `.env` lève D6, sans revue ni test |
| C. **Constante dans le code `BUSINESS_OPEN = False`** (retenue) | Lever D6 demande une revue de code, et un test échoue | Ouvrir Business demandera un déploiement, ce qui est voulu |

### 3.3 Point 3 du brief

| Approche | Pour | Contre |
|---|---|---|
| A. Tout en questions ouvertes | Aucun risque de deviner | F12 ne collecte rien tant que le bilan n'est pas défini |
| B. **Coder la part définie de F12 (collecte), le reste en questions ouvertes** (retenue) | Les données s'accumulent dès maintenant, sans écran ni annonce | Une migration de plus |
| C. Maquetter bilan, ligne de valeur et liste d'attente | Avance visible | Il faudrait inventer des définitions : interdit par le brief |

---

## 4. Boutique suspendue : lecture seule

« Suspendue » = `SellerProfile.is_active` faux. La connexion (`User.is_active`) n'est pas touchée.

### 4.1 Consultation (A1)

Ces routes acceptent la vendeuse suspendue, pour **ses** données seulement :

| Route | Contenu |
|---|---|
| `/orders/seller/dashboard/` et ses fragments `partials/kpi/`, `partials/orders/` | Commandes et indicateurs |
| `/orders/seller/deliveries/` et ses fragments `partials/summary/`, `partials/list/` | Livraisons |
| `/orders/seller/flash-sales/<pk>/export.csv` | Export CSV de ses commandes (lecture) |
| `/orders/seller/deliveries/<uuid>/audio/` | Note vocale (déjà autorisé) |
| `GET /api/v1/delivery/?flash_sale_id=` | Déjà autorisé |

Les autres pages vendeur en `GET` restent consultables comme aujourd'hui.

En lecture seule, les écrans commandes et livraisons **n'affichent aucun bouton d'action** : ni Confirmer, Annuler, Débloquer ce numéro, En livraison, Livré et payé, Livré pas encore payé, Échec, ni « Fermer la vente ». L'accueil vendeur masque « Créer une vente flash ».

Les synchronisations automatiques déjà faites à la lecture (`ensure_deliveries_for_sale`, `_auto_sync_stale_deliveries`) restent : ce sont des mises en cohérence du système, pas des actions de la vendeuse.

### 4.2 Écritures refusées

`accounts.middleware.SuspendedShopReadOnlyMiddleware` : pour un utilisateur connecté, non staff, dont la boutique est suspendue, toute méthode autre que `GET`, `HEAD`, `OPTIONS`, `TRACE` répond **403**, avant la vue. Message unique :

> Boutique suspendue : consultation seule. Aucune modification n'est possible. Contactez l'équipe HayaFlash : contact@hayaflash.com

Forme de la réponse : JSON `{"detail": message}` sous `/api/` ; texte pour une requête HTMX (le toast existant l'affiche) ; sinon page `seller/shop_suspended.html`.

**Exemptions** (conditions du feu vert) :

| Vues | Condition |
|---|---|
| `login`, `logout` | Connexion, déconnexion |
| `seller_settings` | Mot de passe (la vue ne traite rien d'autre) |
| `api-v1-orders`, `flash_sale_interest`, `shop_report`, `payments-initiate` | Actions en tant que cliente |
| `billing_callback_orange`, `subscriptions:payment_callback` | Webhooks Orange |
| tout l'espace de noms `distrib:`, **sauf `distrib:reseller_import`** | Réponse à un versement comprise ; l'**import** d'un produit crée un produit dans la boutique : refusé pour une boutique suspendue (`WRITE_BLOCKED_VIEWS`, décision du 01/12/2026) |
| `partner_doc_accept` | Acceptation d'un document du programme partenaires (décision du 01/12/2026) |

**Données personnelles** : les demandes d'accès ou de suppression sont exemptées, mais l'application n'a **aucune vue** pour elles. Elles se font par e-mail à contact@hayaflash.com (politique de confidentialité), adresse affichée dans le bandeau. Toute vue de ce type ajoutée plus tard doit entrer dans la liste des exemptions.

Les comptes `is_staff` ne sont jamais filtrés (équipe, pas vendeuse). Le webhook `payments-webhook` (fournisseur fictif, appel serveur sans session) n'est pas exempté : le middleware ne le voit jamais comme connecté.

### 4.2 bis Expiration des commandes en attente

Les commandes en attente d'une boutique suspendue **ne sont pas annulées** après 48 h : elles restent en attente, stock réservé. `orders/services/expiration.py` les écarte à la sélection **et** sous verrou. Aucune migration.

À la réactivation, un délai complet de 48 h repart de l'entrée `shop.reactivated` du journal d'audit : sans cela, les commandes anciennes seraient annulées à l'exécution suivante, avant que la vendeuse ait pu les confirmer. Les commandes sans vente rattachée et les boutiques jamais suspendues ne changent pas.

**Conséquences voulues** :
- l'achat d'un abonnement est refusé (prolongation à la réactivation : question Q8) ;
- le profil public n'est plus modifiable.

### 4.3 Bandeau

Sur toutes les pages vendeur et `/distrib/` d'une boutique suspendue (jamais sur les pages clientes `/f/`, `/s/`, `/ventes`, `/order/`, jamais dans un fragment HTMX) :

> **Boutique suspendue.** Vous pouvez consulter vos commandes et vos livraisons. Aucune modification n'est possible. Une question ? Écrivez à l'équipe HayaFlash : contact@hayaflash.com

Contact : `contact@hayaflash.com`, l'adresse déjà publiée dans les pages légales. `LEGAL_ENTITY_CONTACT` peut être vide, il n'est pas utilisé.

### 4.4 Texte de l'action admin (A2)

Remplace le paragraphe de suspension, mot pour mot :

> Suspendre N boutique(s). Elles disparaissent du Marché, leur page boutique n'est plus visible, leurs pages de vente affichent « Boutique indisponible » et n'acceptent plus de commande. La vendeuse peut encore se connecter. Elle consulte en lecture seule ses commandes et ses livraisons (listes, indicateurs, export CSV, notes vocales) et ses autres pages vendeur. Toute modification est refusée : ventes, produits, commandes, livraisons, profil, abonnement. Seul le changement de mot de passe reste possible. Les commandes jamais confirmées restent en attente pendant la suspension (pas d'annulation automatique) ; à la réactivation, le délai de 48 h repart de zéro. Les accès grossiste (Distrib) ne sont pas bloqués. Rien n'est supprimé.

---

## 5. Formule BUSINESS, non souscriptible (A3)

### 5.1 Définition (SPEC_05 § 2)

| Élément | Valeur |
|---|---|
| `Plan.BUSINESS` | `"business"`, libellé « Business » ; aucune valeur existante renommée |
| Prix | 10 000 FCFA (ligne `PlanConfig`, et secours `DEFAULT_PRICES`) |
| Durée | 31 jours |
| Ventes par mois | illimité (`None`) |
| `features` | liste vide : aucune fonction Business n'est livrée (D6) |
| `is_active` | faux, y compris dans le secours |

### 5.2 Verrou

Dans `subscriptions/services/plans.py` :

- `BUSINESS_OPEN: bool = False`, avec en commentaire les conditions de SPEC_05 § 2.3 (D6, 14 jours sans incident, accord du fondateur).
- Tant qu'il est faux : `is_plan_active("business")` est faux **quoi que dise la base** ; `plan_has_feature("business", x)` est faux pour tout `x`.
- Quand il sera vrai : BUSINESS a les droits de PRO (`PLAN_INHERITS = {Plan.BUSINESS: Plan.PRO}`), donc aussi `paid_subscription`. La matrice `PLAN_FEATURES` et `PAID_PLANS` ne changent pas. Proposer BUSINESS à l'achat (`plan_offers`) fera partie de la tâche d'ouverture.
- Admin : `PlanConfig.clean()` refuse `is_active=True` sur BUSINESS ; `Subscription.clean()` refuse `plan="business"`. Les deux messages citent D6.
- `SellerPriceOverride` reste limité à MEDIUM et PRO. Les actions d'admin de simulation n'ajoutent pas BUSINESS.
- Aucune page vendeuse ni publique n'affiche « Business » ni 10 000 FCFA (SPEC_05 § 2.3, aucun prix public).

**Refus à l'éligibilité d'achat** : la page `checkout/business/` redirige vers l'abonnement ; `create_orange_payment(plan="business")` lève une erreur sans créer de paiement. Les deux passent déjà par le contrôle central.

**Test de garde** : il échoue si `BUSINESS_OPEN` devient vrai, si BUSINESS entre dans `PAID_PLANS`, ou si une offre, une page de paiement ou un paiement BUSINESS devient possible, même avec `is_active=True` forcé en base.

### 5.3 Point de vigilance `is_pro` (SPEC_05 § 4, vague 1)

`Subscription.is_pro` devient « niveau Pro ou plus », par le contrôle central (`plan_has_feature(current_plan, "advanced_stats")`). Résultat identique pour FREE, MEDIUM, PRO, expiré ou non. Les deux gabarits qui écrivent « Pro » en dur sous `is_pro` affichent le libellé du plan ; le rendu d'un compte PRO ne change pas.

### 5.4 Migrations

| Migration | Contenu | Nature |
|---|---|---|
| `subscriptions/0011_plan_business_choices` | `AlterField` des `choices` sur `Subscription.plan`, `SubscriptionPayment.plan`, `PlanConfig.plan` | État seul, aucune donnée |
| `subscriptions/0012_seed_plan_business` | `RunPython` : `get_or_create` de la **seule** ligne BUSINESS ; retour arrière : supprime la seule ligne BUSINESS | **Règle d'arrêt b** (voir § 9) |

Sans la ligne, `_all_plans()` écrirait un `logger.error` à chaque lecture : la ligne est donc nécessaire, comme le demande SPEC_05 § 2.1.

### 5.5 Prérequis de l'ouverture, non traités ici

Tarif fondateur (P3), MRR et rapports plateforme limités à MEDIUM et PRO (`platform_reporting.py:134`), ajout aux offres, fonctions Business, texte d'offre.

---

## 6. Éléments du point 3 (A5)

| Élément | Définition trouvée | Décision |
|---|---|---|
| Liste d'attente | « Avant l'ouverture : liste d'attente » (SPEC_05 § 2.3) : ni lieu d'inscription, ni champs, ni texte, ni vue équipe | Question ouverte Q1 |
| Bilan vendeuse complet et export | Une ligne dans un tableau (SPEC_05 § 3, #1) : « complet » et le format d'export ne sont pas définis | Question ouverte Q2 |
| Ligne de valeur « HayaFlash t'a fait gérer X FCFA » | Le calcul de X n'est pas défini | Question ouverte Q3 |
| Boutique personnalisée et badge | « SellerProfile (à étendre) » ; le brief de gouvernance archivé n'est plus une référence | Question ouverte Q4 |
| F12, **collecte** | SPEC_05 § 8 et EXECUTION_V2 § 3 | **Implémentée** (§ 7) |
| F12, **lecture** | Section du bilan vendeuse, qui n'existe pas | Question ouverte Q5 |

---

## 7. F12 : collecte de la source de vente

### 7.1 Règles

- Paramètre de lien `s` : `wa`, `qr`, `marche`. Absent ou inconnu : `direct`.
- Aucune source « partenaire » ; `/r/<code>/` n'ajoute rien.
- Aucune donnée personnelle, aucun traceur, aucun cookie nouveau.
- **Une commande n'échoue jamais à cause de F12.** `create_order` n'est pas modifié.
- Aucun écran, aucun agrégat : rien n'est lu dans cette phase.

### 7.2 Stockage

`analytics.OrderSource` : `order` (`OneToOneField` vers `orders.Order`, `CASCADE`, `related_name="sale_source"`), `source` (`direct`, `wa`, `qr`, `marche`), `created_at`. Une ligne par **nouvelle** commande publique, `direct` compris, pour distinguer plus tard « direct » de « avant la collecte ». Migration `analytics/0003_ordersource` : `CreateModel` seul.

### 7.3 Écriture

`submit_public_order_api`, après la création d'une **nouvelle** commande : `record_order_source(order, data.get("s"))`, dans un point de sauvegarde, toute exception journalisée et avalée. Un rejeu idempotent n'écrit rien. Le tiroir de `/f/<slug>/` et le formulaire `/order/` envoient `s` lu dans l'URL du navigateur (la page `/f/` est en cache : rien n'est rendu côté serveur).

### 7.4 Liens marqués

| Lien | Marque |
|---|---|
| Messages WhatsApp fabriqués par HayaFlash qui mènent à une vente : partage de la vente et des produits sur `/f/`, page `/order/`, partage après commande, « Prévenir mes inscrites » | `s=wa` |
| QR code de la vente | `s=qr` |
| Liens vers `/f/` depuis `/ventes/` | `s=marche` (avant l'ancre `#p-…`) |

Non marqués : `rel=canonical`, `og:url`, sitemap, `flash_sale_url`, et les liens ambigus de la question Q6 (comptés `direct`).

---

## 8. Documents

- **APDP (A4)** : dans `docs/releases/PREREQUIS_PROD.md`, nouvelle section « 8. Programme partenaires — avant le premier versement », une case : « **(bloquant avant le premier versement à un partenaire)** APDP : question de la déclaration et de la régularisation traitée auprès de l'APDP (F-106, F-110, F-143). » Aucun code, aucun texte juridique modifié. Note : `POINT_PRE_PROD.md` dit « régularisation après les premiers revenus » ; la nouvelle ligne fixe une échéance précise, celle du brief.
- Registre des findings (`docs/releases/v1.0.0-rc1.md`) : nouvelle ligne pour l'écart de l'API livraison (§ 2), avec le numéro libre suivant et sa preuve.
- `CLAUDE.md` : un point court sur la lecture seule, le verrou BUSINESS et F12.
- `SPEC_05` : ligne d'état en tête (ce qui est codé).
- Journal : `docs/releases/reports/pending/JOURNAL_B.md` **existe déjà** (ancienne tâche B, premier lien gagnant). La phase B y ajoute une section « Phase B » à la fin ; rien n'est écrasé.

---

## 9. Feu vert (2026-12-01)

1. Migration `subscriptions/0012_seed_plan_business` (`RunPython`, ligne BUSINESS inactive) : **accordée** (règle d'arrêt b levée pour elle seule).
2. F12, source des nouvelles commandes, sans écran : **accordé**.
3. Refus par défaut des écritures d'une boutique suspendue : **accordé** avec les exemptions du § 4.2, Distrib non bloqué, achat d'abonnement bloqué, expiration 48 h suspendue (§ 4.2 bis).

---

## 10. Questions ouvertes (fondateur)

| # | Question |
|---|---|
| Q1 | **Liste d'attente** : où la vendeuse s'inscrit-elle, avec quel texte (sans prix public ni annonce de fonction), quels champs, et où l'équipe la lit-elle ? |
| Q2 | **Bilan vendeuse complet** : quels indicateurs au-delà de `shop_bilan` (admin), quelle période, quel format d'export (CSV, PDF) ? Montre-t-on les signaux destinés à l'équipe ? |
| Q3 | **Ligne de valeur** : X = chiffre encaissé, commandes passées ou commandes confirmées ? Sur le mois ou depuis l'inscription ? Où s'affiche-t-elle, pour quels plans, et à partir de quel montant ? |
| Q4 | **Boutique personnalisée** : quels champs (bannière, logo, adresse lisible, badge), quelles limites de taille, que devient la page après rétrogradation ? |
| Q5 | **F12, lecture** : liée à Q2. Compte-t-on toutes les commandes, les non annulées ou les encaissées ? Des montants en plus des nombres ? |
| Q6 | **F12, liens ambigus** : bouton « Partager » du téléphone, « Copier le lien » côté vendeuse, lien envoyé à la vendeuse par la saisie assistée, passage par la page boutique `/s/`. Aujourd'hui comptés `direct`. |
| Q7 | **Tranchée le 01/12/2026 : gardée telle quelle** (lecture seule ; commandes en attente et livraisons confirmées restent en l'état, stock réservé). |
| Q8 | **Abonnement** : l'achat est bloqué. Prolonger l'abonnement à la réactivation : **reporté en phase C** (décision du 01/12/2026), rien n'est fait. |
| Q9 | **Tranchée le 01/12/2026** : l'import de produit Distrib est bloqué pour une boutique suspendue ; la réponse à un versement et le reste de `/distrib/` restent ouverts. Les actions du grossiste ne sont pas concernées. |
| Q10 | **Tranchée le 01/12/2026** : l'acceptation d'un document partenaire est exemptée. |

Non rouvertes (brief) : renouvellement du contrat partenaire, « Questions de la vente ».

---

## 11. Critères d'acceptation et preuves prévues

| Critère | Preuve |
|---|---|
| A1 | `accounts/tests_suspension_readonly.py` : consultation par route, un test (ou sous-test nommé) par action d'écriture, avec contrôle que rien ne change en base |
| A2 | Test du texte de la page de confirmation admin |
| A3 | `subscriptions/tests_business_locked.py` |
| A4 | La ligne dans `PREREQUIS_PROD.md` (recherche texte au rapport final) |
| A5 | `analytics/tests_sale_source.py` pour la collecte ; § 10 pour le reste |
| A6 | `ruff check . --select E,F,W --ignore E501` ; `makemigrations --check` ; suite complète ; couverture globale ≥ 60, modules critiques ≥ 88 |

Non vérifiable ici et à dire au rapport : PostgreSQL (CI `test_pg`), navigateur réel (dont la lecture de `?s=` par le JavaScript), staging.
