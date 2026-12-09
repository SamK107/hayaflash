# Plusieurs photos par produit — `task/multi-images` (09/12)

Partie de `integration/spec06-fil` (c765300). Ni poussée, ni fusionnée, ni déployée.

## Fait

- `ProductMedia.role` et `is_primary` (une seule principale par produit, contrainte en base).
- Migrations : `products.0012` (schéma), `products.0013` (**RunPython** : une principale par
  produit, ordre renuméroté 0, 1, 2… ; aucun fichier touché), `subscriptions.0013` (schéma).
- Tout passe par `products/services/images.py`.
- Limite par plan (Gratuit 3, Medium 5, Pro 8, Business 10), modifiable dans l'admin
  (`PlanConfig.max_photos_per_product`, vide = défaut). Appliquée à l'ajout seulement.
- Publication rapide : remplace la photo principale, garde le reste de la galerie.
- Écran vendeur : envoi multiple (photos lourdes réduites dans le navigateur), principale,
  monter / descendre, vue, suppression.
- `/f/<slug>/` et `/order/` : carrousel au doigt, toucher = plein écran.
- Miniatures WebP 200 / 480 / 960 avec `srcset` ; cache public invalidé quand une photo change.

## Reste à faire

- **HayaStudio** (`task/hayastudio-v1`, non fusionnée) : à la fusion,
  `studio/services/apply.py` doit appeler
  `add_product_image(product=…, image_file=…, role=…, primary=…)` sans calculer `order`
  (plus d'ordres négatifs).
- Aperçu WhatsApp/OG : toujours l'image par défaut (hors périmètre).

## Au déploiement

- Les boutiques au plan Gratuit sont limitées à 3 photos par produit ; les photos
  existantes au-delà sont conservées.
- Les miniatures 960 px se créent à la première visite de chaque page.

## Test existant modifié

`subscriptions/tests_business_locked.py::SeedBusinessMigrationTests` utilise le modèle
historique de la migration testée (le modèle actuel a une colonne de plus). Vérifications
inchangées.
