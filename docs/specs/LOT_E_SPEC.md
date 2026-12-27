# Lot E : nom de produit sans écrire (SPEC)

**Validée le 26/12.** Réponses : D2 et lot E réunis (§ 2.1) ; listes du § 4 retenues ; quantité visible, départ 1.

Branche `task/nom-produit`, partie de `origin/integration/spec06-fil` (`1414597`).

Objectif : une vendeuse peu ou pas lettrée ajoute un produit en touchant des images.

## 1. Constats (code lu)

| Sujet | Constat | Source |
|---|---|---|
| Nom | `Product.name`, obligatoire, 255 caractères | `products/models.py:32` |
| Détails | `Product.characteristics` (JSON) existe et n'est lu nulle part hors admin | `products/models.py:48`, `products/services/crud.py:21` |
| Variantes | `ProductVariant(type, value)` existe ; la couleur est lue par le fil des ventes si `stock > 0` | `products/models.py:190`, `analytics/services/sale_feed.py:80` |
| Catégorie | Le produit n'en a pas ; la vente a `effective_category` | `flash_sales/models.py:152` |
| Ajout un par un | `ProductForm` : nom, description, prix, quantité, unité, ordre | `products/forms.py` |
| Publication rapide | Grille ; création par `bulk-update` puis `create_product` | `templates/products/quick_publish.html`, `products/api.py:120-175` |
| Autres créations | Saisie assistée par l'équipe et import grossiste : **non concernés** | `assist/services.py`, `distrib/services/allocation.py` |

## 2. Conflits avec les lots existants

1. **Lot D, sous-lot D2** (validé, pas encore codé) : il refait les mêmes deux écrans et propose le nom
   « Article N ». Proposition : **réunir D2 et le lot E en un seul chantier**, sous le même interrupteur
   `HAYAFLASH_SIMPLE_PRODUCT` (faux par défaut). « Article N » ne sert que si aucun type n'est choisi.
2. **Lot C** (tailles et couleurs choisies par la cliente) : ici, tailles et couleur **décrivent** seulement le
   produit ; la cliente ne les choisit pas encore. Elles sont rangées dans `characteristics`, sans créer de
   variantes ; le lot C les reprendra comme valeurs de départ.
3. **Lots A et B** : aucun changement de comportement.

## 3. Comportement (interrupteur activé)

Ordre à l'écran : photo, type d'article, pour qui, couleur, taille, prix, quantité (− / +, départ 1).
« Plus d'options » : état, marque, nom écrit à la main, description et vocal, unité, ordre.

- **Obligatoires** : type d'article et prix. Le reste est facultatif ; rien n'est coché d'avance.
- **Nom** : `<Type> <pour qui> <marque> · <Couleur>`, sans accord. Ex. « Chaussures femme · Noir ».
- **Détails** : « Taille : 38, 39, 40 · Neuf », placés au début de la description quand elle est vide.
- **Neuf / Occasion** : choisi par la vendeuse, jamais supposé.
- **Marque** : seulement si choisie. Jamais « original » ni « authentique » ajoutés.
- **Autre** : ouvre le champ « Nom ». Un nom écrit à la main n'est jamais remplacé.
- Modifier un produit existant : écran actuel, inchangé.
- **Publication rapide** : mode simple par défaut avec les mêmes choix par ligne ; « Mode avancé » = grille actuelle.
- Le serveur recompose et vérifie le nom : une valeur hors liste est refusée.

## 4. Listes proposées (dans le code, à relire)

| Catégorie de la vente | Types d'article | Pour qui | Tailles |
|---|---|---|---|
| Mode | Robe, Boubou, Chemise, Pantalon, T-shirt, Jupe, Sac, Foulard | Femme, Homme, Enfant | XS à 3XL ; pantalons 28 à 44 ; enfants 2 à 14 ans |
| Chaussures | Chaussures, Sandales, Baskets, Talons, Bottes | Femme, Homme, Enfant | 36 à 46 |
| Beauté | Parfum, Crème, Maquillage, Savon, Huile, Perruque, Mèches | — | 30, 50, 100 ml (parfum) |
| Électronique | Téléphone, Écouteurs, Chargeur, Montre, Télévision, Ventilateur | — | — |
| Alimentation | Riz, Huile, Sucre, Lait, Jus, Épices | — | — |
| Maison | Drap, Rideau, Tapis, Marmite, Vaisselle, Lampe | — | — |
| Autre ou vide | Autre | — | — |

Couleurs (lot C) : Noir, Blanc, Gris, Beige, Marron, Rouge, Rose, Orange, Jaune, Vert, Bleu, Violet, Doré, Argenté.
Marques : liste courte par catégorie (Chaussures : Nike, Adidas, Puma ; Électronique : Samsung, Tecno,
Infinix, iPhone, Itel), sinon « Autre marque » à écrire.

Icônes : celles déjà embarquées (Lucide) ; il n'en existe pas pour chaque type, le mot reste sous l'icône.

## 5. Questions

1. Réunir D2 et le lot E (§ 2.1) ? Proposition : oui.
2. Les listes du § 4 conviennent-elles ? Ajoute ou retire des types et des marques.
3. Quantité visible à l'écran, départ 1 (déjà validé pour D2) : on garde.

## 6. Retour arrière

Interrupteur à `false` : écrans actuels. Les noms déjà composés restent. Aucune migration.
