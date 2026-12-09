# Plusieurs photos par produit — `task/multi-images` (09/12)

Partie de `integration/spec06-fil` (c765300). Ni poussée, ni fusionnée, ni déployée.

## Fait

- `ProductMedia.role` et `is_primary` (une seule principale par produit, contrainte en base).
- Migrations : `products.0012` (schéma), `products.0013` (**RunPython** : une principale par
  produit, ordre renuméroté 0, 1, 2… ; aucun fichier touché), `subscriptions.0013` (schéma).
- Tout passe par `products/services/images.py`.
- Limite par plan (Gratuit 3, Medium 5, Pro 8, Business 10), modifiable dans l'admin
  (`PlanConfig.max_photos_per_product`, vide = défaut). Appliquée à l'ajout seulement.
- Publication rapide : bouton « + » et compteur (2/3) par ligne ; la vignette (principale)
  remplace seulement la principale.
- Envoi groupé : aperçu obligatoire (produit, vue, ajouter / remplacer, photos écartées par
  la limite). L'API `bulk-upload-images`, qui rattachait et remplaçait sans demander, est
  supprimée au profit de `preview-images` (n'écrit rien) et `add-image`. Son adresse répond
  410 « Cette page n'est plus à jour » à une page restée ouverte.
- Seuls les fichiers `nom-du-produit__vue.jpg` sont rattachés par leur nom (vues : face, dos,
  detail, porte, libre ; `__detail-2` accepté). Les autres suivent l'ordre des lignes sans photo.
- Écran vendeur : envoi multiple (photos lourdes réduites dans le navigateur), principale,
  monter / descendre, vue, suppression.
- `/f/<slug>/` et `/order/` : carrousel au doigt, toucher = visionneuse plein écran
  (`static/js/hf-gallery.js`) : miniatures, compteur et vue, pincer / toucher deux fois pour
  zoomer (original chargé à ce moment seulement), voisines préchargées, retour du téléphone,
  Échap et flèches, bouton « Commander » (ou « Épuisé » / « Vente terminée »). Une seule
  photo : ni miniatures ni compteur. Pincement vérifié par événements simulés, pas sur un
  vrai téléphone.
- `infra/scripts/smoke_test.sh` écrivait toujours dans `/tmp/hf_smoke_body` : deux
  exécutions simultanées (tests en parallèle) se lisaient l'une l'autre. Un fichier
  temporaire par exécution.
- Miniatures WebP 200 / 480 / 960 avec `srcset` ; cache public invalidé quand une photo change.

## Branche gelée (09/12)

Plus de nouvelles fonctions sur cette branche.

## Pour la fusion

Ordre : `task/form-paiement`, puis `task/hayastudio-v1`, puis cette branche. `merge-tree` ne
signale aucun conflit de texte avec chacune des deux, ni avec `main` (cette branche contient
les 24 commits de `integration/spec06-fil` absents de `main`).

- `task/form-paiement` : quatre fichiers modifiés des deux côtés (`products/api.py`,
  `products/serializers.py`, `static/js/hf-seller.js`, `templates/flash_sales/detail.html`) :
  relancer la suite et revoir la publication rapide après fusion.
- Aucune collision de numéro de migration.

## Reste à faire

- **HayaStudio** (`task/hayastudio-v1`, non fusionnée) : à la fusion,
  `studio/services/apply.py` doit appeler
  `add_product_image(product=…, image_file=…, role=…, primary=…)` sans calculer `order`
  (plus d'ordres négatifs). Sans ce changement, la case « photo principale » de Studio
  n'a plus d'effet, et ses tests ne le détectent pas. La limite par plan s'applique aussi à
  Studio (message d'erreur déjà affiché par ses vues). Ses téléchargements s'appellent `hayastudio-<n>.jpg` : pour être
  reconnus par l'envoi groupé, les nommer `nom-du-produit__vue.jpg`, ex.
  `robe-wax__dos.jpg` (`studio/views.py`, `_download`).
- Aperçu WhatsApp/OG : toujours l'image par défaut (hors périmètre).

## Au déploiement

- Les boutiques au plan Gratuit sont limitées à 3 photos par produit ; les photos
  existantes au-delà sont conservées.
- Les miniatures 960 px se créent à la première visite de chaque page.

## Tests existants modifiés

`subscriptions/tests_business_locked.py::SeedBusinessMigrationTests` utilise le modèle
historique de la migration testée (le modèle actuel a une colonne de plus). Vérifications
inchangées.

Les tests de l'ancien envoi groupé direct (`BulkUploadImagesAPITests`) sont remplacés par
`PreviewImagesAPITests` et `AddImageAPITests`, suite aux nouvelles règles (pas d'attribution
silencieuse, correspondance par nom réservée à HayaStudio).
