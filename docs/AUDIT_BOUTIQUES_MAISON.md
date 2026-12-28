# Audit : boutiques maison et recrutement des premiers grossistes

28/12/2026. Lecture seule : aucun code ni gouvernance modifié, aucune migration, aucun commit, aucun test lancé.
Aucun accès au VPS ni à une base distante.

## 0. Ce qui a été lu

| Référence | État |
|---|---|
| Dossier de travail | branche `main` (`7ede99d`), avec une modification locale de `CLAUDE.md` qui n'est pas de cet audit |
| **Référence de l'audit** | `origin/integration/spec06-fil` (`ca36259`), **113 commits devant `main`**, lue sans changer de branche |
| Non fusionnées, consultées | `task/son-nouvelle-commande` (`c6a53cc`, son à la commande), `task/accroches-v2` (titres de vente, sans effet ici) |

Les chemins et numéros de ligne ci-dessous sont ceux de `origin/integration/spec06-fil`, pas de `main`.

**Conséquence principale :** la commission des règles 1 et 2 est codée, mais sur l'intégration seulement (absente de `main`),
et derrière `DISTRIB_COMMISSION_V2_ENABLED`, faux par défaut (`config/settings/base.py:145`). La valeur réelle des
interrupteurs en staging et en production n'a pas été vérifiée. D'après la note de recette du 25/12, la production est
sur `25ce9c6`, antérieure à ces travaux.

## 1. Tableau des règles

Risque de casse : faible / moyen / élevé.

| Règle | Déjà fait | À modifier | Fichiers concernés | Risque |
|---|---|---|---|---|
| **1. Boutique maison = revendeur ordinaire, marge = vente − gros** | Marge calculée (`reseller_margin`). Commission nulle pour une boutique maison (interrupteur). Aucun abonnement pour un grossiste. Plus d'essai proposé par défaut (interrupteur). | Activer l'interrupteur. Attribuer un plan à chaque boutique maison, sinon **3 ventes par mois** (plan gratuit). Solder à la main les anciennes commissions (`lister_commission_lot_a`). | `distrib/services/commission.py`, `settlement.py`, `forms.py`, `subscriptions/services/limits.py` (aucune exception maison) | Faible |
| **2. 6 %, max 1 500 ; min 100 sous 3 000, 250 au-delà** | Fait à l'identique (interrupteur). Seuil et petit minimum réglables dans l'admin. | Activer. Décider « par vente » ou « par article » : le calcul est **par ligne** (un article d'une commande). | `distrib/services/commission.py`, `distrib/models.py`, migration `distrib/0002` | Faible (les lignes confirmées gardent leur montant) |
| **3. Nom et prix de gros invisibles aux clientes** | Aucun affichage du nom commercial ni du prix de gros trouvé sur les pages clientes. | **Le numéro Orange Money du grossiste est affiché** à la cliente (page de vente, confirmation, message WhatsApp) : il l'identifie. Les pages de reçu montrent le nom du catalogue de gros (`wp.name`) : pas de marque du grossiste dans les noms. | voir règle 9 ; `templates/distrib/receipt_confirm.html`, `distrib/views_receipts.py` | Moyen |
| **4. 10 articles par grossiste** | Rien ne l'empêche, aucune limite codée. | Rien à coder. L'équipe importe chaque article dans chaque boutique (avec un prix), puis le grossiste alloue : pour 3 boutiques et 10 articles, 30 imports et 30 allocations. | `distrib/views_stock.py`, `services/allocation.py` | Faible |
| **5. Plusieurs photos ; prix de gros, minimum, conseillé** | Gros : 5 photos par article. Boutique : photos avec vue (face, dos, détail, porté) et principale. **Deux** prix : gros, et un seul champ « minimum/conseillé ». | Ajouter un 3e prix (migration). Ajouter la vue aux photos de gros et la recopier à l'import. Les photos ajoutées après l'import ne sont pas recopiées. Corriger l'aide « Le revendeur ne pourra pas vendre en dessous » : **fausse**, la vente sous le prix est permise après confirmation. | `distrib/models.py`, `forms.py` (`WholesaleProductForm`), `services/catalog.py`, `pricing.py`, `allocation.py` (`_copy_images`) | Moyen |
| **6. Reversement hebdomadaire, blocage > 10 000, stock par article** | Relevé chaque lundi, « Payé » avec référence, 72 h pour contester, plafond 10 000 par boutique et par grossiste, stock total et alloué par article. | **Aucun numéro à payer n'est affiché** sur le relevé. Sans réponse en 72 h, le versement est **accepté d'office** : quelqu'un doit vérifier chaque boutique maison. Le blocage n'arrête que les nouveaux imports et allocations, **pas les ventes**. | `templates/distrib/statements.html`, `distrib/services/statements.py`, `ceilings.py` | Faible |
| **7. Le grossiste livre et encaisse** | Il voit cliente, téléphone, adresse (note sous interrupteur) ; boutons « Livré et payé » et « Pas livré ». | Il **ne change pas le statut de la commande**. Voir risque A ci-dessous. | `distrib/views_orders.py`, `orders/services/expiration.py`, `delivery/services/delivery.py:248-390` | **Élevé** |
| **8. Grossiste informé à l'ouverture et à la commande** | Liste rafraîchie toutes les 30 s. Son à la commande sur `task/son-nouvelle-commande` (non fusionné, coupé par défaut, page ouverte seulement). | Ouverture de vente : **rien**. Notification page fermée : **rien** (pas de push dans `static/sw.js`, pas d'abonnement, pas de clés). | `flash_sales/tasks.py`, `notifications/`, `static/sw.js`, `distrib/` | Moyen à élevé (nouveau modèle, dépendance, autorisations) |
| **9. Maison : retirer le numéro, nouveau texte** | Texte voisin « Paiement à la livraison / Espèces ou mobile money » dans le tiroir. Aucune distinction maison à l'affichage. | Masquer selon `owner.is_house_shop` et afficher le texte demandé. Ne toucher ni aux champs ni à `payment_phone_snapshot`. L'ETag de la page doit changer avec le drapeau. | voir § 2, dernière question | Moyen (page publique en cache) |

### Risque A : une commande livrée peut être annulée au bout de 48 h

Une commande restée « En attente » plus de 48 h est annulée et son stock rendu (`orders/services/expiration.py`,
`ORDER_PENDING_EXPIRY_HOURS = 48`). Seule la **boutique** fait avancer le statut. Ni la confirmation par la cliente
(`confirm_by_client` ne touche pas au statut) ni « Livré et payé » du grossiste ne le font.

Si l'équipe n'agit pas sur une boutique maison dans les 48 h : commande annulée, stock remis en vente, ligne du
grossiste annulée ; si le grossiste avait déjà confirmé, un signal de conflit part au pilotage. De plus, le délai de
72 h de confirmation automatique ne démarre qu'à la confirmation de la commande par la boutique.

À décider avant la première vente : l'équipe confirme chaque commande (aucun code), ou le grossiste obtient cette action
pour les boutiques maison (contredit SPEC_03, qui lui interdit d'écrire dans `Order`).

## 2. Réponses aux vérifications

**Une boutique maison peut-elle vendre les articles de plusieurs grossistes, avec des comptes séparés ?**
Oui. Chaque grossiste invite le numéro de la boutique ; l'équipe accepte. Lignes, relevés, versements et plafonds de
marge sont tenus par couple grossiste et boutique. Une même vente peut mêler leurs articles. Le plafond de commission
est global au grossiste (ses autres revendeurs peuvent bloquer l'approvisionnement d'une boutique maison).

**Une commande touchant deux grossistes : combien de livraisons et de paiements ?**
- Depuis l'interface cliente : impossible, on commande **un article à la fois**. Deux articles de deux grossistes font
  deux commandes, donc **2 livraisons et 2 encaissements**, à la même cliente.
- Par l'API (plusieurs articles) : **1 commande, 1 livraison** (`Delivery.order` unique), **1 montant à encaisser**,
  2 lignes de suivi, aucun numéro de paiement affiché, aucun bouton « Relancer » pour les grossistes, et rien ne dit
  qui livre ni qui encaisse.
- Aucun paiement n'est enregistré par la plateforme à la livraison du point de vue Distrib : la marge est suivie par
  les relevés.

**Le prix conseillé et les photos multiples existent-ils ?**
Prix conseillé : oui, c'est le champ `min_retail_price`, libellé « Prix de vente conseillé » à l'écran et « Prix de
vente minimum » dans le modèle ; pas de minimum distinct. Photos multiples : oui (règle 5).

**Quelles notifications existent déjà pour le grossiste ?**
Aucune notification envoyée. Seulement des alertes à l'écran (relevés en retard, encours, suspension, compte à rebours)
rafraîchies toutes les 30 s, et le bouton « Relancer sur WhatsApp » vers la cliente, envoyé à la main.

**Peut-on imposer le changement du mot de passe à la première connexion ?**
Pas aujourd'hui. Il faut un indicateur sur le compte (migration additive) et un middleware. Manque plus grave :
**un grossiste sans boutique n'a aucun écran pour changer son mot de passe** (le seul, `accounts/views.py:159`, exige
une boutique). Un compte déjà existant garde son mot de passe. Exclure les boutiques maison (mot de passe géré par
l'équipe, SPEC_06 R-M4).

**Où le numéro de paiement apparaît-il ?**

| Endroit | Référence |
|---|---|
| Page de vente, sous « Commander » (numéro du grossiste, sinon de la boutique) | `templates/analytics/flash_sale_public.html:409-412` ; `analytics/services/public_pages.py:263-289` et ETag l.324 |
| Page de confirmation de la cliente, y compris le message d'erreur « Contacte ce numéro » | `templates/orders/confirmation.html:31` et `:63-71` |
| Message WhatsApp de demande de confirmation | `notifications/services/whatsapp.py:32-37` ; `orders/services/client_confirmation.py:261-266` |
| Choix et figeage à la commande (donnée conservée) | `accounts/services/payment_number.py` ; `client_confirmation.py:65-74` |
| Écrans vendeur et admin (pas visibles des clientes) | `seller/home.html`, `accounts/payment_phone.html`, `accounts/admin.py`, `orders/admin.py` |

Pas de numéro trouvé sur `/order/`, `/s/` ni `/ventes/`. La règle 9 doit couvrir les **trois** premières lignes, pas
seulement « sous Commander ».

Tests qui lisent ces affichages : `analytics/tests_paiement_boutique.py`, `tests_paiement_om.py`,
`orders/tests_client_confirmation.py`, `tests_numero_connexion.py`.

## 3. Contradictions avec la gouvernance

| # | Contradiction | Source |
|---|---|---|
| C1 | La règle 9 et la règle 3 contredisent « produit d'un grossiste : son numéro Orange Money est affiché ». | SPEC_06 F3.2 ; `payment_number.py` |
| C2 | Corrigé le 28/12 : HayaFlash n'encaisse rien de la cliente, la phrase « ne reçoit aucun paiement » reste donc juste (la marge vient du grossiste). Reste à faire relire : pour une boutique maison, « la vendeuse » est HayaFlash, qui écrit ne pas garantir la transaction. | `templates/partials/_payment_warning.html` |
| C3 | « Plus de période d'essai » : SPEC_03 (§ 5.5, § 15.7, test 10, mise en production « pilote 2 mois, commission 0 »), ROADMAP et README Distrib la décrivent encore. Les dates **déjà promises** restent respectées (décision du 26/12) : à confirmer. | LOT_A_SPEC § 7 |
| C4 | « Boutique maison = revendeur ordinaire » : elle a pourtant des règles propres (aucune commission, aucun message, mot de passe géré par l'équipe, pas de paiement d'abonnement, et la règle 9). | SPEC_06 F2 |
| C5 | « Le grossiste livre et encaisse » : le statut de la commande appartient à la boutique. | SPEC_03 ; risque A |
| C6 | Règle 8 : les notifications sont hors périmètre de Distrib V1. Le push n'est pas interdit par les « interdits permanents » (qui visent WhatsApp et SMS automatiques). | SPEC_03 § hors périmètre ; EXECUTION_V2 § 1 |
| C7 | D2 dit « 1 500 FCFA **par commande** », le code plafonne **par ligne**. Sans effet tant qu'on commande un article à la fois. | EXECUTION_V2 D2 |
| C8 | La confidentialité ne cite pas le grossiste parmi les destinataires des données de la cliente. | `privacy.html` (lacune déjà notée au lot A) |
| C9 | SPEC_06 prévoit « 3 boutiques rattachées à **un** grossiste » ; le projet actuel en prévoit plusieurs. | SPEC_06, contexte |

## 4. Mises à jour proposées (aucune faite)

- **EXECUTION_V2 § 3** : décision datée « boutiques maison » reprenant les règles validées, le reversement, qui confirme
  la commande, et la commission par vente ou par article.
- **SPEC_06** : F2 (nom « Haya Sélection [Rayon] », plan attribué, exploitation quotidienne) et F3.2 (exception maison
  sur l'affichage du numéro).
- **SPEC_03** : fin de l'essai par défaut, 3e prix, vues des photos, notifications.
- **ROADMAP, distrib/README, STAGING_CHECKLIST** : retirer l'essai, ajouter l'activation des interrupteurs.
- **Contrat grossiste** (hors dépôt) : commission, 10 articles, livraison et encaissement, reversement, numéro à payer,
  délais.
- **Textes légaux** : points C2 et C8, pour l'avocat.
- **Suivi de release** : findings pour le risque A, l'absence d'écran de mot de passe grossiste, l'absence de numéro à
  payer sur le relevé et l'aide de prix fausse.

## 5. Ordre de priorité proposé

**Avant de recruter (décisions, sans code)**
1. Qui confirme les commandes des boutiques maison (risque A).
2. Numéro qui reçoit les marges, et qui vérifie les versements sous 72 h.
3. Textes légaux (C2).
4. « Trois boutiques par rayon » : 3 au total, une par rayon, ou 3 par rayon ? Trois boutiques par rayon ne peuvent pas
   porter le même nom « Haya Sélection [Rayon] ».

**Avant la première vente**
5. Déployer l'intégration validée, puis activer la commission (après l'inventaire du lot A).
6. Règles 9 et 3 ensemble (un seul petit chantier, sans migration).
7. Risque A, si la réponse au point 1 demande du code.
8. Numéro à payer sur le relevé ; corriger l'aide de prix.
9. Réglages : boutiques marquées « maison » **avant** la première commande, plan attribué, numéros fictifs invités par
   chaque grossiste.

**Avant d'élargir**
10. Écran de mot de passe grossiste et changement imposé à la première connexion.
11. Fusion du son à la commande.
12. Troisième prix et vues des photos de gros.

**Ensuite**
13. Notification à l'ouverture d'une vente, puis push page fermée.

## 6. Limites de cet audit

- Lecture de code seulement : aucun comportement rejoué à l'écran, aucun test lancé.
- Interrupteurs et versions réellement déployés non vérifiés.
- L'absence du nom du grossiste et du prix de gros côté cliente repose sur une recherche dans les gabarits et les
  services publics, pas sur une inspection de toutes les réponses de l'API.

## 7. Suites données le 28/12/2026

- Commandes des boutiques maison confirmées par l'équipe sous 48 h, sans développement.
- Trois boutiques au total, une par rayon ; badge « Haya Boutique » (F-257).
- Reversement sur un numéro Orange Money de HayaFlash convenu par écrit, sans code.
- Règle 9 décidée : développée sur `task/regle9-numero-maison`, non fusionnée.
- Le § 5 « Avant de recruter » est donc réglé sauf la relecture juridique. Procédure : `RUNBOOK_BOUTIQUES_MAISON.md`.
- L'intégration a avancé à `0210023` (titres de vente) après la lecture ; rien de ce qui est audité n'a changé.
