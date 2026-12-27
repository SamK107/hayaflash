# Lot F — Accroche de vente et ligne de produits (journal)

Branche `task/titre-vente`. Spec : `docs/specs/LOT_F_SPEC.md` (validée le 27/12). Non poussé, non
fusionné, non déployé. Interrupteur `HAYAFLASH_HEADLINES` faux par défaut (il suppose
`HAYAFLASH_ASSISTED_SALE`).

## Fait

- Table `SaleHeadline` (migration `flash_sales.0020`), liste de départ de 22 accroches (`0021`,
  données). Admin « Accroches » : ajout, modification, désactivation, ordre ; 32 caractères.
- Carte « ‹ accroche › » sur « Publier ma vente », rotation par boutique, titre écrit conservé.
- Flèches sur la page de vente côté vendeuse (POST, CSRF, propriétaire ; 403 si suspendue).
- Remplacement d'une accroche devenue fausse, avec message et `flash_sale.headline_replaced`.
- Ligne de produits sur `/f/`, `/ventes/`, `/s/`, page vendeuse, description de l'aperçu du lien.

## Décisions

- Conditions vérifiées sur le début et les prix **de la vente**. « Ce soir » est renommée « Soir »
  et « La vente de ce soir » devient « La vente du soir » (la vente peut être pour un autre jour).
- Remplacement déclenché par signaux, après validation de la transaction : enregistrement de la
  vente (début, fin, catégorie ; couvre modification, admin, ouverture anticipée), ajout, retrait
  ou modification d'un produit de la vente (publication rapide comprise) et du produit (prix, actif,
  caractéristiques). Un seul endroit, donc aucun écran oublié ; un échec ne fait jamais échouer
  l'enregistrement d'origine.
- « Titre écrit à la main » = texte absent de la liste. Une accroche dont l'admin a changé le texte
  après publication est donc traitée comme écrite : elle n'est plus remplacée.
- Ligne de produits calculée à chaque requête (une requête par page). Titre et ligne entrent dans
  l'ETag de `/f/` et `/s/` ; le cache navigateur reste de 60 s (`max-age`), comme avant.
- Feuille à part `static/css/hf-headline.css` : aucune reconstruction Tailwind.

## Textes affichés

- Carte : « Titre », boutons « Accroche précédente » / « Accroche suivante » (libellés vocaux).
- Page de vente : « Changer le titre » ; « L'accroche « X » n'était plus vraie : remplacée par « Y ». »
- Ligne : « Robes · Sacs · Parfums · Chaussures · Foulards… ».
- Aperçu du lien : « Robes · Sacs — Vente flash par <boutique>. Commandez en direct sur HayaFlash. »
- Liste de départ : voir spec § 4.

## Contrôle à l'écran (à faire, aucun navigateur lancé)

À 360 px, interrupteurs allumés :
1. « Publier ma vente » : accroche de 32 caractères entière sur deux lignes dans la carte (la
   zone ne défile pas : un mot très long pourrait être coupé).
2. `/f/`, `/ventes/`, `/s/`, page vendeuse : cinq types sous le titre, sans débordement.
3. Flèches : changer de créneau (matin, soir, samedi) et vérifier les accroches proposées.
4. Sur téléphone, après déploiement : aperçu du lien dans WhatsApp.

## Points ouverts (hors périmètre, non corrigés)

- `flash_sales/tests_review_fixes.py::test_title_is_rebuilt_for_the_new_day` échoue certains jours
  (ex. dimanche 27/12), aussi sur la base `eb3d2e0` : le titre attendu coïncide avec l'ancien.
- « Dupliquer » crée « Copie de <accroche> », traité comme un titre écrit.
- Changer le type de la boutique, ou `HAYAFLASH_PROMO_DISPLAY`, ne revérifie pas les ventes déjà
  publiées (rien n'est déclenché avant la prochaine modification de la vente ou d'un produit).
- Pendant la reprise du travail, la copie de la spec dans le worktree était revenue à la version
  « à valider » (identique à `2976123`) ; restaurée depuis le dernier commit.

## Retour arrière

`HAYAFLASH_HEADLINES=false` puis redémarrage : écrans du lot B ; les titres enregistrés restent.
La table peut rester ; pour la retirer : `migrate flash_sales 0019`.

## Texte proposé pour CLAUDE.md

> **Accroches et ligne de produits (lot F, `HAYAFLASH_HEADLINES`, faux par défaut, suppose
> `HAYAFLASH_ASSISTED_SALE`)** : liste en base (`SaleHeadline`, admin « Accroches »), logique dans
> `flash_sales/services/headlines.py` ; l'accroche est enregistrée dans `FlashSale.title`. Les
> conditions portent sur la vente, jamais sur le moment de sa création. Un titre absent de la liste
> est « écrit » et n'est jamais remplacé. La ligne de produits
> (`flash_sales/services/product_line.py`) est calculée à l'affichage, jamais stockée.

## Contrôles (27/12)

- Suite complète sans `DISTRIB_ENABLED`, sur `669b417` : 3433 réussis, 10 ignorés, 1 échec (test
  dépendant de la date, cité ci-dessus), 686 s.
- `ruff check . --select E,F,W --ignore E501` et `makemigrations --check` : rien à signaler.
- Interrupteur coupé : 18 rendus (`/f/`, `/ventes/`, `/s/`, création, « Refaire », page vendeuse)
  identiques à `eb3d2e0`, hors heures et jetons.

## Corrections après relecture et contrôle à l'écran

- Titre écrit à la main jamais remplacé, même identique à une accroche : entrée d'audit
  `flash_sale.title_typed` (sans colonne) posée par « Publier ma vente », « Refaire », la
  modification (si le titre change), la saisie assistée et l'admin. Les flèches écrivent
  `flash_sale.headline_turned` : la règle normale reprend et le message de remplacement disparaît.
  Rien n'est écrit interrupteur coupé : un titre saisi pendant ce temps n'est pas protégé s'il est
  identique à une accroche.
- La protection dépend du journal d'audit : ne pas purger ces actions tant que la vente n'est pas
  terminée.
- Ligne de produits ajoutée sur `/f/` avant l'ouverture ; page « vente terminée » inchangée.
- Choix aux flèches conservé après une erreur de formulaire ; espaces des accroches normalisés ;
  colonne admin « Fiche » ; un contrôle par vente et par transaction ; test d'ouverture anticipée à
  horloge figée.
- À revoir à l'écran : `/f/` avant l'ouverture, à 360 px.
- Suite complète sans `DISTRIB_ENABLED`, sur `55bdb6b` : 3448 réussis, 10 ignorés, 1 échec (le test
  du lot B dépendant de la date), 759 s. Interrupteur coupé : 21 rendus identiques à `eb3d2e0`.
