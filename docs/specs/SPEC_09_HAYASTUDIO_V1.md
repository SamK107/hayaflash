# SPEC 09 — HayaStudio V1

Statut : **brouillon à valider** (Alex). Branche `task/hayastudio-v1`. Remplace et absorbe `SPEC_02_STUDIO_PHOTO.md`
(détourage seul, jamais codé) : on ne duplique rien, SPEC_02 reste la référence pour la mesure VPS du 22/10/2026
(8 Go RAM, ≈ 6,5 Go dispos, budget worker studio 1,5 Go en prod / 1 Go en staging).

Nom officiel dans l'interface : « HayaStudio ». Module Django : `studio`.

## 1. Constats d'audit (S0)

| Constat | Source |
|---|---|
| Aucune app `studio/` n'existe | arborescence du dépôt |
| SPEC_02 (détourage) prête mais « non lancée » : D7 impose « Mon stock avant Studio » | `docs/specs/C_SPEC.md:18`, `:101`; `docs/EXECUTION_V2.md:43` |
| Studio rangé dans le plan BUSINESS (#3) et en vague 2 | `docs/EXECUTION_V2.md:56`, `docs/ROADMAP_V2_V3.md:222` |
| Mesure RAM VPS faite le 22/10 : feu vert | `docs/ROADMAP_V2_V3.md:50`, `SPEC_02 §2` |
| Boutique = `accounts.SellerProfile` (nom, avatar, `public_slug`) | `accounts/models.py:89` |
| Photos produit = `ProductMedia.file` (ImageField), création via `products.services.crud.add_product_image` | `products/models.py:95`, `products/services/crud.py:84` |
| Redimensionnement auto 1600 px à l'upload dans `ProductMedia.save()` | `core/services/image_optimize.py` |
| Noms de fichiers aléatoires : `RandomUploadPath` ; validateurs `IMAGE_VALIDATORS` (taille, extension, contenu) | `core/uploads.py`, `core/validators.py:116` |
| Fichiers privés servis par Django + `X-Accel-Redirect` (`/_protected_media/`) | `delivery/views.py:255-285`, `config/settings/base.py:377` |
| Celery : worker `-Q default,flash_sales,notifications` ; test qui impose que toute tâche parte dans une file écoutée | `docker-compose.production.yml:160`, `core/tests_celery_queues.py` |
| Saisie assistée : staff, sélecteur par `seller_id` dans l'URL | `assist/urls.py`, `assist/views.py` |

**Décision de gouvernance à acter** : D7 (« Mon stock avant Studio ») est levée par la présente demande (HayaStudio V1
prioritaire pour les boutiques maison). Le plan d'accès (BUSINESS vs tous plans) est traité par SPEC_08 :
en V1, HayaStudio est ouvert à toutes les boutiques actives, avec quota quotidien.

## 2. Périmètre V1 (rien de plus)

Accès : vendeuse (sa boutique) ; staff (n'importe quelle boutique, sélecteur). Entrées : photo importée sans fiche
produit, produit existant, lot 20–50 photos. Traitements : détourage, fond (blanc / couleur / couleur de charte),
ombre, recadrage centré, « Améliorer » (Pillow). Original toujours conservé ; détourage raté ⇒ on garde l'original.
Formats 1:1, 4:5, 9:16 ; exports JPG (réseaux) et WebP (site). Charte boutique (couleur, logo, 1 police sur 3,
fond par défaut). 5 affiches (S3). « Appliquer au produit » (S3). Galerie par boutique. Mode lot (S3). Indicateurs (S4).

## 3. Détourage : choix du modèle

Candidats `rembg` (ONNX, CPU) : `u2netp` (≈ 4 Mo), `silueta` (≈ 43 Mo), `isnet-general-use` (≈ 170 Mo, retenu par SPEC_02).
Choix par défaut dans le code : `isnet-general-use` (**à remplacer par `silueta`, voir §10**), repli configurable `STUDIO_REMBG_MODEL`. La comparaison chiffrée
(qualité sur 10 produits, temps, RAM) est le livrable du point d'arrêt (§9) ; le modèle est un réglage, pas du code.
Licences : `rembg` MIT ; `onnxruntime` MIT ; modèles U²-Net / IS-Net : Apache-2.0 ; polices Google Fonts en OFL
(Poppins, Inter, Montserrat — déjà vendorisées ou vendorisables dans `static/fonts/`). À reconfirmer à l'installation
(fichier `LICENSE` de chaque paquet) avant tout déploiement.

## 4. Architecture

- App `studio/` : `models.py`, `services/` (opérations métier : `images.py` Pillow pur, `processing.py`, `limits.py`,
  `access.py`), `providers/` (`base.py` interface `CutoutProvider`, `local_provider.py` rembg local, import **paresseux**),
  `tasks.py`, `views.py`, `urls.py`, `admin.py`, templates `templates/studio/`.
- Pas de crédits, facturation, plugins en V1. L'interface `CutoutProvider` permet un fournisseur externe en V2 (SPEC_07 lot C).
- Celery : file dédiée `studio`, worker dédié `worker-studio` (`-Q studio -c 1 --max-tasks-per-child=50`), modèle chargé
  une fois par processus (cache module), `mem_limit` sur le conteneur, `soft_time_limit=90`, `time_limit=120`.
  Le worker existant ne consomme pas `studio`. Image dédiée (étape Dockerfile `studio`, `requirements-studio.txt`),
  l'image `web` n'embarque ni `rembg` ni `onnxruntime`.
- Interrupteur `STUDIO_ENABLED` (env, **faux par défaut**) : coupé ⇒ URLs en 404, aucun lien, aucune tâche acceptée.

## 5. Modèles (migrations additives uniquement)

- `StudioAsset` : `shop` (FK SellerProfile), `original` (ImageField, `RandomUploadPath("studio/originals")`), `original_name`
  (nettoyé, affichage), `width`, `height`, `product` (FK Product, null), `uploaded_by` (FK User, null), `created_at`.
- `StudioJob` : `asset`, `shop`, `status` (pending/processing/done/failed), `params` (JSON : background, color, shadow,
  fmt, enhance), `error_message`, `duration_ms`, `created_at`, `started_at`, `finished_at`.
- `StudioCreation` : `shop`, `asset`, `job` (null), `kind` (`cutout`), `image` (WebP), `fmt` (1:1/4:5/9:16), `product`
  (FK, null), `applied_media` (FK ProductMedia, null), `keep_until`, `created_at`.
- `ShopBrandKit` : `shop` (OneToOne), `primary_color`, `logo`, `font` (poppins/inter/montserrat), `default_background`.
- `StudioSettings` (singleton admin) : `daily_limit_per_shop` (30), `max_batch` (50), `max_upload_mb` (10).
- Aucune modification de `products/`, `orders/`, `payments/`. Les créations sont rattachées aux produits par FK depuis
  `studio` seulement (aucune colonne ajoutée ailleurs).

## 6. Traitement (service `processing.run_job`)

1. Ouvrir l'original, `exif_transpose`, réduire à 2 000 px (côté long) avant l'IA.
2. `provider.cutout(img)` → RGBA. Échec / exception / image quasi vide (< 2 % d'alpha) ⇒ **repli sur l'original** : la
   création est faite avec l'original centré sur le fond, `StudioJob.status=done` avec avertissement (`error_message`
   lisible : « Le détourage n'a pas marché, l'original est conservé »), jamais de perte.
3. Recadrage sur `getbbox` de l'alpha, marge, produit centré à ~85 % du cadre.
4. Fond (blanc / couleur / charte) ; ombre douce optionnelle (ellipse floutée sous le produit) ; « Améliorer » :
   `ImageOps.autocontrast`, `ImageEnhance` luminosité/contraste/netteté modérés.
5. Sortie au format choisi (1:1 = 1080×1080, 4:5 = 1080×1350, 9:16 = 1080×1920). Stockage en WebP (site) ; l'export JPG est
   généré à la demande à partir de la création.
6. Durée mesurée dans `duration_ms`.

## 7. Limites, sécurité, conservation

- 10 Mo / fichier (validateurs existants), lot ≤ 50, quota 30 traitements / boutique / jour (réglable, **staff exempté**).
- Types MIME vérifiés par Pillow (`validate_image_content`), noms aléatoires, aucune URL `/media/` publique : tout passe par
  `studio:file` (contrôle d'accès par boutique, `X-Accel-Redirect` en staging/prod, `Cache-Control: private, no-store`).
- Isolation : toute requête filtre par `shop` ; une vendeuse ne voit jamais une autre boutique ; staff via `?shop=<id>`.
- Conservation (S4, Celery beat sur la file `studio`) : originaux et images appliquées gardés ; créations non appliquées
  supprimées à 90 j ; fichiers temporaires à 24 h.
- Boutique suspendue ⇒ lecture seule (middleware existant `SuspendedShopReadOnlyMiddleware`, aucune exemption ajoutée).

## 8. Interface

Templates Django + Alpine.js + Tailwind (build statique existant : **toute nouvelle classe exige de reconstruire**
`static/vendor/tailwind/tailwind-hayaflash.css`, cf. `docs/FRONTEND_VENDORING.md`), mobile d'abord, sans script inline
(CSP) : le JS va dans `static/js/hf-studio.js`. Textes en français en dur, tutoiement.
Pages : `/studio/` (galerie + import), `/studio/charte/`, `/studio/photo/<id>/` (traiter/aperçu), `/studio/fichier/…` (accès contrôlé).

## 9. Lots, point d'arrêt, critères

- **S1 Socle** : app, modèles, droits, import, galerie, charte, tests d'isolation.
- **S2 Traitement** : détourage, fond, ombre, recadrage, Améliorer, formats, file Celery, mesure.
- **POINT D'ARRÊT** : 10 exemples avant/après (habit uni, wax/motif, chaussure, sac, parfum, cosmétique) + mesures temps/RAM.
- S3 (affiches, appliquer, lot) et S4 (limites, conservation, indicateurs, mode admin, E2E Playwright) après validation.
- Critères : CI verte, couverture `studio` ≥ 80 %, aucune régression, mesure RAM staging consignée ici (§10).

## 10. Mesures

Mesure **locale** du 06/12/2026 (10 photos de démo) : isnet-general-use 4,5 s et pic 1,7 Go ; silueta 2,2 s et pic 0,86 Go ;
u2netp 0,9 s et pic 0,80 Go. Qualité isnet ≈ silueta sur ce jeu. **isnet dépasse le budget 1 Go / 1,2 Go** : recommandation
silueta, à confirmer sur vraies photos. Détail : `docs/releases/reports/pending/HAYASTUDIO_MESURES.md`.
**Mesure staging : non faite** (accord d'Alex requis).

## 11. Plan de tests

Isolation (A ne voit pas B, 404 fichier d'une autre boutique), staff multi-boutiques, interrupteur coupé ⇒ 404, import
(MIME, taille, lot > 50), quota (vendeuse refusée, staff exempté), pipeline Pillow (formats, centrage, fond, ombre),
repli sur l'original, tâche Celery (mock provider), conservation, validité des migrations (additives).
