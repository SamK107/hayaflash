# Lot F — Accroche de vente et ligne de produits

Statut : **à valider**. Aucun code avant validation.
Branche : `task/titre-vente` (depuis `integration/spec06-fil`, `eb3d2e0`).

## 1. But

Chaque vente (2 h, renouvelée souvent) a un titre attirant sans rien écrire :

> **Habille-toi comme une reine**
> Robes · Sacs · Parfums · Chaussures · Foulards…

## 2. Interrupteur

`HAYAFLASH_HEADLINES`, faux par défaut. Coupé : rien ne change (titres du lot B).
Il suppose `HAYAFLASH_ASSISTED_SALE` ; l'ancien écran `create.html` n'est pas touché.

## 3. L'accroche

- Écran « Publier ma vente » : une seule carte, **‹ accroche ›**. Les boutons « Autres idées »
  et les anciennes phrases (« Notre vente articles », « À vendre : les articles ») disparaissent.
- Une accroche est proposée d'office. Elle change à chaque vente : la suivante de la liste
  après la dernière utilisée par la boutique, jamais deux fois de suite la même.
- Toucher le texte permet d'écrire le sien (**à confirmer**). Un titre écrit n'est jamais remplacé.
- La page de la vente (côté vendeuse) offre les mêmes flèches, pour changer après avoir ajouté
  les produits. Le lien déjà partagé ne change pas.
- « Refaire ma dernière vente » prend une nouvelle accroche.
- 32 caractères au plus (règle actuelle).
- L'accroche est enregistrée dans `FlashSale.title` : toutes les pages existantes continuent
  de fonctionner.

## 4. La liste, gérée par l'admin

Table « Accroches » : texte, type de produits (ou tous), condition, active, ordre.
Ajout, modification, retrait et ordre dans l'admin, sans redéploiement.

Conditions (l'accroche n'est proposée que si elle est vraie) :

| Condition | Proposée |
|---|---|
| Toujours | toujours |
| Ce soir | vente du jour commençant à 17 h ou après |
| Matin | vente commençant avant 12 h |
| Week-end | vente du samedi ou du dimanche |
| Prix barré | au moins un produit avec un prix barré affiché |
| Au choix seulement | jamais d'office ; accessible avec les flèches |

Si une condition cesse d'être vraie (date changée, prix barré retiré), l'accroche choisie dans
la liste est remplacée par une autre. Si la liste est vide, les titres du lot B reviennent.

À la création, une vente n'a pas encore de produits : « Prix barré » ne s'applique qu'à
« Refaire ma dernière vente » et à la page de la vente.

### Liste de départ

| Type | Accroches | Condition |
|---|---|---|
| Tous | « À ne pas rater » · « Choisis pour toi » · « Fais-toi plaisir » | Toujours |
| Tous | « La vente de ce soir » | Ce soir |
| Tous | « Les bonnes affaires du matin » | Matin |
| Tous | « Spécial week-end » | Week-end |
| Tous | « Prix en baisse » | Prix barré |
| Tous | « Nouvel arrivage » · « Déstockage » | Au choix seulement |
| Mode | « Habille-toi comme une reine » · « Prête pour la fête » · « Ton style du jour » | Toujours |
| Chaussures | « Trouve ta paire » · « Du style à tes pieds » | Toujours |
| Beauté | « Prends soin de toi » · « Brille comme jamais » | Toujours |
| Électronique | « Les bons appareils » · « Reste branché » | Toujours |
| Alimentation | « Remplis ta cuisine » · « Pour la famille » | Toujours |
| Maison | « Embellis ta maison » · « Pour ton intérieur » | Toujours |

Plusieurs accroches supposent une cliente (« reine », « Prête ») : l'admin peut les désactiver.

## 5. La ligne de produits

- Calculée à l'affichage à partir des produits **actifs** de la vente : jamais figée. Ajouter,
  retirer ou changer un produit la met à jour. La vendeuse n'a rien à choisir en plus.
- Mots : le type d'article du lot E, au pluriel (« Robes », « Sacs »), sans doublon, dans l'ordre
  des produits, cinq au plus, puis « … ».
- Un produit sans type (nom écrit, type « Autre », produit ancien) n'y figure pas. Aucun type :
  pas de ligne.
- Affichée sous l'accroche : page publique `/f/`, listes `/ventes/` et boutique `/s/`, page de la
  vente côté vendeuse. Le message WhatsApp et l'aperçu du lien ne changent pas dans ce lot.
- La boutique peut vendre de tout : la ligne mélange librement les catégories.

## 6. Données et risques

- Une table nouvelle (`SaleHeadline`) : migration de schéma, puis migration de données séparée
  pour la liste de départ. Aucune colonne ajoutée aux ventes.
- Ne pas alourdir les listes publiques : une requête groupée pour les lignes de produits
  (vérifiée par test).
- Retour arrière : `HAYAFLASH_HEADLINES=false` ; les titres déjà enregistrés restent.

## 7. Hors lot

Saisie vocale du titre, image bannière, traduction, ligne de produits dans WhatsApp.
En marge : le message du marché fermé dirait « jusqu'à minuit » au lieu de « à 00 h ».
