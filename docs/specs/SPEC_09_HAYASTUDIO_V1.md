# SPEC 09 — HayaStudio V1

Statut : **S1 à S4 codés, en attente de validation** (Alex). Décisions du 06/12/2026 : voir § 12. Branche `task/hayastudio-v1`. Remplace et absorbe `SPEC_02_STUDIO_PHOTO.md`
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
Choix par défaut : **`silueta`** (décision du 06/12, § 12), réglage `STUDIO_REMBG_MODEL` (`u2netp`, `silueta`, `isnet-general-use` sans toucher au code), repli configurable `STUDIO_REMBG_MODEL`. La comparaison chiffrée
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
- `StudioSettings` (singleton admin) : `daily_limit_per_shop` (30), `max_batch` (50). (Pas de `max_upload_mb` : la limite est celle du validateur, § 14.)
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

- 5 Mo / fichier **envoyé** (validateur partagé `IMAGE_VALIDATORS` ; réduction dans le navigateur, § 14), lot ≤ 50, quota 30 traitements / boutique / jour (réglable, **staff exempté**).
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
silueta. **Essai sur 28 vraies photos le 06/12 : silueta 1,6 s en moyenne, 2,2 s au maximum, pic 0,85 Go ; u2netp 0,6 s, pic 0,78 Go ; silueta confirmé** (limites : scènes encombrées). Détail : `docs/releases/reports/pending/HAYASTUDIO_MESURES.md`.
**Mesure staging : non faite** (accord d'Alex requis).

## 11. Plan de tests

Isolation (A ne voit pas B, 404 fichier d'une autre boutique), staff multi-boutiques, interrupteur coupé ⇒ 404, import
(MIME, taille, lot > 50), quota (vendeuse refusée, staff exempté), pipeline Pillow (formats, centrage, fond, ombre),
repli sur l'original, tâche Celery (mock provider), conservation, validité des migrations (additives).

## 12. Décisions d'Alex (06/12/2026) et état d'avancement

1. **Modèle : `silueta`**, réglable par `STUDIO_REMBG_MODEL` (défaut `silueta` dans `config/settings/base.py`) ; `u2netp` et `isnet-general-use`
   possibles sans changer le code. Le Dockerfile (étape `studio`) télécharge le modèle choisi au build (`--build-arg STUDIO_REMBG_MODEL=...`).
2. **Essai sur vraies photos** : ~20 photos de téléphone seront déposées hors dépôt dans `C:\projets\hf-photos-test` (jamais commitées) ;
   mesure locale silueta / u2netp faite le 06/12 sur 28 photos, consignée dans `HAYASTUDIO_MESURES.md`. **Fait.**
3. **D7 levée** : Alex valide que HayaStudio passe **avant** « Mon stock » (`docs/EXECUTION_V2.md` D7, `C_SPEC.md` Q3 sont donc
   dépassées sur ce point). Roadmap mise à jour sur la branche `task/gouvernance-dec-2026`.
4. **Worker studio** : profil Docker `studio`, concurrence 1, `mem_limit: 1g` et `memswap_limit: 1g` explicites (prod et dev). Le VPS héberge
   aussi la production et services.symain.africa. Jamais démarré par un `up` ordinaire.
5. **Périmètre** : S3 et S4 codés ; rien fusionné dans `main`, rien touché sur le staging (SPEC_06 et le fil de vente d'abord).
6. **CSS Tailwind** reconstruit (procédure `docs/FRONTEND_VENDORING.md`) avant les captures visuelles.

### S3 (affiches, appliquer au produit, lot)
5 gabarits Pillow (`studio/services/posters.py`) : produit + prix, promo (prix barré, -X %), vente flash (date, heure, QR de la vente avec `?s=qr`),
nouveauté, planche 4 produits (9:16). Nom et prix repris du produit (`?creation=`), modifiables. « Appliquer au produit »
(`studio/services/apply.py`) passe par `add_product_image`, ne supprime rien, option « image principale » (ordre le plus bas). Lot : import
de 2 à 50 photos, même réglage pour tout le lot, puis Garder / Ignorer et rattachement à un produit, photo par photo.
Polices : Poppins, Inter et « Affiche » (Poppins noir), converties de `.woff2` en `.ttf` (OFL, `static/fonts/studio/`).
**Écart au brief** : la 3e police n'est pas Montserrat (non vendorisée, téléchargement non autorisé) ; à remplacer si tu le souhaites.

### S4 (finition)
Quota 30/jour/boutique réglable en admin (`StudioSettings`), équipe exemptée ; lot ≤ `max_batch` (50) ; conservation
(`studio/services/cleanup.py`, tâche `studio.cleanup` planifiée par Celery beat **seulement si `STUDIO_ENABLED`**) : créations ignorées 24 h, créations
jamais appliquées 90 j, traitements en échec 24 h, **originaux et images appliquées jamais supprimés** ; indicateurs `/studio/indicateurs/` (équipe) ;
mode équipe avec sélecteur de boutique ; E2E Playwright `studio/e2e/` (**écrit, non exécuté** : Playwright non installé ici) et parcours équivalent
en test Django (`FlowTest`).

### Déploiement en production (procédure proposée, rien exécuté)
1. Prérequis : SPEC_06 et le fil de vente déployés et validés sur le staging ; accord d'Alex ; moment sans vente flash.
2. Sauvegarde base + médias ; tag `v-avant-studio`. Construire les images (dont `--target studio`) **avant** de toucher aux conteneurs.
3. Déployer l'image `web` avec `STUDIO_ENABLED=False` (migrations `studio.0001`, `0002` additives) ; vérifier `/health/` et les pages habituelles.
4. Variables : `STUDIO_ENABLED=True`, `STUDIO_REMBG_MODEL=silueta`, `DOCKER_IMAGE_STUDIO` (+ `IMAGE_TAG`). Route Nginx : `client_max_body_size` ≥ 10 Mo déjà en place ;
   vérifier que `/_protected_media/` couvre `studio/` (même mécanisme que l'audio de livraison).
5. `docker compose --profile studio up -d worker-studio` ; surveiller `docker stats`, `free -h`, swap pendant 48 h.
6. Retour arrière : `STUDIO_ENABLED=False` (URLs en 404, beat sans purge), `docker compose stop worker-studio`. Les images ajoutées aux produits restent. Aucune donnée existante modifiée.

## 13. Ajouts du 07/12/2026

- **Guide de prise de vue** dans HayaStudio, à l'import (`templates/studio/_guide.html`, repliable, sans script) : un seul produit, fond uni, lumière
  du jour, vues face / dos / détail / porté. La reprise dans le formulaire produit reste à SPEC_07 (lot A3), après la fusion.
- **Avertissement de détourage douteux** : champ `StudioCreation.quality_warning` (migration `studio.0003`, additive, `db_default`), affiché sur
  le résultat, la page de la création et le mode lot. Ne bloque rien. Réglage et limites : `HAYASTUDIO_MESURES.md`.
- **Organisation** : fusion dans la branche d'intégration `integration/spec06-fil` après la recette de SPEC_06, pilotée depuis une autre conversation.

## 14. Import fiable (14/12/2026)

Constat : l'écran annonçait 10 Mo, le validateur refusait au-delà de 5 Mo, et Nginx limite **toute la requête** à 10 Mo :
un lot de photos de téléphone envoyé en une fois échouait.

- **Réduction dans le navigateur** : une photo de plus de 2 000 px (côté long) ou de plus de 5 Mo est réduite à
  2 000 px et réencodée en JPEG (qualité 0,92), orientation EXIF appliquée, transparence aplatie sur blanc. Une photo
  déjà dans les limites part telle quelle. **Conséquence** : pour une photo réduite, l'« original » conservé (§ 2) est
  la version réduite, pas le fichier du téléphone.
- **Envoi une photo par requête**, avec progression. Échec passager (réseau, 5xx, 429) : un nouvel essai automatique, puis
  bouton « Réessayer les photos en échec ». Fichier refusé par le serveur (400) : affiché, non réessayé.
- Le navigateur envoie un identifiant de lot (`batch`) et une clé par photo (`key`) : un réessai après une réponse perdue
  ne crée pas de doublon (clé gardée 1 h en cache, sans migration). Un lot reste limité à `max_batch`.
- Sans JavaScript, l'ancien formulaire reste (limite Nginx de 10 Mo par envoi).
- **Limite affichée** : 5 Mo, lue depuis le validateur (une seule source).
- **Quota et lot** : le quota (30 traitements par jour) est plus petit que le lot (50). La règle ne change pas (« Traiter
  tout le lot » est refusé en entier s'il dépasse le reste du jour) ; l'écran d'import et la page du lot l'annoncent.
  L'équipe n'a pas de quota.
- **Charte** : la page d'une photo et la page d'un lot présélectionnent le fond et la couleur de la boutique.

