# Lot C : tailles, pointures et couleurs (SPEC)

Branche `task/variantes`, worktree `C:\projets\hf-variantes`. Source du besoin : `Claude outputs/PROMPT_MACRO_HayaFlash.md`,
« Lot C ». Plan : `LOT_C_PLAN.md`. Démarre après fusion par le mainteneur de A, B, D, F-247 et HayaStudio.
Décision postérieure au prompt : les arrêts entre lots internes sont supprimés, **sauf un après « commande »**.
Ordre : saisie, commande, **[ARRÊT]**, affichage, Distrib. Lignes citées : base actuelle, à revérifier au démarrage.

## 1. Constats (code lu)

| Sujet | Constat | Référence |
|---|---|---|
| Modèle | `ProductVariant(product, type, value, stock, price_delta)`, `type` et `value` libres, unicité (produit, type, valeur), stock non négatif | `products/models.py:190-221` |
| Saisie existante | Admin Django seulement (inline) | `products/admin.py:20-23,41` |
| Lecture existante | Une seule : couleurs du fil de vente, **`stock__gt=0`** | `analytics/services/sale_feed.py:34,78-95` |
| Autres usages | Contrôle de stock négatif, tests, script de captures | `products/management/commands/controle_stock_negatif.py:33-40`, `scripts/captures_fil_vente.py:81` |
| Commande | `variant`, `stock` et `price_delta` sont ignorés ; prix lu sur le lien de vente, stock sur `Product` | `orders/services/create_order.py:96-190` |
| Chemin unique | `submit_public_order_api` → `build_create_order_payload_from_public` → `create_order` | `orders/services/client_order.py:117-188,335-360` |
| Ligne de commande | `product_name_snapshot`, `price_snapshot`, aucun champ de choix | `orders/models.py:126-150` |
| Saisie 1 : formulaire | Ajout et modification (`ProductForm`), sous verrou de vente | `products/views.py:57-85,88-170` |
| Saisie 2 : Publication rapide | Grille + API ; une **nouvelle** ligne n'envoie que nom, prix, stock, unité ; la page sert aussi à l'équipe | `products/api.py:122-175`, `serializers.py:74-112`, `static/js/hf-seller.js:561-590`, `products/views.py:247` |
| Saisie 3 : assistée | Blocs HTML clonés, envoyés en `FormData` ; tout ou rien | `assist/services.py:48-150`, `templates/assist/products.html`, `static/js/hf-assist.js` |
| Saisie 4 : HayaStudio | **Aucun formulaire de produit** : un lien vers `products:create` (ou `flash_sales:create`) | `studio/views.py:422-432` |
| Saisie 5 : grossiste | `WholesaleProductForm` → `create/update_wholesale_product` | `distrib/forms.py:103-135`, `distrib/services/catalog.py:63-125` |
| Import | `import_product` crée un `Product` et copie les photos ; aucune variante ; les changements ultérieurs du catalogue ne se propagent pas | `distrib/services/allocation.py:92-150` |
| Catégorie | `Product` n'en a pas ; elle existe sur la vente (`effective_category`), la boutique et le produit de gros | `flash_sales/models.py:147`, `accounts/models.py:131`, `distrib/models.py:125`, `core/choices.py:8-22` |
| Pages cliente | `/f/` : cartes et tiroir dans le même composant `orderDrawer` ; `/order/` : `clientOrderForm` | `templates/analytics/flash_sale_public.html:243,347,398`, `static/js/hf-public.js:127,246`, `templates/orders/client_order.html:40,83` |
| Cache public | Invalidé sur `Product`, `FlashSaleProduct`, `ProductMedia`, pas `ProductVariant` | `analytics/signals.py:51-80`, `analytics/services/public_pages.py:297` |
| Vendeuse | Articles sur la carte de commande, export CSV, message WhatsApp, page de confirmation | `templates/orders/partials/order_row.html:26-30`, `orders/views.py:227`, `notifications/services/whatsapp.py:14`, `templates/orders/confirmation.html:44-55` |
| Livreur | Pas de compte livreur ; la carte de livraison **n'affiche aucun article** | `templates/delivery/partials/delivery_row.html:1-150` |
| Grossiste | La carte montre le nom du catalogue × quantité ; la ligne a un `order_item` | `templates/distrib/_orders_live.html:6`, `distrib/models.py:310`, `distrib/views_orders.py:79-90` |
| Idempotence | Serveur : `client_request_id`. F-247 (`task/f247-double-commande`) : clé vente, produit, numéro, quantité | `create_order.py:100-108`, `static/js/hf-components.js` (`hfOrderKey`) |

## 2. Comportement attendu

### 2.1 Données
- Deux axes au plus, stockés dans `ProductVariant.type` : `taille` et `couleur`. Toute ligne existante de type couleur
  (`COLOR_TYPES`) est lue comme couleur, toute autre comme taille. `stock` et `price_delta` restent inutilisés (V1).
- Valeur : 1 à 30 caractères, sans doublon dans l'axe (casse ignorée) ; 30 valeurs au plus par axe.
- « Valeur indisponible » : `is_available=False`, barrée et non sélectionnable.
- La ligne de commande fige un texte `variant_snapshot`, ex. « Taille 42 · Noir ».

### 2.2 Listes prêtes (dans le code)
| Clé | Libellé | Valeurs (proposition, question Q1) |
|---|---|---|
| `clothes` | Vêtements | XS, S, M, L, XL, XXL, 3XL |
| `pants` | Pantalons (tour de taille) | 28 à 44, de 2 en 2 |
| `shoes` | Chaussures | 36 à 46 |
| `kids` | Enfants | 2, 4, 6, 8, 10, 12, 14 ans |
| `perfume` | Parfums | 30, 50, 100 ml |
| couleurs | pastilles | Noir, Blanc, Gris, Beige, Marron, Rouge, Rose, Orange, Jaune, Vert, Bleu, Violet, Doré, Argenté |

« Autre » : saisie libre, sur l'axe taille ou couleur.
Liste proposée : `chaussures` → `shoes`, `beaute` → `perfume`, `mode` → `clothes`, autre → aucune. La catégorie est
celle de la vente (`effective_category`), ou du produit de gros chez le grossiste.

### 2.3 Saisie
- Un même composant sur tous les chemins : case « Tailles et couleurs », **décochée** ; aucune valeur cochée d'office ;
  « Tout cocher » ; « Comme l'article précédent » (dernier produit à variantes de la même boutique ou du même grossiste).
- Publication rapide : sur les lignes nouvelles. Les produits existants se modifient sur la fiche produit (Q5).
- Vente en cours : changer la disponibilité reste permis ; ajouter ou retirer une valeur est refusé (Q3).
- HayaStudio : couvert par le formulaire produit ; aucun code dans `studio/`.

### 2.4 Commande
- Gros boutons sous les photos sur `/f/<slug>/` et `/order/` ; le tiroir de `/f/` reprend et permet de changer le choix.
- Un choix par axe présent est obligatoire. Axe entièrement indisponible : « Indisponible », pas de commande.
- Le corps public porte `variant_ids: [int]`. **La validation est dans `create_order`** (sous verrou du produit) :
  valeur du produit, disponible, une par axe. Message : « Choisissez la taille. » / « Choisissez la couleur. » /
  « Ce choix n'est plus disponible. »
- Stock global : deux choix du même produit puisent dans `Product.stock_available`.
- Idempotence : la clé F-247 reçoit les identifiants triés. Sans variante, la clé reste **identique** à aujourd'hui.
  Un rejeu du même `client_request_id` rend la commande existante, avant toute validation.

### 2.5 Affichage
`variant_snapshot` s'affiche **dès qu'il est rempli** (même interrupteur coupé) : vendeuse (commandes, CSV, WhatsApp),
livreur (carte de livraison), cliente (récapitulatif, confirmation), grossiste (carte de commande), admin.
`product_name_snapshot` n'est pas modifié (les rapports groupent dessus : `analytics/services/monthly_report.py:258`).
Fil de vente : couleurs = `is_available` quand l'interrupteur est actif ; filtre `stock > 0` actuel sinon.

### 2.6 Distrib
- Le grossiste saisit les variantes sur son article (nouvelle table du catalogue).
- L'import les copie sur le produit de la revendeuse, sans ressaisie.
- Proposition (Q2) : chaque modification du catalogue remplace les variantes des produits déjà importés ; la revendeuse
  les voit sans les modifier.
- Écriture hors `distrib/` uniquement par le service `products` (appel autorisé par SPEC_03).

## 3. Migrations (toutes additives)

| Migration | Contenu |
|---|---|
| `products/0014` | `ProductVariant.is_available` (défaut et `db_default` vrai), `position` (défaut 0) |
| `orders/0010` | `OrderItem.variant_snapshot` (`CharField(120)`, vide, `db_default=""`) |
| `distrib/0003` (après la `0002` du lot A) | table `WholesaleProductVariant` (article, type, valeur, disponible, position ; unicité article, type, valeur) |

Aucune reprise de données. Numéros à vérifier au démarrage.

## 4. Interrupteur et retour arrière
- `VARIANTS_ENABLED` (env, **faux** par défaut), dans `base.py` et `test.py`.
- Coupé : aucun composant de saisie, aucun bouton, `variant_ids` ignorés, commande comme aujourd'hui. Les valeurs
  enregistrées restent en base ; les choix déjà figés restent affichés.
- L'état de l'interrupteur entre dans l'empreinte de la page publique (pas de page en cache avec d'anciens boutons).
- Retour arrière : passer la variable à faux et redémarrer. Retour de code possible sans migration inverse (colonnes à
  défaut en base, table ignorée).
- Avant activation : compter les `ProductVariant` existants (commande de lecture, plan C2) ; elles deviendraient
  obligatoires à la commande (Q4).
- Une page ouverte avant l'activation reçoit « Choisissez la taille. » : recharger la page.

## 5. Écarts entre le prompt et le code
1. « Partir de `ProductVariant` » : il n'a ni disponibilité ni ordre, et son `stock` sert au fil de vente (vaudrait 0
   avec une saisie V1 : couleurs disparues sans le correctif du § 2.5).
2. HayaStudio n'a pas de « Créer un produit » propre : un lien vers le formulaire produit.
3. « Visible du livreur » : sa carte n'affiche aucun article ; on ajoute les lignes à choix seulement.
4. « Proposé d'après la catégorie » : le produit n'en a pas ; Pantalons et Enfants n'ont pas de catégorie.
5. Le catalogue de gros est une table distincte de `Product` : `ProductVariant` ne suffit pas.
6. Découpage retenu : la saisie du grossiste est dans le lot interne « Distrib » ; les boutons cliente sont dans
   « commande » (sans eux, rien à tester à l'arrêt).
7. `CLAUDE.md` dit HayaStudio non fusionné ; l'app `studio/` est dans la base, il reste un commit sur
   `task/hayastudio-v1` (fiabilité de l'import), sans fichier commun avec C.

## 6. Questions métier
- **Q1.** Valeurs exactes : pantalons de 2 en 2 ou toutes les tailles ? enfants de 2 en 2 ? palette de couleurs ?
- **Q2.** Le grossiste change ses variantes après import : propager aux revendeuses (proposé) ? Une revendeuse
  peut-elle barrer une valeur elle-même (proposé : non) ?
- **Q3.** Vente en cours : disponibilité modifiable, liste figée (proposé) ?
- **Q4.** Variantes déjà saisies dans l'admin en production : les garder obligatoires, ou les nettoyer avant activation ?
- **Q5.** Publication rapide : variantes sur les seules lignes nouvelles (proposé), ou aussi sur les produits existants ?
- **Q6.** L'indisponibilité porte sur une valeur, pas sur un couple (« 42 noir ») : suffisant en V1 ?

## 7. Réponses validées par Alex (26/12) — font foi sur les § 2 à 6

(1) Pantalons 28 à 44 de 2 en 2 ; enfants 2 à 14 ans de 2 en 2 ; couleurs : noir, blanc, rouge, bleu, vert,
jaune, rose, marron, gris, beige. (2) Changement du grossiste répercuté chez les revendeuses ; elles ne barrent
pas. (3) Vente en cours : disponibilité modifiable, liste figée. (4) Variantes déjà en production : à vérifier
avant activation. (5) Publication rapide : nouvelles lignes seulement. (6) Indisponibilité par valeur en V1.
