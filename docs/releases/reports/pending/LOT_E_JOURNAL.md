# Journal : lot E (nom de produit sans écrire), réuni avec D2

Branche `task/nom-produit`, base `origin/integration/spec06-fil` (`1414597`). Ni push ni fusion.

## Fait

- Spec marquée « Validée le 26/12 ».
- `products/services/naming.py` : listes, contrôle des valeurs, composition du nom et des détails.
- Réglage `HAYAFLASH_SIMPLE_PRODUCT` (faux par défaut).
- « Nouveau produit » simple (`_simple_fields.html`, `hf-simple.css`, `simpleProduct()`).
- Publication rapide : mode simple par défaut, « Mode avancé » = grille actuelle.
- API `bulk-update` : `product_new.choices` (réglage actif seulement) ; une valeur hors liste annule tout le lot.
- « Publier ma vente » > « Plus d'options » : aperçus plus haut, « Comme ma boutique », grand bouton photo.

Aucune migration, aucune `ProductVariant`. Saisie assistée, import grossiste, écran de modification et `create.html` inchangés.

## À faire (mainteneur)

- Activer en staging : `HAYAFLASH_SIMPLE_PRODUCT=true` dans le `.env`, puis recréer `web`.
- Ajouter la variable à `.env.example` (fichier non lu par l'agent).
- Contrôle à l'écran ci-dessous (aucun navigateur utilisé pendant le lot).

## Textes affichés

| Écran | Textes |
|---|---|
| Nouveau produit | « Type d'article », « Pour qui », « Couleur », « Taille », « Prix (FCFA) », « Quantité », « − », « + » (lus « Enlever 1 », « Ajouter 1 »), « Plus d'options », « État », « Marque », « Nom de la marque », « Nom » |
| Publication rapide | « Mode avancé », « Mode simple », « L'ancien prix sera barré. La cliente paie le prix. », « En vente », « Nouveau produit », « Ancien prix (facultatif) », « Retirer cette ligne », « Publier » (retrait seul), « Modifications enregistrées. » |
| Erreurs | « Choisis le type d'article. », « Mets le prix. », « Mets la quantité. », « L'ancien prix doit être plus grand que le prix. », « Choix non reconnu. Recharge la page puis recommence. », « Marque trop longue (40 caractères au plus). », « Ce champ ne peut être vide. » (API) |
| Plus d'options (vente) | « Comme ma boutique », « Choisir une photo » |

## Décisions

- « Article N » : seulement avec le type « Autre » ; sans type ni nom écrit, refus.
- Un nom écrit à la main suffit sans type.
- Tailles : lettres XS à 3XL ; pantalon 28 à 44 de 2 en 2 ; enfant 2 à 14 ans de 2 en 2 ; pointures 36 à 46 ; parfum 30, 50, 100 ml. Sac et Foulard sans taille.
- Un choix facultatif se retire en le touchant une seconde fois.
- Mode simple : une nouvelle ligne démarre à la quantité 1 (0 en mode avancé, inchangé).
- Mode simple, vente en cours : prix d'un produit déjà en vente non modifiable.

## Corrections après relecture

- Publication rapide simple : toute ligne cochée au prix non figé demande un prix > 0, produit existant
  compris. La page envoie `paid_price` ; le serveur refuse (« Mets le prix. ») s'il est vide ou nul.
- Décocher « En vente » retire le produit de la vente (`is_active=false`, prix et ordre du lien, stock
  inchangé). Un refus (produit commandé, vente en cours) s'affiche sur la ligne. Un lien inactif se
  recharge décoché. Publier reste possible pour un retrait seul.
- Nouveau produit : après erreur, « Plus d'options » s'ouvre si « Autre » sans nom, ou champ replié
  rempli ou en erreur.
- Nouveau produit de la Publication rapide : quantité vide ou 0 refusée à l'écran (pas par le serveur) ;
  à l'échec, défilement jusqu'à la première ligne en erreur ; erreurs du serveur sur leur ligne.
- Limite : le contrôle du prix par le serveur ne porte que sur les envois qui contiennent `paid_price`
  (la page en mode simple).
- **Non corrigé, à la demande du pilote** : le mineur 4 de la relecture, sur le mode avancé. Le mode
  avancé est inchangé (un prix vidé y retire la promo, décocher n'y retire pas le produit).

## Contrôle à l'écran (téléphone, 360 à 375 px)

1. Nouveau produit : photo, type, pour qui, couleur, taille, prix, quantité ; vérifier le nom et la description créés.
2. « Autre » ouvre « Plus d'options » ; un nom écrit reste.
3. Publication rapide : Prix 5000 et Ancien prix 7000 (barré 7000, payé 5000) ; Ancien prix inférieur refusé.
4. Passer en « Mode avancé » puis « Mode simple » : valeurs conservées.
5. Photos groupées puis publication ; galerie limitée par le plan.
6. Produit existant : Prix sous le catalogue (barré), égal (rien), au-dessus (rien).
7. « Publier ma vente » > « Plus d'options » : les trois corrections.
8. Interrupteur coupé : écrans actuels.
9. Vider le prix d'un produit en promo puis Publier : « Mets le prix. », la page défile jusqu'à la ligne.
10. Décocher « En vente », Publier, recharger : la ligne reste décochée et le produit n'est plus en vente.

## Points ouverts

- Pointures 36 à 46 aussi pour « Enfant » (liste de la spec) : sans tailles d'enfant.
- La logique JavaScript n'a pas d'outil de test dans le projet ; vérifiée une fois avec un script Node jetable.
- `.hf-error` (erreur de description) n'est pas stylée sur `product_form.html` : antérieur, non corrigé.

## Retour arrière

`HAYAFLASH_SIMPLE_PRODUCT=false` puis recréer `web` : écrans actuels, les noms déjà composés restent.
Les trois corrections de « Plus d'options » ne dépendent pas de ce réglage : `git revert` du commit
`fix(flash_sales)`.

## Texte proposé pour CLAUDE.md

> **Nom de produit sans écrire (lot E / D2)** : `HAYAFLASH_SIMPLE_PRODUCT` (faux par défaut) active le
> « Nouveau produit » simple et la Publication rapide en mode simple. Listes et composition du nom :
> `products/services/naming.py` seulement (valeur hors liste refusée côté serveur ; un nom écrit n'est
> jamais remplacé). Choix rangés dans `Product.characteristics`, aucune `ProductVariant`. En mode simple,
> « Prix » = ce que la cliente paie, « Ancien prix » = prix barré. Spec : `docs/specs/LOT_E_SPEC.md`.

## Vérifications

- Suite complète (sans `DISTRIB_ENABLED`) : 3356 réussis, 10 ignorés, 1152 sous-tests, 11 min 57 (12 min 02 au total).
- `ruff check . --select E,F,W --ignore E501` : propre.
- Interrupteur coupé : HTML de « Nouveau produit » et de la Publication rapide identique à celui d'avant le lot (lignes non vides).
- Aucun build (pas de reconstruction Tailwind).
- Après les corrections de relecture : suite complète 3363 réussis, 10 ignorés, 1160 sous-tests, 12 min 27 (12 min 32 au total) ; ruff propre ; interrupteur coupé, HTML inchangé.
