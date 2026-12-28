# Lot F — Accroche de vente et ligne de produits

Validée le 27/12. Écriture libre du titre conservée.
Les précisions du § 8 priment. En particulier, « Ce soir », « Matin », « Week-end » et « Prix barré »
se vérifient sur la date de début et les prix **de la vente**, jamais sur le moment où on la crée.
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
- Toucher le texte permet d'écrire le sien. Un titre écrit n'est jamais remplacé.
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
| Soir | vente commençant à 17 h ou après (0 h - 4 h 59 comprises), quel que soit le jour |
| Matin | vente commençant avant 12 h |
| Week-end | jour de la vente samedi ou dimanche (la nuit compte pour la veille) |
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
| Tous | « La vente du soir » | Soir |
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
  vente côté vendeuse, et aperçu du lien dans WhatsApp (description de l'aperçu, voir § 8).
- La boutique peut vendre de tout : la ligne mélange librement les catégories.

## 6. Données et risques

- Une table nouvelle (`SaleHeadline`) : migration de schéma, puis migration de données séparée
  pour la liste de départ. Aucune colonne ajoutée aux ventes.
- Ne pas alourdir les listes publiques : une requête groupée pour les lignes de produits
  (vérifiée par test).
- Retour arrière : `HAYAFLASH_HEADLINES=false` ; les titres déjà enregistrés restent.

## 7. Hors lot

Saisie vocale du titre, image bannière, traduction, texte du message WhatsApp pré-rempli.
En marge : le message du marché fermé dirait « jusqu'à minuit » au lieu de « à 00 h ».

## 8. Précisions de validation (27/12)

1. **Date de la vente.** « Soir » (ex « Ce soir »), « Matin » et « Week-end » se vérifient sur la date et l'heure
   de début de la vente, jamais sur celles de sa création (une vente de 0 h à 4 h 59 appartient au
   soir de la veille). La vente pouvant être pour un autre jour, « La vente de ce soir » devient
   « La vente du soir ». Si la date ou un prix change, une accroche devenue fausse est remplacée.
2. **Titre stable après publication.** Une fois la vente publiée, le titre ne change plus tout
   seul : affiche et lien partagé restent cohérents. Les flèches restent un geste volontaire de la
   vendeuse. Seule exception : l'accroche de la liste devenue fausse ; elle est remplacée, la
   vendeuse voit un message (« L'accroche « X » n'était plus vraie : remplacée par « Y ». ») et une
   entrée `flash_sale.headline_replaced` est écrite au journal d'audit (ancien et nouveau titre).
   Un titre écrit à la main n'est jamais remplacé. Une vente terminée ou annulée ne change pas.
3. **Accroches adressées à une femme.** Chaque accroche a une liste de types de produits autorisés
   (plusieurs possibles, réglable dans l'admin ; vide = tous) et une case « s'adresse à une femme ».
   Une telle accroche n'est proposée que pour ses types, jamais quand le type est inconnu, ni quand
   un produit de la vente est marqué « Homme ». Départ : « Habille-toi comme une reine » (mode),
   « Prête pour la fête » (mode, chaussures, beauté).
4. **Petit écran et aperçu.** Vérifier à 360 px la plus longue accroche (32 caractères) et cinq
   types de produits : page publique `/f/` (l'affiche), listes, et balises d'aperçu du lien
   (`og:title`, `og:description`). Rien ne doit être coupé de façon gênante. Le rendu réel dans
   WhatsApp se contrôle sur le téléphone, après déploiement.
5. Branche à part, interrupteur coupé, sans bloquer les essais en cours. Aucun déploiement ni
   fusion sans l'accord d'Alex.

## 9. Liste enrichie (28/12, validée par le mainteneur)

63 accroches ajoutées aux 22 (migration `flash_sales.0023`), soit 85, au moins 10 par type.
Deux conditions de plus (migration `flash_sales.0022`) :

- **Vendredi** : jour de la vente un vendredi (la nuit compte pour la veille).
- **Entre deux dates** (fêtes) : jour de la vente entre « Du » et « Au », saisis dans l'admin,
  bornes comprises. Sans les deux dates, jamais proposée.

Comme pour le matin, le soir et le week-end, rien de tout cela n'est proposé avant qu'une date
de vente soit connue (« Autre heure » à la création) ; les flèches de la page de vente, elles,
utilisent la vraie date. Les titres qui nomment un produit sont écartés : ils répéteraient la
ligne de produits.
